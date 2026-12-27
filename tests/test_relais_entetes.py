"""Vraie adresse derrière le relais, cookie `Secure` en https, en-têtes de sécurité."""

import re

import pytest
from starlette.testclient import TestClient

from app import relais
from app.relais import Relais
from tests.test_auth import _reload_app

CLE = "cle-factice"


def _scope(client="172.30.0.1", **entetes):
    return {"type": "http", "scheme": "http", "client": (client, 5),
            "headers": [(k.replace("_", "-").encode(), v.encode()) for k, v in entetes.items()]}


def _vu(r, *a, **k):
    s = r.appliquer(_scope(*a, **k))
    return s["client"][0], s["scheme"]


VIA = {"x_forwarded_for": "203.0.113.9", "x_forwarded_proto": "https"}


@pytest.mark.parametrize("r,client,entetes,attendu", [
    (Relais(), "172.30.0.1", VIA, ("172.30.0.1", "http")),                                  # rien de déclaré
    (Relais(cle=CLE), "172.30.0.1", {**VIA, "x_relais_cle": CLE}, ("203.0.113.9", "https")),
    (Relais(cle=CLE), "172.30.0.1", VIA, ("172.30.0.1", "http")),
    (Relais(cle=CLE), "172.30.0.1", {**VIA, "x_relais_cle": "autre"}, ("172.30.0.1", "http")),
    (Relais(adresses="172.30.0.1"), "172.30.0.1", VIA, ("203.0.113.9", "https")),
    (Relais(adresses="172.30.0.0/16, 10.0.0.1"), "::ffff:10.0.0.1", VIA, ("203.0.113.9", "https")),
    (Relais(adresses="172.30.0.1"), "192.0.2.7", VIA, ("192.0.2.7", "http")),               # visite directe
    (Relais(cle=CLE, adresses="172.30.0.1"), "192.0.2.7", {**VIA, "x_relais_cle": CLE}, ("192.0.2.7", "http")),
    (Relais(adresses="n'importe quoi"), "192.0.2.7", VIA, ("192.0.2.7", "http")),
    # Adresse glissée par le visiteur avant celle que le relais ajoute ; valeurs illisibles.
    (Relais(cle=CLE), "172.30.0.1", {"x_relais_cle": CLE, "x_forwarded_for": "10.0.0.5, 203.0.113.9"},
     ("203.0.113.9", "http")),
    (Relais(cle=CLE), "172.30.0.1", {"x_relais_cle": CLE, "x_forwarded_for": "x", "x_forwarded_proto": "ftp"},
     ("172.30.0.1", "http"))])
def test_en_tetes_crus_seulement_du_relais(r, client, entetes, attendu):
    assert _vu(r, client, **entetes) == attendu


def test_passerelle_du_conteneur(tmp_path, monkeypatch):
    routes = tmp_path / "route"
    routes.write_text("Iface\tDestination\tGateway\neth0\t00001EAC\t00000000\neth0\t00000000\t01001EAC\n")
    assert relais._passerelle(str(routes)) == "172.30.0.1"
    assert relais._passerelle(str(tmp_path / "absent")) is None
    monkeypatch.setattr(relais, "_passerelle", lambda: "172.30.0.1")
    assert _vu(Relais(adresses="passerelle"), **VIA) == ("203.0.113.9", "https")


# ── Application entière ───────────────────────────────────────────────

@pytest.fixture
def app_relais(tmp_path, monkeypatch):
    for cle, valeur in {"DATABASE_PATH": str(tmp_path / "t.db"), "AUTH_USER": "chef", "AUTH_PASSWORD": "secret",
                        "NOTION_TOKEN": "", "RELAIS_CLE": CLE}.items():
        monkeypatch.setenv(cle, valeur)
    with TestClient(_reload_app().app) as c:
        yield c
    monkeypatch.undo()
    _reload_app()


def _de(adresse, proto="https"):
    return {"X-Relais-Cle": CLE, "X-Forwarded-For": adresse, "X-Forwarded-Proto": proto}


def _entrer(c, mot="secret", entetes=None):
    return c.post("/login", data={"username": "chef", "password": mot}, headers=entetes or {}, follow_redirects=False)


@pytest.mark.parametrize("adresse,privee", [
    ("10.0.0.5", True), ("fd00::/64", True), ("100.100.1.2", True), ("203.0.114.9", False), ("2a01:e0a::/64", False)])
def test_adresses_hors_limite_globale(adresse, privee):
    from app.routers.auth import _privee
    assert _privee(adresse) is privee


