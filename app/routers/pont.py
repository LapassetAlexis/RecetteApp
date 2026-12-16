"""API « pont » serveur à serveur (MuscuApp) : `/api/pont/...`.

Authentifiée par une clé partagée (`RECETTEAPP_API_KEY`) envoyée dans
l'en-tête `X-API-Key` (ou `Authorization: Bearer <clé>`), comparée à temps
constant. Sans clé configurée, l'API n'existe pas (404). Ces chemins ne
passent pas par la connexion par session (cf. `app.main`).

Erreurs : 502 « Notion injoignable » seulement si Notion ou le réseau a
échoué (`app.http.externe`), 500 générique sinon."""

import hmac
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.http import erreur, erreur_exception, lire_json
from app.services import pont, pont_ingredients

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
    except Exception as e:
        logger.exception("Pont : liste des recettes")
        return erreur_exception(e)
    return {"total": len(recettes), "recettes": recettes}


@router.get("/recettes/recherche")
async def recherche(q: str = Query(..., min_length=1, max_length=200),
                    limite: int = Query(5, ge=1, le=50)):
    """Recettes dont le titre ressemble à `q` (accents, casse, ordre des mots ignorés)."""
    try:
        return await pont.rechercher(q, limite)
    except Exception as e:
        logger.exception("Pont : recherche")
        return erreur_exception(e)


@router.post("/recettes/import")
async def importer(request: Request):
    """Importe une recette depuis son URL ; renvoie l'existante si elle y est déjà."""
    data = await lire_json(request)
    try:
        res = await pont.importer(data.get("url", ""))
    except pont.ImportImpossible as e:
        return erreur(e.message, e.status)
    except Exception as e:
        logger.exception("Pont : import")
        return erreur_exception(e)
    return JSONResponse(res, status_code=201 if res["cree"] else 200)


@router.post("/recettes/ingredients")
async def ingredients_groupes(request: Request):
    """Ingrédients de plusieurs recettes d'un coup : {"ids": [...]} (au plus 30)."""
    data = await lire_json(request)
    ids = data.get("ids")
    if (not isinstance(ids, list) or not ids
            or not all(isinstance(i, str) and pont_ingredients.cle_id(i) for i in ids)):
        return erreur("Champ « ids » attendu : liste non vide d'ids de recettes.")
    ids = list(dict.fromkeys(i.strip() for i in ids))   # doublons retirés, ordre gardé
    if len(ids) > pont_ingredients.MAX_IDS:
        return erreur(f"Au plus {pont_ingredients.MAX_IDS} ids par appel.")
    try:
        recettes, inconnus = await pont_ingredients.details(ids)
    except Exception as e:
        logger.exception("Pont : ingrédients groupés")
        return erreur_exception(e)
    return {"recettes": recettes, "inconnus": inconnus}


# Déclarée après /recettes/recherche : « recherche » n'est pas un id.
@router.get("/recettes/{page_id}")
async def une_recette(page_id: str):
    """Fiche d'une recette + portions de base + ingrédients ; 404 si inconnue."""
    if not pont_ingredients.cle_id(page_id):
        return erreur("Recette introuvable", 404)
    try:
        recettes, _ = await pont_ingredients.details([page_id])
    except Exception as e:
        logger.exception("Pont : détail d'une recette")
        return erreur_exception(e)
    if not recettes:
        return erreur("Recette introuvable", 404)
    return recettes[0]
