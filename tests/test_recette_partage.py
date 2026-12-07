"""Fiche recette : partage en texte et version imprimable."""

import json
import re

import app.main as main
from tests.aides import _recipe


def _mock_fiche(monkeypatch, ingredients=True, instructions=True, url="https://exemple.fr/tarte"):
    async def _get(pid):
        r = _recipe("Tarte", "Dessert", id="abc")
        r["url"] = url
        return r

    async def _instr(pid):
        return ["Préchauffer le four.", "Enfourner 20 min."] if instructions else []

    async def _enriched(nid):
        if not ingredients:
            return None
        return {"ingredients": json.dumps([{"nom": "farine", "quantite": "200", "unite": "g"}]),
                "cuisson_minutes": 35}
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)
    monkeypatch.setattr(main.db, "get_enriched", _enriched)


def _page_data(html):
    m = re.search(r'<script type="application/json" id="page-data">(.*?)</script>', html, re.S)
    return json.loads(m.group(1))


def test_boutons_partage_et_impression(client, monkeypatch):
    _mock_fiche(monkeypatch)
    html = client.get("/recette/abc").text
    assert 'id="btn-share"' in html
    assert 'id="btn-print"' in html
    assert '<p class="print-only print-source">Source : https://exemple.fr/tarte</p>' in html


def test_page_data_contient_le_texte_a_partager(client, monkeypatch):
    _mock_fiche(monkeypatch)
    data = _page_data(client.get("/recette/abc").text)
    assert data["nom"] == "Tarte"
    assert data["duree"] == 35
    assert data["source"] == "https://exemple.fr/tarte"
    assert data["instructions"] == ["Préchauffer le four.", "Enfourner 20 min."]


def test_pas_de_boutons_sur_une_recette_vide(client, monkeypatch):
    _mock_fiche(monkeypatch, ingredients=False, instructions=False, url="")
    html = client.get("/recette/abc").text
    assert 'id="btn-share"' not in html
    assert 'id="btn-print"' not in html
    assert "print-source" not in html


def test_styles_impression_masquent_l_interface():
    css = (main.BASE_DIR / "static" / "css" / "recettes.css").read_text()
    bloc = css[css.index("@media print"):]
    for sel in (".detail-links", ".recipe-stars", ".serv-btn", ".cook-raw-box"):
        assert sel in bloc, sel


def test_script_partage_repli_copie():
    js = (main.BASE_DIR / "static" / "js" / "recette-fiche.js").read_text()
    assert "navigator.share && window.isSecureContext" in js
    assert "Common.copyText(text)" in js
    assert "window.RecetteFiche = {buildShareText}" in js
