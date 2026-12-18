"""« Dupliquer » une recette : /ajouter?dupliquer=<id> ouvre « À la main »
avec tous les champs de la recette, rien n'est écrit avant « Enregistrer »,
et l'enregistrement crée une nouvelle recette sans toucher l'originale."""

import asyncio
import html
import json
import re

import pytest

import app.main as main
from tests.aides import _recipe

NUTRITION = json.dumps({"kcal": 520, "proteines": 31})
PIZZA_INGS = [
    {"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": 2}},
    {"nom": "mozzarella", "quantite": "250", "unite": "g"},
    {"nom": "basilic", "quantite": "", "unite": ""},
]


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def base(client, monkeypatch):
    """Pizza complète (cache + Notion simulé) et sa sous-recette ; journal des écritures Notion."""
    async def seed():
        await main.db.save_enriched("pp", "Pâte à pizza", ingredients=json.dumps(
            [{"nom": "farine", "quantite": "500", "unite": "g"}]), cuisson_minutes=90, base_servings=4)
        await main.db.save_enriched("pz", "Pizza maison", ingredients=json.dumps(PIZZA_INGS),
                                    cuisson_minutes=25, nutrition=NUTRITION, base_servings=3)
    _run(seed())
    pizza = _recipe("Pizza maison", id="pz", repas=["Plat"], tags=["Rapide"], base=["Légume"],
                    nature="Recette", moment="Soir", etat="Validée", url="https://site.example/pizza")
    pizza["image"] = "https://img.example/pizza.jpg"
    recettes = {"pz": pizza, "pp": _recipe("Pâte à pizza", id="pp", repas="", nature="Ingrédient")}
    etapes = {"pz": ["Étaler la pâte.", "Garnir.", "Cuire 12 min."]}
    journal = {"creees": [], "ecrits": []}

    async def _get(pid):
        return dict(recettes[pid]) if pid in recettes else None

    async def _instr(pid):
        return list(etapes.get(pid, []))

    async def _create(**kw):
        journal["creees"].append(kw)
        return {"id": "copie1", "url": ""}

    async def _ecrit(*a, **k):
        journal["ecrits"].append(a)
        return {}

    async def _all(force=False):
        return [dict(r) for r in recettes.values()]

    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)
    monkeypatch.setattr(main.notion, "create_recipe", _create)
    for m in ("append_instructions", "update_ingredients", "update_portions", "rewrite_recipe_body",
              "update_recipe_meta", "update_recipe_title", "update_recipe_url", "update_image",
              "archive_recipe"):
        monkeypatch.setattr(main.notion, m, _ecrit)
    return journal


def _valeur(page: str, name: str) -> str:
    m = re.search(rf'<input[^>]*name="{name}"[^>]*value=(?:"([^"]*)"|\'([^\']*)\')', page)
    assert m, name
    return html.unescape(m.group(1) if m.group(1) is not None else m.group(2))


def test_fiche_propose_dupliquer(client, base):
    page = client.get("/recette/pz").text
    assert 'href="/ajouter?dupliquer=pz"' in page and "Dupliquer" in page


def test_formulaire_prerempli_sans_aucune_ecriture(client, base):
    page = client.get("/ajouter?dupliquer=pz").text
    assert _valeur(page, "nom") == "Pizza maison (copie)"
    assert _valeur(page, "base_servings") == "3"
    assert _valeur(page, "url") == "https://site.example/pizza"
    assert _valeur(page, "image_url") == "https://img.example/pizza.jpg"
    assert _valeur(page, "duree_minutes") == "25"
    assert json.loads(_valeur(page, "nutrition_json")) == {"kcal": 520, "proteines": 31}
    assert json.loads(_valeur(page, "sous_recettes"))[0]["id"] == "pp"
    zone = re.search(r'<textarea id="ingredients_manual"[^>]*>(.*?)</textarea>', page, re.S).group(1)
    assert zone.splitlines() == ["250 g mozzarella", "basilic"]
    assert all(e in page for e in ("Étaler la pâte.", "Garnir.", "Cuire 12 min."))
    # Classement : type, tags, base, nature, moment, état.
    for name, val in (("repas", "Plat"), ("tags", "Rapide"), ("base", "Légume"), ("nature", "Recette")):
        assert re.search(rf'name="{name}" value="{val}"[^>]*checked', page), name
    assert re.search(r'<option value="Soir" selected', page)
    assert re.search(r'<option value="Validée" selected', page)
    # Onglet « À la main », formulaire visible, bouton Enregistrer.
    assert 'id="tab-main" aria-controls="pan-main" aria-selected="true"' in page
    assert re.search(r'<form[^>]*id="step2"(?! hidden)>', page)
    assert "💾 Enregistrer" in page
    # Rien n'est écrit tant qu'on n'a pas enregistré.
    assert base["creees"] == [] and base["ecrits"] == []
    assert _run(main.db.get_enriched("copie1")) is None


def test_recette_inconnue(client, base):
    r = client.get("/ajouter?dupliquer=nope")
    assert r.status_code == 404


def test_enregistrer_cree_une_copie_complete_et_garde_l_originale(client, base):
    avant = _run(main.db.get_enriched("pz"))
    page = client.get("/ajouter?dupliquer=pz").text
    data = {
        "nom": _valeur(page, "nom"), "url": _valeur(page, "url"), "repas": ["Plat"], "tags": ["Rapide"],
        "base": ["Légume"], "nature": "Recette", "moment": "Soir", "etat": "Validée",
        "base_servings": "3", "ingredients_manual": "250 g mozzarella\nbasilic",
        "sous_recettes": _valeur(page, "sous_recettes"), "steps": ["Étaler la pâte.", "Garnir.", "Cuire 12 min."],
        "image_url": _valeur(page, "image_url"), "duree_minutes": _valeur(page, "duree_minutes"),
        "nutrition_json": _valeur(page, "nutrition_json"), "copie_de": "pz", "copie_nom": "Pizza maison",
    }
    r = client.post("/ajouter-recette", data=data)
    assert "ajoutée avec succès" in r.text
    cree = base["creees"][0]
    assert cree["nom"] == "Pizza maison (copie)" and cree["etat"] == "Validée" and cree["moment"] == "Soir"
    assert cree["url"] == "https://site.example/pizza" and cree["base_servings"] == 3
    assert cree["repas"] == ["Plat"] and cree["tags"] == ["Rapide"] and cree["base"] == ["Légume"]
    copie = _run(main.db.get_enriched("copie1"))
    assert copie["cuisson_minutes"] == 25 and json.loads(copie["nutrition"])["kcal"] == 520
    ings = json.loads(copie["ingredients"])
    assert ings[0]["sous_recette"] == {"id": "pp", "portions": 2}
    assert [i["nom"] for i in ings[1:]] == ["mozzarella", "basilic"]
    # Seule la nouvelle page est écrite ; l'originale (pz) est intacte.
    assert all(a[0] == "copie1" for a in base["ecrits"])
    assert _run(main.db.get_enriched("pz")) == avant


def test_ajout_classique_inchange(client, base):
    """Sans copie : pas d'état envoyé (défaut Notion « À essayer »), moment « Les deux »."""
    r = client.post("/ajouter-recette", data={"nom": "Soupe", "moment": "", "ingredients_manual": "1 poireau"})
    assert "ajoutée avec succès" in r.text
    assert "etat" not in base["creees"][0]
    page = client.get("/ajouter").text
    assert 'id="tab-lien" aria-controls="pan-lien" aria-selected="true"' in page
    assert 'name="etat"' not in page and "💾 Ajouter" in page
