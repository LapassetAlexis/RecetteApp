"""Corriger une fiche sans la modifier : on répond à une question à la fois, et
la réponse reste dans la base de l'app. Rien ne part dans Notion.

Une correction s'applique à la lecture, pour les courses et les protéines. Elle
garde la valeur d'origine : si la fiche change plus tard, la correction de cette
ligne ne vaut plus et la question peut revenir.

    {"parts": {"de": 4, "a": 6},
     "ingredients": {clé: {"de": "3|filet", "grammes": 450, "comme": "sel", "facteur": 2.5}},
     "passees": ["poids:creme"]}            « Je ne sais pas »"""

import json
import re

from app.deps import db
from app.nutrition import _aliment, _convertir, _lire
from app.services import aliments, sous_recettes
from app.services.recettes import cached_ingredients, detail_base_servings
from app.text_utils import _normalize_form

RIEN = "sel"                # « Presque rien » : compte comme une épice
PARTS_MAX, GRAMMES_MAX = 30, 5000
SEC_EN_CUIT = 2.5           # 100 g secs donnent environ 250 g cuits
_LEGSEC = re.compile(r"haricots? (rouge|blanc|noir)|pois chiche|flageolet")
_ETAT_DIT = re.compile(r"\bsec|seche|cuit|bo[iî]te|conserve|bocal|egoutte")


def cle(ing: dict) -> str:
    return _normalize_form(str(ing.get("nom") or ""))


def _origine(ing: dict) -> str:
    return f"{ing.get('quantite') or ''}|{ing.get('unite') or ''}"


# ── Appliquer ───────────────────────────────────────────────────────────


def corriger(ligne: dict, c: dict | None) -> dict:
    """La ligne du cache d'une recette avec ses corrections (une copie). Pure."""
    if not c:
        return ligne
    out = dict(ligne)
    parts = c.get("parts") or {}
    if parts.get("a") and parts.get("de") == ligne.get("base_servings"):
        out["base_servings"] = parts["a"]
    if c.get("ingredients") and ligne.get("ingredients"):
        try:
            lignes = json.loads(ligne["ingredients"])
        except (json.JSONDecodeError, TypeError):
            return out
        for i in lignes if isinstance(lignes, list) else []:
            x = c["ingredients"].get(cle(i)) if isinstance(i, dict) else None
            if not x or x.get("de") != _origine(i) or sous_recettes.lien(i):
                continue
            if x.get("grammes"):
                i["quantite"], i["unite"] = str(x["grammes"]), "g"
            i |= {k: x[k] for k in sous_recettes.PRECISIONS if x.get(k)}
        out["ingredients"] = json.dumps(lignes, ensure_ascii=False)
    return out


# ── Questions ───────────────────────────────────────────────────────────


def _pese(ing: dict, label: str) -> bool:
    return _convertir(ing["quantite"], label, ing["unite"])[0] is not None


def questions(recette: dict, brute: dict | None, c: dict | None) -> list[dict]:
    """Ce qu'il manque pour connaître les protéines d'une fiche, le plus utile
    d'abord : [{id, genre, nom, texte, aide, valeur}]. Seulement ses propres
    ingrédients : ceux d'une sous-recette se corrigent sur la sous-recette."""
    if not brute or not brute.get("ingredients"):
        return []
    c = c or {}
    ligne = corriger(brute, c)
    ings = [i for i in cached_ingredients(ligne) if not sous_recettes.lien(i)]
    parts = detail_base_servings(ligne, recette)
    out = []
    contenu = aliments.contenu(ings, parts)
    chair = sum(contenu["groupes"].get(g, 0) for g in aliments.CHAIRS)
    if chair > aliments.VIANDE_MAX and not (c.get("parts") or {}).get("a"):
        out.append({"id": "parts", "genre": "parts", "nom": "", "valeur": parts,
                    "texte": "Toute la recette nourrit combien de personnes ?",
                    "aide": f"La fiche dit {parts}. Cela ferait {chair} g de viande ou de poisson chacun."})
    poids, inconnus, secs = [], [], []
    for i in ings:
        k = cle(i)
        label = i.get("comme") or i["nom"]
        _q, _u, nom = _lire(i["quantite"], i["unite"], label)
        a = _aliment(nom)
        quantite = f"{i['quantite']} {i['unite']}".strip()
        base = {"cle": k, "nom": i["nom"], "valeur": ""}
        if a is None:
            inconnus.append({**base, "id": f"aliment:{k}", "genre": "aliment",
                             "texte": f"« {i['nom']} » : c'est quoi ?", "aide": "L'app ne le reconnaît pas."})
        elif a[0][1] > 0 and (aliments.groupe(nom) or a[0][1] >= 3) and not _pese(i, label):
            poids.append({**base, "id": f"poids:{k}", "genre": "poids", "proteines": a[0][1],
                          "texte": f"{i['nom'][:1].upper()}{i['nom'][1:]} : quel poids pour toute la recette ?",
                          "aide": f"La fiche dit « {quantite} »." if quantite else "La fiche ne le dit pas."})
        elif _LEGSEC.search(nom) and not i.get("facteur") and not _ETAT_DIT.search(f"{nom} {i['unite'].lower()}"):
            secs.append({**base, "id": f"sec:{k}", "genre": "sec", "valeur": quantite,
                         "texte": f"{i['nom'][:1].upper()}{i['nom'][1:]} : pesés secs, ou déjà cuits ?",
                         "aide": f"La fiche dit « {quantite} », sans préciser. L'app compte un poids cuit."})
    out += sorted(poids, key=lambda q: -q["proteines"]) + inconnus + secs
    passees = set(c.get("passees") or [])
    return [q for q in out if q["id"] not in passees]


