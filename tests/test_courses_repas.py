"""La liste de courses suit la semaine : quantité qui augmente après la coche,
repas passés, reste du repas en mode cuisine, brouillon à valider."""

import asyncio
import json
from datetime import timedelta

import pytest

import app.main as main
from app.services.courses_repas import est_passe, reporter_les_prises
from app.services.shopping_list import shopping_view
from tests.aides import _case, _construire, _recipe


def _it(nom, quantite, unite="", **k):
    return {"nom": nom, "quantite": quantite, "unite": unite, "key": f"{nom.lower()}|", **k}


def test_article_coche_dont_il_faut_plus_redevient_a_prendre():
    data = {"courses_checked": ["oeufs|"]}
    neufs = [_it("Oeufs", "9")]
    assert reporter_les_prises(data, [_it("Oeufs", "6")], neufs) == ["Oeufs"]
    (v,) = shopping_view({**data, "liste_courses": neufs})["articles"]
    assert (v["checked"], v["qte"], v["deja_pris"]) == (False, "3", "6")
    # Encore un repas : la différence part toujours de ce qui a été pris.
    encore = [_it("Oeufs", "12")]
    assert reporter_les_prises(data, neufs, encore) == [] and encore[0]["encore"] == "6"
    # Le repas est retiré : l'article est de nouveau pris.
    retour = [_it("Oeufs", "6")]
    reporter_les_prises(data, encore, retour)
    assert data["courses_checked"] == ["oeufs|"] and "encore" not in retour[0]


@pytest.mark.parametrize(("avant", "apres", "encore"), [
    (("900", "g"), ("1.2", "kg"), "0.3"), (("52.5", "cl"), ("90", "cl"), "37.5"),
    (("6", ""), ("6", ""), None), (("1", "kg"), ("800", "g"), None), (("quelques", "g"), ("50", "g"), None)])
def test_difference_dans_l_unite_affichee(avant, apres, encore):
    data = {"courses_checked": ["x|"]}
    neuf = _it("X", *apres)
    reporter_les_prises(data, [_it("X", *avant)], [neuf])
    assert neuf.get("encore") == encore and (data["courses_checked"] == []) == (encore is not None)


def test_articles_des_repas_passes_a_part():
    data = {"plats": [{"jour": 1, "moment": "soir", "nom_recette": "Saumon", "notion_id": "s"},
                      {"jour": 3, "moment": "soir", "nom_recette": "Crêpes", "notion_id": "c"},
                      {"jour": 1, "moment": "midi", "nom_recette": "Jambon", "libre": True}],
            "liste_courses": [_it("Aneth", "1", recettes=["Saumon"]), _it("Lait", "1", recettes=["Saumon", "Crêpes"]),
                              _it("Sel", "1", recettes=["Inconnue"]), _it("Citron", "1", recettes=["Saumon"])],
            "courses_checked": ["citron|"]}
    vue = shopping_view(data, jour=3)
    assert [v["nom"] for v in vue["articles"]] == ["Citron", "Lait", "Sel"]   # Citron déjà pris : reste visible
    assert [v["nom"] for v in vue["passes"]] == ["Aneth", "Jambon"] and vue["nb_restants"] == 2
    assert shopping_view(data)["passes"] == []   # semaine pas en cours
    assert not est_passe({"nom": "Vieux"}, data, 3)


CREPES = _recipe("Crêpes", id="cr")
CURRY = _recipe("Curry", id="cu")
RIZ = _recipe("Riz", id="ri")


@pytest.fixture
def catalogue(monkeypatch):
    async def _all():
        return [CREPES, CURRY, RIZ]

    async def _get(rid):
        return next((r for r in (CREPES, CURRY, RIZ) if r["id"] == rid), None)

    async def _enriched(nid):
        return {"ingredients": json.dumps([{"nom": "oeufs", "quantite": "3", "unite": ""}]), "base_servings": 4}

    async def _instr(_rid):
        return ["Mélanger."]
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)
    monkeypatch.setattr(main.db, "get_enriched", _enriched)


def test_ajouter_un_repas_dit_ce_qu_il_faut_racheter_puis_annuler(client, catalogue):
    pid = _construire(client, [_case(1, "midi", main=CREPES)], week_start="2027-03-01")
    lire = lambda: json.loads(asyncio.run(main.db.get_planning_with_recipes(pid))["data_json"])  # noqa: E731
    (cle,) = [i["key"] for i in lire()["liste_courses"]]
    client.post(f"/api/shopping-check/{pid}", json={"item": cle, "checked": True})
    r = client.post(f"/api/planning/{pid}/meals", json={"slots": [{"jour": 2, "moment": "soir"}], "action": "set_main",
                                                        "nom": "Crêpes"}).json()
    assert len(r["a_reprendre"]) == 1 and lire()["courses_checked"] == []
    assert "déjà pris" in client.get(f"/planning/{pid}?vue=courses").text
    client.post(f"/api/planning/{pid}/annuler", json={"jeton": r["annuler"]})
    assert lire()["courses_checked"] == [cle] and "encore" not in lire()["liste_courses"][0]


def test_constructeur_rouvert_dit_aussi_ce_qu_il_faut_en_plus(client, catalogue):
    pid = _construire(client, [_case(1, "midi", main=CREPES)], week_start="2027-03-08")
    lire = lambda: json.loads(asyncio.run(main.db.get_planning_with_recipes(pid))["data_json"])  # noqa: E731
    cle = lire()["liste_courses"][0]["key"]
    client.post(f"/api/shopping-check/{pid}", json={"item": cle, "checked": True})
    cases = [_case(1, "midi", main=CREPES), _case(2, "midi", main=CREPES)]
    client.post("/construire", data={"week_start": "2027-03-08", "meals": json.dumps(cases), "action": "valider",
                                     "draft_id": str(pid)}, follow_redirects=False)
    assert lire()["courses_checked"] == [] and lire()["liste_courses"][0]["encore"] == "3"


def test_cuisine_propose_le_reste_du_repas(client, catalogue):
    html = client.get("/recette/cu/cuisine?portions=3&avec=ri:3,absente:2").text
    assert 'href="/recette/ri/cuisine?portions=3&amp;avec=cu:3"' in html and "Riz ›" in html
    assert html.count('data-id="') == 1
    assert "ck-avec" not in client.get("/recette/cu/cuisine?portions=3").text
    assert client.get("/recette/cu/cuisine?avec=,,::,ri:x").status_code == 200


def test_brouillon_des_jours_a_venir_rappele_partout(client, catalogue, aujourdhui):
    semaine = _construire(client, [_case(1, "midi", main=CURRY), _case(7, "soir", main=CURRY)],
                          week_start=aujourdhui.isoformat())
    asyncio.run(main.db.mark_planning_valid(semaine))
    lien = '/planning/{}"'
    assert "À valider" not in client.get("/").text and 'id="b-reprendre"' not in client.get("/planifier").text
    suite = _construire(client, [_case(1, "midi", main=CURRY)], week_start=(aujourdhui + timedelta(days=7)).isoformat())
    accueil, planifier = client.get("/").text, client.get("/planifier").text
    assert "À valider" in accueil and lien.format(suite) in accueil
    assert "Tu as déjà commencé" in planifier and lien.format(suite) in planifier
    assert "· à valider ›" in client.get(f"/planning/{semaine}").text
    assert 'id="b-reprendre"' not in client.get(f"/planifier?draft={suite}").text
