"""« Faire un retour » : bouton de l'app, transmis au service de retours de la
maison par `services.retours_envoi`. Sans RETOURS_URL ou RETOURS_CLE : pas de
bouton, et la route répond 404. Derrière la connexion, comme le reste."""

import asyncio
import time
from collections import deque
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.deps import VERSION, templates
from app.http import erreur, lire_json
from app.services.retours_envoi import CORPS_MAX, RetourRefuse, Retours

router = APIRouter()
# Écritures extérieures coupées (version d'essai) : pas de retour envoyé, donc pas de bouton.
_reglages = ("", "") if settings.ecritures_coupees else (settings.retours_url, settings.retours_cle)
retours = Retours(url=_reglages[0], cle=_reglages[1], appli="recetteapp", version=VERSION,
                  dossier=Path(settings.database_path).parent / "retours-attente")
templates.env.globals["retours_actif"] = retours.actif

PAR_HEURE = 10          # pour toute l'app ; au-delà, le téléphone garde le retour et réessaie
TROP = "Beaucoup de retours en peu de temps"
_acceptes: deque[float] = deque()


def _trop() -> bool:
    now = time.monotonic()
    while _acceptes and now - _acceptes[0] >= 3600:
        _acceptes.popleft()
    return len(_acceptes) >= PAR_HEURE


@router.post("/api/retours")
async def deposer(request: Request):
    if not retours.actif:
        return erreur("Les retours ne sont pas réglés sur ce serveur.", 404)
    if _trop():                 # avant de lire jusqu'à plusieurs Mo
        return erreur(TROP, 429)
    corps = await lire_json(request, maximum=CORPS_MAX)
    if _trop():                 # d'autres envois ont pu être acceptés pendant la lecture
        return erreur(TROP, 429)
    now = time.monotonic()
    _acceptes.append(now)       # compté avant l'attente : deux envois ensemble ne passent pas la limite
    try:
        etat = await asyncio.to_thread(retours.deposer, corps)
    except RetourRefuse as refus:
        _acceptes.remove(now)
        return JSONResponse({"ok": False, "message": str(refus)}, status_code=refus.statut)
    return {"ok": True, "etat": etat}
