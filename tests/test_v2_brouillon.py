"""Brouillon (hors des courses jusqu'à « Ça nous va ») et historique."""

import sys
from datetime import datetime

import pytest

from app.services import calendrier, horloge
from tests.test_v2_semaine import DU, lance, poste, repas

MER = "2027-01-06:soir"


def articles() -> int:
    return sum(len(p["data"].get("liste_courses") or []) for p in lance(sys.modules["app.main"].db.lire_passages("")))


def geste(client, nom, statut=200):
    return poste(client, "/api/preparer/brouillon", {**DU, "geste": nom}, statut)


@pytest.fixture
def brouillon(client_v2):
    poste(client_v2, "/api/preparer", {**DU, "brouillon": True})
    return client_v2


def test_un_brouillon_n_est_pas_dans_les_courses(brouillon):
    assert repas()[MER]["plats"] and articles() == 0
    for url in ("/", "/repas", "/courses"):
        assert 'id="brouillon"' in brouillon.get(url).text, url
    r = brouillon.get("/preparer", follow_redirects=False)
    assert r.headers["location"] == "/preparer/repas?du=2027-01-05&nb=7"
    avant = {k: r["plats"] for k, r in repas().items()}
    assert "les courses suivent" in geste(brouillon, "valider")["message"]
    assert articles() > 0 and {k: r["plats"] for k, r in repas().items()} == avant
    assert 'id="brouillon"' not in brouillon.get("/").text
    # Et retour : la liste se vide, les plats restent.
    geste(brouillon, "garder")
    assert articles() == 0 and {k: r["plats"] for k, r in repas().items()} == avant


def test_les_gestes_sur_un_brouillon_ne_parlent_pas_des_courses(brouillon):
    d = poste(brouillon, f"/api/repas/{MER}/choisir", {"nom": "Raclette entre amis"})
    assert d["message"] == "Raclette entre amis : c'est noté."
    assert "courses" not in poste(brouillon, f"/api/repas/{MER}/autre", DU)["message"]
    assert "courses" not in poste(brouillon, f"/api/repas/{MER}/etirer", {"vers": "2027-01-07:midi"})["message"]
    assert poste(brouillon, f"/api/repas/{MER}/retirer")["message"] == "Retiré."
    d = poste(brouillon, "/api/prevoir", {"id": "v07", "jour": "2027-01-06", "moment": "soir"})
    assert d["message"].endswith("C'est dans ton brouillon.") and articles() == 0


def test_un_plat_deja_valide_reste_valide(client_v2):
    poste(client_v2, "/api/repas/2027-01-06:soir/choisir", {"id": "v07"})
    poste(client_v2, "/api/preparer", {**DU, "brouillon": True})
    r, avant = repas(), articles()
    assert not r[MER]["brouillon"] and r["2027-01-05:soir"]["brouillon"] and avant > 0
    d = geste(client_v2, "jeter")
    r = repas()
    assert r[MER]["plats"] and [k for k in r if calendrier.prevu(r[k])] == [MER] and articles() == avant
    poste(client_v2, "/api/annuler", {"jeton": d["annuler"]})
    assert repas()["2027-01-05:soir"]["plats"] and repas()["2027-01-05:soir"]["brouillon"]


def test_annee_d_une_semaine_a_cheval(client_v2):
    db = sys.modules["app.main"].db
    r = {**calendrier.vide(["p1"]), "plats": [{"nom": "Soupe inventée", "id": ""}]}
    lance(db.ecrire_repas({"2026-12-30:soir": r}))
    assert "28 déc. au 3 janv.</h2>" in client_v2.get("/repas/historique").text


def test_geste_inconnu(client_v2):
    geste(client_v2, "autre", 400)


def test_historique_et_brouillon_jamais_valide(client_v2, monkeypatch):
    poste(client_v2, "/api/repas/2027-01-05:soir/choisir", {"id": "v07"})
    poste(client_v2, "/api/preparer", {"du": "2027-01-06", "nb": 1, "brouillon": True})
    assert "Rien encore" in client_v2.get("/repas/historique").text
    monkeypatch.setattr(horloge, "maintenant", lambda: datetime(2027, 1, 13, 18))
    poste(client_v2, "/api/avis", {"plat": "v07", "personne": "p1", "avis": "adore", "cle": "2027-01-05:soir"})
    page = client_v2.get("/repas/historique").text
    assert 'data-semaine="2027-01-04"' in page and "Saumon au four" in page
    attendus = sum(len(x["plats"]) for x in repas().values() if x.get("brouillon"))
    assert attendus and f"{attendus} jamais validé" in page and 'id="plus-ancien"' not in page
    assert list(lance(calendrier.usage())) == ["v07"]       # le brouillon ne compte pas comme mangé
    assert 'id="brouillon"' not in client_v2.get("/").text
