"""Plusieurs plats sur un même repas (« je ne peux pas prévoir deux pizzas sur
le même repas ») : répartition des convives, constructeur, page planning,
liste de courses, nutrition, usage, sauvegarde. Un repas à un plat garde
exactement l'ancien format."""

import asyncio
import json

import pytest

import app.main as main
from app.database import Database
from app.services import backup
from app.services.nutrition_week import _week_nutrition
from app.services.planning import group_week
from app.services.planning_builder import builder_from_plats, parse_builder_meals
from app.services.planning_vues import apercu_jours
from app.services.recette_planifier import draft_choices
from app.services.repas import parts_par_defaut, repartir, repas_par_creneau
from tests.aides import _recipe

PATE = [{"nom": "farine", "quantite": "500", "unite": "g"},
        {"nom": "eau", "quantite": "30", "unite": "cl"}]
LIEN_PATE = {"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": 4}}
ING = {
    "pp": PATE,
    "pz": [LIEN_PATE, {"nom": "mozzarella", "quantite": "250", "unite": "g"}],
    "pr": [LIEN_PATE, {"nom": "jambon", "quantite": "4", "unite": "tranches"}],
    "sv": [{"nom": "salade verte", "quantite": "1", "unite": ""}],
}
NUTRI = {"pz": {"calories": 800, "proteines": 30, "glucides": 90, "lipides": 35},
         "pr": {"calories": 600, "proteines": 26, "glucides": 80, "lipides": 20}}
RECETTES = {
    "pp": _recipe("Pâte à pizza", id="pp", repas="", nature="Ingrédient"),
    "pz": _recipe("Pizza 4 fromages", id="pz"),
    "pr": _recipe("Pizza reine", id="pr"),
    "sv": _recipe("Salade verte", id="sv", base=["Légume"]),
}


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def pizzas(client, monkeypatch):
    """Cache réel : pâte, deux pizzas (base 4) et une salade ; Notion simulé."""
    async def seed():
        for rid, ings in ING.items():
            await main.db.save_enriched(rid, RECETTES[rid]["nom"], ingredients=json.dumps(ings),
                                        nutrition=json.dumps(NUTRI[rid]) if rid in NUTRI else None,
                                        base_servings=4)
    _run(seed())

    async def _all(force=False):
        return [dict(r) for r in RECETTES.values()]

    async def _get(pid):
        return dict(RECETTES[pid]) if pid in RECETTES else None

    async def _noop(*a, **k):
        return {}
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "update_ingredients", _noop)
    return client


def _item(rid, **kw):
    r = RECETTES[rid]
    return {"notion_id": r["id"], "nom": r["nom"], "nature": r["nature"], **kw}


def _soir(main_id, autres=(), persons=4, accs=(), jour=1, **main_kw):
    c = {"jour": jour, "moment": "soir", "persons": persons, "main": _item(main_id, **main_kw),
         "accompagnements": [_item(a) for a in accs]}
    if autres:
        c["autres"] = [a if isinstance(a, dict) else _item(a) for a in autres]
    return c


def _construire(client, cases, week_start="2026-01-05", action="valider"):
    r = client.post("/construire", data={"week_start": week_start, "meals": json.dumps(cases),
                                         "action": action, "nb_jours": "1"}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].split("=")[-1].split("&")[0].rsplit("/", 1)[-1])


def _data(pid):
    return json.loads(_run(main.db.get_planning_with_recipes(pid))["data_json"])


def _qte(data, nom):
    return {i["nom"]: i for i in data["liste_courses"]}[nom]["quantite"]


def _meals(client, pid, **body):
    body.setdefault("slots", [{"jour": 1, "moment": "soir"}])
    body.setdefault("nom", "")
    return client.post(f"/api/planning/{pid}/meals", json=body)


# ── Répartition des convives ─────────────────────────────────────────────


@pytest.mark.parametrize("convives,n,attendu", [(4, 2, 2), (5, 2, 3), (1, 3, 1), (6, 3, 2), (4, 1, 4), (0, 2, 1)])
def test_parts_par_defaut_arrondi_au_superieur(convives, n, attendu):
    assert parts_par_defaut(convives, n) == attendu


