"""Propositions de repas (cases vides) et « Mes habitudes » : règles de la
fonction pure, cycle « Autre », routes, « Garder » et son annulation. Données
fictives."""

import copy
import json
from datetime import date, timedelta

import pytest

import app.main as main
from app.services import habitudes
from app.services.profils import RESTES, SOUPE, Catalogue, cle, famille, meme_plat, profil
from app.services.propositions import cle_plat, decrire, proposer
from scripts.importer_recettes import charger as charger_fiches
from tests.aides import _recipe

LUNDI = date(2026, 12, 7)
RECETTES = [
    _recipe("Lasagnes", id="la", base=["Viande"]), _recipe("Curry de pois chiches", id="cu", base=["Végé"]),
    _recipe("Gratin de colin", id="gc", base=["Poisson"]), _recipe("Blanquette", id="bl", base=["Viande"]),
    _recipe("Risotto aux asperges", id="ra", base=["Végé"], tags=["Printemps"]),
    _recipe("Omelette aux herbes", id="om", base=["Œuf"], tags=["Rapide"]),
    _recipe("Tarte au thon", id="tt", base=["Poisson"], tags=["Rapide"]),
    _recipe("Bruschetta au jambon", id="br", base=["Viande"], tags=["Rapide"]),
    _recipe("Pizza maison", id="pi", base=[], tags=["Pizza"]),
    _recipe("Burger maison", id="bu", base=["Viande"], tags=["Burger"]),
    _recipe("Tiramisu", id="ti", repas="Dessert"),
    _recipe("Soupe de légumes maison", id="so", tags=["Soupe"], base=["Légume"]),
    *(_recipe(n, id=n[:3].lower(), repas="", nature="Ingrédient", base=[b]) for n, b in (
        ("Haricots verts", "Légume"), ("Brocolis", "Légume"), ("Salade verte", "Légume"), ("Riz", "Féculent"),
        ("Pommes de terre", "Féculent"), ("Cuisse de poulet", "Viande"), ("Filet de saumon", "Poisson"))),
]
INGS = {"la": "boeuf pates tomate", "cu": "pois chiches riz epinard", "gc": "colin pomme de terre poireau",
        "bl": "veau carotte", "ra": "riz asperge", "om": "oeuf", "tt": "thon tomate", "br": "pain jambon",
        "pi": "farine tomate", "bu": "boeuf pain", "so": "carotte poireau"}
DUREES = {"la": 60, "bl": 90, "om": 10, "tt": 25, "br": 10}


@pytest.fixture
def cat():
    return Catalogue(RECETTES, INGS, DUREES)


def _cases(groupes=((1,), (2,), (3, 4), (5,), (6,), (7,)), debut=LUNDI, poses=None):
    out = [{"cle": f"{g[0]}:midi", "moment": "midi", "jours": list(g)} for g in groupes]
    out += [{"cle": f"{j}:soir", "moment": "soir", "jours": [j]} for j in range(1, 8)]
    return [{**c, "date": debut + timedelta(days=c["jours"][0] - 1), "repas": (poses or {}).get(c["cle"])} for c in out]


def _planning(debut, repas):
    return {"week_start": debut.isoformat(), "data_json": json.dumps({"plats": [
        {"jour": j, "moment": m, "nom_recette": n, "notion_id": ""} for j, m, n in repas]})}


HISTORIQUE = [_planning(date(2026, 10, 5) + timedelta(days=7 * i),
                        [(1, "midi", "Cuisse de poulet"), (2, "midi", "Lasagnes"), (1, "soir", "Pizza maison"),
                         (2, "soir", "Soupe"), (3, "soir", "Restes"), (4, "soir", "Omelette aux herbes")])
              for i in range(3)]


def _hab(cat, avant=LUNDI, reglages=None, plannings=HISTORIQUE):
    return habitudes.completer(habitudes.calculer(plannings, cat, avant), reglages or habitudes.reglages_lus({}), cat)


def _proposer(cat, cases=None, reglages=None, **kw):
    reglages = reglages or habitudes.reglages_lus({})
    return proposer(cases or _cases(), _hab(cat, reglages=reglages), cat, reglages, **kw)


def _noms(r):
    return [p["nom"] for p in r["plats"]]


# ── Noms libres ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("nom,attendu", [("soupe", SOUPE), ("Croq Monsieur", "Croque-monsieur"),
                                         ("Reste flan", RESTES), ("Restes", RESTES), ("Lasagnes", None)])
def test_famille_des_noms_libres(nom, attendu):
    assert famille(nom) == attendu


def test_cle_et_variantes(cat):
    assert cle("Crepes") == cle("Crêpes") and meme_plat(cle("Pizza maison"), cle("Pizza maison 4 fromages"))
    assert cat.trouver("haricot vert")["notion_id"] == "har" and cat.trouver("Truc inconnu")["notion_id"] == ""
    assert profil("Steak haché")["bases"] == {"Viande"}


