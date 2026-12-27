"""Compte : entrer par le compte commun (cf. `app.oidc`), fermer les sessions."""

import logging

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from itsdangerous import BadData, URLSafeTimedSerializer

from app.config import settings
from app.oidc import DUREE_ESSAI, CompteCommun, Indisponible, Refus
from app.routers.auth import _safe_next, page_connexion
from app.services import sessions

router = APIRouter()
logger = logging.getLogger(__name__)

# Accessibles sans session (cf. `main._PUBLIC_PREFIXES`).
PUBLICS = ("/compte/entrer", "/compte/retour", "/compte/fin")

compte_commun = CompteCommun(
    settings.oidc_emetteur, settings.oidc_client_id, settings.oidc_client_secret,
    settings.public_url + "/compte/retour", settings.oidc_groupe) if settings.compte_enabled else None

# Cookie d'essai : ce qui relie le départ vers le service et le retour, 10 minutes.
# `Lax` et non `Strict` : le retour vient d'un autre site.
_ESSAI = "compte_essai"
_essais = URLSafeTimedSerializer(settings.secret_key, salt="compte-commun-essai")
_cookie = {"path": "/compte", "httponly": True, "samesite": "lax", "secure": settings.public_url.startswith("https://")}
_NEXT_MAX = 1000        # au-delà, le cookie dépasserait ce qu'un navigateur garde


class _SansCode(logging.Filter):
    """Journal d'accès d'uvicorn : le retour porte un code à usage unique dans son adresse."""

    def filter(self, record: logging.LogRecord) -> bool:
        a = record.args
        if isinstance(a, tuple) and len(a) > 2 and str(a[2]).startswith("/compte/"):
            record.args = (*a[:2], str(a[2]).partition("?")[0], *a[3:])
        return True


logging.getLogger("uvicorn.access").addFilter(_SansCode())


def _actif() -> CompteCommun:
    if compte_commun is None:
        raise HTTPException(404, "Page introuvable")
    return compte_commun


def _echec(request: Request, e: Exception, next: str, refus: bool = False):
    """Retour à la page de connexion. Une session déjà ouverte n'est pas touchée."""
    logger.warning("Compte commun : %r", e)      # %r : le texte peut venir du visiteur
    if refus:
        return page_connexion(request, next, "Connexion refusée.", 403)
    return page_connexion(request, next, "Le compte commun ne répond pas. Utilise le mot de passe.", 503)


@router.get("/compte/entrer")
async def entrer(request: Request, next: str = "/"):
    compte = _actif()
    next = _safe_next(next)
    try:
        url, essai = await compte.commencer()
    except (Indisponible, Refus) as e:     # refus avant tout départ : service mal réglé, donc en panne pour la personne
        return _echec(request, e, next)
    essai["next"] = next if len(next) <= _NEXT_MAX else "/"
    r = RedirectResponse(url, 303)
    r.set_cookie(_ESSAI, _essais.dumps(essai), max_age=DUREE_ESSAI, **_cookie)
    return r


@router.get("/compte/retour")
async def retour(request: Request):
    compte = _actif()
    try:
        essai = _essais.loads(request.cookies.get(_ESSAI, ""), max_age=DUREE_ESSAI)
    except BadData:
        essai = None
    next = _safe_next((essai or {}).get("next", "/"))
    try:
        qui = await compte.terminer(request.query_params, essai)
    except (Indisponible, Refus) as e:
        r = _echec(request, e, next, refus=isinstance(e, Refus))
        # Retour d'un ancien onglet : l'essai en cours dans un autre reste valable.
        if essai and request.query_params.get("state") == essai["state"]:
            r.delete_cookie(_ESSAI, **_cookie)
        return r
    request.session.clear()
    sessions.ouvrir(request.session, qui.sub)
    r = RedirectResponse(next, 303)
    r.delete_cookie(_ESSAI, **_cookie)
    return r


@router.post("/compte/fin")
async def fin(logout_token: str = Form("")):
    """Message signé du service : cette personne n'a plus accès, ou s'est déconnectée partout."""
    compte = _actif()
    code, corps = 200, {}
    try:
        await sessions.couper(await compte.fin_de_session(logout_token))
    except Indisponible as e:
        logger.warning("Fin de session non vérifiée : %r", e)
        code, corps = 503, {"error": "indisponible"}
    except Refus as e:
        logger.warning("Fin de session refusée : %r", e)
        code, corps = 400, {"error": "invalid_request"}
    return JSONResponse(corps, code, headers={"Cache-Control": "no-store"})


@router.post("/compte/deconnecter-partout")
async def deconnecter_partout(request: Request):
    """Ferme les sessions de tous les appareils, celle-ci comprise. Derrière la
    connexion : ce chemin ne doit jamais entrer dans `main._PUBLIC_PREFIXES`."""
    await sessions.couper()
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)
