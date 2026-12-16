"""API « pont » : ingrédients d'une ou plusieurs recettes, pour la liste de
courses d'une autre appli (MuscuApp). Données du cache local, sinon de la
copie texte Notion ; champs vides ou illisibles tolérés."""

import json
import logging

from app.categories import categorize
from app.deps import notion
from app.services.pont import cache_recettes, chaine, fiche
from app.services.recettes import detail_base_servings
from app.text_utils import _parse_qty, normalize_cached_ingredient, parse_ingredient_lines

logger = logging.getLogger(__name__)


# Nombre maximal d'ids par appel groupé.
MAX_IDS = 30


def cle_id(page_id) -> str:
    """Id Notion comparable : avec ou sans tirets, casse ignorée."""
    return chaine(page_id).replace("-", "").lower()


def _quantite(valeur) -> int | float | None:
    """Quantité numérique (« 1,5 », « 1/2 ») ; entier si rond ; None sinon."""
    n = _parse_qty(valeur) if valeur not in (None, "") else None
    if n is None:
        return None
    return int(n) if n == int(n) else round(n, 3)


def _bruts(recette: dict, cached: dict | None) -> tuple[list[dict], str | None]:
    """Ingrédients bruts : cache local d'abord, sinon copie texte Notion."""
    if cached and cached.get("ingredients"):
        try:
            data = json.loads(cached["ingredients"])
        except (json.JSONDecodeError, TypeError):
            data = None
        if isinstance(data, list):
            ings = [i for i in data if isinstance(i, dict) and chaine(i.get("nom"))]
            if ings:
                return ings, "cache"
    texte = chaine(recette.get("ingredients_text"))
    ings = [i for ligne in texte.splitlines() for i in parse_ingredient_lines(ligne) if i.get("nom")]
    return ings, ("notion" if ings else None)


def ingredients(recette: dict, cached: dict | None) -> tuple[list[dict], str | None]:
    """Ingrédients normalisés {nom, quantite, unite, rayon} et leur origine
    (« cache », « notion » ou None). Un ingrédient illisible est sauté."""
    bruts, source = _bruts(recette, cached)
    out: list[dict] = []
    for ing in bruts:
        try:
            propre = normalize_cached_ingredient({
                "nom": chaine(ing.get("nom")),
                "quantite": str(ing.get("quantite") if ing.get("quantite") is not None else "").strip(),
                "unite": chaine(ing.get("unite")),
            })
        except Exception as e:
            logger.warning("Pont : ingrédient sauté (%s) : %s: %s", recette.get("id"), type(e).__name__, e)
            continue
        for i in propre:
            nom = chaine(i.get("nom"))
            if nom:
                out.append({"nom": nom, "quantite": _quantite(i.get("quantite")),
                            "unite": chaine(i.get("unite")) or None, "rayon": categorize(nom)})
    return out, source


def detail(recette: dict, cached: dict | None) -> dict:
    """Fiche + portions de base + ingrédients (quantités pour ces portions)."""
    cached = cached if isinstance(cached, dict) else None
    ings, source = ingredients(recette, cached)
    return {**fiche(recette, cached), "nombre_portions": detail_base_servings(cached, recette),
            "ingredients": ings, "ingredients_source": source}


async def details(ids: list[str]) -> tuple[list[dict], list[str]]:
    """Détails des recettes `ids` (dans l'ordre demandé) et ids inconnus.

    Un id absent de la liste en cache fait relire Notion une fois (recette
    créée ailleurs depuis). Une recette aux données illisibles est journalisée
    et comptée comme inconnue."""
    recettes = await notion.get_all_recipes()
    par_id = {cle_id(r.get("id")): r for r in recettes if isinstance(r, dict) and cle_id(r.get("id"))}
    if any(cle_id(i) not in par_id for i in ids):
        recettes = await notion.get_all_recipes(force=True)
        par_id = {cle_id(r.get("id")): r for r in recettes if isinstance(r, dict) and cle_id(r.get("id"))}
    cache = {cle_id(k): v for k, v in (await cache_recettes()).items()}
    trouves, inconnus = [], []
    for i in ids:
        r = par_id.get(cle_id(i))
        if r is None:
            inconnus.append(i)
            continue
        try:
            trouves.append(detail(r, cache.get(cle_id(i))))
        except Exception as e:
            logger.warning("Pont : recette %s sautée (données inattendues) : %s: %s", i, type(e).__name__, e)
            inconnus.append(i)
    return trouves, inconnus