# ── Habitudes ────────────────────────────────────────────────────────────


def test_habitudes_calculees_depuis_les_plannings(cat):
    par = {(h["nom"], h["moment"]): h for h in _hab(cat)}
    assert (par[("Lasagnes", "midi")]["fois"], par[("Lasagnes", "midi")]["dernier"]) == (3, "2026-10-20")
    assert par[(SOUPE, "soir")]["fois"] == par[(RESTES, "soir")]["fois"] == 3
    assert par[("Cuisse de poulet", "midi")]["debuts"] == 3
    # Rien de ce qui suit la date demandée, ni planning illisible.
    assert _hab(cat, date(2026, 10, 6), plannings=[*HISTORIQUE, {"week_start": "x", "data_json": "{"}])[0]["fois"] == 1


def test_midis_consecutifs_comptes_une_fois(cat):
    p = _planning(date(2026, 10, 5), [(1, "midi", "Lasagnes"), (2, "midi", "Lasagnes"), (4, "midi", "Lasagnes")])
    assert habitudes.calculer([p], cat, LUNDI)[(cle("Lasagnes"), "midi")]["fois"] == 2


def test_reglages_appliques_et_valeurs_etranges(cat):
    r = habitudes.reglages_lus({"habitudes": {"plats": {"a": 3}, "soupe": "x"}})
    assert r == {"soupe": True, "restes": True, "plats": {}}
    assert habitudes.appliquer(r, {"restes": False}) is None and r["restes"] is False
    assert habitudes.appliquer(r, {"nom": "", "moment": "midi"})
    assert habitudes.appliquer(r, {"nom": "X", "moment": "nuit"})
    assert habitudes.appliquer(r, {"nom": "X", "moment": "midi", "accompagnements": "riz"})
    assert habitudes.appliquer(r, {"nom": "Lasagnes", "moment": "midi", "masque": True}) is None
    out = _proposer(cat, reglages=r)
    assert all("Lasagnes" not in _noms(p) and not p["reste_de"] for p in out.values())
    habitudes.appliquer(r, {"nom": "Lasagnes", "moment": "midi", "retirer": True})
    assert r["plats"] == {}


def test_accompagnements_choisis_a_la_main(cat):
    r = habitudes.reglages_lus({})
    habitudes.appliquer(r, {"nom": "Cuisse de poulet", "moment": "midi", "accompagnements": ["Brocolis"]})
    out = _proposer(cat, reglages=r)
    assert _noms(out["1:midi"]) == ["Cuisse de poulet"]
    assert [a["nom"] for a in out["1:midi"]["accompagnements"]] == ["Brocolis"]


# ── Règles des propositions ──────────────────────────────────────────────


def test_fonction_pure_et_deterministe(cat):
    cases = _cases()
    avant = copy.deepcopy(cases)
    a, b = _proposer(cat, cases), _proposer(Catalogue(list(reversed(RECETTES)), INGS, DUREES), cases)
    assert cases == avant
    assert {k: v["id"] for k, v in a.items()} == {k: v["id"] for k, v in b.items()} and len(a) == 13


def test_regles_sur_une_semaine_vide(cat):
    out = _proposer(cat)
    plats = [n for r in out.values() if not r["reste_de"] for n in _noms(r)]
    assert len(plats) == len(set(plats))                                       # jamais deux fois le même
    assert not {"Tiramisu", "Risotto aux asperges", SOUPE} & set(plats)        # dessert, hors saison, entrée
    assert _noms(out["1:midi"]) == ["Cuisse de poulet"]                        # ouvre souvent la semaine
    midi = out["1:midi"]["accompagnements"]
    assert any(a["legume"] for a in midi) and any(a["feculent"] for a in midi)
    for r in (out[f"{j}:soir"] for j in range(1, 8)):                          # soirs simples, soupe en décembre
        assert r["reste_de"] or all(p["simple"] or p["plaisir"] for p in r["plats"])
    assert out["1:soir"]["entree"] is None                                     # premier soir : plaisir, sans soupe
    assert any(r["entree"] and r["entree"]["nom"] == SOUPE for r in out.values())
    restes = [r["reste_de"] for r in out.values() if r["reste_de"]]
    assert 1 <= len(restes) <= 2 and all(r.endswith(":midi") for r in restes)


def test_pas_la_meme_base_qu_au_repas_voisin(cat):
    pose = decrire([cat.trouver("Lasagnes")], [])
    out = _proposer(cat, _cases(poses={"2:midi": pose}))
    for k in ("1:soir", "2:soir"):
        assert out[k]["reste_de"] == "2:midi" or not out[k]["bases"] & pose["bases"], k
    assert all("Lasagnes" not in _noms(r) or r["reste_de"] for r in out.values())


