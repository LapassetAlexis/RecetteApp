"""Aperçu d'une recette ouvert par-dessus le planning : fragment de la fiche,
sans action ni lien qui ferait quitter la page."""

import asyncio
import json

import app.main as main
from app.services import fusions
from tests.aides import _recipe

ING = json.dumps([{"nom": "riz", "quantite": "200", "unite": "g"}, {"nom": "poulet", "quantite": "1", "unite": "kg"}])


def _mock(monkeypatch, etapes=("Cuire le riz.", "Servir."), **recette):
    async def _get(pid):
        return {**_recipe("Curry", id="abc"), **recette} if pid == "abc" else None

    async def _instr(pid):
        return list(etapes)
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)


def test_fragment_photo_temps_proteines_ingredients_etapes(client, monkeypatch):
    _mock(monkeypatch, image="https://exemple.test/curry.jpg")
    asyncio.run(main.db.save_enriched("abc", "Curry", ingredients=ING, base_servings=4, cuisson_minutes=25))
    html = client.get("/recette/abc/apercu?portions=2").text
    assert html.lstrip().startswith("<div") and "<html" not in html and "<script" not in html
    for attendu in ("https://exemple.test/curry.jpg", "⏱ 25 min", "g de protéines", "poulet", "Cuire le riz."):
        assert attendu in html, attendu
    assert 'data-nom="Curry"' in html and 'data-base="4"' in html and 'data-portions="2"' in html
    for absent in ("<a ", "btn-delete", "recipe-stars", "btn-planifier"):
        assert absent not in html, absent


def test_sans_ingredient_pas_de_lien_vers_l_edition(client, monkeypatch):
    _mock(monkeypatch, etapes=())
    html = client.get("/recette/abc/apercu").text
    assert "Aucun ingrédient enregistré" in html and "<a " not in html
    assert "/recette/abc/enrichir" in client.get("/recette/abc").text


def test_introuvable_et_panne(client, monkeypatch):
    _mock(monkeypatch)
    assert client.get("/recette/zzz/apercu").status_code == 404

    async def _panne(pid):
        raise RuntimeError("panne")
    monkeypatch.setattr(main.notion, "get_recipe", _panne)
    assert client.get("/recette/abc/apercu").status_code >= 500


def test_fiche_fusionnee_montre_la_fiche_gardee(client, monkeypatch):
    _mock(monkeypatch)

    async def _cible(pid):
        return "abc" if pid == "ancienne" else None
    monkeypatch.setattr(fusions, "cible", _cible)
    r = client.get("/recette/ancienne/apercu")
    assert r.status_code == 200 and 'data-nom="Curry"' in r.text
