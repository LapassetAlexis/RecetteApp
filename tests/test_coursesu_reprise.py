"""Remplissage Courses U interrompu puis relancé : rien n'est ajouté deux fois.
Site toujours simulé, aucune commande ni aucun créneau."""

import asyncio
import time
from datetime import datetime, timedelta

import pytest

import app.main as main
from app.services import coursesu, coursesu_panier
from app.services import coursesu_mcp as mcp
from tests.test_coursesu import FauxSite, _attendre, _suivi

LIGNES = [{"article": f"article {i}", "pid": str(i), "quantite": 2, "libelle": f"Produit {i}"} for i in range(1, 41)]


class SiteCoupe(FauxSite):
    """Coupe après `reussis` envois ; `applique` : le site a quand même tout pris."""

    def __init__(self, reussis=1, applique=False, **kw):
        super().__init__(**kw)
        self.reussis, self.applique = reussis, applique

    async def __call__(self, outil, args=None):
        if outil == "set_cart_items" and self.reussis == 0:
            self.reussis = -1
            if self.applique:
                await super().__call__(outil, args)
            raise mcp.CoursesuIndisponible("coupure")
        self.reussis -= outil == "set_cart_items" and self.reussis > 0
        return await super().__call__(outil, args)


def _remplir(lignes=LIGNES):
    return asyncio.run(coursesu.remplir_panier(_suivi(), lignes))


@pytest.mark.parametrize("applique", [False, True])
def test_relance_apres_une_coupure(client, monkeypatch, applique):
    site = SiteCoupe(reussis=1, applique=applique, panier={"1": 1, "99": 5})
    monkeypatch.setattr(mcp, "appeler", site)
    with pytest.raises(mcp.CoursesuIndisponible):
        _remplir()
    assert site.panier["1"] == 3                      # premier lot passé
    r = _remplir()
    assert site.panier == {"1": 3, "99": 5, **{str(i): 2 for i in range(2, 41)}}
    assert len(r["deja"]) == (40 if applique else 30) and not r["echecs"]


def test_produit_retire_du_panier_avant_la_relance(client, monkeypatch):
    site = SiteCoupe(reussis=1, panier={"1": 3})
    monkeypatch.setattr(mcp, "appeler", site)
    with pytest.raises(mcp.CoursesuIndisponible):
        _remplir()
    site.panier["1"] = 0
    _remplir()
    assert site.panier["1"] == 2


def test_quantite_augmentee_a_la_main_jamais_baissee(client, monkeypatch):
    site = SiteCoupe(reussis=1)
    monkeypatch.setattr(mcp, "appeler", site)
    with pytest.raises(mcp.CoursesuIndisponible):
        _remplir()
    site.panier["1"] = 6
    _remplir()
    assert site.panier["1"] == 6


def test_page_fermee_avant_le_compte_rendu(client, monkeypatch):
    """Le panier est rempli mais personne n'a vu le compte rendu : relancer ne
    double rien. Une fois vu, redemander un produit en ajoute."""
    site = FauxSite()
    monkeypatch.setattr(mcp, "appeler", site)
    lignes = {"lignes": LIGNES[:2]}
    tid = client.post("/api/coursesu/remplir", json=lignes).json()["tache"]
    fin = time.monotonic() + 5
    while coursesu.tache(tid)["etat"] == "en_cours" and time.monotonic() < fin:
        client.get("/health")
    assert site.panier == {"1": 2, "2": 2}
    tid = client.post("/api/coursesu/remplir", json=lignes).json()["tache"]
    r = _attendre(client, tid)["resultat"]
    assert site.panier == {"1": 2, "2": 2} and [x["libelle"] for x in r["deja"]] == ["Produit 1", "Produit 2"]
    _attendre(client, client.post("/api/coursesu/remplir", json=lignes).json()["tache"])
    assert site.panier == {"1": 4, "2": 4}
    assert coursesu_panier.CLE_JOURNAL not in asyncio.run(main.db.get_app_prefs())


def test_note_perimee_ignoree(client, monkeypatch):
    site = FauxSite(panier={"1": 2})
    monkeypatch.setattr(mcp, "appeler", site)
    vieux = (datetime.now() - timedelta(days=4)).isoformat()
    asyncio.run(main.db.save_app_prefs({"placard": ["sel"],
                                        coursesu_panier.CLE_JOURNAL: {"1": {"avant": 0, "le": vieux}, "2": "x"}}))
    _remplir(LIGNES[:1])
    assert site.panier == {"1": 4}
    assert asyncio.run(main.db.get_app_prefs())["placard"] == ["sel"]


def _notes():
    return asyncio.run(main.db.get_app_prefs()).get(coursesu_panier.CLE_JOURNAL, {})


def test_note_gardee_jusqu_a_la_confirmation_de_la_page(client, monkeypatch):
    """Le serveur a envoyé le compte rendu, la page s'est fermée avant de l'afficher."""
    site = FauxSite()
    monkeypatch.setattr(mcp, "appeler", site)
    corps = {"lignes": LIGNES[:2], "confirme": True}

    def remplir():
        return _attendre(client, client.post("/api/coursesu/remplir", json=corps).json()["tache"])["resultat"]

    def confirmer(envoi):
        assert client.post("/api/coursesu/recu", json={"envoi": envoi}).json() == {"success": True}
    perdu = remplir()
    vu = remplir()
    assert site.panier == {"1": 2, "2": 2} and len(vu["deja"]) == 2
    confirmer(perdu["envoi"])          # en retard : les notes sont celles du second envoi
    assert set(_notes()) == {"1", "2"}
    confirmer(vu["envoi"])
    confirmer(vu["envoi"])
    assert _notes() == {}
    remplir()
    assert site.panier == {"1": 4, "2": 4}      # vrai nouvel achat
    confirmer(vu["envoi"])             # répétée après un autre envoi : sans effet
    confirmer("")
    assert set(_notes()) == {"1", "2"}


def test_echec_reste_note_apres_confirmation(client, monkeypatch):
    site = SiteCoupe(reussis=1)
    monkeypatch.setattr(mcp, "appeler", site)
    with pytest.raises(mcp.CoursesuIndisponible):
        _remplir()
    envoi = _notes()["1"]["envoi"]
    asyncio.run(coursesu.compte_rendu_recu(envoi))      # jamais relu : rien à confirmer
    assert len(_notes()) == 40
