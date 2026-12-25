"""Édition des repas d'un planning depuis la page planning : édition groupée
(POST /api/planning/{id}/meals : plat principal, accompagnements, sur un ou
plusieurs créneaux) et placement des briques créées à la volée."""

from app.config import recipe_base, recipe_nature, recipe_types
from app.deps import notion
from app.services.planning import (
    build_plat,
    index_by_name,
    nb_jours_periode,
    per_day_list,
    plat_accompagnements,
    set_main,
)
from app.services.profils import Catalogue
from app.services.proteines import par_part
from app.services.repas import convives_du_repas, repartir, repas_par_creneau
from app.services.repas_deplacer import vider
from app.services.unites import UNITES_MAX
from app.text_utils import parse_ingredient_line

MEAL_ACTIONS = ("set_main", "add_side", "remove_side", "add_plat", "remove_plat", "set_parts", "vider")
# Actions qui ne portent pas de nom de recette (plat visé par `index`).
SANS_NOM = ("remove_plat", "set_parts", "vider")
PARTS_MAX = 99


def parse_slots(raw) -> list[dict] | None:
    """Valide la liste `slots` du corps : [{jour 1-7, moment midi|soir,
    persons (optionnel, > 0)}]. Dédoublonne (jour, moment). None si vide ou
    si une entrée est invalide (on refuse tout plutôt que d'en ignorer)."""
    if not isinstance(raw, list) or not raw or len(raw) > 14:
        return None
    out: list[dict] = []
    seen: set[tuple[int, str]] = set()
    for s in raw:
        if not isinstance(s, dict):
            return None
        jour, moment = s.get("jour"), s.get("moment")
        if isinstance(jour, bool) or not isinstance(jour, int) or not 1 <= jour <= 7:
            return None
        if moment not in ("midi", "soir"):
            return None
        if (jour, moment) in seen:
            continue
        seen.add((jour, moment))
        try:
            persons = int(s.get("persons") or 0)
        except (TypeError, ValueError):
            persons = 0
        out.append({"jour": jour, "moment": moment, "persons": max(0, persons)})
    return out


def parse_meal_body(body: dict) -> dict | None:
    """Corps de POST /api/planning/{id}/meals validé : arguments nommés de
    `apply_meals_batch` (slots, action, nom, remplace, index, parts), ou None.
    `parts` (set_parts) : une valeur 1..99 par plat du repas, ou [] pour
    revenir aux parts par défaut."""
    slots = parse_slots(body.get("slots"))
    action = body.get("action")
    nom = str(body.get("nom") or "").strip()
    index, parts = body.get("index", 0), body.get("parts", [])
    if (slots is None or action not in MEAL_ACTIONS or not (nom or action in SANS_NOM)
            or type(index) is not int or index < 0 or not isinstance(parts, list)
            or not all(type(v) is int and 1 <= v <= PARTS_MAX for v in parts)):
        return None
    nb = body.get("unites", [])
    if not isinstance(nb, list) or not all(type(v) is int and 0 <= v <= UNITES_MAX for v in nb):
        return None
    return {"slots": slots, "action": action, "nom": nom, "index": index, "parts": parts,
            "unites": nb, "entree": body.get("entree") is True,
            "remplace": str(body.get("remplace") or "").strip()}


def _new_plat(planning: dict, data: dict, slot: dict, nom: str,
              recette: dict | None) -> dict:
    """Crée le plat d'un créneau encore vide (cas de l'ajout depuis une fiche
    recette) : convives du slot, sinon du jour (`per_day`), sinon du planning."""
    persons = slot["persons"] or per_day_list(planning, data)[slot["jour"] - 1]
    item = {"nom": nom, "notion_id": recette["id"] if recette else "",
            "nature": recipe_nature(recette) if recette else "Recette",
            "libre": not recette}
    by_id = {recette["id"]: recette} if recette else {}
    return build_plat(item, slot["jour"], slot["moment"], persons, by_id)


async def resolve_side(nom: str, entree: bool = False) -> dict:
    """Construit le dict accompagnement pour un nom de recette, en reliant à
    Notion si la recette y existe (sinon accompagnement « libre » sans id).
    Une entrée « Soupe » est la fiche de la soupe maison, si elle existe."""
    acc = {"nom_recette": nom, "notion_id": "", "url": "", "notion_url": "",
           # Nom inconnu au catalogue → accompagnement LIBRE (rappel courses).
           "libre": True}
    recettes = await notion.get_all_recipes()
    r = index_by_name(recettes).get(nom.lower().strip())
    if not r and entree and (fiche := Catalogue(recettes).trouver(nom))["notion_id"]:
        r = next(x for x in recettes if x["id"] == fiche["notion_id"])
        acc["nom_recette"] = r["nom"]
    if r:
        acc.update(libre=False, notion_id=r["id"], url=r.get("url", ""),
                   notion_url=r.get("notion_url", ""))
    return acc


