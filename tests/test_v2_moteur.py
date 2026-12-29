"""2.0 : la proposition de la semaine (moteur pur, sans base ni Notion)."""

import pytest

from app.services import aliments, avis, passages
from app.services import moteur_semaine as moteur

# ── Aliments ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("nom, groupe", [
    ("Lentilles corail", "legsec"), ("pois chiches", "legsec"), ("bouillon de volaille", None), ("lait de coco", None)])
def test_groupes(nom, groupe):
    assert aliments.groupe(nom) == groupe


def test_ce_qui_se_garde():
    assert aliments.garde("épinards surgelés") >= aliments.LONGUE
    assert aliments.garde("riz") >= aliments.LONGUE
    assert aliments.garde("dos de colin") <= 2
    assert aliments.garde("sardines") >= aliments.LONGUE


def test_quantite_inconnue_jamais_un_chiffre():
    sans = aliments.contenu([{"nom": "carottes", "quantite": "", "unite": ""}], 4)
    assert sans["legumes"] is None
    assert aliments.contenu([], 4)["legumes"] is None
    avec = aliments.contenu([{"nom": "carottes", "quantite": "600", "unite": "g"}], 4)
    assert avec["legumes"] == 150


# ── Passage qui convient ────────────────────────────────────────────────

DATES = ["2027-01-05", "2027-01-09"]


@pytest.mark.parametrize("jour, tient, attendu", [
    ("2027-01-10", 99, "2027-01-05"),       # le sec part au premier passage
    ("2027-01-10", 2, "2027-01-09"),        # le frais attend le dernier
    ("2027-01-08", 2, None),                # trop loin : appoint
    ("2027-01-09", 5, "2027-01-05"),        # on achète pour le lendemain, pas le jour même
    ("2027-01-05", 2, "2027-01-05"),        # sauf s'il n'y a rien avant,
    ("2027-01-09", 2, "2027-01-09"),        # ou si le frais ne tiendrait pas
    ("2027-01-04", 99, None)])
def test_choisir_le_passage(jour, tient, attendu):
    assert passages.choisir(DATES, jour, tient) == attendu


# ── Avis ────────────────────────────────────────────────────────────────

def _ligne(date, qui, valeur, plat="p"):
    return {"date": date, "moment": "soir" if date else "", "plat": plat, "personne": qui, "avis": valeur,
            "nom": plat, "quand": date or "2027-01-01"}


def test_plat_pas_fait_ne_compte_ni_comme_avis_ni_comme_repas():
    lignes = [_ligne("2027-01-01", "p1", avis.PAS_FAIT)]
    assert not avis.par_plat(lignes).get("p")
    assert avis.non_faits(lignes) == {("2027-01-01:soir", "p")}


# ── Choix ───────────────────────────────────────────────────────────────

def test_objectifs_reduits_sur_une_periode_courte():
    assert moteur.objectifs(7) == {"poisson": 2, "gras": 1, "legsec": 2}
    court = moteur.objectifs(2)
    assert all(court[g] <= moteur.objectifs(7)[g] for g in court)


def test_message_apres_autre():
    juste = {"trop": [], "manques": []}
    assert "reste équilibrée" in moteur.message(juste, juste)
    assert "un peu plus de viande rouge" in moteur.message(juste, {**juste, "trop": ["de viande rouge"]})
    assert "Il manque un poisson" in moteur.message(juste, {**juste, "manques": ["un poisson"]})


def test_bilan_un_chiffre_incertain_n_est_jamais_compte():
    f = {"proteines": None, "legumes": None, "poisson": False, "gras": False, "legsec": True, "groupes": {}}
    b = moteur.bilan([f, None], 7)
    assert (b["proteines"], b["a_verifier"], b["legumes"], b["legumes_inconnus"]) == (0, 2, 0, 2)


@pytest.mark.parametrize("nom, frais", [
    ("pavé de saumon en cubes", True), ("cube de bouillon de poulet", False), ("tomates pelées ou concassées", False),
    ("tomates concassées", False), ("tomates", True), ("blancs de poulet", True)])
def test_garde_du_frais(nom, frais):
    from app.services.aliments import garde
    assert (garde(nom) <= 4) is frais
