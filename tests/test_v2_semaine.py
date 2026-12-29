"""2.0 : préparer la suite, changer un repas, noter (par l'API, livre inventé)."""

import asyncio
import re
import sys

import pytest

from app.services import calendrier, fiches_plats

DU = {"du": "2027-01-05", "nb": 7}                      # mardi 5 au lundi 11 janvier


def lance(coro):
    return asyncio.run(coro)


def repas() -> dict:
    return calendrier.propres(lance(sys.modules["app.main"].db.lire_repas()))


def poste(client, url, corps=None, statut=200):
    r = client.post(url, json=corps or {})
    assert r.status_code == statut, r.text
    return r.json()


@pytest.fixture
def semaine(client_v2):
    poste(client_v2, "/api/preparer", DU)
    return client_v2


def test_lire_une_page_n_ecrit_rien(client_v2):
    for url in ("/", "/repas", "/preparer", "/preparer/semaine", "/preparer/repas", "/courses", "/reglages",
                "/repas/2027-01-06:soir/fiche", "/repas/2027-01-06:soir/presence", "/repas/2027-01-06:soir/choisir"):
        assert client_v2.get(url).status_code == 200, url
    assert repas() == {}
    assert client_v2.get("/repas/n-importe-quoi/fiche").status_code == 404


def test_semaine_complete_et_equilibree(semaine):
    r, fiches = repas(), lance(fiches_plats.charger())
    prevus = [k for k in r if "2027-01-05" <= k[:10] <= "2027-01-11"]
    assert len(prevus) == 14 and all(calendrier.prevu(r[k]) for k in prevus)
    plats = {k: fiches[r[k]["plats"][0]["id"]] for k in prevus if r[k]["plats"]}
    ids = [f["id"] for f in plats.values()]
    assert len(ids) == len(set(ids))                                    # aucun plat deux fois
    # Soirs rapides, du lundi au vendredi.
    assert all(f["duree"] <= 30 for k, f in plats.items() if k.endswith("soir") and k[:10] not in
               ("2027-01-09", "2027-01-10"))
    assert sum(f["poisson"] for f in plats.values()) >= 2 and sum(f["legsec"] for f in plats.values()) >= 2
    # Une fiche sans quantités n'est jamais proposée avec un chiffre.
    assert all(f["proteines"] is None or f["proteines"] > 0 for f in plats.values())


def test_reste_du_dimanche_et_plat_de_deux_midis(semaine):
    r = repas()
    assert r["2027-01-11:midi"]["reste_de"] == "2027-01-10:midi"        # lundi midi, à égalité
    assert r["2027-01-08:midi"]["reste_de"] == "2027-01-07:midi" and r["2027-01-08:midi"]["duo"]
    # Les parts sont comptées à la source : 2 + 2.
    assert calendrier.parts(r, "2027-01-10:midi")[0][1] == 4


def test_reste_va_ou_il_y_a_du_monde(client_v2):
    for p in ("p1", "p2"):
        poste(client_v2, "/api/repas/2027-01-11:midi/presence", {"personne": p, "la": False})
    poste(client_v2, "/api/preparer", DU)
    r = repas()
    assert not calendrier.prevu(r["2027-01-11:midi"])
    assert r["2027-01-12:midi"]["reste_de"] == "2027-01-10:midi"        # mardi, dans la semaine d'après


def test_autre_ne_change_que_ce_repas_et_ne_se_repete_pas(semaine):
    avant, vus = repas(), set()
    vus.add(avant["2027-01-06:soir"]["plats"][0]["id"])
    for _ in range(3):
        d = poste(semaine, "/api/repas/2027-01-06:soir/autre", DU)
        plat = repas()["2027-01-06:soir"]["plats"][0]["id"]
        assert plat not in vus and d["annuler"] and d["message"]
        vus.add(plat)
    apres = repas()
    assert {k for k in avant if avant[k]["plats"] != apres[k]["plats"]} == {"2027-01-06:soir"}
    poste(semaine, "/api/annuler", {"jeton": d["annuler"]})
    assert repas()["2027-01-06:soir"]["plats"][0]["id"] != plat
    poste(semaine, "/api/annuler", {"jeton": "inconnu"}, 409)


