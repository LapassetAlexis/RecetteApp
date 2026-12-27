"""« Entrer avec mon compte » dans l'application entière, face au faux service de `test_oidc`."""

import asyncio
import json
import logging
from base64 import b64decode, b64encode
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from itsdangerous import TimestampSigner
from starlette.testclient import TestClient

from app.oidc import EVENEMENT_FIN
from tests.test_auth import _reload_app
from tests.test_oidc import AUTRE, Service, claims, signe
from tests.test_sessions import _ancienne, _entrer, _ouverte

URL = "https://recettes.test"
BASE = {"AUTH_USER": "chef", "AUTH_PASSWORD": "secret", "NOTION_TOKEN": "", "SECRET_KEY": "cle-de-test",
        "RECETTEAPP_API_KEY": "cle-pont", "RECETTEAPP_PUBLIC_URL": URL}
OIDC = {"OIDC_EMETTEUR": "https://comptes.test/", "OIDC_CLIENT_ID": "recettes", "OIDC_CLIENT_SECRET": "secret-appli"}
BOUTON = "Entrer avec mon compte"
PANNE = "Le compte commun ne répond pas."


@pytest.fixture
def monter(tmp_path, monkeypatch):
    """`monter(env)` → (module app.main rechargé, faux service)."""
    def _monter(**env):
        for cle, v in {"DATABASE_PATH": str(tmp_path / "t.db"), **BASE, **env}.items():
            monkeypatch.setenv(cle, v)
        main, service = _reload_app(), Service()
        service.sub, service.groupes = "u1", ["recettes"]
        service.jeton = lambda n: signe(claims(n, sub=service.sub, groups=service.groupes))
        from app.routers import compte
        if compte.compte_commun:
            compte.compte_commun._transport = httpx.MockTransport(service)
        return main, service
    yield _monter
    monkeypatch.undo()
    _reload_app()


def _client(main):
    return TestClient(main.app, base_url=URL, follow_redirects=False)


def _partir(c, service, next="/historique"):
    """Touche le bouton ; renvoie les paramètres que le service rapportera."""
    r = c.get("/compte/entrer", params={"next": next})
    assert r.status_code == 303 and r.headers["location"].startswith("https://comptes.test/authorize?")
    q = {k: v[0] for k, v in parse_qs(urlsplit(r.headers["location"]).query).items()}
    assert q["redirect_uri"] == URL + "/compte/retour"
    service.nonce = q["nonce"]
    return {"code": "c0de-secret", "state": q["state"], "iss": "https://comptes.test"}


def _par_compte(c, service, sub="u1", **k):
    service.sub = sub
    return c.get("/compte/retour", params=_partir(c, service, **k))


# ── Sans réglage ──────────────────────────────────────────────────────

@pytest.mark.parametrize("env", [{}, {**OIDC, "OIDC_CLIENT_SECRET": ""}, {**OIDC, "OIDC_EMETTEUR": " "},
                                 {**OIDC, "AUTH_USER": ""}])
def test_sans_reglage_rien_ne_change(monter, env):
    main, _ = monter(**env)
    with _client(main) as c:
        assert c.get("/compte/entrer").status_code == 404
        assert c.get("/compte/retour?code=x&state=y").status_code == 404
        assert c.post("/compte/fin", data={"logout_token": "x"}).status_code == 404
        page = c.get("/login", follow_redirects=True).text
        assert BOUTON not in page
        if "AUTH_USER" not in env:
            assert "autofocus" in page and 'class="btn btn-primary btn-lg login-submit"' in page
            assert "login-note" not in page
            _entrer(c)
            assert _ouverte(c)


# ── Entrée ────────────────────────────────────────────────────────────

def test_parcours_complet(monter):
    main, service = monter(**OIDC)
    with _client(main) as c:
        page = c.get("/login?next=/semaine?vue=courses%26x=1").text
        assert f'href="{URL}/compte/entrer?next=%2Fsemaine%3Fvue%3Dcourses%26x%3D1"' in page
        assert page.index(BOUTON) < page.index('name="username"') and "autofocus" not in page
        r = _par_compte(c, service, next="/semaine?vue=courses&x=1")
        assert r.status_code == 303 and r.headers["location"] == "/semaine?vue=courses&x=1"
        assert _ouverte(c) and "compte_essai" not in c.cookies
        assert c.get("/login").headers["location"] == "/"
        c.post("/logout")
        assert not _ouverte(c)
        _entrer(c)                                      # l'ancienne connexion reste
        assert _ouverte(c)


