"""App FastAPI — Menu Planner : constructeur de semaine, planning, courses et
livre de recettes (Notion). Ce module assemble l'application : cycle de vie,
middlewares (auth par session) et routeurs."""

import asyncio
import logging
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.deps import BASE_DIR, VERSION, db, llm, notion, templates
from app.ecrans import Ecrans
from app.entetes import Entetes, poser
from app.http import ERREUR_INTERNE, CorpsInvalide, erreur, erreur_html, veut_html
from app.limites import LimiteCorps
from app.relais import Relais
from app.routers import (
    admin,
    auth,
    catalogue,
    compte,
    construire,
    corriger,
    courses,
    cuisine,
    pages,
    partage,
    planning,
    pont,
    propositions,
    recettes,
    repas,
    retours,
    table,
    table_api,
    table_courses,
)
from app.services import fiches_plats, migration_v2, passages, sessions

__all__ = ["BASE_DIR", "VERSION", "app", "db", "llm", "notion", "settings", "templates"]

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Chemins accessibles sans session quand l'auth est active : sondes et assets,
# service worker (enregistré par toutes les pages, y compris le login), page de
# login, /courses/<token> et /partage/recette/<jeton> (partages publics : le
# jeton fait office d'accès, à cette liste ou à cette recette seulement),
# l'API pont /api/pont/ (serveur à serveur, protégée par sa propre clé) et la
# connexion par le compte commun. Pas « /compte/ » : « Déconnecter partout » y est.
_PUBLIC_PREFIXES = ("/health", "/static", "/sw.js", "/courses/", "/login", "/logout", pont.PREFIXE + "/",
                    partage.PREFIXE, *compte.PUBLICS)


async def _preparer_les_ecrans() -> None:
    """Au démarrage : listes de courses à jour (une liste d'une version d'avant prend
    la forme d'aujourd'hui), et livre déjà lu pour que le premier geste soit rapide."""
    for nom, etape in (("courses", passages.rafraichir), ("livre", fiches_plats.charger)):
        try:
            await etape()
        except Exception as e:
            logger.warning("Démarrage, %s : %s", nom, type(e).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init()
    logger.info("Base SQLite initialisée")
    await sessions.relire()
    if settings.ecritures_coupees:
        logger.info("Écritures vers l'extérieur coupées (Notion, retours)")
    if not settings.anciens_ecrans and await migration_v2.a_faire(db.path):
        logger.warning("Des plannings attendent la migration : python -m scripts.migrer_v2")
    try:
        if not settings.ecritures_coupees:
            await notion.ensure_ingredients_field()
    except Exception as e:
        logger.warning(f"Impossible de créer le champ Ingrédients Notion: {e}")
    prechauffage = None if settings.anciens_ecrans else asyncio.create_task(_preparer_les_ecrans())
    yield
    if prechauffage:
        prechauffage.cancel()
    retours.retours.fermer()
    await notion.aclose()


app = FastAPI(title=settings.app_title, version=VERSION, lifespan=lifespan)
# Anciennes adresses et version d'essai : après la connexion, donc ajoutée avant.
app.add_middleware(Ecrans)
# Auth par SESSION (formulaire de login), activée seulement si AUTH_USER +
# AUTH_PASSWORD sont définis.
if settings.auth_enabled:

    @app.middleware("http")
    async def session_auth(request: Request, call_next):
        # Chemin routé, pas `request.url` : celle-ci dépend de l'en-tête Host.
        chemin = request.scope["path"]
        ouverte = sessions.ouverte(request.session)
        if not ouverte and request.session:
            request.session.clear()         # fermée par « Déconnecter partout »
        elif ouverte and request.scope["scheme"] == "https" and not request.session.get("https"):
            request.session["https"] = True     # ouverte avant la 1.21.0 : cookie renvoyé, `Secure` cette fois
        if ouverte or chemin.startswith(_PUBLIC_PREFIXES):
            return await call_next(request)
        # API → 401 JSON ; pages → redirection vers le formulaire de login.
        if chemin.startswith("/api/"):
            return erreur("Authentification requise", 401, "auth")
        if request.method not in ("GET", "HEAD"):
            return RedirectResponse(url="/login", status_code=303)      # l'adresse d'un envoi ne s'ouvre pas
        nxt = quote(chemin)
        if request.scope["query_string"]:
            nxt += "?" + request.scope["query_string"].decode("latin-1")
        return RedirectResponse(url=f"/login?next={quote(nxt, safe='')}", status_code=303)

    logger.info("🔒 Auth par session activée")

# SessionMiddleware ajouté EN DERNIER → couche la plus EXTERNE → `request.session`
# est disponible dans le middleware d'auth ci-dessus. Session persistante (cookie
# signé, 30 j) : plus de re-login à chaque visite, le navigateur peut enregistrer
# le mot de passe.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    max_age=60 * 60 * 24 * 30,          # 30 jours
    same_site="lax",
    https_only=False,                    # `Secure` ajouté en https par `app.entetes` (http à la maison)
)
# Pages, CSS et JS compressés (les flux SSE ne le sont pas).
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)
# Avant session et connexion.
app.add_middleware(LimiteCorps)
# Ajoutée en dernier : la première à voir la requête.
app.add_middleware(Entetes, relais=Relais(settings.relais_cle, settings.relais_adresses))


# ── Erreurs : toujours un statut HTTP et un corps {"error": …} (D4) ;
# une navigation (GET qui accepte du HTML, hors /api/) reçoit une page. ──

@app.exception_handler(CorpsInvalide)
async def _corps_invalide(request: Request, exc: CorpsInvalide):
    """Corps refusé par `app.http.lire_json` (400 illisible, 413 trop gros)."""
    return exc.reponse


@app.exception_handler(RequestValidationError)
async def _validation(request: Request, exc: RequestValidationError):
    """Paramètres de route, de requête ou de formulaire invalides : 400."""
    return JSONResponse(
        {"error": "Paramètres invalides", "detail": jsonable_encoder(exc.errors())},
        status_code=400,
    )


@app.exception_handler(StarletteHTTPException)
async def _http(request: Request, exc: StarletteHTTPException):
    """404 de route inconnue, 405 de méthode refusée… : même forme que les
    autres erreurs (`detail` gardé pour les anciens lecteurs)."""
    if exc.status_code == 404 and veut_html(request):
        return erreur_html(request, 404)
    message = exc.detail if isinstance(exc.detail, str) else "Erreur"
    return JSONResponse({"error": message, "detail": exc.detail},
                        status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(Exception)
async def _interne(request: Request, exc: Exception):
    """Exception non prévue : message générique, détail dans les logs."""
    logger.error("Erreur non gérée sur %s %s", request.method, request.url.path, exc_info=exc)
    request.scope.setdefault("session", {})     # posée sur une copie derrière le relais (`app.relais`)
    reponse = erreur_html(request, 500) if veut_html(request) else erreur(ERREUR_INTERNE, 500)
    poser(reponse.headers, request.scope)       # rendue hors des middlewares
    return reponse


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

for _router in (pages.router, planning.router, construire.router, courses.router, recettes.router, repas.router,
                catalogue.router, auth.router, admin.router, cuisine.router, pont.router,
                propositions.router, partage.router, retours.router, compte.router,
                table.router, table_api.router, table_courses.router, corriger.router):
    app.include_router(_router)
