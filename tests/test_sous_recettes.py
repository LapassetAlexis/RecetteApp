"""Sous-recettes (lot 10) : une recette utilisée comme ingrédient d'une autre
(« Pâte à pizza » dans « Pizza 4 fromages »).

Mise à l'échelle (fiche, mode cuisine, courses), refus des boucles,
dégradation sans erreur 500, durée totale, nutrition, pont, sauvegarde."""

import asyncio
import json
import logging
import re

import pytest

import app.main as main
from app.services import backup, sous_recettes
from app.services.recettes import detail_nutrition
from app.services.shopping import collect_shopping, ingredients_to_text
from tests.aides import _recipe

PATE = [{"nom": "farine", "quantite": "500", "unite": "g"},
        {"nom": "eau", "quantite": "30", "unite": "cl"}]
LIEN_PATE = {"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": 4}}
PIZZA = [LIEN_PATE, {"nom": "mozzarella", "quantite": "250", "unite": "g"}]


def _row(rid, nom, ings, base=4, duree=0, nutrition=""):
    return {"notion_id": rid, "recipe_name": nom, "ingredients": json.dumps(ings), "base_servings": base,
            "cuisson_minutes": duree, "nutrition": nutrition}


CACHE = {"pp": _row("pp", "Pâte à pizza", PATE, duree=90), "pz": _row("pz", "Pizza 4 fromages", PIZZA, duree=25)}


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def base_pizza(client, monkeypatch):
    """Cache réel (SQLite temporaire) : pâte (base 4, 90 min) et pizza (base 4,
    25 min) ; Notion simulé (recettes et étapes)."""
    async def seed():
        for r in CACHE.values():
            await main.db.save_enriched(r["notion_id"], r["recipe_name"], ingredients=r["ingredients"],
                                        cuisson_minutes=r["cuisson_minutes"], base_servings=4)
    _run(seed())
    recettes = {"pp": _recipe("Pâte à pizza", id="pp", repas="", nature="Ingrédient"),
                "pz": _recipe("Pizza 4 fromages", id="pz")}
    etapes = {"pp": ["Mélanger.", "Pétrir.", "Laisser lever.", "Étaler."], "pz": ["Garnir.", "Cuire.", "Servir."]}
    ecrits = []

    async def _get(pid):
        return dict(recettes[pid]) if pid in recettes else None

    async def _all(force=False):
        return [dict(r) for r in recettes.values()]

    async def _instr(pid):
        return list(etapes.get(pid, []))

    async def _ecrit(*a, **k):
        ecrits.append(a)
        return {}
    monkeypatch.setattr(main.notion, "get_recipe", _get)
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _instr)
    async def _create(nom="", **kw):
        return {"id": "neuve", "url": ""}
    monkeypatch.setattr(main.notion, "create_recipe", _create)
    for m in ("append_instructions", "update_ingredients", "update_portions", "rewrite_recipe_body",
              "update_recipe_meta", "update_recipe_title", "update_recipe_url", "update_image"):
        monkeypatch.setattr(main.notion, m, _ecrit)
    return ecrits


# ── Dépliage pur ─────────────────────────────────────────────────────────


def test_developper_met_a_l_echelle_et_porte_via():
    # Pizza de base 4 cuisinée pour 2 : facteur 0,5 ; pâte entière (4 portions de base 4).
    out = sous_recettes.developper(PIZZA, CACHE, facteur=0.5, chemin=("pz",))
    assert out == [{"nom": "farine", "quantite": "250", "unite": "g", "via": "Pâte à pizza"},
                   {"nom": "eau", "quantite": "15", "unite": "cl", "via": "Pâte à pizza"},
                   {"nom": "mozzarella", "quantite": "125", "unite": "g"}]
    # Demi-pâte (2 portions sur 4) pour la base de la pizza.
    demi = [{**LIEN_PATE, "sous_recette": {"id": "pp", "portions": 2}}]
    assert sous_recettes.developper(demi, CACHE)[0]["quantite"] == "250"


def test_recette_sans_sous_recette_inchangee():
    simple = [{"nom": "riz", "quantite": "300", "unite": "g"}]
    assert sous_recettes.developper(simple, CACHE) == simple


