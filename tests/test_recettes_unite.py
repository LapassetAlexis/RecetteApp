"""Recettes comptées à l'unité (« les recettes, c'est pour UNE pizza, quel que
soit le nombre de personnes ») : rendement de la recette, plats réglés en
unités (constructeur et planning), courses (2 pizzas = 2 paquets de fromage),
nutrition par part et de la semaine, formulaires ; plus les correctifs de la
liste de la soirée pizza (« paquet », « Levure : 1 g », lignes en double)."""

import asyncio
import json

import pytest

import app.main as main
from app.services import unites
from app.services.coursesu_liste import analyser_liste, convertir_quantite
from app.services.nutrition_week import _week_nutrition
from app.services.planning_builder import builder_from_plats, parse_builder_meals
from app.text_utils import merge_ingredients, normalize_cached_ingredient, parse_ingredient_line
from tests.aides import _recipe

# La soirée pizza d'Alexis : pâte pour 4 portions (2 pizzas), chaque pizza en
# prend 2 portions ; un paquet / sachet de fromage râpé par pizza.
PATE = [{"nom": "Farine Tipo 00", "quantite": "500", "unite": "g"},
        {"nom": "Eau", "quantite": "300", "unite": "ml"},
        {"nom": "Sel de mer fin", "quantite": "15", "unite": "g"},
        {"nom": "Levure boulangère sèche: 1 g", "quantite": "", "unite": ""}]   # telle qu'en prod


def _lien(portions=2):
    return {"nom": "Pâte a Pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": portions}}


ING = {
    "pp": PATE,
    "p4": [_lien(), {"nom": "Bleu", "quantite": "30", "unite": "g"},
           {"nom": "fromages à pizza", "quantite": "1", "unite": "paquet"},
           {"nom": "Sauce tomate", "quantite": "150", "unite": "g"}],
    "pm": [_lien(), {"nom": "jambon cru", "quantite": "6", "unite": "tranche"},
           {"nom": "fromages à pizza", "quantite": "1", "unite": "sachet"},
           {"nom": "Sauce tomate", "quantite": "", "unite": ""}],
    "sv": [{"nom": "salade verte", "quantite": "1", "unite": ""}],
}
NUTRI = {"p4": {"calories": 700, "proteines": 30, "glucides": 80, "lipides": 30},
         "pm": {"calories": 500, "proteines": 26, "glucides": 70, "lipides": 15}}
RECETTES = {
    "pp": _recipe("Pâte a Pizza", id="pp", repas="", nature="Ingrédient"),
    "p4": _recipe("Pizza 4 Fromages", id="p4"),
    "pm": _recipe("Pizza Mozza Jambon Cru", id="pm"),
    "sv": _recipe("Salade verte", id="sv", base=["Légume"]),
}
UNITE = {"p4": "pizza", "pm": "pizza"}
BASE = {"pp": 4, "p4": 2, "pm": 2, "sv": 4}


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def soiree(client, monkeypatch):
    async def seed():
        for rid, ings in ING.items():
            await main.db.save_enriched(rid, RECETTES[rid]["nom"], ingredients=json.dumps(ings),
                                        nutrition=json.dumps(NUTRI[rid]) if rid in NUTRI else None,
                                        base_servings=BASE[rid], unite=UNITE.get(rid))
    _run(seed())

    async def _all(force=False):
        return [dict(r) for r in RECETTES.values()]

    async def _get(pid):
        return dict(RECETTES[pid]) if pid in RECETTES else None

    async def _noop(*a, **k):
        return {}
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    for nom in ("update_ingredients", "update_portions", "update_recipe_title", "rewrite_recipe_body",
                "update_recipe_meta", "update_image", "update_recipe_url"):
        monkeypatch.setattr(main.notion, nom, _noop)
    return client


def _item(rid, **kw):
    r = RECETTES[rid]
    return {"notion_id": r["id"], "nom": r["nom"], "nature": r["nature"], **kw}


