"""Taille des envois limitée, connecté ou non, taille annoncée ou non."""

import asyncio

import pytest

import app.main as main
from app import limites
from tests.test_auth import _reload_app

FORMULAIRE = [(b"content-type", b"application/x-www-form-urlencoded")]


def envoyer(app, chemin, corps, entetes=FORMULAIRE, annoncer=False, bloc=4096):
    """Appel ASGI direct : (statut, en-têtes, octets réellement lus)."""
    entetes = [*entetes, (b"host", b"testserver")]
    if annoncer:
        entetes.append((b"content-length", str(len(corps)).encode()))
    else:
        entetes.append((b"transfer-encoding", b"chunked"))
    blocs = [corps[i:i + bloc] for i in range(0, len(corps), bloc)] or [b""]
    etat = {"lu": 0, "i": 0, "statut": None, "entetes": {}}

    async def receive():
        i = etat["i"]
        if i >= len(blocs):
            return {"type": "http.disconnect"}
        etat["i"] += 1
        etat["lu"] += len(blocs[i])
        return {"type": "http.request", "body": blocs[i], "more_body": i + 1 < len(blocs)}

    async def send(m):
        if m["type"] == "http.response.start":
            assert etat["statut"] is None, "une seule réponse"
            etat["statut"], etat["entetes"] = m["status"], dict(m["headers"])

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
             "scheme": "http", "path": chemin, "raw_path": chemin.encode(), "query_string": b"",
             "root_path": "", "headers": entetes, "client": ("127.0.0.1", 1), "server": ("testserver", 80)}
    asyncio.run(app(scope, receive, send))
    return etat["statut"], etat["entetes"], etat["lu"]


@pytest.fixture
def app_auth(tmp_path, monkeypatch):
    for cle, valeur in {"DATABASE_PATH": str(tmp_path / "test.db"), "AUTH_USER": "chef",
                        "AUTH_PASSWORD": "secret", "NOTION_TOKEN": ""}.items():
        monkeypatch.setenv(cle, valeur)
    yield _reload_app().app
    monkeypatch.undo()
    _reload_app()


@pytest.mark.parametrize("annoncer", [True, False])
@pytest.mark.parametrize("chemin,taille", [("/login", limites.MAX_CONNEXION), ("/construire", limites.MAX_CORPS)])
def test_envoi_trop_gros_refuse_sans_tout_lire(client, chemin, taille, annoncer):
    champ = b"meals=" + b"x" * 8000 + b"&"
    corps = champ * ((taille + 20 * 4096) // len(champ) + 1)
    statut, entetes, lu = envoyer(main.app, chemin, corps, annoncer=annoncer)
    assert statut == 413
    assert entetes[b"connection"] == b"close"
    assert lu == 0 if annoncer else lu <= taille + 4096


@pytest.mark.parametrize("annoncer", [True, False])
def test_connexion_protegee_avant_le_mot_de_passe(app_auth, annoncer):
    statut, _, lu = envoyer(app_auth, "/login", b"username=" + b"x" * 100_000, annoncer=annoncer)
    assert statut == 413 and lu <= limites.MAX_CONNEXION + 4096


def test_connexion_normale_acceptee(app_auth):
    assert envoyer(app_auth, "/login", b"username=chef&password=secret&next=%2F")[0] == 303


def test_sauvegarde_volumineuse_acceptee(client):
    """Un fichier de 3 Mo passe la limite et arrive jusqu'à sa validation."""
    r = client.post("/admin/import", files={"fichier": ("s.json", b" " * 3_000_000 + b"{}")})
    assert r.status_code == 400 and "Fichier refusé" in r.text


def test_grande_recette_acceptee(client, monkeypatch):
    async def absente(_pid):
        return None
    monkeypatch.setattr(main.notion, "get_recipe", absente)
    r = client.post("/recette/r1/enrichir", data={"nom": "Curry", "steps": ["Étape. " * 1000] * 40},
                    follow_redirects=False)
    assert r.status_code == 303


def test_refus_en_json_ou_en_page(client):
    gros = b"x" * (limites.MAX_CORPS + 1)
    assert client.post("/construire", content=gros).json() == {"error": limites.MESSAGE, "code": "taille"}
    page = client.post("/construire", content=gros, headers={"accept": "text/html"})
    assert page.status_code == 413 and limites.MESSAGE in page.text