def repondre(brute: dict, c: dict | None, question: dict, valeur) -> dict | None:
    """Les corrections avec une réponse de plus ; None si elle n'est pas possible.
    `valeur` "" : « Je ne sais pas »."""
    c = json.loads(json.dumps(c or {}))
    if valeur in ("", None):
        c["passees"] = sorted({*(c.get("passees") or []), question["id"]})
        return c
    genre = question["genre"]
    if genre == "parts":
        n = _entier(valeur, PARTS_MAX)
        if not n:
            return None
        c["parts"] = {"de": brute.get("base_servings"), "a": n}
        return c
    ing = next((i for i in cached_ingredients(brute) if cle(i) == question["cle"]), None)
    if not ing:
        return None
    x = c.setdefault("ingredients", {}).get(question["cle"]) or {}
    x = x if x.get("de") == _origine(ing) else {"de": _origine(ing)}
    if genre == "poids":
        x["grammes"] = _entier(valeur, GRAMMES_MAX)
        if not x["grammes"]:
            return None
    elif genre == "aliment":
        comme = " ".join(str(valeur).split())[:60]
        if _aliment(comme) is None:
            return None
        x["comme"] = comme
    elif genre == "sec":
        if valeur not in ("sec", "cuit"):
            return None
        x["facteur"] = SEC_EN_CUIT if valeur == "sec" else 1
    c["ingredients"][question["cle"]] = x
    return c


def _entier(valeur, maximum: int) -> int | None:
    try:
        n = round(float(str(valeur).replace(",", ".")))
    except ValueError:
        return None
    return n if 1 <= n <= maximum else None


def resume(c: dict | None, brute: dict | None) -> list[str]:
    """Les corrections d'une fiche, en clair (celles qui valent encore)."""
    if not c or not brute:
        return []
    out = []
    parts = c.get("parts") or {}
    if parts.get("a") and parts.get("de") == brute.get("base_servings"):
        out.append(f"pour {parts['a']} personnes au lieu de {parts['de']}")
    for i in cached_ingredients(brute):
        x = (c.get("ingredients") or {}).get(cle(i))
        if not x or x.get("de") != _origine(i):
            continue
        if x.get("grammes"):
            out.append(f"{i['nom']} : {x['grammes']} g")
        if x.get("comme"):
            out.append(f"{i['nom']} : " + ("presque rien" if x["comme"] == RIEN else f"comme « {x['comme']} »"))
        if x.get("facteur"):
            out.append(f"{i['nom']} : " + ("pesés secs" if x["facteur"] != 1 else "déjà cuits"))
    return out


# ── Base ────────────────────────────────────────────────────────────────


async def lignes() -> dict[str, dict]:
    """Le cache des recettes, corrections comprises : ce que lisent les repas et
    les courses. Les formulaires de recette lisent la fiche d'origine."""
    cache, toutes = await db.get_all_enriched(), await db.lire_corrections()
    return {k: corriger(v, toutes.get(k)) for k, v in cache.items()} if toutes else cache
