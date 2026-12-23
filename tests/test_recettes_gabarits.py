"""Gabarits des pages Recettes : accessibilité clavier et code JS mutualisé (L06)."""

import json
import re
from pathlib import Path

import app.main as main
from tests.aides import _recipe

TEMPLATES = Path(main.BASE_DIR) / "templates"
RATING_SRC = '<script src="/static/js/rating.js'
STEPS_SRC = '<script src="/static/js/steps-editor.js'


def _mock_liste(monkeypatch):
    async def _all():
        r = _recipe("Tarte", "Dessert", id="t1", tags=["Fun"])
        r["note"] = "⭐⭐⭐"
        return [r, _recipe("Curry", id="c1")]
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)


def _mock_fiche(monkeypatch, note=""):
    async def _get(pid):
        if pid != "abc":
            return None
        r = _recipe("Tarte", "Dessert", id="abc")
        r["note"] = note
        return r

    async def _instr(pid):
        return ["Préchauffer le four.", "Enfourner."]

    async def _enriched(nid):
        return {"ingredients": json.dumps([{"nom": "farine", "quantite": "200", "unite": "g"}])}
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)
    monkeypatch.setattr(main.db, "get_enriched", _enriched)


def test_assets_partages_servis(client):
    for path, marker in (
        ("/static/js/rating.js", "/api/rate/"),
        ("/static/js/steps-editor.js", "addStepRow"),
        ("/static/css/recettes.css", ".recipe-card-link"),
    ):
        r = client.get(path)
        assert r.status_code == 200, path
        assert marker in r.text, path


def test_liste_cartes_en_liens_et_note_en_lecture_seule(client, monkeypatch):
    """Lot 6 : la note se lit dans la liste (« ★ 3 ») et se donne sur la fiche ;
    plus d'étoiles cliquables qu'on toucherait en faisant défiler."""
    _mock_liste(monkeypatch)
    html = client.get("/recettes").text
    assert RATING_SRC not in html
    assert "/static/css/recettes.css" in html
    # le titre de chaque carte est un lien vers la fiche, plus de data-href
    assert '<a class="recipe-card-link" href="/recette/t1">Tarte</a>' in html
    assert '<a class="recipe-card-link" href="/recette/c1">Curry</a>' in html
    assert "data-href" not in html
    assert "Noter " not in html and 'class="star' not in html
    tarte = html[html.index('href="/recette/t1"'):html.index('href="/recette/c1"')]
    assert '<span class="recipe-note" aria-label="Note 3 sur 5">★ 3</span>' in tarte
    curry = html[html.index('href="/recette/c1"'):]
    assert "recipe-note" not in curry                                 # pas de note → rien
    assert "border-left" not in html and 'style="' not in html.split("<main", 1)[1]


def test_liste_chips_de_filtre_en_boutons(client, monkeypatch):
    _mock_liste(monkeypatch)
    html = client.get("/recettes").text
    assert '<span class="stat-chip' not in html
    chips = [c for c in re.findall(r'<button type="button"[^>]*class="stat-chip[^"]*"[^>]*>', html)
             if 'id="btn-filtres"' not in c]                          # ouvre la feuille
    assert chips and all("aria-pressed=" in c for c in chips)
    assert re.search(r'aria-pressed="true" class="stat-chip active" data-filter="nature" data-value="Recette"', html)
    assert 'id="chip-rapide" aria-pressed="false"' in html
    js = client.get("/static/js/recettes-liste.js").text          # JS sorti en fichier (M08)
    assert "setTimeout(applyFilters, 120)" in js                     # recherche temporisée


def test_fiche_notation_partagee_et_modale_accessible(client, monkeypatch):
    _mock_fiche(monkeypatch, note="⭐⭐")
    html = client.get("/recette/abc").text
    assert RATING_SRC in html
    assert html.count('class="star ') == 5
    assert 'aria-label="Noter 2 sur 5" aria-pressed="true"' in html
    assert re.search(r'class="star-clear"[^>]*aria-label="Retirer la note">', html)  # visible
    assert 'role="dialog"' in html and 'aria-modal="true"' in html
    assert 'aria-labelledby="del-title"' in html and 'id="del-title"' in html
    assert "'Escape'" in html + client.get("/static/js/common.js").text  # Common.modal (M08)


def test_aucun_bloc_de_notation_inline():
    for name in ("recettes.html", "recette_detail.html"):
        src = (TEMPLATES / name).read_text(encoding="utf-8")
        assert "/api/rate/" not in src, name
    assert RATING_SRC in (TEMPLATES / "recette_detail.html").read_text(encoding="utf-8")


def test_editeur_etapes_mutualise(client, monkeypatch):
    for name in ("ajouter.html", "enrichir.html"):
        src = (TEMPLATES / name).read_text(encoding="utf-8")
        assert STEPS_SRC in src, name
        assert "function renumberSteps" not in src, name
        assert "function bindDel" not in src, name
        assert "function addStepRow" not in src, name

    html = client.get("/ajouter").text
    assert STEPS_SRC in html
    assert 'placeholder="Un ingrédient par ligne : 200 g de farine"' in html

    async def _get(pid):
        return _recipe("Curry", id="abc", url="")

    async def _enriched(nid):
        return None

    async def _instr(pid):
        return ["Cuire le riz."]
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.db, "get_enriched", _enriched)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)
    page = client.get("/recette/abc/enrichir")
    assert page.status_code == 200
    assert STEPS_SRC in page.text and "Cuire le riz." in page.text


def test_enrichir_tout_deplace_dans_donnees(client, monkeypatch):
    """Lot 6 : « Enrichir toutes les recettes » quitte le livre pour /admin."""
    _mock_liste(monkeypatch)
    liste = client.get("/recettes").text
    assert 'id="btn-enrich"' not in liste and "enrich-modal" not in liste
    admin = client.get("/admin").text
    assert 'id="btn-enrich"' in admin and 'id="enrich-modal"' in admin
    assert '<script src="/static/js/enrichir-tout.js' in admin
    assert "/api/enrich-all/stream" in client.get("/static/js/enrichir-tout.js").text


def test_liste_filtres_dans_une_feuille(client, monkeypatch):
    _mock_liste(monkeypatch)
    html = client.get("/recettes").text
    feuille = html.split('id="filtres"', 1)[1].split('id="recettes-grid"', 1)[0]
    assert 'role="dialog"' in feuille.split(">", 1)[0] and " hidden" in feuille.split(">", 1)[0]
    for groupe in ("nature", "type", "tag"):
        assert f'data-filter="{groupe}"' in feuille, groupe
    assert 'id="recipe-sort"' in feuille and 'id="filtres-effacer"' in feuille and 'id="filtres-voir"' in feuille
    raccourcis = html.split('class="rl-raccourcis"', 1)[1].split("</div>", 1)[0]
    assert raccourcis.index('id="btn-filtres"') < raccourcis.index('id="chip-rapide"')   # toujours visible
    assert re.findall(r'data-tri="(\w+)"', raccourcis) == ["proteines", "oubliees", "notees"]
    assert 'id="chip-rapide"' in raccourcis and 'id="btn-filtres"' in raccourcis