def test_cookie_d_essai(monter):
    main, _ = monter(**OIDC)
    with _client(main) as c:
        cookie = c.get("/compte/entrer").headers["set-cookie"].lower()
        for attribut in ("compte_essai=", "httponly", "secure", "samesite=lax", "path=/compte", "max-age=600"):
            assert attribut in cookie


@pytest.mark.parametrize("next", ["//pirate", "https://pirate.test", "/\\pirate", "/" + "a" * 5000])
def test_suite_detournee_ou_trop_longue(monter, next):
    main, service = monter(**OIDC)
    with _client(main) as c:
        assert _par_compte(c, service, next=next).headers["location"] == "/"


def test_retours_refuses(monter, caplog):
    main, service = monter(**OIDC)
    with _client(main) as c, caplog.at_level(logging.INFO):
        bon = _partir(c, service)
        autre = TestClient(main.app, base_url=URL, follow_redirects=False)
        assert autre.get("/compte/retour", params=bon).status_code == 403          # sans le cookie
        essai = c.cookies["compte_essai"]
        r = c.get("/compte/retour", params=bon | {"state": "faux"})
        assert r.status_code == 403 and "Connexion refusée." in r.text and BOUTON in r.text
        assert not _ouverte(c)
        bon = _partir(c, service)
        assert c.get("/compte/retour", params=bon).status_code == 303
        c.post("/logout")
        assert c.get("/compte/retour", params=bon).status_code == 403              # rejoué
        assert not _ouverte(c)
        # Un cookie d'essai n'est pas une session, et inversement.
        c.cookies.set("session", essai)
        assert not _ouverte(c)
        service.groupes = ["sport"]
        assert _par_compte(c, service).status_code == 403 and not _ouverte(c)
    for secret in ("c0de-secret", "secret-appli", bon["state"]):
        assert secret not in "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("app."))


def test_panne_ne_ferme_rien_et_laisse_le_mot_de_passe(monter):
    main, service = monter(**OIDC)
    with _client(main) as c:
        _par_compte(c, service)
        retour = _partir(c, service)
        for panne in ("arret", 502):
            service.panne = panne
            r = c.get("/compte/entrer?next=/semaine")
            assert r.status_code == 503 and PANNE + " Utilise le mot de passe." in r.text
            assert 'name="next" value="/semaine"' in r.text and 'name="password"' in r.text
            assert c.get("/compte/retour", params=retour).status_code in (403, 503)
            assert _ouverte(c)                          # session existante gardée
        c.cookies.clear()
        _entrer(c)
        assert _ouverte(c)


def test_service_mal_regle_vu_comme_une_panne(monter):
    main, service = monter(**OIDC)
    service.meta = {"issuer": "https://pirate.test"}
    with _client(main) as c:
        r = c.get("/compte/entrer")
        assert r.status_code == 503 and PANNE in r.text


def test_code_absent_du_journal_d_acces(monter):
    monter(**OIDC)
    r = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                          ("1.2.3.4:5", "GET", "/compte/retour?code=secret&state=x", "1.1", 303), None)
    autre = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                              ("1.2.3.4:5", "GET", "/semaine?vue=courses", "1.1", 200), None)
    for x in (r, autre):
        assert logging.getLogger("uvicorn.access").filter(x)
    assert r.getMessage() == '1.2.3.4:5 - "GET /compte/retour HTTP/1.1" 303'
    assert "/semaine?vue=courses" in autre.getMessage()


def test_deux_onglets_et_cookie_d_essai_efface(monter):
    main, service = monter(**OIDC)
    with _client(main) as c:
        ancien, bon = _partir(c, service), _partir(c, service)
        assert c.get("/compte/retour", params=ancien).status_code == 403
        assert c.get("/compte/retour", params=bon).status_code == 303
        service.groupes = []
        assert _par_compte(c, service).status_code == 403 and "compte_essai" not in c.cookies


def test_session_precedente_videe_et_secret_envoye(monter):
    from app.services import sessions
    main, service = monter(**OIDC)
    vus = []
    from app.routers import compte

    def espion(r):
        vus.append(r.headers.get("authorization"))
        return service(r)
    compte.compte_commun._transport = httpx.MockTransport(espion)
    with _client(main) as c:
        _entrer(c)
        avant = {}
        sessions.ouvrir(avant)
        avant["reste"] = "x"
        c.cookies.clear()
        c.cookies.set("session", TimestampSigner("cle-de-test").sign(b64encode(json.dumps(avant).encode())).decode(),
                      domain="recettes.test")
        _par_compte(c, service)
        contenu = json.loads(b64decode(c.cookies["session"].split(".")[0]))
        assert contenu["sub"] == "u1" and "reste" not in contenu
    assert "Basic " + b64encode(b"recettes:secret-appli").decode() in vus