def test_autre_du_dimanche_garde_le_reste(semaine):
    poste(semaine, "/api/repas/2027-01-10:midi/autre", DU)
    assert repas()["2027-01-11:midi"]["reste_de"] == "2027-01-10:midi"
    poste(semaine, "/api/repas/2027-01-11:midi/autre", DU, 409)          # un reste suit son plat


def test_tout_proposer_autrement_garde_les_choix(semaine):
    poste(semaine, "/api/repas/2027-01-06:soir/choisir", {"nom": "Raclette entre amis"})
    avant = repas()
    poste(semaine, "/api/preparer", {**DU, "tout": True})
    apres = repas()
    assert apres["2027-01-06:soir"]["plats"] == [{"nom": "Raclette entre amis", "id": ""}]
    assert apres["2027-01-05:soir"]["plats"] != avant["2027-01-05:soir"]["plats"]


def test_plat_et_ingredient_ecartes(client_v2):
    poste(client_v2, "/api/ecarter", {"genre": "ingredients", "valeur": "carottes"})
    poste(client_v2, "/api/ecarter", {"genre": "plats", "valeur": "v06"})
    poste(client_v2, "/api/preparer", DU)
    fiches = lance(fiches_plats.charger())
    ids = {p["id"] for r in repas().values() for p in r["plats"]}
    assert ids and "v06" not in ids and not any("carotte" in fiches[i]["noms_ingredients"] for i in ids)
    # Toujours choisissable à la main, et repris quand on veut.
    poste(client_v2, "/api/repas/2027-01-06:soir/choisir", {"id": "v06"})
    poste(client_v2, "/api/ecarter", {"genre": "plats", "valeur": "v06", "oui": False})
    assert "Colin" not in client_v2.get("/reglages").text


def test_pas_pour_moi_compte_seulement_si_la_personne_est_la(client_v2):
    poste(client_v2, "/api/preparer", DU)
    soir = "2027-01-06:soir"
    plat = repas()[soir]["plats"][0]["id"]
    poste(client_v2, "/api/avis", {"plat": plat, "personne": "p1", "avis": "non"})
    poste(client_v2, "/api/preparer", {**DU, "tout": True})
    ids = {p["id"] for r in repas().values() for p in r["plats"]}
    assert plat not in ids


def test_echanger_deux_repas_laisse_les_personnes(semaine):
    a, b = "2027-01-05:soir", "2027-01-06:soir"
    poste(semaine, f"/api/repas/{a}/presence", {"plus": 1})
    avant = repas()
    poste(semaine, f"/api/repas/{a}/echanger", {"avec": b})
    apres = repas()
    assert (apres[a]["plats"], apres[b]["plats"]) == (avant[b]["plats"], avant[a]["plats"])
    assert (apres[a]["invites"], apres[b]["invites"]) == (1, 0)


def test_presences_un_geste_a_la_fois(client_v2):
    url = "/api/repas/2027-01-06:soir/presence"
    poste(client_v2, url, {"personne": "p1", "la": False})
    poste(client_v2, url, {"personne": "p2", "la": False})
    poste(client_v2, url, {"plus": -1})
    assert calendrier.convives(repas()["2027-01-06:soir"]) == 0
    poste(client_v2, url, {"personne": "inconnu", "la": True}, 400)
    poste(client_v2, url, {"plus": 50}, 400)
    poste(client_v2, "/api/repas/2027-01-03:soir/presence", {"plus": 1}, 409)    # passé
    poste(client_v2, "/api/repas/xx/presence", {"plus": 1}, 404)


def test_personne_a_table_libere_le_repas(semaine):
    for p in ("p1", "p2"):
        poste(semaine, "/api/repas/2027-01-10:midi/presence", {"personne": p, "la": False})
    r = repas()
    assert not calendrier.prevu(r["2027-01-10:midi"]) and not calendrier.prevu(r["2027-01-11:midi"])


def test_semaine_habituelle(client_v2):
    poste(client_v2, "/api/repas/2027-01-06:midi/presence", {"personne": "p1", "la": False})
    poste(client_v2, "/api/preparer/courses", {**DU, "jour": "2027-01-06", "oui": True})
    poste(client_v2, "/api/preparer/habitude", DU)
    page = client_v2.get("/preparer/semaine?du=2027-01-12&nb=7").text
    assert '<output id="nb-2027-01-13-midi">1</output>' in page and '<output id="nb-2027-01-13-soir">2</output>' in page
    assert "3 fois les courses" in page


# ── Avis ────────────────────────────────────────────────────────────────

