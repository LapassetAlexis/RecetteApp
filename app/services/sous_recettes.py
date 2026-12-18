"""Sous-recettes : une recette utilisée comme ingrédient d'une autre
(« Pâte à pizza » dans « Pizza 4 fromages »).

Le lien est porté par la ligne d'ingrédient, sans nouvelle table :

    {"nom": "Pâte à pizza", "quantite": "", "unite": "",
     "sous_recette": {"id": "<notion_id>", "portions": 4}}

`portions` = portions de la sous-recette nécessaires pour `base_servings`
portions de la parente. Mise à l'échelle :
facteur_enfant = facteur_parent × portions / base_servings_enfant.

Tout le dépliage passe par ce module (fonctions pures, cache fourni par
l'appelant : {notion_id: ligne du cache}). Un code qui ignore la clé
`sous_recette` voit un ingrédient simple « Pâte à pizza » : rien ne disparaît.
Garde-fous : ids déjà visités et profondeur maximale ; sous-recette
introuvable, sans ingrédients ou en boucle → ligne simple + avertissement."""

import json
import logging

from app.deps import BASE_SERVINGS
from app.text_utils import clean_recipe_title, normalize_cached_ingredient, scale_ingredients

logger = logging.getLogger(__name__)

# Niveaux de sous-recettes dépliés au plus (pizza › pâte › levain › …).
MAX_PROFONDEUR = 3
SEP = " › "


def lien(ing) -> dict | None:
    """{id, portions} de la sous-recette portée par la ligne, ou None si la
    ligne est un ingrédient simple (ou un lien illisible)."""
    if not isinstance(ing, dict):
        return None
    sr = ing.get("sous_recette")
    if not isinstance(sr, dict):
        return None
    rid = str(sr.get("id") or "").strip()
    try:
        portions = float(sr.get("portions"))
    except (TypeError, ValueError):
        return None
    if not rid or not portions > 0:
        return None
    return {"id": rid, "portions": int(portions) if portions == int(portions) else portions}


def ingredients_du_cache(cached: dict | None) -> list[dict]:
    """Lignes d'ingrédients d'une entrée de cache (liens compris), [] si rien."""
    if not cached or not cached.get("ingredients"):
        return []
    try:
        data = json.loads(cached["ingredients"])
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    return [i for i in data if isinstance(i, dict) and str(i.get("nom") or "").strip()]


def base_portions(cached: dict | None) -> int:
    try:
        n = int((cached or {}).get("base_servings") or BASE_SERVINGS)
    except (TypeError, ValueError):
        n = BASE_SERVINGS
    return n if n > 0 else BASE_SERVINGS


def _simple(ing: dict) -> dict:
    return {"nom": str(ing.get("nom") or "").strip(), "quantite": str(ing.get("quantite") or ""),
            "unite": str(ing.get("unite") or "")}


def developper(ingredients, cache: dict, facteur: float = 1.0, chemin: tuple = (), via: str = "",
               alertes: list | None = None) -> list[dict]:
    """Liste à plat : les lignes `sous_recette` sont remplacées par les
    ingrédients de la sous-recette, mis à l'échelle. Chaque ingrédient issu
    d'une sous-recette porte `via` (« Pâte à pizza », « Pâte › Levain »).

    `chemin` : ids déjà ouverts (y mettre l'id de la recette de départ pour
    détecter qu'elle s'utilise elle-même). `alertes` reçoit les titres des
    sous-recettes gardées comme ligne simple (introuvable, vide, boucle,
    trop profonde)."""
    out: list[dict] = []
    for ing in ingredients or []:
        if not isinstance(ing, dict) or not str(ing.get("nom") or "").strip():
            continue
        sr = lien(ing)
        if sr is not None:
            enfant = cache.get(sr["id"]) if isinstance(cache, dict) else None
            lignes = ingredients_du_cache(enfant)
            raison = ("boucle" if sr["id"] in chemin else "trop profonde" if len(chemin) > MAX_PROFONDEUR
                      else "introuvable" if enfant is None else "sans ingrédients" if not lignes else "")
            if not raison:
                f = facteur * sr["portions"] / base_portions(enfant)
                titre = str(ing["nom"]).strip()
                out.extend(developper(lignes, cache, f, chemin + (sr["id"],), via + SEP + titre if via else titre,
                                      alertes))
                continue
            logger.warning("Sous-recette « %s » (%s) gardée comme ingrédient simple : %s",
                           ing.get("nom"), sr["id"], raison)
            if alertes is not None:
                alertes.append(str(ing["nom"]).strip())
        simple = _simple(ing)
        if facteur != 1 and not simple["quantite"] and any(ch.isdigit() for ch in simple["nom"]):
            # Quantité restée dans le nom (« Levure sèche: 1 g ») : lue avant la
            # mise à l'échelle, sinon elle échapperait au facteur.
            simple = (normalize_cached_ingredient(simple) or [simple])[0]
        item = scale_ingredients([simple], facteur)[0] if facteur != 1 else simple
        if via:
            item["via"] = via
        out.append(item)
    return out