def _construire(client, cases):
    r = client.post("/construire", data={"week_start": "2026-12-18", "meals": json.dumps(cases),
                                         "action": "valider", "nb_jours": "2"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[-1])


def _data(pid):
    return json.loads(_run(main.db.get_planning_with_recipes(pid))["data_json"])


def _courses(data):
    return {i["nom"]: (i["quantite"], i["unite"]) for i in data["liste_courses"]}


def _samedi(main_kw=None, autre_kw=None, persons=4):
    return {"jour": 2, "moment": "soir", "persons": persons,
            "main": _item("p4", **(main_kw or {})), "autres": [_item("pm", **(autre_kw or {}))],
            "accompagnements": []}


# ── Lecture des ingrédients (soirée pizza) ───────────────────────────────


def test_paquet_est_une_unite_et_levure_deux_points():
    assert normalize_cached_ingredient({"nom": "paquet fromages à pizza", "quantite": "1", "unite": ""}) == [
        {"nom": "fromages à pizza", "quantite": "1", "unite": "paquet"}]
    assert parse_ingredient_line("Levure boulangère sèche: 1 g") == {
        "nom": "Levure boulangère sèche", "quantite": "1", "unite": "g"}
    # Pas de quantité derrière les deux-points : ligne inchangée.
    assert parse_ingredient_line("Sauce: tomate")["nom"] == "Sauce: tomate"


def test_fusion_sachet_paquet_et_ligne_sans_quantite():
    out = merge_ingredients([
        {"nom": "fromages à pizza", "quantite": "1", "unite": "paquet", "recette": "A"},
        {"nom": "fromages à pizza", "quantite": "1", "unite": "sachet", "recette": "B"},
        {"nom": "Sauce tomate", "quantite": "150", "unite": "g", "recette": "A"},
        {"nom": "Sauce tomate", "quantite": "", "unite": "", "recette": "B"},
        {"nom": "Basilic", "quantite": "", "unite": "", "recette": "B"},
    ])
    assert [(i["nom"], i["quantite"], i["unite"], i["recettes"]) for i in out] == [
        ("Basilic", "", "", ["B"]),
        ("fromages à pizza", "2", "paquet", ["A", "B"]),
        ("Sauce tomate", "150", "g", ["A", "B"]),
    ]


def test_courses_u_deux_sachets_donnent_deux_sachets():
    a = analyser_liste("fromages à pizza (2 sachets)")["articles"][0]
    assert a["quantite"] == 2 and a["besoin"]["unite"] == "cond"
    assert convertir_quantite(a["article"], a["besoin"], {"name": "Fromage râpé 200g"})["quantite"] == 2


# ── Fonctions pures ──────────────────────────────────────────────────────


def test_rendement_et_libelles():
    assert unites.rendement(None) == ("", 0)
    assert unites.rendement({"unite": "", "base_servings": 4}) == ("", 0)
    assert unites.rendement({"unite": "pizza", "base_servings": 2}) == ("pizza", 2)
    assert unites.libelle(1, "pizza") == "1 pizza" and unites.libelle(2, "pizza") == "2 pizzas"
    assert unites.libelle(2, "pièce") == "2 pièces" and unites.libelle(3, "croque-monsieur") == "3 croque-monsieurs"
    assert unites.unite_saisie({}) is None
    assert unites.unite_saisie({"rendement": "portions", "unite_nom": "pizza"}) == ""
    assert unites.unite_saisie({"rendement": "unite", "unite_nom": "  grande   pizza "}) == "grande pizza"
    assert unites.unite_saisie({"rendement": "unite", "unite_nom": ""}) == "pièce"


def test_annoter_et_parts_mangees():
    plats = [{"notion_id": "p4", "persons": 2, "unites": 3}, {"notion_id": "sv", "persons": 4, "unite": "x"}]
    unites.annoter(plats, {"p4": {"unite": "pizza", "base_servings": 2}, "sv": {"unite": ""}})
    assert plats[0] == {"notion_id": "p4", "persons": 2, "unites": 3, "unite": "pizza", "parts_unite": 2}
    assert plats[1] == {"notion_id": "sv", "persons": 4}
    assert unites.parts_mangees(plats[0]) == 6 and unites.parts_mangees(plats[1]) == 4
    neuf = [{"notion_id": "p4", "persons": 4}]
    unites.annoter(neuf, {"p4": {"unite": "pizza", "base_servings": 2}})
    assert neuf[0]["unites"] == 1     # 1 unité par plat par défaut


def test_builder_lit_et_rend_les_unites():
    c = parse_builder_meals(json.dumps([_samedi({"unite": "pizza", "unites": 2}, {"unites": 99})]))[0]
    assert c["main"]["unite"] == "pizza" and c["main"]["unites"] == 2
    assert c["autres"][0]["unites"] == unites.UNITES_MAX
    plats = [{"jour": 2, "moment": "soir", "persons": 4, "nom_recette": "Pizza 4 Fromages",
              "notion_id": "p4", "unite": "pizza", "unites": 2, "parts_unite": 2}]
    case = builder_from_plats(plats, [], 4, nb_jours=2)[3]
    assert case["main"]["unite"] == "pizza" and case["main"]["unites"] == 2


# ── La soirée de samedi : 4 convives, deux pizzas différentes ────────────


def test_samedi_deux_pizzas_pour_quatre_deux_paquets_de_fromage(soiree):
    pid = _construire(soiree, [_samedi()])
    data = _data(pid)
    p4, pm = data["plats"]
    assert (p4["unite"], p4["unites"], p4["parts_unite"]) == ("pizza", 1, 2)
    assert (pm["unite"], pm["unites"]) == ("pizza", 1)
    c = _courses(data)
    assert c["fromages à pizza"] == ("2", "paquet")      # un par pizza
    # Pâte en sous-recette : 2 portions sur 4 par pizza → une recette de pâte.
    assert c["Farine Tipo 00"] == ("500", "g") and c["Eau"] == ("300", "ml")
    assert c["Sel de mer fin"] == ("15", "g") and c["Levure boulangère sèche"] == ("1", "g")
    assert c["Sauce tomate"] == ("150", "g") and c["Bleu"] == ("30", "g")
    assert "Pâte a Pizza" not in c


def test_le_nombre_de_convives_ne_change_pas_la_pizza(soiree):
    """Seul à table ou à huit : une pizza = la recette entière."""
    for persons in (1, 8):
        data = _data(_construire(soiree, [_samedi(persons=persons)]))
        assert _courses(data)["fromages à pizza"] == ("2", "paquet")
        assert _courses(data)["Farine Tipo 00"] == ("500", "g")


def test_deux_pizzas_de_la_meme_recette(soiree):
    data = _data(_construire(soiree, [_samedi({"unite": "pizza", "unites": 2})]))
    assert data["plats"][0]["unites"] == 2
    c = _courses(data)
    assert c["fromages à pizza"] == ("3", "paquet") and c["Bleu"] == ("60", "g")
    assert c["Farine Tipo 00"] == ("750", "g")


def test_planning_regle_les_pizzas_et_garde_les_parts_des_autres(soiree):
    pid = _construire(soiree, [_samedi()])
    r = soiree.post(f"/api/planning/{pid}/meals", json={
        "slots": [{"jour": 2, "moment": "soir"}], "action": "set_parts", "nom": "", "parts": [], "unites": [2, 1]})
    assert r.json().get("success"), r.text
    data = _data(pid)
    assert [p["unites"] for p in data["plats"]] == [2, 1]
    assert _courses(data)["fromages à pizza"] == ("3", "paquet")
    # Longueur fausse ou valeur hors bornes : refusé, rien n'est écrit.
    for unites_ in ([2], [0, 21], ["2", 1]):
        r = soiree.post(f"/api/planning/{pid}/meals", json={
            "slots": [{"jour": 2, "moment": "soir"}], "action": "set_parts", "nom": "", "unites": unites_})
        assert r.status_code in (400, 404) and "error" in r.json()
    assert [p["unites"] for p in _data(pid)["plats"]] == [2, 1]


def test_page_planning_affiche_une_pizza(soiree):
    pid = _construire(soiree, [_samedi()])
    html = soiree.get(f"/planning/{pid}").text
    assert html.count("· 1 pizza<") == 4 and "· 2 parts" not in html
    assert 'data-unite="pizza" data-unites="1"' in html
    # Le lien « Cuisiner » met la recette à l'échelle d'une pizza (2 parts).
    assert "/recette/p4?portions=2" in html


def test_page_planning_un_seul_plat_pizza(soiree):
    pid = _construire(soiree, [{"jour": 2, "moment": "soir", "persons": 4, "main": _item("p4"),
                                "accompagnements": [_item("sv")]}])
    html = soiree.get(f"/planning/{pid}").text
    assert "🍕 Nombre de pizzas…" in html and 'class="meal-plat meal-parts meal-unites"' in html
    c = _courses(_data(pid))
    assert c["fromages à pizza"] == ("1", "paquet") and c["salade verte"] == ("1", "")


def test_ancien_plan_sans_unites_compte_une_pizza_par_plat(soiree):
    """Plan enregistré avant le rendement (persons = parts) : relu, chaque
    plat d'une recette à l'unité vaut une pizza."""
    pid = _construire(soiree, [_samedi()])
    data = _data(pid)
    for p in data["plats"]:
        for k in ("unite", "unites", "parts_unite"):
            p.pop(k, None)
    _run(main.db.update_planning_data(pid, json.dumps(data)))
    r = soiree.post(f"/api/planning/{pid}/meals", json={
        "slots": [{"jour": 2, "moment": "soir"}], "action": "set_parts", "nom": "", "parts": []})
    assert r.json().get("success")
    assert _courses(_data(pid))["fromages à pizza"] == ("2", "paquet")


def test_nutrition_par_part_et_semaine(soiree):
    # Fiche : 1 pizza = 2 parts (la nutrition affichée est par part).
    assert "Recette pour 1 pizza entière = 2 parts" in soiree.get("/recette/p4").text
    # Semaine : 2 pizzas de 2 parts pour 4 convives = une part chacun,
    # (2×700 + 2×500) / 4 = 600 kcal.
    plats = [{"jour": 2, "moment": "soir", "persons": 2, "convives": 4, "notion_id": "p4"},
             {"jour": 2, "moment": "soir", "persons": 2, "convives": 4, "notion_id": "pm"}]
    unites.annoter(plats, _run(main.db.get_all_enriched()))
    assert _run(_week_nutrition(plats))["par_jour"][0]["soir"]["calories"] == 600
    # Une pizza 4 fromages de plus : (2×2×700 + 1×2×500) / 4 = 950.
    plats[0]["unites"] = 2
    assert _run(_week_nutrition(plats))["par_jour"][0]["soir"]["calories"] == 950


def test_catalogue_signale_les_recettes_a_l_unite(soiree):
    cat = {r["id"]: r for r in soiree.get("/api/catalogue").json()}
    assert cat["p4"]["unite"] == "pizza" and "unite" not in cat["sv"]


# ── Formulaires ──────────────────────────────────────────────────────────


def test_modifier_passe_a_l_unite_puis_en_portions(soiree):
    html = soiree.get("/recette/sv/enrichir").text
    assert 'name="rendement" value="portions" checked' in html
    form = {"nom": "Salade verte", "ingredients_text": "1 salade verte", "base_servings": "3",
            "rendement": "unite", "unite_nom": "saladier", "nature": "Recette"}
    r = soiree.post("/recette/sv/enrichir", data=form, follow_redirects=False)
    assert r.status_code == 303, r.text
    row = _run(main.db.get_enriched("sv"))
    assert (row["unite"], row["base_servings"]) == ("saladier", 3)
    html = soiree.get("/recette/sv/enrichir").text
    assert 'name="rendement" value="unite" checked' in html and 'value="saladier"' in html
    r = soiree.post("/recette/sv/enrichir", data={**form, "rendement": "portions"}, follow_redirects=False)
    assert _run(main.db.get_enriched("sv"))["unite"] == ""


def test_dupliquer_garde_le_rendement(soiree):
    html = soiree.get("/ajouter?dupliquer=p4").text
    assert 'name="rendement" value="unite" checked' in html and 'value="pizza"' in html


def test_sauvegarde_ancienne_sans_unite_importee_en_portions(soiree):
    from app.services import backup
    data = _run(backup.export_all(main.db))
    assert {e["notion_id"]: e["unite"] for e in data["enriched"]}["p4"] == "pizza"
    for e in data["enriched"]:
        e.pop("unite", None)
    _run(backup.import_all(main.db, data, mode="replace"))
    assert _run(main.db.get_enriched("p4"))["unite"] == ""