def test_repartir_garde_le_format_d_un_plat_seul():
    seul = [{"persons": 3}]
    repartir(seul)
    assert seul == [{"persons": 3}]
    deux = [{"persons": 5}, {"persons": 5, "parts": 4}]
    repartir(deux, 5)
    assert deux == [{"persons": 3, "convives": 5}, {"persons": 4, "parts": 4, "convives": 5}]
    repartir(deux[:1])   # retour à un plat : convives / parts retirés
    assert deux[0] == {"persons": 5}


def test_parse_builder_meals_lit_les_autres_plats_et_les_parts():
    c = parse_builder_meals(json.dumps([_soir("pz", [_item("pr", parts=3), {"nom": ""}], parts="x")]))[0]
    assert c["main"]["nom"] == "Pizza 4 fromages" and "parts" not in c["main"]
    assert [a["nom"] for a in c["autres"]] == ["Pizza reine"] and c["autres"][0]["parts"] == 3
    # Principal absent mais autres plats : le premier devient le principal.
    c = parse_builder_meals(json.dumps([{**_soir("pz", ["pr"]), "main": None}]))[0]
    assert c["main"]["nom"] == "Pizza reine" and c["autres"] == []


# ── Constructeur → planning ──────────────────────────────────────────────


def test_deux_pizzas_un_soir_les_courses_additionnent_la_pate(pizzas):
    pid = _construire(pizzas, [_soir("pz", ["pr"], persons=4, accs=["sv"])])
    data = _data(pid)
    plats = data["plats"]
    assert [(p["nom_recette"], p["persons"], p["convives"]) for p in plats] == [
        ("Pizza 4 fromages", 2, 4), ("Pizza reine", 2, 4)]
    assert [a["nom_recette"] for a in plats[0]["accompagnements"]] == ["Salade verte"]
    assert plats[1]["accompagnements"] == []
    # 2 parts de chaque pizza = une demi-pâte chacune → 250 g + 250 g de farine.
    assert _qte(data, "farine") == "500"
    assert _qte(data, "mozzarella") == "125" and _qte(data, "jambon") == "2"
    # La salade sert les 4 convives, pas les 2 parts d'une pizza.
    assert _qte(data, "salade verte") == "1"
    # Deux lignes planning_recipes (usage, alternatives).
    rows = _run(main.db.get_planning_with_recipes(pid))["recipes"]
    assert [r["recipe_name"] for r in rows] == ["Pizza 4 fromages", "Pizza reine"]


def test_deux_fois_la_meme_recette_et_parts_reglees(pizzas):
    pid = _construire(pizzas, [_soir("pz", [_item("pz", parts=4)], persons=5)])
    plats = _data(pid)["plats"]
    # 5 convives sur 2 plats : 3 par défaut ; le second réglé à 4.
    assert [(p["nom_recette"], p["persons"], p.get("parts")) for p in plats] == [
        ("Pizza 4 fromages", 3, None), ("Pizza 4 fromages", 4, 4)]
    assert _qte(_data(pid), "mozzarella") == "440"   # 250 g × 7 parts / 4, arrondi


def test_un_plat_seul_garde_l_ancien_format(pizzas):
    pid = _construire(pizzas, [_soir("pz", persons=4, parts=3)])
    plat = _data(pid)["plats"][0]
    assert plat["persons"] == 4 and "convives" not in plat and "parts" not in plat
    case = next(c for c in _data(pid)["builder"] if c["jour"] == 1 and c["moment"] == "soir")
    assert "autres" not in case


def test_grille_reconstruite_garde_les_plats_et_les_parts(pizzas):
    pid = _construire(pizzas, [_soir("pz", [_item("pr", parts=3)], persons=4)])
    data = _data(pid)
    case = next(c for c in builder_from_plats(data["plats"], [], 4, nb_jours=1)
                if c["jour"] == 1 and c["moment"] == "soir")
    assert case["persons"] == 4 and case["main"]["nom"] == "Pizza 4 fromages" and "parts" not in case["main"]
    assert [(a["nom"], a.get("parts")) for a in case["autres"]] == [("Pizza reine", 3)]
    # Rouverte dans le constructeur : la grille porte les deux plats.
    html = pizzas.get(f"/planifier?planning={pid}").text
    assert "Pizza reine" in html and '"autres"' in html