def directes(ingredients, cache: dict, chemin: tuple = ()) -> list[dict]:
    """Sous-recettes de premier niveau, dans l'ordre de la liste :
    [{id, nom, portions, base, duree, ingredients (dépliés, pour les portions
    de base de la parente), ok}]. `ok` False : gardée comme ligne simple."""
    out = []
    for ing in ingredients or []:
        sr = lien(ing)
        if sr is None:
            continue
        enfant = cache.get(sr["id"]) if isinstance(cache, dict) else None
        lignes = ingredients_du_cache(enfant)
        ok = enfant is not None and bool(lignes) and sr["id"] not in chemin
        base = base_portions(enfant)
        try:
            duree = int((enfant or {}).get("cuisson_minutes") or 0)
        except (TypeError, ValueError):
            duree = 0
        out.append({
            "id": sr["id"], "nom": str(ing["nom"]).strip(), "portions": sr["portions"], "base": base,
            "duree": duree, "ok": ok,
            "ingredients": developper(lignes, cache, sr["portions"] / base, chemin + (sr["id"],)) if ok else [],
        })
    return out


def libelle_portions(portions, base: int) -> str:
    """« 1 recette (4 portions) », « ½ recette (2 portions) », « 3 portions »."""
    p = float(portions)
    n = int(p) if p == int(p) else round(p, 2)
    nb = f"{n} portion{'s' if p > 1 else ''}".replace(".", ",")
    if base and p == base:
        return f"1 recette ({nb})"
    if base and p * 2 == base:
        return f"½ recette ({nb})"
    if base and p == base * 2:
        return f"2 recettes ({nb})"
    return nb


def boucle(parent_id: str, parent_nom: str, enfant_id: str, enfant_nom: str, cache: dict) -> str | None:
    """Message d'erreur si `enfant_id` ne peut pas devenir sous-recette de
    `parent_id` (la recette elle-même, ou la parente déjà utilisée, même
    indirectement, par l'enfant) ; None sinon."""
    if not enfant_id:
        return None
    if parent_id and enfant_id == parent_id:
        return f"« {parent_nom or enfant_nom} » ne peut pas s'utiliser elle-même."
    if not parent_id:
        return None
    a_voir, vus = [enfant_id], set()
    while a_voir:
        rid = a_voir.pop()
        if rid in vus:
            continue
        vus.add(rid)
        for ing in ingredients_du_cache(cache.get(rid) if isinstance(cache, dict) else None):
            sr = lien(ing)
            if sr is None:
                continue
            if sr["id"] == parent_id:
                return f"Boucle : « {enfant_nom} » utilise déjà « {parent_nom} »."
            a_voir.append(sr["id"])
    return None


def parentes(recette_id: str, cache: dict) -> list[str]:
    """Ids des recettes qui utilisent `recette_id` comme sous-recette."""
    out = []
    for rid, row in (cache or {}).items():
        if rid != recette_id and any((lien(i) or {}).get("id") == recette_id for i in ingredients_du_cache(row)):
            out.append(rid)
    return out


def duree_totale(duree: int, sous: list[dict]) -> int:
    """Durée propre + durées connues des sous-recettes (filtre « ≤ 30 min »)."""
    return (duree or 0) + sum(s.get("duree") or 0 for s in sous if s.get("ok"))


def fmt_duree(minutes) -> str:
    """« 25 min », « 1 h », « 1 h 30 »."""
    try:
        m = int(minutes or 0)
    except (TypeError, ValueError):
        return ""
    if m <= 0:
        return ""
    if m < 60:
        return f"{m} min"
    h, r = divmod(m, 60)
    return f"{h} h {r:02d}" if r else f"{h} h"


def libelle_duree(duree, sous: list[dict]) -> str:
    """« 25 min + 1 h 30 (pâte à pizza) » : durée propre puis celle de
    chaque sous-recette connue."""
    parts = [fmt_duree(duree)] if fmt_duree(duree) else []
    for s in sous:
        if s.get("ok") and fmt_duree(s.get("duree")):
            parts.append(f"{fmt_duree(s['duree'])} ({s['nom'][:1].lower() + s['nom'][1:]})")
    return " + ".join(parts)


