"""Protéines par part affichées dans les listes de choix d'un plat (livre de
recettes, constructeur, « Changer » / « Ajouter un plat » du planning).

Rien n'est stocké : la valeur vient du même calcul que la fiche
(`detail_nutrition` : valeurs du site si on les a, sinon estimation depuis les
ingrédients). Elle suit donc toute modification d'une recette, et une valeur
déjà enregistrée n'est jamais remplacée."""

import logging

from app.services.recettes import cached_ingredients, detail_base_servings, detail_nutrition

logger = logging.getLogger(__name__)

INCONNUES = {"g": None, "fiable": False, "libelle": "prot. inconnues", "doutes": []}


def _nombre(valeur) -> float | None:
    try:
        return None if valeur is None or isinstance(valeur, bool) else float(valeur)
    except (TypeError, ValueError):
        return None


def par_part(recette: dict, cache: dict[str, dict]) -> dict:
    """{g, fiable, libelle, doutes} d'une recette. `g` vaut None si la valeur
    est inconnue ; un zéro douteux est une valeur inconnue, jamais « 0 g »."""
    try:
        rid = recette.get("id") or ""
        cached = cache.get(rid)
        nutri = detail_nutrition(cached, cached_ingredients(cached), detail_base_servings(cached, recette),
                                 cache=cache, recette_id=rid) or {}
    except Exception as e:  # une recette aux données inattendues ne casse pas la liste
        logger.warning(f"Protéines non calculées pour {recette.get('id')}: {type(e).__name__}: {e}")
        return dict(INCONNUES)
    g = _nombre(nutri.get("proteines"))
    doutes = list(nutri.get("doutes") or [])
    estimee = nutri.get("source") == "estimation"
    if g is None or g < 0 or (g == 0 and (doutes or not estimee)):
        return {**INCONNUES, "doutes": doutes}
    nombre = "< 1" if g < 1 else str(int(g + 0.5))
    if doutes:
        return {"g": g, "fiable": False, "libelle": f"~ {nombre} g prot./part (peu fiable)", "doutes": doutes}
    return {"g": g, "fiable": True, "libelle": f"{nombre} g prot./part", "doutes": []}
