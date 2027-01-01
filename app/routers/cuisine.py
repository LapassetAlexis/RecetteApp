"""Mode cuisine : une recette en plein écran, étape par étape, ingrédients
cochables et minuteurs (le comportement est côté client, `js/cuisine.js`)."""

import asyncio
import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import deps
from app.http import erreur_html_exception, recette_introuvable
from app.services import corrections, sous_recettes
from app.services.recettes import cached_ingredients, detail_base_servings, etapes_ou_vide, portions_demandees
from app.services.shopping_list import fmt_quantite
from app.text_utils import clean_recipe_title, scale_ingredients

logger = logging.getLogger(__name__)
router = APIRouter()
# Instances partagées lues via `deps.` à chaque requête (et non importées par
# nom) : les tests qui rechargent `app.deps` restent cohérents sans recharger
# ce routeur.

@router.get("/recette/{page_id}/cuisine", response_class=HTMLResponse)
async def mode_cuisine(request: Request, page_id: str, portions: str | None = None, avec: str = ""):
    """Page plein écran sans navigation : ingrédients mis à l'échelle de
    `portions` et étapes une à une. `avec` (« id:portions,… ») : autres recettes
    du même repas, à un geste."""
    try:
        precisions = await deps.db.lire_corrections()       # « Préciser la fiche » : mêmes parts partout
        cached = corrections.corriger(await deps.db.get_enriched(page_id) or {}, precisions.get(page_id))
        ingredients = cached_ingredients(cached)
        sous = []
        if any(sous_recettes.lien(i) for i in ingredients):
            try:
                cache = await deps.db.get_all_enriched()
            except Exception as e:
                logger.warning(f"Lecture du cache des recettes échouée : {e}")
                cache = {}
            sous = [s for s in sous_recettes.directes(ingredients, cache, chemin=(page_id,)) if s["ok"]]
        # Notion : la fiche, ses étapes et celles des sous-recettes, ensemble.
        recette, instructions, *etapes_sous = await asyncio.gather(
            deps.notion.get_recipe(page_id),
            etapes_ou_vide(deps.notion, page_id), *(etapes_ou_vide(deps.notion, s["id"]) for s in sous))
        if not recette:
            return recette_introuvable(request)
        for s, etapes in zip(sous, etapes_sous, strict=True):
            s["etapes"] = etapes
        base = detail_base_servings(cached, recette)
        n = portions_demandees(portions, base)
        ratio = n / base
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
                "avec": await _reste_du_repas(avec, page_id, n),
            },
        )
    except Exception as e:
        logger.exception("Erreur mode cuisine")
        return erreur_html_exception(request, e)


async def _reste_du_repas(avec: str, page_id: str, portions: int) -> list[dict]:
    """[{nom, url}] des autres recettes du repas ; chaque adresse ramène aux
    autres. Notion injoignable ou recette supprimée : elle n'est pas proposée."""
    demandes = [(rid, n if n.isdigit() else "") for rid, _, n in (x.partition(":") for x in avec.split(",")[:6]) if rid]
    if not demandes:
        return []
    try:
        noms = {r["id"]: clean_recipe_title(r["nom"]) for r in await deps.notion.get_all_recipes()}
    except Exception as e:
        logger.warning(f"Reste du repas illisible : {e}")
        return []
    repas = [(page_id, str(portions)), *[d for d in demandes if d[0] in noms and d[0] != page_id]]
    out = []
    for rid, n in repas[1:]:
        params = {"portions": n} if n else {}
        params["avec"] = ",".join(f"{r}:{k}" for r, k in repas if r != rid)
        out.append({"id": rid, "nom": noms[rid], "url": f"/recette/{rid}/cuisine?{urlencode(params, safe=':,')}"})
    return out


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
