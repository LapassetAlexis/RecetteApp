"""2.1 : saison, recettes de reste, déjeuner seul, légumes secs (plats inventés)."""

import pytest

from app.services import calendrier, semaine
from app.services import moteur_semaine as moteur
from app.services.fiches_plats import fiche
from app.services.profils import origine_du_reste, profil
from app.services.proteines import INCONNUES
from app.services.saisons import mois_du_plat


def _i(nom, quantite="", unite=""):
    return {"nom": nom, "quantite": quantite, "unite": unite}


@pytest.mark.parametrize("nom, ings, froid, janvier, juillet", [
    ("Gratin du jardin", [_i("courgettes", "800", "g")], False, False, True),
    ("Pâtes du mardi", [_i("tomates pelées", "800", "g")], False, True, True),
    ("Poêlée", [_i("haricots verts surgelés", "600", "g")], False, True, True),
    ("Poêlée", [_i("haricots verts", "600", "g")], False, False, True),
    ("Mijoté", [_i("poulet", "600", "g"), _i("poivron", "50", "g")], False, True, True),       # un détail
    ("Salade du midi", [_i("riz", "200", "g"), _i("tomates", "100", "g")], True, False, True),  # froid : même un peu
    ("Salade d'été", [_i("riz", "200", "g")], True, False, True),
    ("Tarte à la tomate", [], False, False, True),
    ("Tarte à la tomate", [_i("tomates en boîte", "400", "g")], False, True, True),
    ("Velouté de potiron", [_i("potiron", "1", "kg")], False, True, False),
    ("Soupe aux poireaux", [_i("poireaux", "800", "g")], False, True, True)])
def test_mois_d_un_plat(nom, ings, froid, janvier, juillet):
    mois = mois_du_plat(nom, ings, 4, froid)
    assert (1 in mois, 7 in mois) == (janvier, juillet)


def _fiche(rid, nom, ings, minutes, base=(), tags=()):
    r = {"id": rid, "nom": nom, "base": list(base), "tags": list(tags), "repas": ["Plat"], "nature": "Recette"}
    import json
    cached = {"ingredients": json.dumps(ings), "base_servings": 4}
    p = profil(nom, r, " ".join(i["nom"] for i in ings), minutes)
    return fiche(p, r, cached, {rid: cached}, minutes, {**INCONNUES, "g": 30, "fiable": True})


def _case(moment="midi", jour="2027-01-12", convives=2, role=None, avant=()):
    return {"cle": f"{jour}:{moment}", "date": jour, "moment": moment, "role": role or moment, "convives": convives,
            "presents": [], "delai": 1, "repas": 1, "avant": list(avant)}


@pytest.mark.parametrize("nom, attendu", [
    ("Croquettes au reste de dinde", {"dinde"}), ("Parmentier du reste de canard", {"canard"}),
    ("Poulet rôti", set()), ("Restaurant maison", set())])
def test_recette_de_reste_reconnue(nom, attendu):
    assert origine_du_reste(nom) == attendu


def test_recette_de_reste_seulement_apres_son_plat():
    f = _fiche("r1", "Galettes au reste de dinde", [_i("dinde", "300", "g")], 15, ["Viande"])
    avant = [{"cle": "2027-01-11:midi", "nom": "Dinde aux marrons", "mots": frozenset({"dinde", "marron"})}]
    autre = [{"cle": "2027-01-11:midi", "nom": "Colin", "mots": frozenset({"colin"})}]
    for souple in (0, 1, 2):
        assert not moteur.admissible(f, _case(), souple) and not moteur.admissible(f, _case(avant=autre), souple)
    assert moteur.admissible(f, _case(avant=avant))
    assert moteur.origine(f, _case(avant=avant)) == "2027-01-11:midi"