def test_texte_du_visiteur_sur_une_seule_ligne_du_journal(monter, caplog):
    main, service = monter(**OIDC)
    with _client(main) as c:
        q = _partir(c, service)
        c.get("/compte/retour", params={"state": q["state"], "iss": q["iss"], "error": "x\nINFO: faux"})
    lignes = [r.getMessage() for r in caplog.records if "Compte commun" in r.getMessage()]
    assert lignes and not any("\n" in x for x in lignes)


# ── Fermer ────────────────────────────────────────────────────────────

def _message(sub, cle=None, **k):
    return signe(claims(None, sub=sub, jti="1", events={EVENEMENT_FIN: {}}, **k), *([cle] if cle else []))


def test_fin_de_session_d_une_seule_personne(monter):
    main, service = monter(**OIDC)
    with _client(main) as a:
        b, commun, dehors = (_client(main) for _ in range(3))
        _par_compte(a, service, "u1")
        _par_compte(b, service, "u2")
        _entrer(commun)
        for faux in ("", "a.b.c", _message("u1", AUTRE), _message("u1", aud="sport"), signe(claims("n"))):
            r = dehors.post("/compte/fin", data={"logout_token": faux})
            assert r.status_code == 400 and r.headers["cache-control"] == "no-store"
        assert _ouverte(a)
        assert dehors.get("/compte/fin").status_code == 405
        assert dehors.post("/compte/fin", data={"logout_token": "x" * 20_000}).status_code == 413
        assert dehors.post("/compte/fin", data={"logout_token": _message("u1")}).status_code == 200
        assert not _ouverte(a) and _ouverte(b) and _ouverte(commun)
        assert a.get("/login").status_code == 200               # pas de boucle
        _par_compte(a, service, "u1")
        assert _ouverte(a)


def test_fin_de_session_service_injoignable(monter):
    main, service = monter(**OIDC)
    with _client(main) as c:
        _par_compte(c, service)
        from app.routers import compte
        compte.compte_commun._cles_lues = float("-inf")
        service.panne = 502
        assert _client(main).post("/compte/fin", data={"logout_token": _message("u1")}).status_code == 503
        assert _ouverte(c)


def test_deconnecter_partout_ferme_aussi_les_comptes(monter):
    main, service = monter(**OIDC)
    with _client(main) as a:
        b, commun, vieux, dehors = (_client(main) for _ in range(4))
        _par_compte(a, service)
        _par_compte(b, service)
        _entrer(commun)
        _ancienne(vieux)
        assert dehors.post("/compte/deconnecter-partout").headers["location"] == "/login"
        assert a.get("/compte/deconnecter-partout").status_code == 405
        assert all(map(_ouverte, (a, b, commun, vieux)))
        a.post("/compte/deconnecter-partout")
        assert not any(map(_ouverte, (a, b, commun, vieux)))
        assert b.get("/login").status_code == 200
        _par_compte(b, service)
        assert _ouverte(b) and not _ouverte(commun)


def test_coupure_d_une_personne_gardee_au_redemarrage_et_hors_sauvegarde(monter):
    main, service = monter(**OIDC)
    with _client(main) as c:
        _par_compte(c, service)
        garde = c.cookies["session"]
        assert _client(main).post("/compte/fin", data={"logout_token": _message("u1")}).status_code == 200
        _entrer(c)
        export = json.dumps(c.get("/admin/export").json())
        assert "coupures" not in export and "u1" not in export
        asyncio.run(main.db.restore_all([], [], {}, replace=True))
    main, _ = monter(**OIDC)
    with _client(main) as c:
        c.cookies.set("session", garde)
        assert not _ouverte(c)


def test_partages_et_pont_inchanges(monter):
    main, _ = monter(**OIDC)
    with _client(main) as c:
        assert c.get("/courses/inconnu").status_code == 404
        assert c.get("/partage/recette/inconnu").status_code == 404
        assert c.get("/api/pont/recettes").status_code == 401
        assert c.get("/api/pont/recettes/recherche?q=x", headers={"X-API-Key": "cle-pont"}).status_code != 401
