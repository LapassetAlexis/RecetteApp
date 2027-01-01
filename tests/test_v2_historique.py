"""L'historique : semaines, résumé, et qui signe les avis (livre inventé)."""

import sys
from datetime import date, datetime

import pytest

from app.services import calendrier, historique, horloge
from tests.test_v2_semaine import lance, poste

LUN, MAR, MER = "2026-12-21:soir", "2026-12-22:midi", "2026-12-23:midi"


def plat(nom: str, page_id: str = "") -> dict:
    return {**calendrier.vide(["p1", "p2"]), "plats": [{"nom": nom, "id": page_id}]}


@pytest.fixture
def passe(client_v2):
    lance(sys.modules["app.main"].db.ecrire_repas({
        LUN: plat("Saumon au four et brocolis", "v07"), MAR: plat("Chili aux haricots rouges", "v02"),
        MER: {**calendrier.vide(["p1"]), "reste_de": MAR, "duo": True},
        "2026-12-30:soir": plat("Soupe inventée")}))
    return client_v2


def avis(client, qui, valeur, cle=LUN, page_id="v07"):
    poste(client, "/api/avis", {"plat": page_id, "personne": qui, "avis": valeur, "cle": cle})


def lire() -> dict:
    return lance(historique.semaines(8))


@pytest.mark.parametrize(("lundi", "attendu"), [
    ("2026-12-07", "7 au 13 déc. 2026"), ("2026-12-28", "28 déc. au 3 janv."), ("2027-02-01", "1er au 7 févr."),
    ("2025-12-29", "29 déc. au 4 janv. 2026")])
def test_titre_court(monkeypatch, lundi, attendu):
    monkeypatch.setattr(horloge, "aujourdhui", lambda: date(2027, 1, 4))
    assert historique.titre(lundi) == attendu


def test_semaines_de_la_plus_recente_a_la_plus_ancienne(passe):
    h = lire()
    assert [s["du"] for s in h["semaines"]] == ["2026-12-28", "2026-12-21"] and not h["encore"]
    jours = h["semaines"][1]["jours"]
    assert len(jours) == 7 and jours[0]["soir"]["plats"][0]["nom"].startswith("Saumon")
    assert jours[2]["midi"] == {"plats": [], "reste": "mar. 22"}


def test_resume_et_pas_fait_barre_sans_etre_repete(passe):
    avis(passe, "p1", "adore")
    avis(passe, "p1", "pas_fait", MAR, "v02")
    r = lire()["semaines"][1]["resume"]
    assert (r["faits"], r["rates"], [(a["mot"], a["nb"]) for a in r["avis"]]) == (1, 1, [("J'adore", 1)])
    page = passe.get("/repas/historique").text
    assert "1 pas fait<" in page and "h-plat h-rate" in page and "Pas fait" not in page


def test_une_seule_personne_note_pas_de_nom(passe):
    avis(passe, "p1", "adore")
    avis(passe, "p2", "pas_fait", MAR, "v02")           # « Pas fait » n'est pas un avis
    page = passe.get("/repas/historique").text
    assert "Personne 1" not in page and "😋" in page and 'id="noms"' not in page


def test_plusieurs_personnes_le_vrai_nom_des_qu_il_est_regle(passe):
    avis(passe, "p1", "adore")
    avis(passe, "p2", "non")
    page = passe.get("/repas/historique").text
    assert "Personne 1" in page and 'id="noms"' in page
    poste(passe, "/api/foyer", {"personnes": [
        {"id": "p1", "nom": "Nom inventé A"}, {"id": "p2", "nom": "Nom inventé B"}]})
    page = passe.get("/repas/historique").text
    assert "Nom inventé A" in page and "Nom inventé B" in page
    assert "Personne 1" not in page and 'id="noms"' not in page


def test_plus_ancien(passe, monkeypatch):
    monkeypatch.setattr(historique, "PAGE", 1)
    assert "/repas/historique?n=2" in passe.get("/repas/historique?n=1").text
    monkeypatch.setattr(horloge, "maintenant", lambda: datetime(2026, 12, 20, 18))
    assert "Rien encore" in passe.get("/repas/historique").text