def test_recette_de_reste_part_avec_son_plat():
    repas = calendrier.propres({"2027-01-11:midi": {"personnes": ["p1"]}, "2027-01-12:midi": {"personnes": ["p1"]}})
    calendrier.mettre(repas["2027-01-11:midi"], [{"nom": "Dinde aux marrons", "id": "a"}])
    calendrier.mettre(repas["2027-01-12:midi"], [{"nom": "Galettes au reste de dinde", "id": "r1"}],
                      apres="2027-01-11:midi", apres_nom="Dinde aux marrons")
    calendrier.relier(repas)
    assert repas["2027-01-12:midi"]["plats"]
    assert semaine._avant(repas, "2027-01-12:midi")[0]["cle"] == "2027-01-11:midi"
    calendrier.mettre(repas["2027-01-11:midi"], [{"nom": "Colin", "id": "b"}])
    calendrier.relier(repas)
    assert not repas["2027-01-12:midi"]["plats"]


def test_seul_a_midi_du_tres_simple():
    seul = _case(convives=1)
    four = _fiche("a", "Gratin de pâtes", [_i("pâtes", "300", "g")], 15)
    rapide = _fiche("b", "Omelette aux herbes", [_i("oeufs", "8")], 10, ["Œuf"])
    long = _fiche("c", "Curry de dinde", [_i("dinde", "600", "g")], 45, ["Viande"])
    inconnu = _fiche("d", "Dinde du voisin", [_i("dinde", "600", "g")], 0, ["Viande"])
    assert [moteur.admissible(f, seul) for f in (four, rapide, long, inconnu)] == [False, True, False, False]
    assert not moteur.admissible(four, seul, 1)
    assert moteur.admissible(four, _case(convives=2))


def test_un_legume_n_est_pas_un_repas():
    f = _fiche("a", "Purée de carottes", [_i("carottes", "800", "g")], 15)
    assert not moteur.admissible({**f, "proteines": 2}, _case())


def test_deux_repas_de_legumes_secs_quand_le_livre_le_permet():
    """Les plats à légumes secs plaisent moins : la semaine en garde deux quand même."""
    livre = [_fiche(f"p{i}", nom, [_i("dinde", "600", "g"), _i("carottes", "500", "g")], 20, ["Viande"])
             for i, nom in enumerate(("Dinde rouge", "Dinde bleue", "Dinde verte", "Dinde rose", "Dinde grise",
                                      "Dinde jaune", "Dinde noire", "Dinde brune"))]
    livre += [_fiche(f"s{i}", nom, [_i("lentilles", "300", "g"), _i("carottes", "500", "g")], 25)
              for i, nom in enumerate(("Lentilles du lundi", "Lentilles du jeudi"))]
    cases = [_case(m, f"2027-01-{j}") for j in (11, 12, 13) for m in ("midi", "soir")]
    ctx = {"avis": {f"p{i}": {"x": "adore"} for i in range(8)}, "derniers": {}, "nb_jours": 7, "graine": "g",
           "noms": {}}
    choix = moteur.choisir(cases, livre, ctx)
    assert sum(f["legsec"] for f in choix.values()) == 2
    assert all(f["duree"] <= moteur.SOIR_MINUTES for k, f in choix.items() if k.endswith("soir"))


def test_proposition_d_hiver_sans_legumes_d_ete(client_v2):
    from tests.test_v2_semaine import DU, poste
    poste(client_v2, "/api/preparer", DU)
    import asyncio
    ids = {p["id"] for r in asyncio.run(calendrier.lire(DU["du"])).values() for p in r["plats"]}
    assert ids and not ids & {"v13", "v17", "v18"}       # haricots verts frais, poivrons, courgettes


def test_le_frais_doit_tenir_depuis_les_courses():
    """Courses pour le lendemain : pas de poisson trois jours après, qui obligerait à y retourner."""
    f = _fiche("f1", "Colin au riz", [_i("dos de colin", "300", "g"), _i("riz", "150", "g")], 20, ["Poisson"])
    assert moteur.admissible(f, {**_case(), "delai": 1}) and not moteur.admissible(f, {**_case(), "delai": 3})