@pytest.mark.parametrize("cache, raison", [
    ({}, "introuvable"),
    ({"pp": _row("pp", "Pâte à pizza", [])}, "sans ingrédients"),
    ({"pp": _row("pp", "Pâte à pizza", [{"nom": "Pizza 4 fromages", "sous_recette": {"id": "pz", "portions": 4}}])},
     "boucle"),
])
def test_degradation_en_ligne_simple_avec_avertissement(cache, raison, caplog):
    cache = {**cache, "pz": CACHE["pz"]}
    alertes = []
    with caplog.at_level(logging.WARNING, logger="app.services.sous_recettes"):
        out = sous_recettes.developper(PIZZA, cache, chemin=("pz",), alertes=alertes)
    if raison == "boucle":
        # La pâte (importée) utilise la pizza : sa ligne « Pizza 4 fromages » reste simple.
        assert {"nom": "Pizza 4 fromages", "quantite": "", "unite": "", "via": "Pâte à pizza"} in out
        assert alertes == ["Pizza 4 fromages"]
    else:
        assert out[0] == {"nom": "Pâte à pizza", "quantite": "", "unite": ""}
        assert alertes == ["Pâte à pizza"]
    assert raison in caplog.text


def test_profondeur_limitee_a_trois_niveaux(caplog):
    # a › b › c › d › e : trois niveaux dépliés sous `a`, `e` reste une ligne simple.
    chaine = "abcde"
    cache = {}
    for k, rid in enumerate(chaine):
        ings = [{"nom": f"ingrédient {rid}", "quantite": "1", "unite": ""}]
        if k + 1 < len(chaine):
            ings.append({"nom": f"Recette {chaine[k + 1]}", "quantite": "", "unite": "",
                         "sous_recette": {"id": chaine[k + 1], "portions": 4}})
        cache[rid] = _row(rid, f"Recette {rid}", ings)
    with caplog.at_level(logging.WARNING):
        out = sous_recettes.developper(sous_recettes.ingredients_du_cache(cache["a"]), cache, chemin=("a",))
    noms = [i["nom"] for i in out]
    assert noms == ["ingrédient a", "ingrédient b", "ingrédient c", "ingrédient d", "Recette e"]
    assert out[3]["via"] == "Recette b › Recette c › Recette d"
    assert "trop profonde" in caplog.text


def test_boucles_refusees_avec_message_clair():
    assert sous_recettes.boucle("pz", "Pizza 4 fromages", "pz", "Pizza 4 fromages", CACHE) == \
        "« Pizza 4 fromages » ne peut pas s'utiliser elle-même."
    # Directe : la pâte deviendrait parente de la pizza, qui l'utilise déjà.
    assert sous_recettes.boucle("pp", "Pâte à pizza", "pz", "Pizza 4 fromages", CACHE) == \
        "Boucle : « Pizza 4 fromages » utilise déjà « Pâte à pizza »."
    # Indirecte : levain › pâte › pizza.
    cache = {**CACHE, "lv": _row("lv", "Levain", [{"nom": "farine", "quantite": "50", "unite": "g"}])}
    cache["pp"] = _row("pp", "Pâte à pizza", PATE + [{"nom": "Levain", "sous_recette": {"id": "lv", "portions": 4}}])
    assert "Boucle" in sous_recettes.boucle("lv", "Levain", "pz", "Pizza 4 fromages", cache)
    assert sous_recettes.boucle("pz", "Pizza 4 fromages", "lv", "Levain", cache) is None


def test_libelles_portions_et_duree():
    assert sous_recettes.libelle_portions(4, 4) == "1 recette (4 portions)"
    assert sous_recettes.libelle_portions(2, 4) == "½ recette (2 portions)"
    assert sous_recettes.libelle_portions(3, 4) == "3 portions"
    sous = sous_recettes.directes(PIZZA, CACHE, chemin=("pz",))
    assert sous_recettes.libelle_duree(25, sous) == "25 min + 1 h 30 (pâte à pizza)"
    assert sous_recettes.durees_totales({"pp": 90, "pz": 25}, CACHE) == {"pp": 90, "pz": 115}


def test_texte_notion_et_rehydratation_par_titre():
    texte = ingredients_to_text(PIZZA)
    assert texte.splitlines()[0] == "- Pâte à pizza (sous-recette, 4 portions)"
    lu = backup.ingredients_from_text(texte, {"pâte à pizza": "pp"})
    assert lu[0] == LIEN_PATE and lu[1]["nom"] == "mozzarella"
    # Titre inconnu : ingrédient simple, sans erreur.
    assert backup.ingredients_from_text(texte, {})[0] == {"nom": "Pâte à pizza", "quantite": "", "unite": ""}


# ── Courses, nutrition ───────────────────────────────────────────────────


def test_courses_pizza_pour_deux_fusionne_la_pate(base_pizza):
    plats = [{"notion_id": "pz", "nom_recette": "Pizza 4 fromages", "jour": 1, "persons": 2}]
    ings, non_enrichis = _run(collect_shopping(plats, [2], 2))
    par_nom = {i["nom"]: i for i in ings}
    assert "pâte à pizza" not in {n.lower() for n in par_nom}
    assert par_nom["farine"]["quantite"] == "250" and par_nom["farine"]["recette"] == "Pizza 4 fromages › Pâte à pizza"
    assert par_nom["mozzarella"]["quantite"] == "125" and par_nom["mozzarella"]["recette"] == "Pizza 4 fromages"
    assert non_enrichis == []


