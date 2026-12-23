"""« Soupe » et « Restes » : vrais éléments d'un repas (lien vers le repas
d'origine, entrée du soir), dans les courses, la nutrition, l'usage et les
écrans ; anciens plannings en texte libre inchangés."""

import asyncio
import json
from datetime import date

import pytest

import app.main as main
from app.services import habitudes, restes
from app.services.nutrition_week import _week_nutrition
from app.services.planning_builder import builder_from_plats
from app.services.planning_vues import apercu_jours
from app.services.profils import Catalogue
from tests.aides import _recipe

RECETTES = [
    _recipe("Couscous", id="co", base=["Viande"]),
    _recipe("Semoule aux herbes", id="se", base=["Féculent"]),
    _recipe("Soupe de légumes maison", id="so", base=["Légume"], tags=["Soupe"]),
    _recipe("Omelette", id="om", base=["Œuf"]),
]
INGREDIENTS = {"co": ("merguez", "400"), "se": ("semoule", "200"), "so": ("carotte", "800"), "om": ("jambon", "100")}
NUTRI = {"co": 40, "se": 5, "so": 3, "om": 20}


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def cuisine(client, monkeypatch):
    async def seed():
        for r in RECETTES:
            nom, g = INGREDIENTS[r["id"]]
            await main.db.save_enriched(
                r["id"], r["nom"], ingredients=json.dumps([{"nom": nom, "quantite": g, "unite": "g"}]), base_servings=4,
                nutrition=json.dumps({"calories": 100, "proteines": NUTRI[r["id"]], "glucides": 1, "lipides": 1}))
    _run(seed())

    async def _all(force=False):
        return [dict(r) for r in RECETTES]

    async def _noop(*a, **k):
        return {}
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.notion, "update_ingredients", _noop)
    return client


def _item(rid, **kw):
    r = next(r for r in RECETTES if r["id"] == rid)
    return {"notion_id": rid, "nom": r["nom"], "nature": "Recette", **kw}


def _case(jour, moment, item=None, accs=(), persons=2):
    c = {"jour": jour, "moment": moment, "persons": persons, "accompagnements": list(accs)}
    if moment == "midi":
        c["group"] = jour
    if item:
        c["main"] = item
    return c


def _reste(lien):
    return {"notion_id": "", "nom": "Restes", "nature": "Restes", "libre": False, "reste_de": lien}


SOUPE = _item("so", entree=True)


def _construire(client, cases, week_start="2026-01-05"):
    r = client.post("/construire", data={"week_start": week_start, "meals": json.dumps(cases), "nb_jours": "3"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def _data(pid):
    return json.loads(_run(main.db.get_planning_with_recipes(pid))["data_json"])


def _qte(data, nom):
    return {i["nom"]: str(i["quantite"]) for i in data["liste_courses"]}.get(nom)


# ── Restes ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("noms,attendu", [
    (["Couscous"], "Restes de Couscous"), (["Enchiladas"], "Restes d'Enchiladas"), ([], "Restes"),
    (["Pizza A", "Pizza B"], "Restes de Pizza A & Pizza B")])
def test_nom_des_restes(noms, attendu):
    assert restes.nom_restes(noms) == attendu


def test_restes_augmentent_le_repas_d_origine_sans_second_plat(cuisine):
    midi = _case(1, "midi", _item("co"), [_item("se")])
    sans = _data(_construire(cuisine, [midi]))
    avec = _data(_construire(cuisine, [midi, _case(1, "soir", _reste("1:midi"), [SOUPE])]))
    assert (_qte(sans, "merguez"), _qte(sans, "semoule")) == ("200", "100")
    # 2 convives + 2 parts de restes ; la soupe du soir compte pour ses 2 convives seulement.
    assert (_qte(avec, "merguez"), _qte(avec, "semoule"), _qte(avec, "carotte")) == ("400", "200", "400")
    reste = avec["plats"][1]
    assert (reste["nom_recette"], reste["reste_de"], reste["libre"]) == ("Restes de Couscous", "1:midi", False)
    # Aucune trace en texte libre : ni repas libre, ni recette à compléter.
    assert not avec.get("repas_libres") and "Restes" not in json.dumps(avec["liste_courses"], ensure_ascii=False)


def test_restes_suivent_un_changement_puis_la_disparition_du_repas(cuisine):
    pid = _construire(cuisine, [_case(1, "midi", _item("co")), _case(1, "soir", _reste("1:midi"), [SOUPE])])
    r = cuisine.post(f"/api/planning/{pid}/meals", json={
        "slots": [{"jour": 1, "moment": "midi"}], "action": "set_main", "nom": "Omelette"})
    assert r.status_code == 200
    data = _data(pid)
    assert data["plats"][1]["nom_recette"] == "Restes d'Omelette" and _qte(data, "jambon") == "100"
    # Les restes ne suivent plus rien : repas libre « Restes », la soupe reste.
    orphelin = _data(_construire(cuisine, [_case(1, "soir", _reste("1:midi"), [SOUPE])]))["plats"][0]
    assert orphelin["nom_recette"] == "Restes" and orphelin["libre"] and "reste_de" not in orphelin
    assert orphelin["accompagnements"][0]["entree"] is True


