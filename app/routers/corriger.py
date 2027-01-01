"""« Préciser les fiches » (2.1). Rien n'est écrit dans Notion."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.http import ERREUR_NOTION, erreur, erreur_html, lire_json
from app.routers.table import page
from app.services import vues_corriger

router = APIRouter()


@router.get("/corriger", response_class=HTMLResponse)
async def corriger(request: Request, plat: str = ""):
    try:
        vue = await vues_corriger.page(plat)
    except Exception:
        return erreur_html(request, 502, "Notion ne répond pas", ERREUR_NOTION)
    if vue is None:
        return erreur_html(request, 404, "Recette introuvable", "Cette adresse ne mène à aucune recette.")
    return page(request, "corriger", vue)


@router.post("/api/corriger")
async def repondre(request: Request):
    """{"plat", "question", "valeur"} (valeur vide : « Je ne sais pas »), ou
    {"plat", "oublier": true} pour revenir à la fiche d'origine."""
    corps = await lire_json(request)
    plat = str(corps.get("plat") or "")
    if corps.get("oublier") is True:
        await vues_corriger.oublier(plat)
        return {"ok": True, "message": "La fiche d'origine est reprise.", "annuler": ""}
    message = await vues_corriger.repondre(plat, str(corps.get("question") or ""), corps.get("valeur"))
    if message is None:
        return erreur("Cette réponse ne convient pas. Essaie un nombre, ou un aliment plus courant.")
    return {"ok": True, "message": message, "annuler": ""}
