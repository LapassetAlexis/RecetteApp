"""2.1 : « Préciser les fiches », portion de chacun, basiques, rapidité."""

import asyncio
import json
import sys

import pytest

from app.services import corrections, foyer
from tests.test_v2_courses import article, noms, vues
from tests.test_v2_semaine import poste

P1 = "2027-01-05"
RECETTE = {"id": "x", "nom": "Plat", "base_servings": 4}


def _brute(*ings, parts=4):
    return {"notion_id": "x", "base_servings": parts,
            "ingredients": json.dumps([{"nom": n, "quantite": q, "unite": u} for n, q, u in ings])}


def _suite(brute, *reponses):
    """Répond aux questions dans l'ordre ; renvoie (corrections, questions restantes)."""
    c = None
    for r in reponses:
        c = corrections.repondre(brute, c, corrections.questions(RECETTE, brute, c)[0], r)
        assert c is not None
    return c, corrections.questions(RECETTE, brute, c)


def test_une_question_a_la_fois_la_plus_utile_d_abord():
    brute = _brute(("poulet", "2", "kg"), ("dinde", "", ""), ("zorglub", "1", ""), ("haricots rouges", "400", "g"))
    assert [q["genre"] for q in corrections.questions(RECETTE, brute, None)] == ["parts", "poids", "aliment", "sec"]
    c, reste = _suite(brute, "10", "300", "fromage", "100", "sec")     # du fromage, mais combien ?
    assert not reste
    ligne = corrections.corriger(brute, c)
    ings = {i["nom"]: i for i in json.loads(ligne["ingredients"])}
    assert ligne["base_servings"] == 10 and (ings["dinde"]["quantite"], ings["dinde"]["unite"]) == ("300", "g")
    assert ings["zorglub"]["comme"] == "fromage" and ings["zorglub"]["quantite"] == "100"
    assert ings["haricots rouges"]["facteur"] == corrections.SEC_EN_CUIT
    assert len(corrections.resume(c, brute)) == 5
    assert brute["base_servings"] == 4 and "300" not in brute["ingredients"]      # la fiche ne bouge pas


def test_je_ne_sais_pas_ne_revient_pas():
    c, reste = _suite(_brute(("dinde", "", "")), "")
    assert not reste and corrections.corriger(_brute(("dinde", "", "")), c) == _brute(("dinde", "", ""))


def test_fiche_modifiee_ensuite_la_correction_tombe():
    c, _ = _suite(_brute(("dinde", "", "")), "300")
    neuve = _brute(("dinde", "2", "kg"))
    assert corrections.corriger(neuve, c)["ingredients"] == neuve["ingredients"]


@pytest.mark.parametrize("ing, valeur", [
    (("dinde", "", ""), "beaucoup"), (("dinde", "", ""), "0"), (("dinde", "", ""), "99999"),
    (("zorglub", "1", ""), "zorglub"), (("haricots rouges", "400", "g"), "peut-être")])
def test_reponses_refusees(ing, valeur):
    brute = _brute(ing)
    assert corrections.repondre(brute, None, corrections.questions(RECETTE, brute, None)[0], valeur) is None


def test_preciser_change_les_proteines_et_les_courses_sans_toucher_la_fiche(client_v2):
    db = sys.modules["app.main"].db
    poste(client_v2, "/api/passages", {"jour": P1})
    poste(client_v2, "/api/repas/2027-01-06:midi/choisir", {"id": "v21"})
    avant = asyncio.run(db.get_enriched("v21"))
    page = client_v2.get("/corriger").text
    assert "Tajine sans quantités" in page and "quel poids" in page         # le plat au menu d'abord
    r = poste(client_v2, "/api/corriger", {"plat": "v21", "question": "poids:agneau", "valeur": "800"})
    assert "g de protéines par part" in r["message"]
    a = next(a for v in vues().values() for a in v["shop"]["articles"] if a["nom"] == "agneau")
    assert a["qte"] == "400 g"                      # deux personnes sur quatre parts
    assert asyncio.run(db.get_enriched("v21")) == avant
    assert "agneau : 800 g" in client_v2.get("/corriger?plat=v21").text
    poste(client_v2, "/api/corriger", {"plat": "v21", "oublier": True})
    assert asyncio.run(db.lire_corrections()) == {}


def test_corriger_refuse_l_inconnu(client_v2):
    assert client_v2.get("/corriger?plat=nulle-part").status_code == 404
    for corps in ({}, {"plat": "v21", "question": "poids:rien", "valeur": "3"}, {"plat": "zz", "question": "parts"}):
        assert client_v2.post("/api/corriger", json=corps).status_code == 400


def test_corrections_dans_la_sauvegarde(client_v2):
    from app.services import backup
    db = sys.modules["app.main"].db
    asyncio.run(db.ecrire_corrections("v21", {"parts": {"de": 4, "a": 6}}))
    sauvegarde = json.loads(json.dumps(asyncio.run(backup.export_all(db))))
    asyncio.run(db.ecrire_corrections("v21", None))
    asyncio.run(backup.import_all(db, sauvegarde, "replace"))
    assert asyncio.run(db.lire_corrections()) == {"v21": {"parts": {"de": 4, "a": 6}}}


# ── Portions ────────────────────────────────────────────────────────────