def _hier(client):
    db = sys.modules["app.main"].db
    r = calendrier.vide(["p1", "p2"])
    r["plats"] = [{"nom": "Colin au citron et épinards", "id": "v06"}]
    lance(db.ecrire_repas({"2027-01-03:soir": r}))


def test_avis_en_un_geste(client_v2):
    _hier(client_v2)
    corps = {"plat": "v06", "cle": "2027-01-03:soir", "personne": "p1", "avis": "adore"}
    assert "1 plat à noter" in client_v2.get("/preparer/avis?qui=p1").text
    poste(client_v2, "/api/avis", corps)
    assert "Tout est noté" in client_v2.get("/preparer/avis?qui=p1").text
    assert "1 plat à noter" in client_v2.get("/preparer/avis?qui=p2").text
    poste(client_v2, "/api/avis", {**corps, "avis": ""})                 # retiré
    assert "1 plat à noter" in client_v2.get("/preparer/avis?qui=p1").text


def test_avis_refuses(client_v2):
    base = {"plat": "v06", "personne": "p1", "avis": "adore"}
    poste(client_v2, "/api/avis", {**base, "avis": "bof"}, 400)
    poste(client_v2, "/api/avis", {**base, "personne": "x"}, 404)
    poste(client_v2, "/api/avis", {**base, "avis": "pas_fait"}, 400)     # se dit d'un repas
    poste(client_v2, "/api/avis", {**base, "cle": "2027-01-06:soir"}, 409)   # pas encore mangé


# ── Foyer ───────────────────────────────────────────────────────────────

def test_personne_retiree_garde_ses_avis(client_v2):
    _hier(client_v2)
    poste(client_v2, "/api/avis", {"plat": "v06", "cle": "2027-01-03:soir", "personne": "p2", "avis": "non"})
    poste(client_v2, "/api/foyer", {"personnes": [{"id": "p1", "nom": "Personne A"}]})
    assert "Personne A" in client_v2.get("/reglages").text
    assert len(lance(sys.modules["app.main"].db.lire_avis())) == 1
    poste(client_v2, "/api/foyer", {"personnes": []}, 400)
    poste(client_v2, "/api/foyer", {"jour": 9, "oui": True}, 400)


# ── Notion en panne ─────────────────────────────────────────────────────

def test_notion_en_panne_les_repas_restent(semaine, monkeypatch):
    import httpx

    async def ko(*_a, **_k):
        raise httpx.ConnectError("boum")
    monkeypatch.setattr(sys.modules["app.main"].notion, "get_all_recipes", ko)
    for url in ("/", "/repas", "/preparer/repas", "/courses", "/preparer/semaine"):
        assert semaine.get(url).status_code == 200, url
    assert "Notion ne répond pas" in semaine.get("/repas").text
    poste(semaine, "/api/repas/2027-01-06:soir/autre", DU, 502)


# ── D'une course à l'autre ──────────────────────────────────────────────

def test_compteur_le_foyer_puis_les_invites(client_v2):
    cle = "2027-01-06:soir"
    vus = []
    for plus in (1, 1, -1, -1, -1, -1, -1, 1, 1, 1):
        poste(client_v2, f"/api/repas/{cle}/presence", {"plus": plus})
        r = repas()[cle]
        vus.append((r["personnes"], r["invites"]))
    p1, tous = ["p1"], ["p1", "p2"]
    assert vus == [(tous, 1), (tous, 2), (tous, 1), (tous, 0), (p1, 0), ([], 0), ([], 0), (p1, 0), (tous, 0), (tous, 1)]


def courses() -> list[str]:
    return [p["date"] for p in lance(sys.modules["app.main"].db.lire_passages()) if not p["appoint"]]


def _jours(page: str) -> list[str]:
    return re.findall(r'id="pan-([-0-9]+)"', page)


