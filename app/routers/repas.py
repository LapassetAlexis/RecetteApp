"""Routes pour corriger la semaine : déplacer un repas, annuler la dernière
modification (cf. `services.repas_deplacer`)."""

import logging

from fastapi import APIRouter, Request

from app.http import depuis_service, erreur_exception, lire_json
from app.services import conflits, repas_deplacer
from app.services.shopping import refresh_shopping_and_save

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/api/planning/{planning_id}/deplacer")
async def api_deplacer(planning_id: int, request: Request):
    """Corps : {"de": {"jour", "moment"}, "vers": {"jour", "moment"}}. Créneau
    d'arrivée occupé : les deux repas s'échangent. `vu` et `forcer` : cf.
    `services.conflits`."""
    body = await lire_json(request)
    try:
        return depuis_service(await refresh_shopping_and_save(
            planning_id, lambda planning, data: conflits.verifier(planning, data, body, repas_deplacer.creneaux(body))
            or repas_deplacer.deplacer(planning, data, body)))
    except Exception as e:
        logger.exception("Erreur déplacement d'un repas")
        return erreur_exception(e)


@router.post("/api/planning/{planning_id}/annuler")
async def api_annuler(planning_id: int, request: Request):
    """Corps : {"jeton": valeur `annuler` rendue par la modification}. Refusé
    (409) si les repas ont changé depuis."""
    jeton = (await lire_json(request)).get("jeton")
    try:
        return depuis_service(await refresh_shopping_and_save(
            planning_id, lambda _p, data: repas_deplacer.annuler(data, jeton), annulable=False), 409)
    except Exception as e:
        logger.exception("Erreur annulation")
        return erreur_exception(e)
