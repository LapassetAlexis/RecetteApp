"""API « pont » serveur à serveur (MuscuApp) : `/api/pont/...`.

Authentifiée par une clé partagée (`RECETTEAPP_API_KEY`) envoyée dans
l'en-tête `X-API-Key` (ou `Authorization: Bearer <clé>`), comparée à temps
constant. Sans clé configurée, l'API n'existe pas (404). Ces chemins ne
passent pas par la connexion par session (cf. `app.main`)."""

import hmac
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.http import ERREUR_NOTION, erreur, lire_json
from app.services import pont

logger = logging.getLogger(__name__)

PREFIXE = "/api/pont"


def _cle_fournie(request: Request) -> str:
    cle = request.headers.get("x-api-key", "")
    if not cle:
        schema, _, valeur = request.headers.get("authorization", "").partition(" ")
        if schema.lower() == "bearer":
            cle = valeur
    return cle.strip()


def verifier_cle(request: Request) -> None:
    attendue = settings.pont_api_key
    if not attendue:
        raise HTTPException(404, "Not Found")
    if not hmac.compare_digest(_cle_fournie(request).encode(), attendue.encode()):
        raise HTTPException(401, "Clé d'API absente ou invalide")


router = APIRouter(prefix=PREFIXE, dependencies=[Depends(verifier_cle)])


@router.get("/recettes")
async def liste():
    """Toutes les recettes : id, titre, lien public, kcal et protéines par portion."""
    try:
        recettes = await pont.lister()
    except Exception:
        logger.exception("Pont : liste des recettes")
        return erreur(ERREUR_NOTION, 502)
    return {"total": len(recettes), "recettes": recettes}


@router.get("/recettes/recherche")
async def recherche(q: str = Query(..., min_length=1, max_length=200),
                    limite: int = Query(5, ge=1, le=50)):
    """Recettes dont le titre ressemble à `q` (accents, casse, ordre des mots ignorés)."""
    try:
        return await pont.rechercher(q, limite)
    except Exception:
        logger.exception("Pont : recherche")
        return erreur(ERREUR_NOTION, 502)


@router.post("/recettes/import")
async def importer(request: Request):
    """Importe une recette depuis son URL ; renvoie l'existante si elle y est déjà."""
    data = await lire_json(request)
    try:
        res = await pont.importer(data.get("url", ""))
    except pont.ImportImpossible as e:
        return erreur(e.message, e.status)
    except Exception:
        logger.exception("Pont : import")
        return erreur(ERREUR_NOTION, 502)
    return JSONResponse(res, status_code=201 if res["cree"] else 200)