def test_courses_pour_le_lendemain(client_v2):
    """Courses le mardi 5 et le vendredi 8 : repas du mercredi 6 au vendredi 8 compris."""
    url = "/api/preparer/periode"
    page = client_v2.get(poste(client_v2, url, {"du": "2027-01-05", "jusqu": "2027-01-08"})["aller"]).text
    assert page.index('id="periode"') < page.index("Combien à table")
    assert _jours(page) == ["2027-01-06", "2027-01-07", "2027-01-08"]
    assert "tout pour ces jours-là" in page and "fois les courses" not in page       # une seule liste
    assert 'name="du" value="2027-01-05"' in page and 'name="jusqu" value="2027-01-08"' in page
    assert 'name="meme">' in page
    for faux in ("2027-01-01", "2027-01-05", "n-importe", "2028-01-01"):
        poste(client_v2, url, {"du": "2027-01-05", "jusqu": faux}, 400)
    # Tout est acheté le 5, même le soir du 8 ; la suite part du 8, pour le 9.
    poste(client_v2, "/api/preparer", {"du": "2027-01-06", "nb": 3})
    assert courses() == ["2027-01-05"]
    page = client_v2.get("/preparer/semaine").text
    assert 'name="du" value="2027-01-08"' in page and _jours(page)[0] == "2027-01-09"


def test_courses_du_jour_glissent_a_demain(client_v2):
    """Prévues aujourd'hui, faites demain pour les repas de demain."""
    poste(client_v2, "/api/passages", {"jour": "2027-01-04"})
    poste(client_v2, "/api/passages/2027-01-04/extra", {"texte": "piles"})
    demain = {"du": "2027-01-05", "jusqu": "2027-01-07", "meme": True}
    aller = poste(client_v2, "/api/preparer/periode", demain)["aller"]
    page = client_v2.get(aller).text
    assert _jours(page) == ["2027-01-05", "2027-01-06", "2027-01-07"] and 'name="meme" checked' in page
    assert courses() == ["2027-01-05"]                                  # pas de doublon la veille
    poste(client_v2, "/api/preparer", {"du": "2027-01-05", "nb": 3})
    assert courses() == ["2027-01-05"] and "iles" in client_v2.get("/courses").text
    assert not [p for p in lance(sys.modules["app.main"].db.lire_passages()) if p["appoint"]]


def test_courses_habituelles_bornent_la_suite(client_v2):
    for jour in (1, 4):                                                 # mardi et vendredi
        poste(client_v2, "/api/foyer", {"jour": jour, "oui": True})
    for du, attendu in (("2027-01-06", ("2027-01-05", "2027-01-08")), ("2027-01-09", ("2027-01-08", "2027-01-12"))):
        page = client_v2.get(f"/preparer/semaine?du={du}").text
        assert (f'name="du" value="{attendu[0]}"' in page) and (f'name="jusqu" value="{attendu[1]}"' in page)


def test_choisir_la_date_deplace_les_courses(client_v2):
    poste(client_v2, "/api/preparer", DU)
    assert courses() == ["2027-01-04", "2027-01-08"]
    poste(client_v2, "/api/preparer/periode", {"du": "2027-01-07", "jusqu": "2027-01-11"})
    assert courses() == ["2027-01-04", "2027-01-07"]                     # le 8 vient au 7
    poste(client_v2, "/api/preparer/courses", {"du": "2027-01-08", "nb": 4, "jour": "2027-01-10", "oui": True})
    poste(client_v2, "/api/preparer/periode", {"du": "2027-01-07", "jusqu": "2027-01-11"})
    assert courses() == ["2027-01-04", "2027-01-07", "2027-01-10"]       # un jour ajouté reste


def test_habitude_d_une_portion_garde_les_autres_jours(client_v2):
    for du, nb in (("2027-01-06", 3), ("2027-01-09", 4)):               # mardi, vendredi, mardi
        poste(client_v2, "/api/preparer/habitude", {"du": du, "nb": nb})
    from app.services import foyer
    assert lance(foyer.charger())["courses"] == [1, 4]


def test_deux_portions_font_une_semaine_equilibree(client_v2):
    poste(client_v2, "/api/preparer", {"du": "2027-01-05", "nb": 3})
    assert max(k[:10] for k, r in repas().items() if r["plats"]) == "2027-01-07"
    poste(client_v2, "/api/preparer", {"du": "2027-01-08", "nb": 4})
    r, fiches = repas(), lance(fiches_plats.charger())
    ids = [x["plats"][0]["id"] for x in r.values() if x["plats"]]
    assert len(ids) == len(set(ids))
    assert sum(fiches[i]["poisson"] for i in ids) >= 2 and sum(fiches[i]["legsec"] for i in ids) >= 2
    assert "Sur 7 jours" in client_v2.get("/preparer/repas?du=2027-01-08&nb=4").text
    assert courses() == ["2027-01-04", "2027-01-07"]