def test_courses_sous_recette_supprimee_ligne_simple(base_pizza):
    _run(main.db.delete_enriched("pp"))
    plats = [{"notion_id": "pz", "nom_recette": "Pizza 4 fromages", "jour": 1, "persons": 4}]
    ings, non_enrichis = _run(collect_shopping(plats, [4], 4))
    assert any(i["nom"].lower() == "pâte à pizza" for i in ings)
    assert non_enrichis == ["Pâte à pizza"]


def test_nutrition_estimee_inclut_la_pate_mais_pas_la_source():
    ings = sous_recettes.ingredients_du_cache(CACHE["pz"])
    avec = detail_nutrition(CACHE["pz"], ings, 4, CACHE, "pz")
    sans = detail_nutrition(CACHE["pz"], ings, 4)
    assert avec["calories"] > sans["calories"]
    publiee = {"calories": 700, "proteines": 30, "glucides": 80, "lipides": 25}
    row = {**CACHE["pz"], "nutrition": json.dumps(publiee)}
    assert detail_nutrition(row, ings, 4, CACHE, "pz")["calories"] == 700


# ── Fiche, mode cuisine ──────────────────────────────────────────────────


def test_fiche_ligne_depliable_a_preparer_avant_duree(client, base_pizza):
    html = client.get("/recette/pz?portions=2").text
    assert '<details class="sr-det">' in html and 'href="/recette/pp"' in html
    assert re.search(r'<span class="ing-n">Pâte à pizza</span><span class="sr-q" data-portions="4" data-base="4">'
                     r'1 recette \(4 portions\)</span>', html)
    # Quantités de la pâte pour la base de la pizza ; le JS applique le ratio 2/4.
    assert 'data-qty="500" data-unit="g"><span class="ing-q"></span><span class="ing-n">farine' in html
    assert '<details class="card sr-avant" id="sr-avant">' in html and "Laisser lever." in html
    assert "⏱ 25 min + 1 h 30 (pâte à pizza)" in html
    pate = client.get("/recette/pp").text
    assert 'Utilisée dans : <a href="/recette/pz">Pizza 4 fromages</a>' in pate
    assert "Elle est utilisée dans « Pizza 4 fromages »" in pate


def test_fiche_sans_sous_recette_trouvable_pas_d_erreur(client, base_pizza):
    _run(main.db.delete_enriched("pp"))
    r = client.get("/recette/pz")
    assert r.status_code == 200
    assert 'class="sr-det"' not in r.text and '<span class="ing-n">Pâte à pizza</span>' in r.text


def test_mode_cuisine_groupes_et_etapes_de_la_pate_d_abord(client, base_pizza):
    html = client.get("/recette/pz/cuisine?portions=2").text
    assert re.findall(r'<h3 class="ck-groupe">([^<]+)</h3>', html) == ["Pâte à pizza", "Pizza 4 fromages"]
    assert re.search(r'250 g</span>\s*<span class="ck-ing-n">farine', html)
    assert re.search(r'125 g</span>\s*<span class="ck-ing-n">mozzarella', html)
    labels = re.findall(r'data-label="([^"]+)"', html)
    assert labels[0] == "Pâte à pizza · étape 1 / 4" and labels[4] == "Pizza 4 fromages · étape 1 / 3"
    assert len(labels) == 7
    assert "J'ai déjà : pâte à pizza" in html
    assert "Pâte à pizza · étape 1 / 4 · Étape 1 / 7" in html


def test_mode_cuisine_sans_sous_recette_inchange(client, base_pizza):
    html = client.get("/recette/pp/cuisine").text
    assert 'class="ck-groupe"' not in html and "data-label" not in html and "ck-skip" not in html
    assert "Étape 1 / 4" in html


# ── Formulaire Modifier ──────────────────────────────────────────────────


def _form(**k):
    return {"nom": "Pizza 4 fromages", "nature": "Recette", "ingredients_text": "250 g mozzarella",
            "base_servings": "4", **k}


def test_formulaire_affiche_le_lien_hors_zone_de_texte(client, base_pizza):
    html = client.get("/recette/pz/enrichir").text
    zone = html.split('name="ingredients_text"', 1)[1].split("</textarea>", 1)[0]
    assert "Pâte à pizza" not in zone and "mozzarella" in zone
    valeur = json.loads(re.search(r"id=\"sr-json\" value='([^']*)'", html).group(1))
    assert valeur == [{"id": "pp", "nom": "Pâte à pizza", "portions": 4, "base": 4}]
    # La recette elle-même n'est pas proposée.
    assert 'data-id="pp"' in html and 'data-id="pz"' not in html


