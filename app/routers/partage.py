"""Lien public d'une recette : création, révocation et page partagée."""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.deps import notion, templates
from app.http import erreur, erreur_exception, externe, lire_json
from app.services import partage_recette

logger = logging.getLogger(__name__)
router = APIRouter()
PREFIXE = "/partage/recette/"      # public : cf. `main._PUBLIC_PREFIXES`
# Le lien vaut accès : ni gardé, ni transmis au site source, ni indexé.
ENTETES = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow"}


@router.post("/api/recette/{page_id}/partage")
async def api_partage(page_id: str, request: Request):
    """Corps : {} → {"url"} du lien (créé au besoin) ; {"action": "revoquer"}
    → {"url": null}, l'ancien lien répond 404."""
    action = (await lire_json(request)).get("action") or ""
    if action not in ("", "revoquer"):
        return erreur("Action inconnue")
    try:
        if action == "revoquer":
            await partage_recette.revoquer(page_id)
            return {"url": None}
        recette = await notion.get_recipe(page_id)
        if not recette or recette.get("archive"):
            return erreur("Recette introuvable", 404)
        return {"url": PREFIXE + await partage_recette.partager(page_id)}
    except Exception as e:
        logger.exception("Erreur partage d'une recette")
        return erreur_exception(e)


@router.get(PREFIXE + "{jeton}", response_class=HTMLResponse)
async def recette_partagee(request: Request, jeton: str, portions: str | None = None):
    """La recette du lien, sans connexion et en lecture seule."""
    statut, vue = 200, None
    try:
        vue = await partage_recette.vue_publique(jeton, portions)
        statut = 200 if vue else 404
    except Exception as e:
        logger.exception("Erreur recette partagée")
        statut = 502 if externe(e) else 500
    return templates.TemplateResponse(request, "recette_publique.html", {"r": vue, "statut": statut},
                                      status_code=statut, headers=ENTETES)