def test_plat_recent_passe_derriere(cat):
    ancien = _planning(date(2026, 10, 5), [(2, "midi", "Gratin de colin"), (4, "midi", "Lasagnes")])
    encore = _planning(date(2026, 10, 12), [(2, "midi", "Gratin de colin"), (4, "midi", "Lasagnes")])
    recent = _planning(date(2026, 11, 30), [(2, "midi", "Gratin de colin")])
    r = habitudes.reglages_lus({})
    ordre = {}
    for nom, pl in (("avant", [ancien, encore]), ("apres", [ancien, encore, recent])):
        vues, noms = [], []
        for _ in range(20):
            p = proposer(_cases(((3,),))[:1], _hab(cat, plannings=pl), cat, r, vues={"3:midi": vues})["3:midi"]
            if p["tour"]:
                break
            noms += _noms(p)
            vues.append(cle_plat(p["id"]))
        ordre[nom] = noms
    assert ordre["avant"].index("Gratin de colin") < ordre["apres"].index("Gratin de colin")


def test_pas_de_soupe_en_ete_ni_si_reglee_a_non(cat):
    ete = _proposer(cat, _cases(debut=date(2026, 7, 6)))
    sans = _proposer(cat, reglages={**habitudes.reglages_lus({}), "soupe": False})
    assert not any(r["entree"] for r in [*ete.values(), *sans.values()])


def test_autre_passe_a_la_suivante_sans_toucher_aux_autres_puis_recommence(cat):
    out = _proposer(cat)
    affichees = {k: r["id"] for k, r in out.items() if k != "5:midi"}
    vues, noms = [], [out["5:midi"]["id"]]
    for _ in range(30):
        vues.append(cle_plat(noms[-1]))
        suite = _proposer(cat, affichees=affichees, vues={"5:midi": vues})
        assert {k: r["id"] for k, r in suite.items() if k != "5:midi"} == affichees
        if suite["5:midi"]["tour"]:
            break
        noms.append(suite["5:midi"]["id"])
    else:
        pytest.fail("le cycle ne se termine pas")
    assert len(noms) > 1 and len(noms) == len(set(noms)) and suite["5:midi"]["id"] in noms


def test_case_a_laisser_vide_et_semaine_pleine(cat):
    cases = _cases()
    cases[0]["proposer"] = False
    assert "1:midi" not in _proposer(cat, cases)
    pose = decrire([cat.trouver("Lasagnes")], [])
    assert _proposer(cat, _cases(poses={c["cle"]: pose for c in cases})) == {}


def test_catalogue_vide_ne_propose_que_les_assemblages(cat):
    vide = Catalogue([])
    out = proposer(_cases(), _hab(vide, plannings=[]), vide, habitudes.reglages_lus({}))
    assert out and all(not p["notion_id"] for r in out.values() for p in r["plats"])


# ── Routes ───────────────────────────────────────────────────────────────


@pytest.fixture
def app_fictive(client, monkeypatch, aujourdhui):
    async def _all(force=False):
        return [dict(r) for r in RECETTES]

    async def _noop(*a, **k):
        return {}
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.notion, "update_ingredients", _noop)
    return client


def _grille(**repas):
    return [{"jour": j, "moment": m, "persons": 2, "group": j, "main": repas.get(f"{m}{j}"), "accompagnements": []}
            for j in range(1, 4) for m in ("midi", "soir")]


LASAGNES = {"notion_id": "la", "nom": "Lasagnes", "nature": "Recette"}


def _planning_enregistre(client, debut="2026-11-24"):
    r = client.post("/construire", data={
        "week_start": debut, "meals": json.dumps(_grille(midi2=LASAGNES)), "nb_jours": "3"}, follow_redirects=False)
    return int(r.headers["location"].rsplit("/", 1)[1])


def _etat(client, pid):
    return client.portal.call(main.db.get_planning_with_recipes, pid)["data_json"]


def test_api_grille_du_constructeur(app_fictive):
    d = app_fictive.post("/api/propositions", json={
        "week_start": "2026-12-07", "nb_jours": 3, "meals": _grille(midi2=LASAGNES)}).json()
    assert set(d["propositions"]) == {"1:midi", "1:soir", "2:soir", "3:midi", "3:soir"}
    p = d["propositions"]["1:midi"]
    assert p["main"]["nom"] == p["texte"].split(" · ")[0] and p["jours"] == [1]
    assert d["soupe"] == {"notion_id": "so", "nom": SOUPE, "nature": "Recette", "libre": False, "entree": True}


@pytest.mark.parametrize("corps,statut", [
    ({}, 404), ({"week_start": "x"}, 404), ({"planning_id": 999}, 404), ({"planning_id": "1"}, 404),
    ({"week_start": "2026-12-07", "meals": 3, "nb_jours": True, "vues": 1, "affichees": []}, 200)])