async def resolve_meal_action(action: str, nom: str, entree: bool = False) -> dict | None:
    """Ce que l'action place, lu dans Notion AVANT d'écrire (hors verrou) :
    la recette du catalogue pour set_main (None : repas libre), l'accompagnement
    résolu pour add_side, rien pour remove_side."""
    if action in ("set_main", "add_plat"):
        return index_by_name(await notion.get_all_recipes()).get(nom.lower().strip())
    if action == "add_side":
        return await resolve_side(nom, entree)
    return None


def _position(plats: list[dict], plat: dict) -> int:
    """Rang de CE plat (identité, pas égalité : deux fois la même recette)."""
    return next(i for i, p in enumerate(plats) if p is plat)


def apply_meals_batch(planning: dict, data: dict, slots: list[dict], action: str,
                      nom: str, remplace: str = "", resolved: dict | None = None,
                      index: int = 0, parts: list[int] | None = None,
                      unites: list[int] | None = None, entree: bool = False) -> str | None:
    """Applique UNE action à plusieurs créneaux, EN MÉMOIRE (`data["plats"]`).

    `resolved` : résultat de `resolve_meal_action` (recette ou accompagnement).

    Renvoie un message d'erreur (rien n'est persisté : l'appelant n'écrit pas)
    ou None si toutes les mutations ont réussi ; l'appelant régénère alors la
    liste de courses et écrit une seule fois.

    - set_main : remplace le plat n° `index` du repas (0 = plat principal :
      accompagnements remis à zéro) ; un créneau VIDE (ou « absent ») reçoit
      un nouveau plat ;
    - add_plat : ajoute le plat `nom` à la fin du repas (même recette deux
      fois possible) ; les convives se répartissent sur les plats ;
    - remove_plat : retire le plat n° `index` (un repas garde au moins un
      plat ; le suivant hérite des accompagnements du principal) ;
    - vider : retire tout le repas, la case redevient libre ;
    - set_parts : parts de chaque plat du repas (`parts`, une par plat), ou
      parts par défaut si `parts` est vide ; `unites` (une valeur par plat,
      0 = plat en portions) : nombre de pizzas des plats à l'unité ;
    - add_side : ajoute l'accompagnement `nom` (doublon ignoré) ; si `remplace`
      est fourni, retire d'abord cet accompagnement (« ↻ Changer ») ; avec
      `entree`, il devient l'entrée du repas (soupe), en tête et seule ;
    - remove_side : retire l'accompagnement `nom`.
    Toutes les actions sauf set_main exigent un repas existant dans chaque
    créneau."""
    if action == "vider":
        return vider(data, slots)
    plats = data.setdefault("plats", [])
    repas = repas_par_creneau(plats)
    if action != "set_main" and any((s["jour"], s["moment"]) not in repas for s in slots):
        return "Repas non trouvé dans le planning"
    if action == "set_parts" and parts and any(
            len(repas.get((s["jour"], s["moment"]), [])) != len(parts) for s in slots):
        return "Une valeur de parts par plat du repas est attendue"
    if action == "set_parts" and unites and any(
            len(repas.get((s["jour"], s["moment"]), [])) != len(unites) for s in slots):
        return "Une valeur d'unités par plat du repas est attendue"
    if action == "remove_plat" or (action == "set_main" and index):
        if any(index >= len(repas.get((s["jour"], s["moment"]), [])) for s in slots):
            return "Plat non trouvé dans ce repas"
    if action == "remove_plat" and any(len(repas[(s["jour"], s["moment"])]) < 2 for s in slots):
        return "Un repas garde au moins un plat : change-le plutôt."

    if action in ("set_main", "add_plat"):
        recette = resolved
        off = set(data.get("off_meals") or [])
        for s in slots:
            meal = repas.get((s["jour"], s["moment"]))
            if meal is None:
                plats.append(_new_plat(planning, data, s, nom, recette))
                off.discard(f"{s['jour']}:{s['moment']}")
                continue
            convives = s["persons"] or convives_du_repas(meal)
            if action == "add_plat":
                plat = _new_plat(planning, data, s, nom, recette)
                plats.insert(_position(plats, meal[-1]) + 1, plat)
                meal.append(plat)
            else:
                target = meal[index]
                set_main(target, nom, recette)
                target["libre"] = not bool(recette)
                if index:
                    target.pop("accompagnements", None)
                    target["accompagnements"] = []
            repartir(meal, convives)
        plats.sort(key=lambda p: (p.get("jour", 0), p.get("moment") != "midi"))
        if "off_meals" in data:
            data["off_meals"] = sorted(off)
        if data.get("nb_jours"):
            data["nb_jours"] = nb_jours_periode(data)
        return None

    if action in ("remove_plat", "set_parts"):
        for s in slots:
            meal = repas[(s["jour"], s["moment"])]
            if action == "set_parts":
                for plat, n in zip(meal, parts or [None] * len(meal), strict=True):
                    if n and len(meal) > 1:
                        plat["parts"] = n
                    else:
                        plat.pop("parts", None)
                for plat, n in zip(meal, unites or [0] * len(meal), strict=True):
                    if n:
                        plat["unites"] = n
            else:
                retire = meal.pop(index)
                del plats[_position(plats, retire)]
                if index == 0:   # le suivant devient le plat principal
                    meal[0]["accompagnements"] = plat_accompagnements(retire)
                    meal[0].pop("accompagnement", None)
            repartir(meal)
        return None

    cle = nom.lower().strip()
    ancien = remplace.lower().strip()
    side = resolved if action == "add_side" else None
    for s in slots:
        target = repas[(s["jour"], s["moment"])][0]
        accs = plat_accompagnements(target)
        retire = cle if action == "remove_side" else ancien
        if retire:
            accs = [a for a in accs if a.get("nom_recette", "").lower().strip() != retire]
        if side and entree:
            accs = [{**side, "entree": True}] + [a for a in accs if not a.get("entree")
                                                 and a.get("nom_recette", "").lower().strip() != cle]
        elif side and not any(a.get("nom_recette", "").lower().strip() == cle for a in accs):
            accs.append(dict(side))
        target["accompagnements"] = accs
        target.pop("accompagnement", None)
    return None


