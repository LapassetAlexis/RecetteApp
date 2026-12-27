"""« Faire un retour » : absent sans réglage, transmis, gardé si le service est arrêté."""

import asyncio
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from starlette.testclient import TestClient

from app import limites
from tests.test_auth import _reload_app

JPEG = "data:image/jpeg;base64,/9j"


def _retour(**k):
    return {"id": str(uuid.uuid4()), "texte": "Un essai", "ecran": "Accueil", "photos": [], **k}


@pytest.fixture
def service():
    """Faux service de retours : garde ce qu'il reçoit."""
    recus = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            recus.append((self.headers["Authorization"],
                          json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(201)
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *_a):
            pass
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}", recus
    s.shutdown()
    s.server_close()


@pytest.fixture
def lancer(tmp_path, monkeypatch):
    mains = []

    def _lancer(url="", cle="", auth=True):
        for k, v in {"DATABASE_PATH": str(tmp_path / "t.db"), "NOTION_TOKEN": "", "RETOURS_URL": url,
                     "RETOURS_CLE": cle, **({"AUTH_USER": "chef", "AUTH_PASSWORD": "secret"} if auth else {})}.items():
            monkeypatch.setenv(k, v)
        mains.append(_reload_app())
        return TestClient(mains[-1].app)
    yield _lancer
    monkeypatch.undo()
    _reload_app()


def _entrer(c):
    c.post("/login", data={"username": "chef", "password": "secret"})


@pytest.mark.parametrize("url,cle", [("", ""), ("http://retours:8000", ""), ("", "cle"), ("retours:8000", "cle")])
def test_sans_reglage_rien_ne_change(lancer, tmp_path, url, cle):
    with lancer(url, cle, auth=False) as c:
        assert "retours" not in c.get("/historique").text
        assert c.post("/api/retours", json=_retour()).status_code == 404
    assert not (tmp_path / "retours-attente").exists()


def test_bouton_et_envoi_derriere_la_connexion(lancer, service, caplog):
    url, recus = service
    with lancer(url, "cle-factice") as c:
        assert "retours" not in c.get("/login").text
        assert c.post("/api/retours", json=_retour()).status_code == 401
        _entrer(c)
        page = c.get("/historique").text
        assert "/static/js/retours-bouton.js" in page and "cle-factice" not in page and url not in page
        # Un profil envoyé par le téléphone n'est pas cru.
        r = c.post("/api/retours", json=_retour(texte="Texte privé", profil="Quelqu'un"))
        assert r.json() == {"ok": True, "etat": "recu"}
    [(autorisation, corps)] = recus
    assert autorisation == "Bearer cle-factice"
    assert (corps["appli"], corps["texte"], corps["profil"]) == ("recetteapp", "Texte privé", None)
    assert "Texte privé" not in caplog.text and "cle-factice" not in caplog.text


def test_service_arrete_le_retour_attend_sur_le_disque(lancer, tmp_path):
    with lancer("http://127.0.0.1:9", "cle-factice", auth=False) as c:
        assert c.post("/api/retours", json=_retour()).json()["etat"] == "garde"
        assert c.get("/health").status_code == 200
    assert len(list((tmp_path / "retours-attente").glob("*.json"))) == 1


def test_refus_limite_par_heure_et_taille(lancer, service):
    url, recus = service
    with lancer(url, "cle-factice", auth=False) as c:
        r = c.post("/api/retours", json=_retour(texte=" "))
        assert r.status_code == 400 and r.json()["message"]
        # Quatre photos : bien au-delà des 64 Ko et 2 Mo des autres routes.
        lourd = _retour(photos=[JPEG + "A" * 1_390_000] * 4)
        assert c.post("/api/retours", json=lourd).json()["etat"] == "recu"
        assert c.post("/api/retours", content=b"x" * (limites.MAX_RETOUR + 1)).status_code == 413
        codes = [c.post("/api/retours", json=_retour()).status_code for _ in range(10)]
    assert codes == [200] * 9 + [429] and len(recus) == 10


def test_envois_simultanes_dans_la_limite(lancer, monkeypatch):
    with lancer("http://127.0.0.1:9", "cle-factice", auth=False):
        from app.routers import retours as route

        async def lent(*_a, **_k):
            await asyncio.sleep(.01)
            return {}
        monkeypatch.setattr(route, "lire_json", lent)
        monkeypatch.setattr(route.retours, "deposer", lambda _c: "attend")

        async def tous():
            return await asyncio.gather(*(route.deposer(None) for _ in range(25)))
        rendus = asyncio.run(tous())
    assert sum(isinstance(r, dict) for r in rendus) == 10