def test_midis_groupes_partagent_tous_les_plats(pizzas):
    cases = [{"jour": j, "moment": "midi", "persons": 2, "group": 1, "accompagnements": []} for j in (1, 2)]
    cases[0].update(main=_item("pz"), autres=[_item("pr")])
    r = pizzas.post("/construire", data={"week_start": "2026-01-05", "meals": json.dumps(cases), "nb_jours": "2"},
                    follow_redirects=False)
    pid = int(r.headers["location"].rsplit("/", 1)[-1])
    plats = _data(pid)["plats"]
    assert [(p["jour"], p["nom_recette"], p["persons"]) for p in plats] == [
        (1, "Pizza 4 fromages", 1), (1, "Pizza reine", 1), (2, "Pizza 4 fromages", 1), (2, "Pizza reine", 1)]
    runs = group_week(plats)["midi"]
    assert len(runs) == 1 and runs[0]["jours"] == [1, 2] and runs[0]["parts"] == 4
    assert [p["nom_recette"] for p in runs[0]["plats"]] == ["Pizza 4 fromages", "Pizza reine"]


# ── Page planning : ajouter, retirer, parts ──────────────────────────────


def test_ajouter_regler_retirer_un_plat_depuis_le_planning(pizzas):
    pid = _construire(pizzas, [_soir("pz", persons=4, accs=["sv"])])
    assert _meals(pizzas, pid, action="add_plat", nom="Pizza reine").json()["success"]
    plats = _data(pid)["plats"]
    assert [(p["nom_recette"], p["persons"]) for p in plats] == [("Pizza 4 fromages", 2), ("Pizza reine", 2)]
    assert _qte(_data(pid), "farine") == "500"
    case = next(c for c in _data(pid)["builder"] if c["jour"] == 1 and c["moment"] == "soir")
    assert [a["nom"] for a in case["autres"]] == ["Pizza reine"]

    assert _meals(pizzas, pid, action="set_parts", parts=[2, 3]).json()["success"]
    assert [(p["persons"], p["parts"]) for p in _data(pid)["plats"]] == [(2, 2), (3, 3)]
    # Liste vide : retour aux parts par défaut (4 ÷ 2).
    assert _meals(pizzas, pid, action="set_parts", parts=[]).json()["success"]
    assert [(p["persons"], p.get("parts")) for p in _data(pid)["plats"]] == [(2, None), (2, None)]
    assert _meals(pizzas, pid, action="set_parts", parts=[1, 3]).json()["success"]

    # Retirer le principal : la reine prend sa place et garde la salade.
    assert _meals(pizzas, pid, action="remove_plat", index=0).json()["success"]
    (seul,) = _data(pid)["plats"]
    assert seul["nom_recette"] == "Pizza reine" and seul["persons"] == 4
    assert "convives" not in seul and "parts" not in seul
    assert [a["nom_recette"] for a in seul["accompagnements"]] == ["Salade verte"]
    assert _meals(pizzas, pid, action="remove_plat", index=0).json().get("error")


def test_meme_recette_deux_fois_et_changer_le_second(pizzas):
    pid = _construire(pizzas, [_soir("pz", persons=4)])
    assert _meals(pizzas, pid, action="add_plat", nom="Pizza 4 fromages").json()["success"]
    assert [p["nom_recette"] for p in _data(pid)["plats"]] == ["Pizza 4 fromages"] * 2
    assert _meals(pizzas, pid, action="set_main", index=1, nom="Pizza reine").json()["success"]
    assert [p["nom_recette"] for p in _data(pid)["plats"]] == ["Pizza 4 fromages", "Pizza reine"]
    # Les alternatives de « Ajouter un plat » incluent les recettes déjà prévues.
    noms = {a["nom"] for a in pizzas.get(f"/api/alternatives/{pid}?tous=1").json()["alternatives"]}
    assert "Pizza 4 fromages" in noms
    assert "Pizza 4 fromages" not in {a["nom"] for a in pizzas.get(f"/api/alternatives/{pid}").json()["alternatives"]}


@pytest.mark.parametrize("body", [
    {"action": "set_parts", "parts": 3},               # une liste est attendue
    {"action": "set_parts", "parts": [2, 0]},
    {"action": "set_parts", "parts": [2, 100]},
    {"action": "remove_plat", "index": "1"},
    {"action": "add_plat"},                            # nom manquant
])
def test_corps_invalide_refuse(pizzas, body):
    pid = _construire(pizzas, [_soir("pz", ["pr"])])
    assert _meals(pizzas, pid, **body).status_code == 400
    assert len(_data(pid)["plats"]) == 2