@pytest.mark.parametrize("lien", ["2:soir", "1:soir", "8:midi", "x", 3, None])
def test_lien_illisible_ou_vers_un_repas_plus_tardif_ignore(cuisine, lien):
    data = _data(_construire(cuisine, [_case(1, "soir", _reste(lien)), _case(2, "soir", _item("co"))]))
    assert "reste_de" not in data["plats"][0] and _qte(data, "merguez") == "200"


def test_restes_affiches_avec_les_parts_en_plus(cuisine):
    pid = _construire(cuisine, [_case(1, "midi", _item("co")), _case(1, "soir", _reste("1:midi"), [SOUPE])])
    html = cuisine.get(f"/planning/{pid}").text
    assert "+ 2 parts pour les restes" in html and "/recette/co?portions=4" in html
    assert "📝 Repas libre" not in html and "⚠ À compléter" not in html
    assert html.index("meal-entree") < html.index("Restes de Couscous</div>")
    apercu = apercu_jours(_data(pid)["plats"], "2026-01-05")[0]
    assert apercu["soir"] == "Soupe de légumes maison puis Restes de Couscous"


# ── Nutrition, usage, réouverture ────────────────────────────────────────


def test_nutrition_des_restes_et_de_la_soupe(cuisine):
    data = _data(_construire(cuisine, [_case(1, "midi", _item("co"), [_item("se")]),
                                       _case(1, "soir", _reste("1:midi"), [SOUPE])]))
    jour = _run(_week_nutrition(data["plats"], [{"court": "Lun", "long": "Lundi", "date": ""}] * 7))["par_jour"][0]
    assert (jour["midi"]["proteines"], jour["soir"]["proteines"]) == (45, 48)   # 40 + 5, puis 45 + 3 de soupe


def test_soupe_comptee_dans_l_usage_et_gardee_au_changement(cuisine):
    pid = _construire(cuisine, [_case(j, "soir", _item(p), [SOUPE]) for j, p in ((1, "om"), (2, "co"))])
    cuisine.post(f"/planning/{pid}/valider")
    usage = _run(main.db.get_recipe_usage())
    assert usage["so"]["count"] == 2 and usage["om"]["count"] == 1
    cuisine.post(f"/api/planning/{pid}/meals", json={
        "slots": [{"jour": 1, "moment": "soir"}], "action": "set_main", "nom": "Couscous"})
    plat = _data(pid)["plats"][0]
    assert plat["nom_recette"] == "Couscous" and [a["notion_id"] for a in plat["accompagnements"]] == ["so"]


def test_ajouter_une_soupe_depuis_le_planning(cuisine):
    """« Soupe » devient la fiche de la soupe maison, en tête et une seule fois."""
    pid = _construire(cuisine, [_case(1, "soir", _item("om"), [_item("se")])])
    for _ in range(2):
        r = cuisine.post(f"/api/planning/{pid}/meals", json={
            "slots": [{"jour": 1, "moment": "soir"}], "action": "add_side", "nom": "Soupe", "entree": True})
        assert r.status_code == 200
    accs = _data(pid)["plats"][0]["accompagnements"]
    assert [(a["notion_id"], a.get("entree", False)) for a in accs] == [("so", True), ("se", False)]


def test_reouverture_dans_le_constructeur(cuisine):
    data = _data(_construire(cuisine, [_case(1, "midi", _item("co")), _case(1, "soir", _reste("1:midi"), [SOUPE])]))
    soir = next(c for c in builder_from_plats(data["plats"], []) if (c["jour"], c["moment"]) == (1, "soir"))
    assert soir["main"]["reste_de"] == "1:midi" and soir["accompagnements"][0]["entree"] is True


# ── Anciens plannings et retour arrière ──────────────────────────────────


ANCIEN = {"plats": [
    {"jour": 1, "moment": "soir", "nom_recette": "Soupe", "notion_id": "", "persons": 2, "libre": True},
    {"jour": 2, "moment": "soir", "nom_recette": "Restes", "notion_id": "", "persons": 2, "libre": True}],
    "liste_courses": [], "nb_jours": 2}


def test_ancien_planning_en_texte_libre_inchange_mais_compte(cuisine):
    async def poser():
        pid = await main.db.save_planning(week_start="2026-01-05", saison="", nb_personnes=2, ingredients_force="",
                                          data_json=json.dumps(ANCIEN), recipes=[])
        await main.db.mark_planning_valid(pid)
        return pid
    pid = _run(poser())
    assert cuisine.get(f"/planning/{pid}").status_code == 200
    assert _data(pid) == ANCIEN
    liste, _ = _run(habitudes.charger(Catalogue(RECETTES), date(2026, 2, 1)))
    fois = {h["nom"]: h["fois"] for h in liste if h["moment"] == "soir" and h["fois"]}
    assert fois == {"Soupe de légumes maison": 1, "Restes": 1}


def test_format_lisible_par_la_version_precedente(cuisine):
    """Retour arrière : l'ancienne app lit un titre sans recette et un
    accompagnement ordinaire (mêmes champs que d'habitude)."""
    data = _data(_construire(cuisine, [_case(1, "midi", _item("co")), _case(1, "soir", _reste("1:midi"), [SOUPE])]))
    reste = data["plats"][1]
    assert {"jour", "moment", "nom_recette", "notion_id", "persons", "accompagnements"} <= set(reste)
    assert reste["notion_id"] == "" and {"nom_recette", "notion_id"} <= set(reste["accompagnements"][0])
