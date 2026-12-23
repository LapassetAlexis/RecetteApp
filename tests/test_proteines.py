"""Protéines par part dans les listes de choix d'un plat : valeur, fiabilité,
affichage, et script de contrôle en lecture seule."""

import asyncio
import json
import sqlite3

import pytest

from app import main
from app.nutrition import _to_grams, estimate_nutrition
from app.services.proteines import par_part
from scripts import proteines_catalogue
from tests.aides import _case, _construire, _recipe


def _ligne(ingredients, base=4, **kw):
    return {"ingredients": json.dumps([{"nom": n, "quantite": q, "unite": u} for n, q, u in ingredients]),
            "base_servings": base, "recipe_name": kw.pop("nom", "Essai"), **kw}


def _prot(ligne, cache=None, rid="r"):
    return par_part({"id": rid}, {rid: ligne, **(cache or {})})


def test_estimation_fiable_par_part():
    p = _prot(_ligne([("blanc de poulet", "600", "g"), ("riz", "200", "g"), ("sel", "", "")]))
    assert p == {"g": 38.0, "fiable": True, "libelle": "38 g prot./part", "doutes": []}


@pytest.mark.parametrize("ligne", [
    None, {"ingredients": "", "base_servings": 4}, {"ingredients": "pas du json"},
    _ligne([("bidule", "2", "")]), _ligne([("sel", "", "")]),
    _ligne([("poulet", "", "")]),                 # protéiné mais sans quantité
])
def test_inconnue_jamais_zero(ligne):
    p = _prot(ligne)
    assert p["g"] is None and not p["fiable"] and p["libelle"] == "prot. inconnues"


def test_ingredient_non_reconnu_ou_non_pese_rend_peu_fiable():
    p = _prot(_ligne([("bidule", "200", "g"), ("riz", "300", "g"), ("carottes", "2", ""), ("oignon", "1", "")]))
    assert not p["fiable"] and p["libelle"].endswith("g prot./part (peu fiable)")
    assert p["doutes"] == ["bidule : non reconnu"]
    p = _prot(_ligne([("lardons", "", ""), ("riz", "300", "g")]))
    assert p["doutes"] == ["lardons : sans quantité"]


def test_ingredient_sans_proteines_non_pese_ne_change_rien():
    p = _prot(_ligne([("poulet", "600", "g"), ("huile d'olive", "", ""), ("crème fraîche", "", "")]))
    assert p["fiable"] and p["g"] == 34.5


def test_part_invraisemblable():
    r = estimate_nutrition([{"nom": "poulet", "quantite": "2", "unite": "kg"}], 2)
    assert r["confiance"] == "Mauvaise" and "trop élevée" in r["doutes"][0]
    assert not _prot(_ligne([("farine", "800", "g"), ("mozzarella", "200", "g")], base=2))["fiable"]


def test_moins_d_un_gramme():
    assert _prot(_ligne([("courgettes", "100", "g")]))["libelle"] == "< 1 g prot./part"


def test_plat_simple_et_recette_a_l_unite():
    assert _prot(_ligne([("cuisse de poulet", "1", "")], base=1))["libelle"] == "29 g prot./part"
    assert _prot(_ligne([("riz", "80", "g")], base=1))["libelle"] == "6 g prot./part"
    pate = _ligne([("farine", "500", "g")], base=4)
    pizza = {"base_servings": 2, "unite": "pizza", "recipe_name": "Pizza", "ingredients": json.dumps([
        {"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pate", "portions": 2}},
        {"nom": "mozzarella", "quantite": "125", "unite": "g"}])}
    # Une pizza = 250 g de farine + 125 g de mozzarella, pour 2 parts.
    p = _prot(pizza, {"pate": pate})
    assert p["fiable"] and p["g"] == pytest.approx((25 + 22.5) / 2, abs=0.1)
    assert _prot(pizza)["doutes"] == ["Pâte à pizza : non reconnu"]     # pâte introuvable : pas comptée en silence