def test_plat_inexistant_refuse_sans_ecrire(pizzas):
    pid = _construire(pizzas, [_soir("pz", ["pr"])])
    avant = _data(pid)
    assert _meals(pizzas, pid, action="set_parts", parts=[2, 2, 2]).json().get("error")
    assert _meals(pizzas, pid, action="remove_plat", index=5).json().get("error")
    assert _meals(pizzas, pid, action="add_plat", nom="Pizza reine",
                  slots=[{"jour": 2, "moment": "soir"}]).json().get("error")
    assert _data(pid) == avant


def test_page_planning_affiche_les_plats_et_cuisiner_propose_le_choix(pizzas, aujourdhui):
    pid = _construire(pizzas, [_soir("pz", ["pr"], persons=4)], week_start=aujourdhui.isoformat())
    html = pizzas.get(f"/planning/{pid}").text
    assert html.count('class="meal-plats"') == 2          # grille + liste mobile
    assert "👤 4 · 2 plats" in html
    assert "＋ Ajouter un plat" in html and "✕ Retirer « Pizza reine »" in html
    assert "👤 Parts par plat…" in html and "· 2 parts" in html
    assert "stepper" not in html.split('id="vue-repas"')[1].split('id="vue-nutrition"')[0]   # case allégée
    assert "meal-cook-more" in html
    assert "/recette/pr/cuisine?portions=2" in html and "/recette/pz/cuisine?portions=2" in html


def test_page_planning_un_plat_inchangee(pizzas, aujourdhui):
    pid = _construire(pizzas, [_soir("pz", persons=4)], week_start=aujourdhui.isoformat())
    html = pizzas.get(f"/planning/{pid}").text
    assert "meal-plats" not in html and "meal-cook-more" not in html
    assert "↻ Changer le plat" in html and "＋ Ajouter un plat" in html
    assert "/recette/pz/cuisine?portions=4" in html


# ── Nutrition, aperçu, brouillons, usage ─────────────────────────────────


def test_nutrition_part_moyenne_ponderee_par_les_parts(pizzas):
    def plat(rid, persons):
        return {"jour": 1, "moment": "soir", "notion_id": rid, "nom_recette": RECETTES[rid]["nom"],
                "persons": persons, "convives": 4}
    nut = _run(_week_nutrition([plat("pz", 2), plat("pr", 2)]))
    assert nut["calories"] == 700 and nut["meals_total"] == 1
    nut = _run(_week_nutrition([plat("pz", 3), plat("pr", 1)]))
    assert nut["calories"] == 750


def test_apercu_et_creneaux_occupes_nomment_tous_les_plats():
    plats = [{"jour": 1, "moment": "soir", "nom_recette": "Pizza 4 fromages"},
             {"jour": 1, "moment": "soir", "nom_recette": "Pizza reine"}]
    assert apercu_jours(plats, "2026-01-05")[0]["soir"] == "Pizza 4 fromages & Pizza reine"
    d = draft_choices([{"id": 1, "week_start": "2026-01-05", "data_json": json.dumps({"plats": plats})}])[0]
    assert d["occupied"] == {"1:soir": "Pizza 4 fromages & Pizza reine"}
    assert list(repas_par_creneau(plats)) == [(1, "soir")]


def test_usage_meme_recette_deux_fois_sur_un_repas_compte_une_fois(pizzas):
    pid = _construire(pizzas, [_soir("pz", ["pz"])], week_start="2026-01-05")
    assert pizzas.post(f"/planning/{pid}/valider").json()["success"]
    assert _run(main.db.get_recipe_usage())["pz"]["count"] == 1


def test_sauvegarde_export_import_garde_les_plats(pizzas, tmp_path):
    pid = _construire(pizzas, [_soir("pz", [_item("pr", parts=3)])])
    export = _run(backup.export_all(main.db))
    dest = Database()
    dest.path = str(tmp_path / "dest.db")
    _run(dest.init())
    _run(backup.import_all(dest, json.loads(json.dumps(export)), mode="replace"))
    data = json.loads(_run(dest.get_planning_with_recipes(pid))["data_json"])
    assert [(p["nom_recette"], p["persons"], p.get("parts")) for p in data["plats"]] == [
        ("Pizza 4 fromages", 2, None), ("Pizza reine", 3, 3)]
