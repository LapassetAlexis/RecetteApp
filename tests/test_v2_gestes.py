"""Déplacer, étirer, retirer et changer plusieurs plats (par l'API, livre inventé)."""

import pytest

from app.services import calendrier
from tests.test_v2_semaine import DU, poste, repas, semaine  # noqa: F401

MER_MIDI, MER, JEU_MIDI, JEU = "2027-01-06:midi", "2027-01-06:soir", "2027-01-07:midi", "2027-01-07:soir"
VEN_MIDI, VEN = "2027-01-08:midi", "2027-01-08:soir"


def choisi(client, cle, nom="Blanquette inventée"):
    poste(client, f"/api/repas/{cle}/choisir", {"nom": nom})


def nom(r, cle):
    return r[cle]["plats"][0]["nom"] if r[cle]["plats"] else ""


# ── Déplacer ────────────────────────────────────────────────────────────


def test_deplacer_vers_un_repas_libre(client_v2):
    choisi(client_v2, MER)
    d = poste(client_v2, f"/api/repas/{MER}/echanger", {"avec": VEN})
    r = repas()
    assert d["message"].startswith("Déplacé") and nom(r, VEN) == "Blanquette inventée" and r[VEN]["choisi"]
    assert not calendrier.prevu(r[MER])
    poste(client_v2, "/api/annuler", {"jeton": d["annuler"]})
    assert nom(repas(), MER) == "Blanquette inventée"


def test_deplacer_la_ou_personne_ne_mangeait(client_v2):
    choisi(client_v2, MER)
    for p in ("p1", "p2"):
        poste(client_v2, f"/api/repas/{VEN}/presence", {"personne": p, "la": False})
    poste(client_v2, f"/api/repas/{MER}/echanger", {"avec": VEN})
    r = repas()
    assert nom(r, VEN) and r[VEN]["personnes"] == r[MER]["personnes"]


def test_deplacer_refuse_un_reste_le_passe_et_le_vide(semaine):  # noqa: F811
    poste(semaine, f"/api/repas/{MER}/echanger", {"avec": VEN_MIDI}, 409)       # finit le plat de jeudi
    poste(semaine, f"/api/repas/{MER}/echanger", {"avec": "2027-01-03:midi"}, 409)
    poste(semaine, "/api/repas/2027-01-20:soir/echanger", {"avec": MER}, 409)
    poste(semaine, f"/api/repas/{MER}/echanger", {"avec": MER}, 400)


def test_deplacer_apres_son_reste_libere_le_reste(semaine):  # noqa: F811
    d = poste(semaine, f"/api/repas/{JEU_MIDI}/echanger", {"avec": "2027-01-09:midi"})
    assert "à revoir" in d["message"] and not calendrier.prevu(repas()[VEN_MIDI])


# ── Étirer ──────────────────────────────────────────────────────────────


def test_etirer_mercredi_sur_jeudi_midi(semaine):  # noqa: F811
    choisi(semaine, MER)
    d = poste(semaine, f"/api/repas/{MER}/etirer", {"vers": JEU_MIDI})
    r = repas()
    assert "aussi jeudi 7 midi, à la place de" in d["message"]
    assert r[JEU_MIDI]["reste_de"] == MER and r[JEU_MIDI]["duo"] and not r[JEU_MIDI]["plats"]
    assert calendrier.parts(r, MER)[0][1] == calendrier.convives(r[MER]) + calendrier.convives(r[JEU_MIDI])
    assert not calendrier.prevu(r[VEN_MIDI])            # finissait le plat remplacé
    assert "Aussi pour jeudi 7 midi" in semaine.get("/repas?du=2027-01-05").text
    # « Tout proposer autrement » n'y touche pas ; ✕ sur le deuxième repas l'enlève seul.
    poste(semaine, "/api/preparer", {**DU, "tout": True})
    r = repas()
    assert nom(r, MER) == "Blanquette inventée" and r[JEU_MIDI]["reste_de"] == MER
    poste(semaine, f"/api/repas/{JEU_MIDI}/retirer")
    r = repas()
    assert nom(r, MER) == "Blanquette inventée" and not calendrier.prevu(r[JEU_MIDI])