def test_valeur_du_site_gardee():
    site = json.dumps({"calories": 400, "proteines": 31.4, "glucides": 20, "lipides": 10})
    assert _prot(_ligne([("riz", "80", "g")], nutrition=site))["libelle"] == "31 g prot./part"
    zero = json.dumps({"calories": 400, "proteines": 0, "glucides": 20, "lipides": 10})
    assert _prot(_ligne([], nutrition=zero))["g"] is None


def test_feuilles_de_pates_pesees():
    assert _to_grams("12", "pâtes à cannellonis", "feuille") == 120
    assert _to_grams("10", "lasagne", "feuilles") == 180
    assert _to_grams("3", "basilic", "feuilles") == 0


def _notion(monkeypatch, *recettes):
    async def _all():
        return list(recettes)
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)


def test_affichees_partout_ou_l_on_choisit_un_plat(client, monkeypatch):
    poulet, soupe, vide = _recipe("Poulet", id="p1"), _recipe("Soupe", id="s1"), _recipe("Mystère", id="m1")
    _notion(monkeypatch, poulet, soupe, vide)
    ings = json.dumps([{"nom": "poulet", "quantite": "600", "unite": "g"}])
    asyncio.run(main.db.save_enriched("p1", "Poulet", ings))

    cat = {r["id"]: r["proteines"] for r in client.get("/api/catalogue").json()}
    assert cat["p1"]["libelle"] == "35 g prot./part" and cat["p1"]["fiable"]
    assert cat["m1"]["libelle"] == "prot. inconnues"

    pid = _construire(client, [_case(1, "soir", soupe)])
    alts = {a["nom"]: a["proteines"] for a in client.get(f"/api/alternatives/{pid}").json()["alternatives"]}
    assert alts["Poulet"] == cat["p1"] and alts["Mystère"]["g"] is None

    html = client.get("/recettes").text
    assert 'data-prot="34.5"' in html and "35 g prot./part" in html
    assert "prot. inconnues" in html and ">0 g prot" not in html


def test_fiche_dit_pourquoi_c_est_peu_fiable(client, monkeypatch):
    async def _une(_id):
        return _recipe("Riz mystère", id="x")

    async def _rien(_id):
        return []
    monkeypatch.setattr(main.notion, "get_recipe", _une)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _rien)
    ligne = _ligne([("riz", "400", "g"), ("bidule", "1", "")])
    asyncio.run(main.db.save_enriched("x", "Riz mystère", ligne["ingredients"]))
    html = client.get("/recette/x").text
    assert "7 g de protéines (peu fiable)" in html
    assert "Protéines peu fiables : bidule : non reconnu." in html


def test_script_lecture_seule(tmp_path, capsys):
    chemin = tmp_path / "t.db"
    con = sqlite3.connect(chemin)
    con.execute("CREATE TABLE enriched_recipes (notion_id, recipe_name, ingredients, nutrition, base_servings, unite)")
    for rid, ligne in (("a", _ligne([("poulet", "600", "g")], nom="Poulet")),
                       ("b", _ligne([("bidule", "1", ""), ("riz", "80", "g")], nom="Riz bidule")),
                       ("c", _ligne([], nom="Vide"))):
        con.execute("INSERT INTO enriched_recipes VALUES (?, ?, ?, '', ?, '')",
                    (rid, ligne["recipe_name"], ligne["ingredients"], ligne["base_servings"]))
    con.commit()
    con.close()
    avant = chemin.read_bytes()
    stats = proteines_catalogue.bilan(proteines_catalogue.lire(str(chemin)))
    assert stats == {"recettes": 3, "fiables": 1, "peu_fiables": 1, "inconnues": 1}
    sortie = capsys.readouterr().out
    assert "Riz bidule" in sortie and "bidule : non reconnu" in sortie and "Poulet :" not in sortie
    assert chemin.read_bytes() == avant