def test_une_adresse_bloquee_ne_bloque_pas_les_autres(app_relais):
    for _ in range(5):
        assert _entrer(app_relais, "faux", _de("203.0.113.9")).status_code == 401
    assert _entrer(app_relais, "secret", _de("203.0.113.9")).status_code == 429
    assert _entrer(app_relais, "secret", _de("203.0.113.10")).status_code == 303
    # Sans la clé du relais, l'en-tête ne donne pas une nouvelle adresse à chaque essai.
    codes = [_entrer(app_relais, "faux", {"X-Forwarded-For": f"198.51.100.{i}"}).status_code for i in range(6)]
    assert codes == [401] * 5 + [429]


def test_limite_globale_sauf_pour_la_maison(app_relais):
    codes = [_entrer(app_relais, "faux", _de(f"203.0.{i}.9")).status_code for i in range(31)]
    assert codes == [401] * 30 + [429]
    assert _entrer(app_relais, "secret", _de("10.0.0.20", "http")).status_code == 303


def test_ipv6_meme_abonne_meme_limite(app_relais):
    codes = [_entrer(app_relais, "faux", _de(f"2001:db8:1:2::{i}")).status_code for i in range(6)]
    assert codes == [401] * 5 + [429]
    assert _entrer(app_relais, "faux", _de("2001:db8:1:3::1")).status_code == 401


def _cookie(r):
    return next((v.lower() for v in r.headers.get_list("set-cookie") if v.startswith("session=")), "")


def test_cookie_secure_en_https_seulement(app_relais):
    assert "; secure" in _cookie(_entrer(app_relais, entetes=_de("203.0.113.9")))
    app_relais.cookies.clear()
    direct = _entrer(app_relais, entetes={"X-Forwarded-Proto": "https"})     # accès direct, en-tête non cru
    assert _cookie(direct) and "secure" not in _cookie(direct)
    # Session déjà ouverte sans `Secure` : gardée, et renvoyée une fois avec.
    r = app_relais.get("/historique", headers=_de("203.0.113.9"), follow_redirects=False)
    assert r.status_code == 200 and "; secure" in _cookie(r)


@pytest.mark.parametrize("chemin,statut", [
    ("/login", 200), ("/historique", 303), ("/api/placard", 401), ("/static/style.css", 200), ("/sw.js", 200),
    ("/courses/inconnu", 404), ("/health", 200)])
def test_en_tetes_sur_toutes_les_reponses(app_relais, chemin, statut):
    r = app_relais.get(chemin, follow_redirects=False)
    assert r.status_code == statut
    csp = r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "'unsafe-inline'" not in csp.split("style-src")[0]
    assert (r.headers["x-frame-options"], r.headers["x-content-type-options"]) == ("DENY", "nosniff")
    assert r.headers["referrer-policy"] == "same-origin"


def test_en_tetes_sur_un_refus_de_taille_et_une_erreur_500(client, monkeypatch):
    import app.main as main
    r = client.post("/login", content=b"x" * 20_000)
    assert r.status_code == 413 and r.headers["x-frame-options"] == "DENY"

    async def casse(*_a, **_k):
        raise RuntimeError("x")
    monkeypatch.setattr(main.db, "list_plannings", casse)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        r = c.get("/historique", headers={"accept": "text/html"})
    assert r.status_code == 500
    nonce = re.search(r"'nonce-([^']+)'", r.headers["content-security-policy"]).group(1)
    assert f'<script nonce="{nonce}">' in r.text


def test_page_d_erreur_500_par_le_relais(app_relais, monkeypatch):
    """Le relais travaille sur une copie du scope : la page d'erreur n'a pas la session."""
    import app.main as main
    _entrer(app_relais, entetes=_de("203.0.113.9"))

    async def casse(*_a, **_k):
        raise RuntimeError("x")
    monkeypatch.setattr(main.db, "list_plannings", casse)
    c = TestClient(main.app, raise_server_exceptions=False, cookies=dict(app_relais.cookies))
    r = c.get("/historique", headers={"accept": "text/html", **_de("203.0.113.9")})
    assert r.status_code == 500 and r.headers["x-frame-options"] == "DENY"
    nonce = re.search(r"'nonce-([^']+)'", r.headers["content-security-policy"]).group(1)
    assert f'<script nonce="{nonce}">' in r.text


def test_nonce_different_a_chaque_page_et_sur_chaque_script(client):
    pages = [client.get("/historique") for _ in range(2)]
    nonces = [re.search(r"'nonce-([^']+)'", r.headers["content-security-policy"]).group(1) for r in pages]
    assert nonces[0] != nonces[1]
    for r, n in zip(pages, nonces, strict=True):
        scripts = re.findall(r"<script(?![^>]*(?:src=|application/json))[^>]*>", r.text)
        assert scripts and set(scripts) == {f'<script nonce="{n}">'}


def test_page_partagee_garde_son_reglage_plus_strict(client):
    assert client.get("/partage/recette/inconnu").headers["referrer-policy"] == "no-referrer"
