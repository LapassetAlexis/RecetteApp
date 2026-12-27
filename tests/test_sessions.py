"""« Déconnecter partout » : toutes les sessions se ferment, sans changer SECRET_KEY."""

import asyncio
import json
from base64 import b64encode

import itsdangerous
import pytest
from starlette.testclient import TestClient

from tests.test_auth import _reload_app


@pytest.fixture
def main_auth(tmp_path, monkeypatch):
    for cle, valeur in {"DATABASE_PATH": str(tmp_path / "t.db"), "AUTH_USER": "chef", "AUTH_PASSWORD": "secret",
                        "NOTION_TOKEN": "", "SECRET_KEY": "cle-de-test", "RECETTEAPP_API_KEY": "cle-pont"}.items():
        monkeypatch.setenv(cle, valeur)
    yield _reload_app()
    monkeypatch.undo()
    _reload_app()


def _entrer(c):
    assert c.post("/login", data={"username": "chef", "password": "secret"}, follow_redirects=False).status_code == 303


def _ouverte(c):
    return c.get("/historique", follow_redirects=False).status_code == 200


def _ancienne(c):
    """Cookie posé par la 1.20.0 : `authed` seul."""
    donnees = b64encode(json.dumps({"authed": True}).encode())
    c.cookies.set("session", itsdangerous.TimestampSigner("cle-de-test").sign(donnees).decode())


def test_tous_les_appareils_puis_nouvelle_entree(main_auth):
    with TestClient(main_auth.app) as tel:
        pc, vieux, dehors = (TestClient(main_auth.app) for _ in range(3))
        _entrer(tel)
        _entrer(pc)
        _ancienne(vieux)
        assert _ouverte(tel) and _ouverte(pc) and _ouverte(vieux)
        assert "/compte/deconnecter-partout" in tel.get("/historique").text
        # Sans session, ou en GET : refusé, rien n'est fermé.
        assert dehors.post("/compte/deconnecter-partout", follow_redirects=False).headers["location"].startswith(
            "/login?next=")
        assert tel.get("/compte/deconnecter-partout").status_code == 405
        assert _ouverte(pc)

        copie = dict(tel.cookies)
        r = tel.post("/compte/deconnecter-partout", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"
        tel.cookies.update(copie)                       # cookie gardé de côté : fermé aussi
        assert not (_ouverte(tel) or _ouverte(pc) or _ouverte(vieux))
        pc.cookies.update(copie)
        assert pc.get("/login", follow_redirects=False).status_code == 200      # pas de boucle
        assert pc.get("/api/placard").status_code == 401
        pc.cookies.clear()
        _entrer(pc)
        assert _ouverte(pc)
        # Hors session : rien ne change.
        assert dehors.get("/api/pont/recettes/recherche?q=x", headers={"X-API-Key": "cle-pont"}).status_code != 401
        assert dehors.get("/courses/inconnu", follow_redirects=False).status_code == 404
        assert dehors.get("/partage/recette/inconnu", follow_redirects=False).status_code == 404


def test_coupure_gardee_au_redemarrage_et_hors_sauvegarde(main_auth):
    with TestClient(main_auth.app) as c:
        _ancienne(c)
        c.post("/compte/deconnecter-partout")
        _entrer(c)
        export = c.get("/admin/export").json()
        assert "coupures" not in json.dumps(export)
        asyncio.run(main_auth.db.restore_all([], [], {}, replace=True))
        assert _ouverte(c)
    main_auth = _reload_app()
    with TestClient(main_auth.app) as c:
        _ancienne(c)
        assert not _ouverte(c)


def test_coupure_d_une_seule_personne_et_horloge_qui_recule(main_auth, monkeypatch):
    from app.services import sessions
    asyncio.run(main_auth.db.init())
    a, b = {}, {}
    sessions.ouvrir(a, sub="a")
    sessions.ouvrir(b)
    asyncio.run(sessions.couper("a"))
    assert not sessions.ouverte(a) and sessions.ouverte(b)
    asyncio.run(sessions.couper())
    monkeypatch.setattr(sessions.time, "time", lambda: 1000.0)
    sessions.ouvrir(b)
    assert sessions.ouverte(b)
