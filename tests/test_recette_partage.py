"""Fiche recette : partage en texte, lien public limité à cette recette, impression."""

import asyncio
import json
import re

import httpx
import pytest

import app.main as main
from tests.aides import _recipe
from tests.test_auth import _reload_app

INGREDIENTS = [{"nom": "farine", "quantite": "200", "unite": "g"},
               {"nom": "Pâte brisée", "quantite": "", "unite": "", "sous_recette": {"id": "pate", "portions": 4}},
               {"nom": "sel", "quantite": "une pincée", "unite": ""}]


@pytest.fixture
def fiche(client, monkeypatch):
    """Une tarte (qui utilise une pâte) ; `fiche` modifie la page Notion."""
    page = {**_recipe("Tarte", "Dessert", id="abc"), "url": "https://exemple.fr/tarte", "note": "⭐⭐⭐⭐⭐"}

    async def lire(pid):
        return dict(page) if pid == "abc" else {**_recipe("Pâte brisée"), "id": pid}

    async def etapes(pid):
        return ["Préchauffer le four."] if pid == "abc" else ["SECRET DE LA PATE"]
    monkeypatch.setattr(main.notion, "get_recipe", lire)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", etapes)
    asyncio.run(main.db.save_enriched("abc", "Tarte", ingredients=json.dumps(INGREDIENTS), cuisson_minutes=35))
    asyncio.run(main.db.save_enriched("pate", "Pâte brisée", ingredients=json.dumps(
        [{"nom": "beurre", "quantite": "100", "unite": "g"}])))
    return page


def _partager(client, **corps):
    return client.post("/api/recette/abc/partage", json=corps).json()["url"]


def test_boutons_dans_le_menu(client, fiche):
    html = client.get("/recette/abc").text
    menu = html[html.index('id="fiche-menu"'):html.index('id="btn-delete"')]
    for bouton in ("btn-share", "btn-lien", "btn-print"):
        assert f'id="{bouton}"' in menu
    assert re.search(r'id="btn-revoquer" hidden', menu)
    assert '<p class="print-only print-source">Source : https://exemple.fr/tarte</p>' in html
    data = json.loads(re.search(r'id="page-data">(.*?)</script>', html, re.S).group(1))
    assert (data["nom"], data["source"], data["instructions"]) == (
        "Tarte", "https://exemple.fr/tarte", ["Préchauffer le four."]) and "35 min" in data["duree"]
    _partager(client)
    assert 'id="btn-revoquer">' in client.get("/recette/abc").text


def test_pas_de_boutons_sur_une_recette_vide(client, fiche, monkeypatch):
    async def rien(_pid):
        return []
    monkeypatch.setattr(main.notion, "get_recipe_instructions", rien)
    asyncio.run(main.db.delete_enriched("abc"))
    html = client.get("/recette/abc").text
    assert 'id="btn-share"' not in html and 'id="btn-lien"' not in html and 'id="btn-print"' not in html


def test_lien_public_montre_cette_recette_seulement(client, fiche):
    url = _partager(client)
    assert url == _partager(client) and len(url.rsplit("/", 1)[1]) == 22     # même lien, 128 bits
    r = client.get(url)
    assert r.status_code == 200
    assert "Tarte" in r.text and "200 g" in r.text and "Préchauffer le four." in r.text
    # Sous-recette : une ligne, sans ses ingrédients, ses étapes ni son adresse.
    assert "Pâte brisée" in r.text and "4 portions" in r.text
    assert "beurre" not in r.text and "SECRET" not in r.text
    # Aucun id, aucune note, aucun lien vers l'app.
    assert "abc" not in r.text and "pate" not in r.text and "⭐" not in r.text
    assert re.findall(r'href="(/[^"]*)"', r.text) == [h for h in re.findall(r'href="(/[^"]*)"', r.text)
                                                      if h.startswith("/static/")]
    assert "<script" not in r.text and "<form" not in r.text
    assert (r.headers["cache-control"], r.headers["referrer-policy"]) == ("no-store", "no-referrer")
    assert "noindex" in r.headers["x-robots-tag"]


def test_portions_du_lien(client, fiche):
    r = client.get(_partager(client) + "?portions=2")
    assert "Pour 2 personnes" in r.text and "100 g" in r.text and "2 portions" in r.text and "une pincée" in r.text


def test_lien_revoque_inconnu_ou_recette_supprimee(client, fiche):
    url = _partager(client)
    assert client.get("/partage/recette/inconnu").status_code == 404
    assert client.get("/partage/recette/é").status_code == 404
    fiche["archive"] = True
    assert client.get(url).status_code == 404
    assert client.post("/api/recette/abc/partage", json={}).status_code == 404
    fiche["archive"] = False
    assert _partager(client, action="revoquer") is None
    r = client.get(url)
    assert r.status_code == 404 and "plus valide" in r.text and "Tarte" not in r.text
    assert _partager(client) != url                                         # nouveau jeton


def test_notion_en_panne(client, fiche, monkeypatch):
    url = _partager(client)

    async def panne(_pid):
        raise httpx.ConnectError("x")
    monkeypatch.setattr(main.notion, "get_recipe", panne)
    r = client.get(url)
    assert r.status_code == 502 and "indisponible" in r.text


def test_source_non_web_pas_affichee(client, fiche):
    fiche["url"] = "javascript:alert(1)"
    assert "javascript:" not in client.get(_partager(client)).text


def test_le_lien_n_ouvre_rien_d_autre_sans_connexion(tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    for cle, valeur in {"DATABASE_PATH": str(tmp_path / "t.db"), "AUTH_USER": "chef", "AUTH_PASSWORD": "secret",
                        "NOTION_TOKEN": ""}.items():
        monkeypatch.setenv(cle, valeur)
    try:
        with TestClient(_reload_app().app, follow_redirects=False) as c:
            assert c.get("/partage/recette/inconnu").status_code == 404      # public, mais jeton faux
            assert c.get("/recette/abc").status_code == 303
            assert c.get("/partage/recette").status_code == 303
            assert c.post("/api/recette/abc/partage", json={}).status_code == 401
            assert c.post("/recette/abc/restaurer").status_code == 303
    finally:
        monkeypatch.undo()
        _reload_app()


def test_lien_d_une_fiche_fusionnee_se_revoque_depuis_la_fiche_gardee(client, fiche):
    async def ancien_lien():
        prefs = await main.db.get_app_prefs()
        await main.db.save_app_prefs({**prefs, "fusions": {"vieille": "abc"},
                                      "recettes_partagees": {"vieille": "jeton-ancien", "autre": "jeton-autre"}})
    asyncio.run(ancien_lien())
    assert client.get("/partage/recette/jeton-ancien").status_code == 200
    assert 'id="btn-revoquer">' in client.get("/recette/abc").text
    assert _partager(client).endswith("/jeton-ancien")
    _partager(client, action="revoquer")
    assert client.get("/partage/recette/jeton-ancien").status_code == 404
    assert asyncio.run(main.db.get_app_prefs())["recettes_partagees"] == {"autre": "jeton-autre"}
