"""Fiche recette (rapport UX, lot 5) : ligne de faits sous le titre, trois
actions au plus (Cuisiner, Planifier, ⋯), parts du repas reprises par
?portions=, compteur de portions et ingrédients sans cadre, aucun style en
ligne."""

import asyncio
import json
import re
from pathlib import Path

import app.main as main
from app.services.recettes import portions_demandees
from tests.aides import _recipe

GABARIT = Path(main.__file__).resolve().parent / "templates" / "recette_detail.html"
ING = json.dumps([{"nom": "riz", "quantite": "200", "unite": "g"}, {"nom": "poulet", "quantite": "1", "unite": "kg"}])


def _mock(monkeypatch, cached=None, **recette):
    async def _get(pid):
        return {**_recipe("Curry", id="abc"), **recette} if pid == "abc" else None

    async def _instr(pid):
        return ["Cuire le riz.", "Servir."]
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)
    if cached:
        asyncio.run(main.db.save_enriched("abc", "Curry", **cached))


def _page_data(html: str) -> dict:
    return json.loads(html.split('id="page-data">', 1)[1].split("</script>", 1)[0])


def _actions(html: str) -> str:
    return html.split('class="detail-actions"', 1)[1].split('id="fiche-menu"', 1)[0]


def test_ligne_de_faits_sous_le_titre(client, monkeypatch):
    _mock(monkeypatch, cached={"ingredients": ING, "base_servings": 4, "cuisson_minutes": 25})
    html = client.get("/recette/abc").text
    faits = re.search(r'<p class="detail-faits">(.*?)</p>', html, re.S).group(1)
    assert faits.startswith("⏱ 25 min · ") and " kcal · " in faits and faits.endswith("g de protéines par part")
    assert html.index("detail-faits") < html.index("detail-actions")


def test_pas_de_ligne_de_faits_sans_donnee(client, monkeypatch):
    _mock(monkeypatch)
    assert "detail-faits" not in client.get("/recette/abc").text


def test_trois_actions_et_le_reste_dans_le_menu(client, monkeypatch):
    _mock(monkeypatch, cached={"ingredients": ING}, url="https://exemple.test/r", notion_url="https://notion.test/r")
    html = client.get("/recette/abc").text
    visibles = _actions(html)
    ids = re.findall(r'id="(btn-cuisine|btn-planifier|fiche-more)"', visibles)
    assert ids == ["btn-cuisine", "btn-planifier", "fiche-more"]
    assert visibles.count("<a ") + visibles.count("<button") == 3
    assert 'class="btn btn-primary" id="btn-cuisine"' in visibles
    menu = html.split('id="fiche-menu"', 1)[1].split("</div>", 1)[0]
    for libelle in ("Modifier", "Source", "Notion", "Format Cooklang", "Supprimer"):
        assert libelle in menu, libelle
    assert "Retour aux recettes" not in html


def test_sans_ingredient_ni_etape_planifier_devient_principal(client, monkeypatch):
    async def _get(pid):
        return _recipe("Vide", id="abc")

    async def _instr(pid):
        return []
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)
    html = client.get("/recette/abc").text
    assert 'id="btn-cuisine"' not in html
    assert 'class="btn btn-primary" id="btn-planifier"' in html
    assert 'id="btn-cooklang"' not in html


def test_portions_du_repas_reprises(client, monkeypatch):
    _mock(monkeypatch, cached={"ingredients": ING, "base_servings": 4})
    html = client.get("/recette/abc?portions=2").text
    assert _page_data(html)["portions"] == 2 and _page_data(html)["base_servings"] == 4
    assert '<span id="srv-n">2</span>' in html
    assert "/recette/abc/cuisine?portions=2" in html
    # Absent ou illisible : base de la recette ; borné à 1..50.
    assert _page_data(client.get("/recette/abc").text)["portions"] == 4
    assert _page_data(client.get("/recette/abc?portions=abc").text)["portions"] == 4
    assert _page_data(client.get("/recette/abc?portions=999").text)["portions"] == 50


def test_portions_demandees():
    assert portions_demandees(None, 4) == 4
    assert portions_demandees("", 3) == 3
    assert portions_demandees("6", 4) == 6
    assert portions_demandees("0", 4) == 1
    assert portions_demandees("x", 4) == 4


def test_compteur_et_ingredients_sans_cadre():
    src = (GABARIT.parent / "partials" / "_fiche_recette.html").read_text(encoding="utf-8")
    assert 'class="stepper serv"' in src
    css = (GABARIT.parents[1] / "static" / "style.css").read_text(encoding="utf-8")
    regle_ing = re.search(r"\n\.ing \{([^}]*)\}", css).group(1)
    assert "border:1px" not in regle_ing.replace("border-bottom", "")
    assert "grid-template-columns:88px 1fr" in regle_ing
    assert re.search(r"\.stepper button \{[^}]*width:44px; height:44px", css)


def test_aucun_style_en_ligne():
    for f in (GABARIT, *(GABARIT.parent / "partials").glob("_fiche_*.html")):
        assert "style=" not in f.read_text(encoding="utf-8"), f.name


def test_nutrition_liste_les_non_chiffres_et_les_poids_supposes(client, monkeypatch):
    ings = json.dumps([{"nom": "farine", "quantite": "1", "unite": "pt"},
                       {"nom": "fromages à pizza", "quantite": "1", "unite": "sachet"},
                       {"nom": "poulet", "quantite": "300", "unite": "g"}])
    _mock(monkeypatch, cached={"ingredients": ings, "base_servings": 2})
    html = client.get("/recette/abc").text
    assert "Confiance : Mauvaise" in html   # 2/3 reconnus (Moyenne) et un non chiffré
    assert "Non comptés (à préciser dans la fiche) : farine : unité « pt » inconnue." in html
    assert "Poids supposés : fromages à pizza : 1 sachet = 150 g (conditionnement courant de 150 g)." in html