def test_api_corps_douteux(app_fictive, corps, statut):
    assert app_fictive.post("/api/propositions", json=corps).status_code == statut


def test_api_planning_jours_passes_et_rien_d_ecrit(app_fictive):
    pid = _planning_enregistre(app_fictive)          # mardi 24 → jeudi 26, « aujourd'hui » mercredi 25
    avant = _etat(app_fictive, pid)
    d = app_fictive.post("/api/propositions", json={"planning_id": pid}).json()
    assert set(d["propositions"]) == {"2:soir", "3:midi", "3:soir"}
    assert _etat(app_fictive, pid) == avant


def _repas(d, *cles):
    return [{"jour": int(k[0]), "moment": k[2:], **{c: d["propositions"][k][c] for c in ("main", "accompagnements")}}
            for k in cles]


def test_garder_puis_annuler(app_fictive):
    pid = _planning_enregistre(app_fictive)
    avant = json.loads(_etat(app_fictive, pid))
    d = app_fictive.post("/api/propositions", json={"planning_id": pid}).json()
    repas = _repas(d, *d["propositions"])
    url = f"/api/planning/{pid}/repas"
    assert app_fictive.post(url, json={"repas": repas}).json()["success"]
    apres = json.loads(_etat(app_fictive, pid))
    assert len(apres["plats"]) == 4
    assert [p["nom_recette"] for p in apres["plats"]][1:] == [r["main"]["nom"] for r in repas]
    # Case déjà remplie : refus, rien ne change.
    assert app_fictive.post(url, json={"repas": repas[:1]}).status_code == 400
    assert json.loads(_etat(app_fictive, pid)) == apres
    assert app_fictive.post(url, json={"repas": repas, "annuler": True}).json()["success"]
    fin = json.loads(_etat(app_fictive, pid))
    assert fin["plats"] == avant["plats"] and fin["liste_courses"] == avant["liste_courses"]
    assert app_fictive.post(url, json={"repas": repas, "annuler": True}).status_code == 400


@pytest.mark.parametrize("repas", [None, [], [{"jour": 9, "moment": "soir", "main": LASAGNES}],
                                   [{"jour": 1, "moment": "soir"}],
                                   [{"jour": 5, "moment": "soir", "main": LASAGNES}],
                                   [{"jour": 1, "moment": "soir", "main": LASAGNES}] * 2])
def test_garder_refuse_un_corps_invalide(app_fictive, repas):
    pid = _planning_enregistre(app_fictive)
    avant = _etat(app_fictive, pid)
    assert app_fictive.post(f"/api/planning/{pid}/repas", json={"repas": repas}).status_code == 400
    assert _etat(app_fictive, pid) == avant
    assert app_fictive.post("/api/planning/999/repas", json={"repas": [
        {"jour": 1, "moment": "soir", "main": LASAGNES}]}).status_code == 404


def test_page_et_reglages_des_habitudes(app_fictive):
    html = app_fictive.get("/habitudes").text
    assert "Mes habitudes" in html and "Cuisse de poulet" in html and "Haricots verts, Brocolis ou" in html
    for corps in ({"nom": "cuisses de poulet", "moment": "midi", "masque": True},
                  {"nom": "Tarte au thon", "moment": "midi", "ajoute": True}, {"soupe": False}):
        assert app_fictive.post("/api/habitudes", json=corps).json()["success"]
    html = app_fictive.get("/habitudes").text
    assert "ne propose plus (1)" in html and 'data-nom="Tarte au thon" data-moment="midi"' in html
    assert app_fictive.post("/api/habitudes", json={"nom": "X", "moment": "nuit"}).status_code == 400
    d = app_fictive.post("/api/propositions", json={
        "week_start": "2026-12-07", "nb_jours": 3, "meals": _grille()}).json()
    textes = " ".join(p["texte"] for p in d["propositions"].values())
    assert "Cuisse de poulet" not in textes and "Soupe" not in textes


# ── Fiches à créer en production ─────────────────────────────────────────


def test_fiches_des_habitudes_au_format_du_script_d_import():
    fiches = charger_fiches("scripts/fiches_habitudes.json")
    assert [f["nom"] for f in fiches] == [SOUPE, "Côte de porc", "Poulet rôti", "Steak haché", "Croque-monsieur",
                                          "Crêpes", "Sardines"]
    # Les noms libres d'aujourd'hui retrouvent leur fiche.
    cat = Catalogue([_recipe(f["nom"], id=f["nom"], base=f["base"], tags=f["tags"]) for f in fiches])
    for libre, fiche in (("Soupe", SOUPE), ("croq monsieur", "Croque-monsieur"), ("Crepes", "Crêpes"),
                         ("sardine", "Sardines")):
        assert cat.trouver(libre)["nom"] == fiche
