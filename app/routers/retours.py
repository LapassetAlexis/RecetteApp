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
retours = Retours(url=settings.retours_url, cle=settings.retours_cle, appli="recetteapp", version=VERSION,
                  dossier=Path(settings.database_path).parent / "retours-attente")
templates.env.globals["retours_actif"] = retours.actif

PAR_HEURE = 10          # pour toute l'app ; au-delà, le téléphone garde le retour et réessaie
_acceptes: deque[float] = deque()


@router.post("/api/retours")
async def deposer(request: Request):
    if not retours.actif:
        return erreur("Les retours ne sont pas réglés sur ce serveur.", 404)
    now = time.monotonic()
    while _acceptes and now - _acceptes[0] >= 3600:
        _acceptes.popleft()
    if len(_acceptes) >= PAR_HEURE:
        return erreur("Beaucoup de retours en peu de temps", 429)
    corps = await lire_json(request, maximum=CORPS_MAX)
    _acceptes.append(now)       # compté avant l'attente : deux envois ensemble ne passent pas la limite
    try:
        etat = await asyncio.to_thread(retours.deposer, corps)
    except RetourRefuse as refus:
        _acceptes.remove(now)
        return JSONResponse({"ok": False, "message": str(refus)}, status_code=refus.statut)
    return {"ok": True, "etat": etat}
