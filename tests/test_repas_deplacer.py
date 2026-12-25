"""Corriger une semaine : déplacer, échanger, retirer un repas, annuler."""

import json

import pytest

from app.services.repas_deplacer import deplacer, empreinte

PLANNING = {"nb_personnes": 3}


def _plat(jour, moment, nom, persons=3, **k):
    return {"jour": jour, "moment": moment, "nom_recette": nom, "notion_id": "", "persons": persons, **k}


def _noms(data):
    return {f"{p['jour']}:{p['moment']}": p["nom_recette"] for p in data["plats"]}


def _aller(de, vers):
    f = lambda v: {"jour": int(v[0]), "moment": v[2:]}  # noqa: E731
    return {"de": f(de), "vers": f(vers)}


def test_deplacer_vers_une_case_libre_garde_la_semaine_entiere():
    data = {"plats": [_plat(1, "midi", "Quiche"), _plat(3, "soir", "Curry")], "off_meals": ["2:soir"]}
    assert deplacer(PLANNING, data, _aller("3:soir", "2:soir")) is None
    assert _noms(data) == {"1:midi": "Quiche", "2:soir": "Curry"}
    assert data["off_meals"] == [] and data["nb_jours"] == 3


def test_case_prise_les_repas_s_echangent_avec_tous_leurs_plats():
    data = {"plats": [_plat(1, "soir", "Pizza A", 2, convives=3), _plat(1, "soir", "Pizza B", 2, convives=3),
                      _plat(2, "midi", "Soupe")]}
    assert deplacer(PLANNING, data, _aller("1:soir", "2:midi")) is None
    assert [(p["jour"], p["moment"], p["nom_recette"]) for p in data["plats"]] == [
        (1, "soir", "Soupe"), (2, "midi", "Pizza A"), (2, "midi", "Pizza B")]


def test_convives_du_jour_mais_les_invites_suivent_le_repas():
    data = {"plats": [_plat(1, "soir", "Curry", 3), _plat(1, "midi", "Raclette", 8)], "per_day": "3,2,3,3,3,3,3"}
    deplacer(PLANNING, data, _aller("1:soir", "2:soir"))
    deplacer(PLANNING, data, _aller("1:midi", "2:midi"))
    assert {p["nom_recette"]: p["persons"] for p in data["plats"]} == {"Curry": 2, "Raclette": 8}


def test_les_restes_suivent_le_repas_deplace():
    data = {"plats": [_plat(1, "midi", "Couscous"), _plat(4, "soir", "Restes de Couscous", reste_de="1:midi")]}
    deplacer(PLANNING, data, _aller("1:midi", "2:soir"))
    assert data["plats"][1]["reste_de"] == "2:soir"


@pytest.mark.parametrize("body", [
    {}, _aller("1:midi", "1:midi"), {"de": {"jour": 9, "moment": "midi"}, "vers": {"jour": 1, "moment": "soir"}},
    _aller("5:midi", "1:soir"), {"de": "1:midi", "vers": None}])
def test_deplacement_impossible_ne_change_rien(body):
    data = {"plats": [_plat(1, "midi", "Quiche")]}
    assert deplacer(PLANNING, data, body)
    assert _noms(data) == {"1:midi": "Quiche"}


def test_empreinte_ignore_les_details_de_la_fiche():
    a = {"plats": [_plat(1, "midi", "Quiche")]}
    assert empreinte(a) == empreinte({"plats": [_plat(1, "midi", "Quiche", tags=["rapide"])]})
    assert empreinte(a) != empreinte({"plats": [_plat(1, "midi", "Quiche", 4)]})


# ── Par HTTP ────────────────────────────────────────────────────────────

@pytest.fixture
def semaine(client, monkeypatch):
    from app.deps import db, notion

    async def recettes():
        return []
    monkeypatch.setattr(notion, "get_all_recipes", recettes)
    data = {"plats": [_plat(1, "midi", "Quiche"), _plat(2, "soir", "Curry")], "nb_jours": 7, "liste_courses": [],
            "extras": [], "courses_checked": []}
    import asyncio
    pid = asyncio.run(db.save_planning(week_start="2027-03-01", saison="", nb_personnes=3, ingredients_force="",
                                       data_json=json.dumps(data), recipes=[]))

    def lire():
        return json.loads(asyncio.run(db.get_planning_with_recipes(pid))["data_json"])
    return pid, lire


def test_retirer_un_repas_puis_annuler(client, semaine):
    pid, lire = semaine
    r = client.post(f"/api/planning/{pid}/meals", json={"slots": [{"jour": 1, "moment": "midi"}], "action": "vider"})
    assert r.status_code == 200 and _noms(lire()) == {"2:soir": "Curry"} and lire()["nb_jours"] == 7
    r = client.post(f"/api/planning/{pid}/annuler", json={"jeton": r.json()["annuler"]})
    assert r.status_code == 200 and _noms(lire()) == {"1:midi": "Quiche", "2:soir": "Curry"}
    assert "annulation" not in lire()


def test_deplacer_puis_annuler(client, semaine):
    pid, lire = semaine
    r = client.post(f"/api/planning/{pid}/deplacer", json=_aller("1:midi", "2:soir"))
    assert _noms(lire()) == {"1:midi": "Curry", "2:soir": "Quiche"}
    client.post(f"/api/planning/{pid}/annuler", json={"jeton": r.json()["annuler"]})
    assert _noms(lire()) == {"1:midi": "Quiche", "2:soir": "Curry"}


def test_annuler_n_ecrase_pas_une_modification_plus_recente(client, semaine):
    pid, lire = semaine
    vieux = client.post(f"/api/planning/{pid}/deplacer", json=_aller("1:midi", "3:midi")).json()["annuler"]
    client.post(f"/api/planning/{pid}/deplacer", json=_aller("3:midi", "4:midi"))
    r = client.post(f"/api/planning/{pid}/annuler", json={"jeton": vieux})
    assert r.status_code == 409 and "a changé" in r.json()["error"]
    assert _noms(lire()) == {"4:midi": "Quiche", "2:soir": "Curry"}
    assert client.post(f"/api/planning/{pid}/annuler", json={}).status_code == 409


def test_repas_absent_ou_planning_inconnu(client, semaine):
    pid, _ = semaine
    assert client.post(f"/api/planning/{pid}/deplacer", json=_aller("5:midi", "6:midi")).status_code == 400
    assert client.post("/api/planning/9999/deplacer", json=_aller("1:midi", "6:midi")).status_code >= 400
    vide = {"slots": [{"jour": 5, "moment": "midi"}], "action": "vider"}
    assert client.post(f"/api/planning/{pid}/meals", json=vide).status_code == 404
