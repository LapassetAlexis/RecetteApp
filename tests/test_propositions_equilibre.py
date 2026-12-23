"""Équilibre d'une semaine proposée : recettes à essayer, genres variés, soirs
de restes, protéines, midis cuisinés en quantité, soupe des petits plats,
variation d'une semaine à l'autre. Catalogue fictif."""

from datetime import timedelta

import pytest

from app.services import habitudes
from app.services.profils import SOUPE, Catalogue, cle, profil
from app.services.propositions import MIDIS_A_ESSAYER, PROTEINES_MIN, cle_plat, decrire, proposer
from tests.aides import _recipe
from tests.test_propositions import LUNDI, _cases, _planning


def _r(rid, nom, base, *tags, essai="", nature="Recette"):
    return _recipe(nom, id=rid, base=[base], tags=list(tags), nature=nature,
                   repas="Plat" if nature == "Recette" else "", etat="À essayer" if essai else "Testée", moment=essai)


# (recette, g de protéines par part ou None)
PLATS = [
    # Habitudes
    (_r("br1", "Bruschetta au thon", "Poisson", "Rapide"), 26),
    (_r("br2", "Bruschetta au jambon", "Viande", "Rapide"), 29),
    (_r("bu", "Burger maison", "Viande", "Burger", "Rapide"), 38),
    (_r("cr", "Crêpes salées", "Œuf", "Fun", "Rapide"), None),
    (_r("fl", "Flan aux poireaux", "Œuf", "Rapide"), 12), (_r("om", "Omelette aux herbes", "Œuf", "Rapide"), 27),
    (_r("ta", "Tarte au saumon", "Poisson", "Rapide"), 28), (_r("ca", "Carbonara express", "Viande", "Rapide"), 30),
    (_r("cs", "Couscous", "Viande", "Mijoté"), 44), (_r("la", "Lasagnes", "Viande"), 35),
    (_r("cu", "Curry de pois chiches", "Végé", "Mijoté"), 26), (_r("gr", "Gratin de lentilles", "Végé", "Gratin"), 28),
    # À essayer, le soir
    (_r("e1", "Colin au citron", "Poisson", "Rapide", essai="Soir"), 40),
    (_r("e2", "Dinde minute", "Viande", "Rapide", essai="Soir"), 42),
    (_r("e3", "Œufs mimosa", "Œuf", "Rapide", essai="Soir"), 33),
    (_r("e4", "Truite aux amandes", "Poisson", "Rapide", essai="Soir"), 38),
    (_r("e5", "Roulés de jambon", "Viande", "Rapide", essai="Soir"), 31),
    (_r("q", "Quesadillas au reste de poulet", "Viande", "Rapide", essai="Soir"), 37),
    (_r("ri", "Rillettes du reste de saumon", "Poisson", "Rapide", essai="Soir"), 27),
    (_r("bo", "Bouillon-repas au poulet", "Viande", "Rapide", "Soupe", essai="Soir"), 29),
    (_r("v1", "Velouté de lentilles corail", "Végé", "Rapide", "Soupe", essai="Soir"), 23),
    (_r("v2", "Velouté de fenouil", "Végé", "Rapide", "Soupe", essai="Soir"), 4),
    # À essayer, le midi
    (_r("m1", "Rôti de dinde", "Viande", essai="Midi"), 50), (_r("m2", "Keftas au four", "Viande", essai="Midi"), 48),
    (_r("m3", "Chili", "Viande", "Mijoté", essai="Midi"), 37),
    # Jamais faite, pas choisie (l'état est mis par défaut, sans moment)
    ({**_r("x", "Salade de poulpe", "Poisson", "Rapide"), "etat": "À essayer"}, 45),
    (_r("so", SOUPE, "Légume", "Soupe"), 3),
    (_r("po", "Cuisse de poulet", "Viande", nature="Ingrédient"), 28),
    (_r("sa", "Filet de saumon", "Poisson", nature="Ingrédient"), 30),
    (_r("ha", "Haricots verts", "Légume", nature="Ingrédient"), 2),
    (_r("rz", "Riz", "Féculent", nature="Ingrédient"), 4),
]
ESSAIS = {r["nom"] for r, _g in PLATS if r["moment"]}
SOIR, MIDI = [f"{j}:soir" for j in range(1, 8)], ((1, 2), (3, 4, 5), (6,), (7,))
SEMAINES = [LUNDI + timedelta(days=7 * i) for i in range(4)]
HISTORIQUE = [_planning(LUNDI - timedelta(days=70 + 7 * i), [
    (1, "midi", "Couscous"), (3, "midi", "Lasagnes"), (5, "midi", "Curry de pois chiches"),
    (6, "midi", "Gratin de lentilles"), (1, "soir", "Burger maison"), (2, "soir", "Bruschetta au thon"),
    (3, "soir", "Bruschetta au jambon"), (4, "soir", "Omelette aux herbes"), (5, "soir", "Flan aux poireaux"),
    (6, "soir", "Crêpes salées"), (7, "soir", "Tarte au saumon")]) for i in range(3)]


@pytest.fixture
def cat():
    return Catalogue([r for r, _g in PLATS], {r["id"]: "x" for r, _g in PLATS}, {}, {r["id"]: g for r, g in PLATS})


def _proposer(cat, debut=LUNDI, poses=None, groupes=MIDI, reglages=None, **kw):
    r = reglages or habitudes.reglages_lus({})
    hab = habitudes.completer(habitudes.calculer(HISTORIQUE, cat, debut), r, cat)
    return proposer(_cases(groupes, debut, poses), hab, cat, r, **kw)


def _plat(r):
    return r["plats"][0]


