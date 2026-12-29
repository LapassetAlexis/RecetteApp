"""Tests de l'auth par session (formulaire de login) optionnelle."""

import importlib
import os

import pytest
from starlette.testclient import TestClient

# Ordre de dépendance : les modules qui font `from app.config import settings`
# (ou `from app.deps import db`) gardent sinon l'ancien objet.
_MODULES = (
    "app.config", "app.essai", "app.http", "app.database", "app.notion_client", "app.llm_client", "app.deps",
    "app.services.planning", "app.services.conflits", "app.services.store", "app.services.placard",
    "app.services.shopping_list",
    "app.services.planning_builder", "app.services.shopping", "app.services.planning_construire",
    "app.services.planning_batch", "app.services.nutrition_week",
    "app.services.recettes", "app.services.recette_edition", "app.services.recette_copie",
    "app.services.enrichissement",
    "app.services.recette_planifier", "app.services.creations", "app.services.pont", "app.services.fusions",
    "app.services.pont_ingredients", "app.services.habitudes", "app.services.propositions_semaine",
    "app.services.partage_recette", "app.services.corbeille",
    "app.services.sessions",
    "app.services.foyer", "app.services.avis", "app.services.reserve", "app.services.calendrier",
    "app.services.corrections", "app.services.listes",
    "app.services.fiches_plats", "app.services.passages", "app.services.semaine", "app.services.migration_v2",
    "app.services.vues_repas", "app.services.historique",
    "app.services.provenance", "app.services.vues_corriger",
    "app.services.vues_courses", "app.services.vues_recette",
    "app.routers.table", "app.routers.table_api", "app.routers.table_courses", "app.routers.corriger", "app.ecrans",
    "app.routers.pages", "app.routers.planning", "app.routers.construire",
    "app.routers.courses",
    "app.routers.recettes", "app.routers.catalogue", "app.routers.auth", "app.routers.pont",
    "app.routers.propositions", "app.routers.partage", "app.routers.retours",
    "app.routers.compte", "app.main",
)


def _reload_app():
    """Recharge la config, les instances partagées, les routeurs puis l'app."""
    mod = None
    for name in _MODULES:
        mod = importlib.reload(importlib.import_module(name))
    return mod


def _client(tmp_path, auth_user="", auth_password=""):
    """Recharge la config + l'app avec l'environnement voulu, sans réseau Notion."""
    os.environ["DATABASE_PATH"] = str(tmp_path / "test.db")
    os.environ["AUTH_USER"] = auth_user
    os.environ["AUTH_PASSWORD"] = auth_password
    os.environ["NOTION_TOKEN"] = ""  # ensure_ingredients_field échouera, c'est capturé

    return TestClient(_reload_app().app)


def test_auth_desactivee_par_defaut(tmp_path):
    with _client(tmp_path) as c:
        assert c.get("/health").status_code == 200
        # route protégée accessible sans login quand l'auth est off
        assert c.get("/historique").status_code == 200


def test_auth_active_redirige_vers_login(tmp_path):
    with _client(tmp_path, "chef", "secret") as c:
        r = c.get("/historique", follow_redirects=False)
        assert r.status_code == 303 and "/login" in r.headers["location"]
        # API → 401 (pas de redirection)
        assert c.get("/api/catalogue", follow_redirects=False).status_code == 401


def test_auth_login_ouvre_session_persistante(tmp_path):
    with _client(tmp_path, "chef", "secret") as c:
        c.post("/login", data={"username": "chef", "password": "secret", "next": "/historique"})
        # session ouverte → route protégée accessible, sans re-login
        assert c.get("/historique").status_code == 200
        # déconnexion → de nouveau protégé
        assert c.get("/logout").status_code == 405   # GET refusé (M09)
        c.post("/logout")
        assert c.get("/historique", follow_redirects=False).status_code == 303


def test_auth_refuse_mauvais_mot_de_passe(tmp_path):
    with _client(tmp_path, "chef", "secret") as c:
        r = c.post("/login", data={"username": "chef", "password": "mauvais"},
                   follow_redirects=False)
        assert r.status_code == 401
        assert c.get("/historique", follow_redirects=False).status_code == 303  # toujours protégé


def test_health_et_login_publics_meme_avec_auth(tmp_path):
    with _client(tmp_path, "chef", "secret") as c:
        assert c.get("/health").status_code == 200
        assert c.get("/login").status_code == 200


def test_api_pont_hors_session_avec_sa_cle(tmp_path):
    """Auth active : le pont passe par sa clé, sans session ; la clé n'ouvre
    rien d'autre (connexion habituelle inchangée)."""
    os.environ["RECETTEAPP_API_KEY"] = "cle-factice"
    with _client(tmp_path, "chef", "secret") as c:
        cle = {"X-API-Key": "cle-factice"}
        assert c.get("/api/pont/recettes").status_code == 401          # sans clé
        r = c.get("/api/pont/recettes/recherche?q=x", headers=cle)
        assert r.status_code != 401                                     # clé acceptée sans session
        assert c.get("/api/catalogue", headers=cle).status_code == 401  # reste de l'API : session
        assert c.get("/historique", headers=cle, follow_redirects=False).status_code == 303


@pytest.fixture(autouse=True)
def _cleanup_env():
    yield
    for k in ("DATABASE_PATH", "AUTH_USER", "AUTH_PASSWORD", "NOTION_TOKEN", "RECETTEAPP_API_KEY"):
        os.environ.pop(k, None)
    # Restaurer un app.main propre (sans middleware d'auth) pour les autres
    # fichiers de tests : le reload ci-dessus laisse sinon l'auth activée sur le
    # module partagé.
    _reload_app()


@pytest.mark.parametrize("hote", ["exemple.test/static?", "exemple.test/courses/x?", "exemple.test/login#"])
def test_en_tete_host_trafique_ne_contourne_pas_la_connexion(tmp_path, hote):
    """Le chemin était relu dans `request.url`, reconstruite avec l'en-tête
    Host : « Host: x/static? » faisait passer toute page pour un fichier public."""
    with _client(tmp_path, "chef", "secret") as c:
        r = c.get("/admin/export", headers={"host": hote}, follow_redirects=False)
        assert r.status_code == 303 and "/login" in r.headers["location"]
        assert c.get("/api/placard", headers={"host": hote}).status_code == 401