# ── Briques (composants simples créés depuis la page planning) ──────────


def brique_ingredients(nom: str, quantite: str, unite: str) -> list[dict]:
    """L'ingrédient de courses d'une brique est elle-même. On normalise via
    parse_ingredient_line pour découper qté/unité proprement, avec repli sur
    les valeurs saisies si le parsing ne renvoie rien d'exploitable."""
    parsed = parse_ingredient_line(" ".join(p for p in (quantite, unite, nom) if p))
    if parsed and parsed.get("nom"):
        return [parsed]
    return [{"nom": nom, "quantite": quantite, "unite": unite}]


def place_brique_repas(target: dict, slot: str, nom: str, page_id: str,
                       notion_url: str, base: list[str]) -> None:
    """Place une brique fraîchement créée dans le repas `target`, en plat
    (elle remplace le plat, comme /api/free-meal) ou en accompagnement (ajout
    en fin de liste, sans écraser les autres)."""
    if slot == "plat":
        set_main(target, nom, {
            "id": page_id,
            "url": "",
            "notion_url": notion_url,
            "nature": "Ingrédient",
            "base": base,
            "repas": [],
            "tags": [],
        })
        return
    accs = plat_accompagnements(target)
    accs.append({
        "nom_recette": nom,
        "notion_id": page_id,
        "url": "",
        "notion_url": notion_url,
        "nature": "Ingrédient",
        "base": base,
    })
    target["accompagnements"] = accs
    target.pop("accompagnement", None)


# ── Recettes proposées en remplacement (sélecteur de la page planning) ──


def alternatives(recettes: list[dict], used_names: set[str], cache: dict[str, dict]) -> list[dict]:
    """Recettes proposables en remplacement, hors celles déjà au planning.

    On expose la Nature pour que le picker distingue les recettes des
    « briques » (composants simples). On garde aussi les briques
    (Nature=Ingrédient) : réutilisables en plat (n'importe quelle Base) comme
    en accompagnement (Base=Légume). `cache` ({id: ligne du cache}) sert aux
    protéines par part."""
    return [
        {"nom": r["nom"], "repas": recipe_types(r), "base": recipe_base(r),
         "tags": r["tags"], "nature": recipe_nature(r), "proteines": par_part(r, cache)}
        for r in recettes
        if r["nom"] not in used_names
        and (
            recipe_nature(r) == "Ingrédient"
            or not recipe_types(r)
            or set(recipe_types(r)) & {"Plat", "Entrée"}
            or "Légume" in recipe_base(r)
        )
    ]
