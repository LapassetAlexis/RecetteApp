"""Accueil « Aujourd'hui » : repas du jour et de demain, courses restantes,
suite à planifier ; anciens liens du constructeur ; semaine terminée."""

import asyncio
import json
from datetime import date, timedelta

import pytest

from app import main
from app.services.accueil import date_longue, jour_vue, suite_a_prevoir


def _plat(jour, moment, nom, rid="p1", **kw):
    return {"jour": jour, "moment": moment, "nom_recette": nom, "notion_id": rid, "persons": 3, **kw}


def _creer(debut: date, plats=(), nb=7, valide=True, **data) -> int:
    async def go():
        corps = {"plats": list(plats), "nb_jours": nb, **data}
        pid = await main.db.save_planning(debut.isoformat(), "", 3, "", json.dumps(corps), [])
        if valide:
            await main.db.mark_planning_valid(pid)
        return pid
    return asyncio.run(go())


def test_date_longue():
    assert date_longue(date(2026, 12, 25)) == "Vendredi 25 décembre"
    assert date_longue(date(2027, 1, 1)) == "Vendredi 1er janvier"


def test_jour_vue_hors_periode_et_absent():
    data = {"plats": [_plat(2, "soir", "Curry")], "off_meals": ["2:midi"]}
    lundi = date(2026, 12, 21)
    v = jour_vue(data, lundi, 7, date(2026, 12, 22))
    assert v["midi"]["absent"] and not v["soir"]["vide"]
    assert jour_vue(data, lundi, 3, date(2026, 12, 24)) is None
    assert jour_vue(data, lundi, 3, date(2026, 12, 20)) is None


@pytest.mark.parametrize("fin, attendu", [(0, 1), (1, 2), (2, None)])
def test_suite_a_prevoir_dans_les_deux_jours(fin, attendu):
    t = date(2026, 12, 25)
    periodes = [(t - timedelta(days=3), t + timedelta(days=fin))]
    assert suite_a_prevoir(periodes, t) == (t + timedelta(days=attendu) if attendu else None)


def test_suite_deja_planifiee_ou_aucune_semaine():
    t = date(2026, 12, 25)
    deux = [(t, t), (t + timedelta(days=1), t + timedelta(days=7))]
    assert suite_a_prevoir(deux, t) is None
    assert suite_a_prevoir([], t) is None


def test_accueil_ce_soir_en_un_geste(client, aujourdhui):
    pid = _creer(aujourdhui - timedelta(days=1), [
        _plat(2, "soir", "Curry de lentilles", "c1",
              accompagnements=[{"nom_recette": "Riz", "notion_id": "r1"}]),
        _plat(3, "soir", "Quiche", "q1")])
    html = client.get("/").text
    assert 'href="/recette/c1/cuisine?portions=3&amp;avec=r1:3"' in html   # le riz du repas suit
    assert "Curry de lentilles" in html and 'href="/recette/r1?portions=3"' in html
    assert "Quiche" in html                                   # demain
    assert f"/planning/{pid}?ajouter=2:midi" in html          # rien ce midi : un choix direct
    assert f"/planning/{pid}?changer=2:soir" in html
    assert 'id="grid"' not in html                            # plus le constructeur


def test_accueil_sans_semaine_propose_le_brouillon(client, aujourdhui):
    html = client.get("/").text
    assert "Aucune semaine n&#39;est prévue" in html or "Aucune semaine n'est prévue" in html
    assert 'href="/planifier"' in html and "Reprendre le brouillon" not in html
    pid = _creer(aujourdhui, valide=False)
    html = client.get("/").text
    assert f'href="/planning/{pid}">Reprendre le brouillon' in html


def test_accueil_restes_rien_a_cuisiner(client, aujourdhui):
    _creer(aujourdhui, [_plat(1, "soir", "Restes de curry", "", reste_de="1:midi"), _plat(1, "midi", "Curry", "c1")])
    html = client.get("/").text
    assert "Rien à cuisiner" in html


def test_anciens_liens_du_constructeur(client):
    r = client.get("/?draft=4&saved=1", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/planifier?draft=4&saved=1"
    r = client.get("/?planning=7", follow_redirects=False)
    assert r.headers["location"] == "/planifier?planning=7"


def test_planifier_a_partir_d_une_date(client):
    assert 'value="2027-01-04"' in client.get("/planifier?du=2027-01-04").text
    assert client.get("/planifier?du=nimporte").status_code == 200


def test_semaine_terminee_le_dit(client, aujourdhui):
    vieille = _creer(aujourdhui - timedelta(days=20), [_plat(1, "soir", "Curry")])
    assert 'id="semaine-finie"' in client.get(f"/planning/{vieille}").text
    actuelle = _creer(aujourdhui, [_plat(1, "soir", "Curry")])
    assert 'id="semaine-finie"' not in client.get(f"/planning/{actuelle}").text
    assert 'id="semaine-finie"' not in client.get(f"/planning/{vieille}").text   # ouverte depuis l'historique
