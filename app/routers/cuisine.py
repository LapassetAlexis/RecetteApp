"""Mode cuisine : une recette en plein écran, étape par étape, ingrédients
cochables et minuteurs (le comportement est côté client, `js/cuisine.js`)."""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import deps
from app.services import sous_recettes
from app.services.recettes import cached_ingredients, detail_base_servings, portions_demandees
from app.services.shopping_list import fmt_quantite
from app.text_utils import clean_recipe_title, scale_ingredients

logger = logging.getLogger(__name__)
router = APIRouter()
# Instances partagées lues via `deps.` à chaque requête (et non importées par
# nom) : les tests qui rechargent `app.deps` restent cohérents sans recharger
# ce routeur.

@router.get("/recette/{page_id}/cuisine", response_class=HTMLResponse)
async def mode_cuisine(request: Request, page_id: str, portions: str | None = None):
    """Page plein écran sans navigation : ingrédients mis à l'échelle de
    `portions` et étapes une à une."""
    try:
        recette = await deps.notion.get_recipe(page_id)
        if not recette:
            return HTMLResponse("Recette non trouvée", status_code=404)
        cached = await deps.db.get_enriched(page_id)
        base = detail_base_servings(cached, recette)
        n = portions_demandees(portions, base)
        ratio = n / base
        ingredients = cached_ingredients(cached)
        try:
            instructions = await deps.notion.get_recipe_instructions(page_id)
        except Exception as e:
            logger.warning(f"Instructions illisibles pour {page_id}: {e}")
            instructions = []
        sous = []
        if any(sous_recettes.lien(i) for i in ingredients):
            try:
                cache = await deps.db.get_all_enriched()
            except Exception as e:
                logger.warning(f"Lecture du cache des recettes échouée : {e}")
                cache = {}
            sous = [s for s in sous_recettes.directes(ingredients, cache, chemin=(page_id,)) if s["ok"]]
        for s in sous:
            try:
                s["etapes"] = await deps.notion.get_recipe_instructions(s["id"])
            except Exception as e:
                logger.warning(f"Étapes de la sous-recette {s['id']} illisibles : {e}")
                s["etapes"] = []
        groupes, etapes = _groupes_et_etapes(recette, ingredients, instructions, sous, ratio)
        return deps.templates.TemplateResponse(
            request,
            "cuisine.html",
            {
                "recette": recette,
                "groupes": groupes,
                "nb_ingredients": sum(len(g["ingredients"]) for g in groupes),
                "etapes": etapes,
                "sous_recettes": [{"id": s["id"], "nom": s["nom"]} for s in sous if s.get("etapes")],
                "portions": n,
            },
        )
    except Exception:
        logger.exception("Erreur mode cuisine")
        return HTMLResponse("Erreur interne lors du chargement de la recette.", status_code=500)


def _fmt(ings: list[dict]) -> list[dict]:
    # Virgule décimale française à l'affichage (« 1,5 kg »), comme les courses.
    return [{**i, "quantite": fmt_quantite(i.get("quantite"))} for i in ings]


def _simple(i: dict) -> dict:
    return {k: i.get(k, "") for k in ("nom", "quantite", "unite")}


def _groupes_et_etapes(recette: dict, ingredients: list[dict], instructions: list[str], sous: list[dict],
                       ratio: float) -> tuple[list[dict], list[dict]]:
    """Ingrédients groupés par recette (sous-recettes d'abord, puis la
    recette) et étapes à la suite : celles des sous-recettes en premier,
    chacune avec son libellé (« Pâte à pizza · étape 2 / 4 »). Sans
    sous-recette : un seul groupe sans titre et des étapes sans libellé."""
    titre = clean_recipe_title(recette.get("nom") or "")
    ids = {s["id"] for s in sous}
    propres = [i for i in ingredients if (sous_recettes.lien(i) or {}).get("id") not in ids]
    groupes = [{"titre": s["nom"], "sr": s["id"], "ingredients": _fmt(scale_ingredients(s["ingredients"], ratio))}
               for s in sous]
    groupes.append({"titre": titre if sous else "", "sr": "",
                    "ingredients": _fmt(scale_ingredients([_simple(i) for i in propres], ratio))})
    groupes = [g for g in groupes if g["ingredients"]]
    k = 0
    for g in groupes:
        for i in g["ingredients"]:
            i["idx"] = k
            k += 1
    etapes = []
    for s in sous:
        lst = s.get("etapes") or []
        etapes += [{"texte": t, "sr": s["id"], "label": f"{s['nom']} · étape {j + 1} / {len(lst)}"}
                   for j, t in enumerate(lst)]
    n = len(instructions)
    propres_etapes = [{"texte": t, "sr": "", "label": f"{titre} · étape {j + 1} / {n}" if etapes else ""}
                      for j, t in enumerate(instructions)]
    return groupes, etapes + propres_etapes
