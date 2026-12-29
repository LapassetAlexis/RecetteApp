"""2.0 : les courses par passage et la réserve (par l'API, livre inventé)."""

import asyncio
import sys
from datetime import datetime

import pytest

from app.services import horloge, passages
from tests.test_v2_semaine import poste

P1, P2 = "2027-01-05", "2027-01-09"


def vues() -> dict:
    async def lire():
        return {p["cle"]: await passages.vue(p) for p in await sys.modules["app.main"].db.lire_passages()}
    return asyncio.run(lire())


def noms(vue) -> set[str]:
    return {a["nom"].lower() for a in vue["shop"]["articles"]}


def article(vue, nom) -> dict:
    return next(a for a in vue["shop"]["articles"] if a["nom"].lower() == nom)


@pytest.fixture
def liste(client_v2):
    """Deux soirs choisis : du colin mercredi 6, du saumon dimanche 10."""
    for jour in (P1, P2):
        poste(client_v2, "/api/passages", {"jour": jour})
    poste(client_v2, "/api/repas/2027-01-06:soir/choisir", {"id": "v06"})
    poste(client_v2, "/api/repas/2027-01-10:soir/choisir", {"id": "v07"})
    return client_v2


def test_le_sec_part_avant_le_frais_attend(liste):
    v = vues()
    assert {"dos de colin", "riz", "quinoa"} <= noms(v[P1])
    assert "pavés de saumon" in noms(v[P2]) and "pavés de saumon" not in noms(v[P1])
    assert "Mercredi" in article(v[P1], "dos de colin")["detail"] or article(v[P1], "dos de colin")["detail"]


def test_loin_des_courses_un_appoint(client_v2):
    poste(client_v2, "/api/passages", {"jour": P1})
    poste(client_v2, "/api/repas/2027-01-10:soir/choisir", {"id": "v07"})
    v = vues()
    assert "pavés de saumon" in noms(v["a2027-01-10"]) and "quinoa" in noms(v[P1])
    poste(client_v2, "/api/repas/2027-01-10:soir/retirer")
    assert "a2027-01-10" not in vues()


def test_coche_gardee_quand_un_autre_repas_change(liste):
    key = article(vues()[P1], "riz")["key"]
    poste(liste, f"/api/passages/{P1}/check", {"item": key, "checked": True})
    poste(liste, "/api/repas/2027-01-07:soir/choisir", {"id": "v18"})
    etat = liste.get(f"/api/passages/{P1}/etat").json()
    assert key in etat["checked"] and etat["version"]
    poste(liste, f"/api/passages/{P1}/check", {"item": "inconnu|x", "checked": True}, 400)
    poste(liste, "/api/passages/2030-01-01/check", {"item": key, "checked": True}, 404)


def test_achete_pas_rachete_meme_si_le_plat_change_de_jour(liste):
    poste(liste, f"/api/passages/{P1}/fait", {})
    poste(liste, "/api/repas/2027-01-07:soir/choisir", {"id": "v18"})
    poste(liste, "/api/repas/2027-01-06:soir/echanger", {"avec": "2027-01-07:soir"})
    v = vues()
    assert v[P1]["fige"]
    autres = set().union(*(noms(x) for k, x in v.items() if k != P1))
    assert "dos de colin" not in autres and "filets de truite" in autres


def test_fait_avec_ce_qui_manque(liste):
    v = vues()[P1]
    for a in v["shop"]["articles"]:
        if a["nom"].lower() != "riz":
            poste(liste, f"/api/passages/{P1}/check", {"item": a["key"], "checked": True})
    poste(liste, f"/api/passages/{P1}/fait", {"racheter": True})
    assert "riz" in {n for k, x in vues().items() if k != P1 for n in noms(x)}


def test_chaque_article_dit_pour_quel_plat(client_v2):
    poste(client_v2, "/api/repas/2027-01-06:soir/choisir", {"id": "v07"})
    page = client_v2.get("/courses").text
    assert "Saumon au four et brocolis (mer. 6)" in page