def test_enregistrer_garde_l_ordre_et_la_quantite(client, base_pizza):
    cache = {**CACHE, "lv": _row("lv", "Levain", [{"nom": "farine", "quantite": "50", "unite": "g"}])}
    _run(main.db.save_enriched("lv", "Levain", ingredients=cache["lv"]["ingredients"]))
    sr = json.dumps([{"id": "lv", "nom": "Levain", "portions": 2}, {"id": "pp", "nom": "Pâte à pizza", "portions": 2}])
    r = client.post("/recette/pz/enrichir", data=_form(sous_recettes=sr), follow_redirects=False)
    assert r.status_code == 303
    ings = sous_recettes.ingredients_du_cache(_run(main.db.get_enriched("pz")))
    assert [(i["nom"], (i.get("sous_recette") or {}).get("portions")) for i in ings] == \
        [("Levain", 2), ("Pâte à pizza", 2), ("mozzarella", None)]
    # Retirée : la ligne disparaît.
    client.post("/recette/pz/enrichir", data=_form(sous_recettes="[]"), follow_redirects=False)
    ings = sous_recettes.ingredients_du_cache(_run(main.db.get_enriched("pz")))
    assert [i["nom"] for i in ings] == ["mozzarella"]


@pytest.mark.parametrize("page, enfant, message", [
    ("pz", {"id": "pz", "nom": "Pizza 4 fromages"}, "ne peut pas s'utiliser elle-même"),
    ("pp", {"id": "pz", "nom": "Pizza 4 fromages"}, "Boucle : « Pizza 4 fromages » utilise déjà « Pâte à pizza »."),
])
def test_enregistrer_refuse_les_boucles(client, base_pizza, page, enfant, message):
    avant = _run(main.db.get_enriched(page))["ingredients"]
    nom = "Pizza 4 fromages" if page == "pz" else "Pâte à pizza"
    sr = json.dumps([{**enfant, "portions": 4}])
    r = client.post(f"/recette/{page}/enrichir", data=_form(nom=nom, sous_recettes=sr), follow_redirects=False)
    assert r.status_code == 200
    assert message in r.text.replace("&#39;", "'") and "Rien n'a été enregistré" in r.text.replace("&#39;", "'")
    assert _run(main.db.get_enriched(page))["ingredients"] == avant
    assert base_pizza == []   # aucune écriture Notion


def test_ajouter_une_recette_avec_sous_recette(client, base_pizza):
    sr = json.dumps([{"id": "pp", "nom": "Pâte à pizza", "portions": 2}])
    r = client.post("/ajouter-recette", data={"nom": "Calzone", "ingredients_manual": "100 g jambon",
                                              "sous_recettes": sr})
    assert "ajoutée avec succès" in r.text
    ings = sous_recettes.ingredients_du_cache(_run(main.db.get_enriched("neuve")))
    assert ings[0] == {**LIEN_PATE, "sous_recette": {"id": "pp", "portions": 2}} and ings[1]["nom"] == "jambon"
    texte = next(a[1] for a in base_pizza if len(a) == 2 and "sous-recette" in str(a[1]))
    assert texte.splitlines() == ["- Pâte à pizza (sous-recette, 2 portions)", "100 g jambon"]
    # Le formulaire d'ajout propose les recettes en cache.
    assert 'data-id="pp"' in client.get("/ajouter").text


# ── Pont, sauvegarde ─────────────────────────────────────────────────────


def test_pont_detail_deplie_avec_via(client, base_pizza, monkeypatch):
    monkeypatch.setattr(main.settings, "pont_api_key", "cle")
    monkeypatch.setattr(main.settings, "public_url", "https://recettes.exemple")
    d = client.get("/api/pont/recettes/pz", headers={"X-API-Key": "cle"}).json()
    assert d["sous_recettes"] == [{"id": "pp", "titre": "Pâte à pizza", "url": "https://recettes.exemple/recette/pp",
                                   "portions": 4}]
    farine = next(i for i in d["ingredients"] if i["nom"] == "farine")
    assert farine["via"] == "Pâte à pizza" and farine["quantite"] == 500
    pate = client.get("/api/pont/recettes/pp", headers={"X-API-Key": "cle"}).json()
    assert pate["sous_recettes"] == [] and all("via" not in i for i in pate["ingredients"])


def test_export_puis_import_garde_le_lien(client, base_pizza):
    dump = _run(backup.export_all(main.db))
    _run(backup.import_all(main.db, json.loads(json.dumps(dump)), mode="replace"))
    ings = sous_recettes.ingredients_du_cache(_run(main.db.get_enriched("pz")))
    assert ings[0]["sous_recette"] == {"id": "pp", "portions": 4}