def _personnes(client, *portions):
    poste(client, "/api/foyer", {"personnes": [{"id": f"p{i}", "nom": f"Personne {i}", "portion": p}
                                               for i, p in enumerate(portions, 1)]})


def test_portion_change_les_achats_et_les_proteines_de_chacun(client_v2):
    poste(client_v2, "/api/passages", {"jour": P1})
    poste(client_v2, "/api/repas/2027-01-06:soir/choisir", {"id": "v06"})
    assert article(vues()[P1], "dos de colin")["qte"] == "300 g"
    assert "environ" not in client_v2.get("/repas/2027-01-06:soir/fiche").text
    _personnes(client_v2, "2", "1")
    assert article(vues()[P1], "dos de colin")["qte"] == "450 g"
    feuille = client_v2.get("/repas/2027-01-06:soir/fiche").text
    assert 'id="chacun"' in feuille and "portions=3" in feuille


def test_portion_gardee_par_les_autres_reglages(client_v2):
    _personnes(client_v2, "1.5", "7")
    poste(client_v2, "/api/foyer", {"jour": 2, "oui": True})
    poste(client_v2, "/api/foyer", {"personnes": [{"id": "p1", "nom": "Renommée"}, {"id": "p2", "nom": "Personne 2"}]})
    assert foyer.portions(asyncio.run(foyer.charger())) == {"p1": 1.5, "p2": 1}     # 7 : refusé


# ── Basiques ────────────────────────────────────────────────────────────


@pytest.fixture
def avec_basiques(client_v2):
    db = sys.modules["app.main"].db
    ings = [{"nom": n, "quantite": q, "unite": u} for n, q, u in (
        ("dos de colin", "600", "g"), ("huile d'olive", "2", "c. à s."), ("paprika", "", ""))]
    asyncio.run(db.save_enriched("v06", "Colin", ingredients=json.dumps(ings)))
    for jour in (P1, "2027-01-09"):
        poste(client_v2, "/api/passages", {"jour": jour})
    poste(client_v2, "/api/repas/2027-01-06:soir/choisir", {"id": "v06"})
    return client_v2


def _geste(client, vue, nom, geste):
    a = next(a for a in vue["shop"]["articles"] + vue["shop"]["basiques"] if a["nom"] == nom)
    poste(client, f"/api/passages/{vue['cle']}/article", {"key": a["key"], "geste": geste})


def test_basiques_replies_hors_du_compte(avec_basiques):
    v = vues()[P1]
    assert noms(v) == {"dos de colin"} and v["nb"] == 1
    assert [a["nom"] for a in v["shop"]["basiques"]] == ["huile d'olive", "paprika"]
    assert "À vérifier chez toi (2)" in avec_basiques.get("/courses").text
    _geste(avec_basiques, v, "paprika", "demander")
    assert noms(vues()[P1]) == {"dos de colin", "paprika"}
    _geste(avec_basiques, vues()[P1], "paprika", "suffit")
    assert noms(vues()[P1]) == {"dos de colin"}


def test_basique_demande_et_pas_trouve_revient(avec_basiques):
    poste(avec_basiques, "/api/repas/2027-01-10:soir/choisir", {"id": "v06"})
    poste(avec_basiques, "/api/repas/2027-01-06:soir/retirer")
    poste(avec_basiques, "/api/repas/2027-01-06:soir/choisir", {"id": "v06"})
    _geste(avec_basiques, vues()[P1], "paprika", "demander")
    poste(avec_basiques, f"/api/passages/{P1}/fait", {"racheter": True})
    suite = vues()["2027-01-09"]
    assert "paprika" in noms(suite) and "huile d'olive" not in noms(suite)


# ── Rapidité ────────────────────────────────────────────────────────────


def test_autre_ne_relit_ni_ne_recalcule_le_livre(client_v2, monkeypatch):
    """Un geste ne doit pas attendre Notion ni refaire toutes les fiches."""
    from app.services import fiches_plats
    faits = []
    vrai = fiches_plats._calculer
    monkeypatch.setattr(fiches_plats, "_calculer", lambda *a: faits.append(1) or vrai(*a))
    monkeypatch.setattr(fiches_plats, "_lues", None)
    for _ in range(3):
        poste(client_v2, "/api/repas/2027-01-06:soir/autre")
        client_v2.get("/repas")
    assert len(faits) == 1
    poste(client_v2, "/api/corriger", {"plat": "v21", "question": "poids:agneau", "valeur": "800"})
    assert len(faits) == 2


def test_livre_servi_tout_de_suite_puis_relu(monkeypatch):
    from app.notion_client import CACHE_TTL, NotionClient
    c = NotionClient()
    lectures = []

    async def lire():
        lectures.append(1)
        if len(lectures) == 3:
            raise OSError("panne")
        return [{"id": str(len(lectures))}]

    monkeypatch.setattr(c, "_fetch_all_recipes", lire)

    async def parcours():
        assert (await c.livre())[0]["id"] == "1"
        c._cache_ts -= CACHE_TTL + 1
        assert (await c.livre())[0]["id"] == "1"        # rendu sans attendre
        await c._relecture
        assert (await c.livre())[0]["id"] == "2"
        c._cache_ts -= CACHE_TTL + 1
        await c.livre()
        await c._relecture
        assert (await c.livre())[0]["id"] == "2"        # Notion en panne : on garde

    asyncio.run(parcours())