def test_article_a_la_main_masque_et_placard(liste):
    poste(liste, f"/api/passages/{P1}/extra", {"texte": "2 l lait"})
    v = vues()[P1]
    assert article(v, "lait")["qte"].replace(" ", " ") == "2 l"
    poste(liste, f"/api/passages/{P1}/article", {"key": article(v, "lait")["key"], "geste": "retirer"})
    poste(liste, f"/api/passages/{P1}/article", {"key": article(v, "riz")["key"], "geste": "masquer"})
    poste(liste, f"/api/passages/{P1}/article", {"key": article(v, "quinoa")["key"], "geste": "placard"})
    assert not {"lait", "riz", "quinoa"} & noms(vues()[P1])
    poste(liste, "/api/placard/reprendre", {"nom": "quinoa"})
    poste(liste, f"/api/passages/{P1}/article", {"key": article(v, "riz")["key"], "geste": "remettre"})
    assert {"riz", "quinoa"} <= noms(vues()[P1])
    poste(liste, f"/api/passages/{P1}/article", {"key": "x", "geste": "bizarre"}, 400)


def test_reporter_garde_les_coches(liste):
    key = article(vues()[P1], "riz")["key"]
    poste(liste, f"/api/passages/{P1}/check", {"item": key, "checked": True})
    d = poste(liste, f"/api/passages/{P1}/reporter", {"jour": "2027-01-06"})
    assert d["aller"] == "/courses?passage=2027-01-06"
    v = vues()
    assert P1 not in v and key in v["2027-01-06"]["shop"]["checked"]
    poste(liste, "/api/passages/2027-01-06/reporter", {"jour": P2}, 409)


def test_au_moins_un_jour_de_courses(client_v2):
    poste(client_v2, "/api/preparer/periode", {"du": P1, "jusqu": P2, "meme": True})
    poste(client_v2, "/api/preparer/courses", {"du": P1, "nb": 5, "jour": P1, "oui": False}, 409)


def test_passage_oublie_se_ferme_le_lendemain(liste, monkeypatch):
    monkeypatch.setattr(horloge, "maintenant", lambda: datetime(2027, 1, 6, 9))
    assert vues()[P1]["fige"]


# ── Lien public ─────────────────────────────────────────────────────────

def test_lien_public_puis_coupe(liste):
    url = poste(liste, f"/api/passages/{P1}/partager")["url"]
    assert url.startswith("/courses/") and "colin" in liste.get(url).text.lower()
    key = article(vues()[P1], "riz")["key"]
    poste(liste, f"{url}/check", {"item": key, "checked": True})
    assert key in liste.get(f"{url}/etat").json()["checked"]
    poste(liste, f"/api/passages/{P1}/partager", {"action": "revoquer"})
    assert liste.get(url).status_code == liste.get(f"{url}/etat").status_code == 404
    poste(liste, f"{url}/check", {"item": key, "checked": True}, 404)


# ── Réserve ─────────────────────────────────────────────────────────────

def test_reserve_de_depart_et_rien_achete_sans_reponse(liste):
    from app.services import reserve
    depart = asyncio.run(reserve.charger())
    assert len(depart) == 6 and not any(a["etat"] for a in depart)
    assert not any(a.get("reserve") for a in vues()[P1]["shop"]["articles"])


def test_en_rade_part_au_premier_passage_puis_se_remet(liste):
    from app.services import reserve
    oeufs = next(a["id"] for a in asyncio.run(reserve.charger()) if "uf" in a["nom"])
    poste(liste, "/api/reserve", {"id": oeufs, "etat": "rade"})
    v = vues()
    ligne = next(a for a in v[P1]["shop"]["articles"] if a.get("reserve") == oeufs)
    assert not any(a.get("reserve") for a in v[P2]["shop"]["articles"])
    poste(liste, f"/api/passages/{P1}/check", {"item": ligne["key"], "checked": True})
    poste(liste, f"/api/passages/{P1}/fait")
    assert not next(a for a in asyncio.run(reserve.charger()) if a["id"] == oeufs)["etat"]


def test_reserve_et_repas_une_seule_ligne(liste):
    poste(liste, "/api/reserve", {"nom": "Riz"})
    from app.services import reserve
    riz = next(a["id"] for a in asyncio.run(reserve.charger()) if a["nom"] == "Riz")
    poste(liste, "/api/reserve", {"id": riz, "etat": "rade"})
    lignes = [a for a in vues()[P1]["shop"]["articles"] if a["nom"].lower() == "riz"]
    assert len(lignes) == 1 and "g" in lignes[0]["qte"]
    poste(liste, "/api/reserve", {"id": riz, "retirer": True})
    poste(liste, "/api/reserve", {"id": riz, "etat": "rade"}, 404)
    poste(liste, "/api/reserve", {"nom": "   "}, 400)