def _pose(cat, nom):
    return decrire([cat.trouver(nom)], [])


@pytest.mark.parametrize("debut", SEMAINES)
def test_semaine_vide_equilibree(cat, debut):
    out = _proposer(cat, debut)
    cuisines = {k: _plat(r) for k, r in out.items() if not r["reste_de"]}
    essais = [k for k, p in cuisines.items() if p["nom"] in ESSAIS]
    assert 2 <= sum(k in SOIR for k in essais) <= 4
    # Jamais deux soirs de suite (sauf pour finir un reste), un ou deux jours de midi.
    soirs = [int(k[0]) for k in essais if k in SOIR and not out[k]["finit"]]
    assert all(b - a > 1 for a, b in zip(soirs, soirs[1:], strict=False))
    midis = sum(len(g) for g in MIDI if f"{g[0]}:midi" in essais)
    assert 1 <= midis <= MIDIS_A_ESSAYER
    assert "Salade de poulpe" not in {p["nom"] for p in cuisines.values()}
    # Un seul plat par genre.
    genres = [p["genre"] for p in cuisines.values() if p["genre"]]
    assert len(genres) == len(set(genres))
    # Un ou deux midis resservis, et assez de protéines partout où on les connaît.
    assert 1 <= sum(bool(r["reste_de"]) for r in out.values()) <= 2
    assert all(p["proteines"] is None or p["proteines"] >= PROTEINES_MIN for p in cuisines.values())
    # Midis de plusieurs jours : cuisinés en quantité.
    assert _plat(out["1:midi"])["lot"] and _plat(out["3:midi"])["lot"]
    # Soupe devant un petit plat seulement.
    assert all(p["leger"] for r in out.values() if r["entree"] for p in r["plats"])


def test_les_semaines_se_suivent_sans_se_ressembler(cat):
    """Même si la semaine d'avant n'a pas été gardée."""
    semaines = [{_plat(r)["nom"] for r in _proposer(cat, d).values() if not r["reste_de"]} for d in SEMAINES]
    for a, b in zip(semaines, semaines[1:], strict=False):
        assert len(a & b) <= 5 < len(a)   # petit catalogue : sans le tour de rôle, 8 ou 9


def test_restes_apres_un_midi_lie_deja_choisi(cat):
    out = _proposer(cat, poses={"3:midi": _pose(cat, "Couscous")})
    assert out["5:soir"]["reste_de"] == "5:midi" and _plat(out["5:soir"])["nom"] == "Couscous"
    assert out["5:soir"]["entree"] is None       # un couscous se passe de soupe


@pytest.mark.parametrize("midi,attendus", [
    ("Cuisse de poulet", {"Quesadillas au reste de poulet", "Bouillon-repas au poulet"}),
    ("Filet de saumon", {"Rillettes du reste de saumon"})])
def test_recette_de_restes_apres_son_midi(cat, midi, attendus):
    out = _proposer(cat, groupes=((3,),), poses={"3:midi": _pose(cat, midi)})
    soir = out["3:soir"]
    assert _plat(soir)["nom"] in attendus and soir["finit"] == "3:midi" and not soir["reste_de"]
    assert soir["avec"] == ""                    # midi déjà posé : rien d'autre à garder avec


def test_pas_de_recette_de_restes_sans_reste(cat):
    recettes = {"Quesadillas au reste de poulet", "Bouillon-repas au poulet", "Rillettes du reste de saumon"}
    sans = {**habitudes.reglages_lus({}), "restes": False}
    for kw in ({"poses": {"3:midi": _pose(cat, "Curry de pois chiches")}},
               {"poses": {"3:midi": _pose(cat, "Cuisse de poulet")}, "reglages": sans}):
        vues = []
        for _ in range(12):
            soir = _proposer(cat, groupes=((3,),), vues={"3:soir": vues}, **kw)["3:soir"]
            assert _plat(soir)["nom"] not in recettes
            vues.append(cle_plat(soir["id"]))


def test_soupe_riche_une_fois_par_semaine_et_gardee_a_l_ecran(cat):
    out = _proposer(cat, groupes=())
    riches = [k for k, r in out.items() if r["entree"] and r["entree"]["nom"] != SOUPE]
    assert len(riches) == 1 and out[riches[0]]["entree"]["nom"] == "Velouté de lentilles corail"   # pas le fenouil
    assert _plat(out[riches[0]])["nom"] not in ESSAIS
    affichees = {k: r["id"] for k, r in out.items()}
    assert {k: r["id"] for k, r in _proposer(cat, groupes=(), affichees=affichees).items()} == affichees


def test_recette_a_essayer_ecartee_ou_deja_faite(cat):
    r = habitudes.reglages_lus({})
    for nom in ("Colin au citron", "Velouté de lentilles corail"):
        assert habitudes.appliquer(r, {"nom": nom, "moment": "soir", "masque": True}) is None
    out = _proposer(cat, reglages=r)
    noms = {p["nom"] for x in out.values() for p in [*x["plats"], *([x["entree"]] if x["entree"] else [])]}
    assert not noms & {"Colin au citron", "Velouté de lentilles corail"}


def test_profils_du_soir():
    assert profil("Quiche sans pâte au thon")["genre"] == "tarte" and profil("Pâtes au thon")["genre"] == "pates"
    assert not profil("Carbonara")["leger"] and not profil("Burger")["leger"] and profil("Omelette")["leger"]
    assert profil("Quesadillas au reste de poulet")["cuisine_reste"] == {"poulet"}
    assert not profil("Quesadillas au poulet")["cuisine_reste"]
    assert profil("Poisson pané, pommes de terre vapeur")["feculent"] and cle("Restes") == cle("Reste flan")
