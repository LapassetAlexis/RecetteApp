"""Erreurs 404 et 500 : page HTML pour une navigation dans le navigateur,
JSON inchangé pour `/api/...` et les appels sans `Accept: text/html`."""

import pytest

import app.main as main

HTML = {"accept": "text/html,application/xhtml+xml"}


def test_404_navigation_en_page(client):
    r = client.get("/page-qui-n-existe-pas", headers=HTML)
    assert r.status_code == 404 and r.headers["content-type"].startswith("text/html")
    assert "<h1 id=\"erreur-t\">Page introuvable</h1>" in r.text
    assert 'href="/semaine" class="btn btn-primary" id="erreur-retour">Retour à la semaine' in r.text
    assert 'class="tabbar"' in r.text           # dans la mise en page de l'application


@pytest.mark.parametrize("chemin, entetes", [
    ("/api/inconnue", HTML),                    # /api/ : toujours du JSON
    ("/page-qui-n-existe-pas", {}),             # appel sans Accept HTML
    ("/page-qui-n-existe-pas", {"accept": "application/json"}),
])
def test_404_json_inchange(client, chemin, entetes):
    r = client.get(chemin, headers=entetes)
    assert r.status_code == 404
    assert r.json() == {"error": "Not Found", "detail": "Not Found"}


def test_recette_inconnue_en_page(client, monkeypatch):
    async def _aucune(pid):
        return None
    monkeypatch.setattr(main.notion, "get_recipe", _aucune)
    for chemin in ("/recette/zzz", "/recette/zzz/cuisine", "/recette/zzz/enrichir"):
        r = client.get(chemin, headers=HTML)
        assert r.status_code == 404 and "Recette introuvable" in r.text and "Retour à la semaine" in r.text


@pytest.fixture
def route_en_panne():
    """Deux routes qui lèvent une exception imprévue (page et API), retirées après."""
    async def _boom():
        raise RuntimeError("secret interne")
    avant = list(main.app.router.routes)
    main.app.add_api_route("/test-panne", _boom, methods=["GET"])
    main.app.add_api_route("/api/test-panne", _boom, methods=["GET"])
    yield
    main.app.router.routes[:] = avant


def test_500_navigation_en_page_et_api_en_json(client, route_en_panne):
    from starlette.testclient import TestClient
    with TestClient(main.app, raise_server_exceptions=False) as c:
        r = c.get("/test-panne", headers=HTML)
        assert r.status_code == 500 and r.headers["content-type"].startswith("text/html")
        assert "Oups, une erreur" in r.text and "secret interne" not in r.text
        assert 'href="/test-panne" class="btn btn-secondary">Réessayer' in r.text
        r = c.get("/api/test-panne", headers=HTML)
        assert r.status_code == 500 and r.json() == {"error": "Erreur interne, réessaie plus tard."}


# ── Jetons communs (lot 9) ───────────────────────────────────────────────


def test_jetons_communs_importes_par_style_et_cuisine():
    from pathlib import Path
    static = Path(__file__).resolve().parents[1] / "app" / "static"
    assert '@import url("css/jetons.css");' in (static / "style.css").read_text(encoding="utf-8")
    cuisine = (static / "css" / "cuisine.css").read_text(encoding="utf-8")
    assert '@import url("jetons.css");' in cuisine
    # Plus de couleur en dur dans le mode cuisine ni la liste publique : tout passe par les jetons.
    import re
    assert re.findall(r"#[0-9a-fA-F]{3,6}\b", cuisine) == []
    assert re.findall(r"#[0-9a-fA-F]{3,6}\b", (static / "css" / "courses.css").read_text(encoding="utf-8")) == []