def test_etirer_vers_un_repas_plus_tot_le_cuisine_plus_tot(client_v2):
    choisi(client_v2, JEU)
    d = poste(client_v2, f"/api/repas/{JEU}/etirer", {"vers": MER})
    r = repas()
    assert nom(r, MER) == "Blanquette inventée" and r[JEU]["reste_de"] == MER and not r[JEU]["plats"]
    poste(client_v2, "/api/annuler", {"jeton": d["annuler"]})
    r = repas()
    assert nom(r, JEU) == "Blanquette inventée" and not calendrier.prevu(r.get(MER))


def test_etirer_deux_jours_au_plus_du_premier_au_dernier(client_v2):
    choisi(client_v2, MER)
    poste(client_v2, f"/api/repas/{MER}/etirer", {"vers": "2027-01-09:midi"}, 409)
    poste(client_v2, f"/api/repas/{MER}/etirer", {"vers": VEN})
    poste(client_v2, f"/api/repas/{MER}/etirer", {"vers": "2027-01-05:soir"}, 409)       # mardi à vendredi
    poste(client_v2, f"/api/repas/{MER}/etirer", {"vers": MER_MIDI})
    r = repas()
    assert nom(r, MER_MIDI) and r[MER]["reste_de"] == r[VEN]["reste_de"] == MER_MIDI
    poste(client_v2, f"/api/repas/{VEN}/etirer", {"vers": JEU}, 409)                     # pas de plat à lui


def test_etirer_achete_une_fois_pour_les_deux(client_v2):
    poste(client_v2, f"/api/repas/{MER}/choisir", {"id": "v07"})
    seul = calendrier.parts(repas(), MER)[0][1]
    d = poste(client_v2, f"/api/repas/{MER}/etirer", {"vers": JEU_MIDI})
    assert "se garde mal" in d["message"]               # du saumon : permis, mais dit
    r = repas()
    assert calendrier.parts(r, MER)[0][1] > seul and calendrier.suites(r, MER) == [JEU_MIDI]


def test_dimanche_etire_a_la_main_garde_ses_repas(semaine):  # noqa: F811
    poste(semaine, "/api/repas/2027-01-10:midi/etirer", {"vers": "2027-01-10:soir"})
    poste(semaine, "/api/preparer", {**DU, "tout": True})
    r = repas()
    assert r["2027-01-10:soir"]["reste_de"] == r["2027-01-11:midi"]["reste_de"] == "2027-01-10:midi"


# ── Changer plusieurs plats ─────────────────────────────────────────────


def test_changer_les_plats_coches_seulement(semaine):  # noqa: F811
    avant, cles = repas(), ["2027-01-05:soir", MER, VEN]
    d = poste(semaine, "/api/repas/changer", {**DU, "cles": cles})
    apres = repas()
    assert d["message"].startswith("3 plats changés. ") and "Changé." not in d["message"]
    assert {k for k in avant if avant[k]["plats"] != apres[k]["plats"]} == set(cles)
    ids = [p["id"] for r in apres.values() for p in r["plats"]]
    assert len(ids) == len(set(ids))
    poste(semaine, "/api/annuler", {"jeton": d["annuler"]})
    assert {k: r["plats"] for k, r in repas().items()} == {k: r["plats"] for k, r in avant.items()}


def test_changer_encore_et_encore_trouve_toujours(semaine):  # noqa: F811
    for _ in range(6):
        avant = repas()
        poste(semaine, "/api/repas/changer", {"cles": [MER, VEN]})
        apres = repas()
        assert all(apres[k]["plats"] for k in (MER, VEN))
        assert any(apres[k]["plats"] != avant[k]["plats"] for k in (MER, VEN))


@pytest.mark.parametrize(("cles", "statut"), [([], 400), ("x", 400), (["n-importe"], 400), ([VEN_MIDI], 409),
                                              (["2027-01-03:midi"], 409)])
def test_changer_refuse(semaine, cles, statut):  # noqa: F811
    poste(semaine, "/api/repas/changer", {"cles": cles}, statut)
