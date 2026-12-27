"""Compte : fermer toutes les sessions."""

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from app.services import sessions

router = APIRouter()


@router.post("/compte/deconnecter-partout")
async def deconnecter_partout(request: Request):
    """Ferme les sessions de tous les appareils, celle-ci comprise. Derrière la
    connexion : ce chemin ne doit jamais entrer dans `main._PUBLIC_PREFIXES`."""
    await sessions.couper()
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)
