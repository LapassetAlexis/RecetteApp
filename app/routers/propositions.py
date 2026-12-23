"""Routes des propositions de repas (cases vides) et de « Mes habitudes »."""

import logging
from datetime import timedelta

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.deps import templates
from app.http import depuis_service, erreur, erreur_exception, lire_json, page_erreur
from app.routers.pages import aujourdhui
from app.services import habitudes
from app.services.propositions_semaine import garder, lire_catalogue, proposer_semaine

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/api/propositions")
async def api_propositions(request: Request):
    """Un repas complet proposé pour chaque case vide. N'écrit RIEN.

    Corps : {"planning_id": int} (planning enregistré) ou {"week_start",
    "nb_jours", "meals": [cases du constructeur]}, et en option `affichees`
    {clé: id} (propositions à l'écran, gardées si possible) et `vues` {clé:
    [ids]} (déjà refusées par « Autre »). Les jours passés ne reçoivent rien.
    Réponse : {"propositions": {"3:soir": {id, plat, jours, avec, main,
    accompagnements, texte, proteines, tour}}, "soupe": item}."""
    try:
        return depuis_service(await proposer_semaine(await lire_json(request), aujourdhui()), 404)
    except Exception as e:
        logger.exception("Erreur propositions de repas")
        return erreur_exception(e)


@router.post("/api/planning/{planning_id}/repas")
async def api_garder_repas(planning_id: int, request: Request):
    """« Garder » : pose des repas dans des cases vides du planning, tout ou
    rien, puis régénère la liste de courses. `annuler: true` retire ces mêmes
    repas s'ils n'ont pas changé. Voir `propositions_semaine.garder`."""
    try:
        return depuis_service(await garder(planning_id, await lire_json(request)))
    except Exception as e:
        logger.exception("Erreur en gardant une proposition")
        return erreur_exception(e)


@router.get("/habitudes", response_class=HTMLResponse)
async def page_habitudes(request: Request):
    """« Mes habitudes » : ce que l'app propose dans les cases vides."""
    try:
        catalogue, _cache = await lire_catalogue()
    except Exception:
        logger.exception("Catalogue illisible (habitudes)")
        return page_erreur(request, templates, "Le livre de recettes est injoignable : réessaie dans un instant.", 502)
    liste, reglages = await habitudes.charger(catalogue, aujourdhui() + timedelta(days=1))
    plats = [habitudes.en_clair(h) for h in liste if habitudes.est_habitude(h) and not habitudes.de_routine(h)]
    fois = {nom: sum(h["fois"] for h in liste if h["cle"] == cle)
            for nom, cle in (("soupe", habitudes.CLE_SOUPE), ("restes", habitudes.RESTES))}
    return templates.TemplateResponse(request, "habitudes.html", {
        "reglages": reglages, "fois": fois,
        "moments": [(m, lib, [h for h in plats if h["moment"] == m])
                    for m, lib in (("midi", "☀️ Midi"), ("soir", "🌙 Soir"))],
        "noms": [p["nom"] for p in catalogue.tous() if p["repas"]],
    })


@router.post("/api/habitudes")
async def api_habitudes(request: Request):
    """Modifie « Mes habitudes » (cf. `habitudes.appliquer`)."""
    body = await lire_json(request)
    try:
        if body.get("nom"):   # nom tapé à la main → titre exact de la fiche
            catalogue, _cache = await lire_catalogue()
            body = {**body, "nom": catalogue.trouver(str(body["nom"]))["nom"]}
        message = await habitudes.regler(body)
    except Exception as e:
        logger.exception("Erreur réglage des habitudes")
        return erreur_exception(e)
    return erreur(message) if message else {"success": True}