def fiche(recette_id: str, ingredients: list[dict], cache: dict, duree=0) -> dict:
    """Champs de la fiche : `sous_recettes` (premier niveau, dépliées pour
    la base de la recette), `utilisee_dans` [{id, nom}] et `duree_label`."""
    sous = directes(ingredients, cache, chemin=(recette_id,)) if recette_id else []
    for s in sous:
        s["libelle"] = libelle_portions(s["portions"], s["base"])
    utilisee = [{"id": rid, "nom": clean_recipe_title((cache.get(rid) or {}).get("recipe_name") or "")}
                for rid in parentes(recette_id, cache)]
    return {"sous_recettes": sous, "utilisee_dans": sorted(utilisee, key=lambda u: u["nom"].lower()),
            "duree_label": libelle_duree(duree, sous)}


# ── Formulaires Modifier / Ajouter ──────────────────────────────────────


def _cache_complet(cache: dict | None) -> dict:
    return cache if isinstance(cache, dict) else {}


def formulaire_ctx(page_id: str, ingredients: list[dict], cache: dict) -> dict:
    """Champs du bloc « Recettes utilisées comme ingrédient » : les lignes
    liées (`sous_recettes_form`, dans l'ordre) et les recettes proposées
    (`sous_recettes_choix` : recettes en cache avec des ingrédients, sauf
    celle-ci). Les lignes liées ne vont pas dans la zone de texte."""
    cache = _cache_complet(cache)
    liees = []
    for i in ingredients or []:
        sr = lien(i)
        if sr is not None:
            liees.append({"id": sr["id"], "nom": str(i.get("nom") or "").strip(), "portions": sr["portions"],
                          "base": base_portions(cache.get(sr["id"]))})
    choix = sorted(
        ({"id": rid, "nom": clean_recipe_title(row.get("recipe_name") or ""),
          "base": base_portions(row)}
         for rid, row in cache.items()
         if rid != page_id and (row.get("recipe_name") or "").strip() and ingredients_du_cache(row)),
        key=lambda c: c["nom"].lower())
    return {"sous_recettes_form": liees, "sous_recettes_choix": choix}


def saisie_brute(raw) -> list[dict]:
    """Saisie brute du bloc sous-recettes, re-proposée telle quelle après
    un refus (la sous-recette refusée comprise, pour la retirer)."""
    try:
        data = json.loads(raw) if raw else []
    except (json.JSONDecodeError, TypeError):
        return []
    out = []
    for d in data if isinstance(data, list) else []:
        sr = lien({"sous_recette": d}) if isinstance(d, dict) else None
        if sr is not None:
            out.append({"nom": str(d.get("nom") or ""), "quantite": "", "unite": "", "sous_recette": sr})
    return out


def simples(ingredients: list[dict]) -> list[dict]:
    """Ingrédients sans les lignes de sous-recette (zone de texte)."""
    return [i for i in ingredients or [] if lien(i) is None]


def lire_formulaire(raw, page_id: str, nom: str, cache: dict) -> tuple[list[dict], str | None]:
    """Lignes d'ingrédient liées depuis le champ caché `sous_recettes`
    (JSON [{id, nom, portions}], ordre de saisie conservé, doublons ignorés)
    et message d'erreur si une recette s'utiliserait elle-même ou ferait
    une boucle."""
    try:
        data = json.loads(raw) if raw else []
    except (json.JSONDecodeError, TypeError):
        data = []
    lignes, vus = [], set()
    for d in data if isinstance(data, list) else []:
        if not isinstance(d, dict):
            continue
        titre = clean_recipe_title(str(d.get("nom") or "").strip())
        sr = lien({"sous_recette": d})
        if sr is None or not titre or sr["id"] in vus:
            continue
        erreur = boucle(page_id, nom, sr["id"], titre, _cache_complet(cache))
        if erreur:
            return [], erreur
        vus.add(sr["id"])
        lignes.append({"nom": titre, "quantite": "", "unite": "", "sous_recette": sr})
    return lignes, None


def durees_totales(durees: dict[str, int], cache: dict) -> dict[str, int]:
    """Durées propres + celles des sous-recettes (filtres « rapide ») :
    {id: minutes}. Sans sous-recette, la durée ne change pas."""
    def total(rid: str, chemin: tuple) -> int:
        n = durees.get(rid, 0)
        if len(chemin) > MAX_PROFONDEUR:
            return n
        for ing in ingredients_du_cache(cache.get(rid)):
            sr = lien(ing)
            if sr is not None and sr["id"] not in chemin and sr["id"] in cache:
                n += total(sr["id"], chemin + (sr["id"],))
        return n
    out = dict(durees)
    for rid, row in (cache or {}).items():
        if any(lien(i) for i in ingredients_du_cache(row)):
            t = total(rid, (rid,))
            if t:
                out[rid] = t
    return out
