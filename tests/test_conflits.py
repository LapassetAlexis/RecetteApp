"""Même semaine modifiée sur deux appareils : prévenir, ne rien écraser."""

import asyncio
import json
import re

import app.main as main
from app.services import conflits
from tests.aides import _case, _construire, _recipe

PLATS = {n: _recipe(n, id=n[0].lower() + "1") for n in ("Poulet", "Curry", "Quiche")}
P, C, Q = PLATS.values()


def _semaine(client, monkeypatch):
    async def tout():
        return list(PLATS.values())

    async def fiche(pid):
        return next((r for r in PLATS.values() if r["id"] == pid), None)
    monkeypatch.setattr(main.notion, "get_all_recipes", tout)
    monkeypatch.setattr(main.notion, "get_recipe", fiche)
    return _construire(client, [_case(1, "midi", P), _case(1, "soir", C)], "2036-01-07")


def _data(pid):
    return json.loads(asyncio.run(main.db.get_planning_with_recipes(pid))["data_json"])


def _plats(pid):
    return {f"{p['jour']}:{p['moment']}": p["nom_recette"] for p in _data(pid)["plats"]}


def _vu(client, pid):
    """Ce que la page reçoit à l'ouverture."""
    page = client.get(f"/planning/{pid}").text
    return json.loads(re.search(r'id="page-data">(.*?)</script>', page, re.S).group(1))["vu"]


def _changer(client, pid, jour, moment, nom, **plus):
    return client.post(f"/api/planning/{pid}/meals", json={
        "slots": [{"jour": jour, "moment": moment}], "action": "set_main", "nom": nom, **plus})


def test_repas_change_ailleurs_409_rien_d_ecrit(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    vu = _vu(client, pid)
    assert _changer(client, pid, 1, "midi", "Quiche", vu=vu).status_code == 200    # appareil A
    r = _changer(client, pid, 1, "midi", "Curry", vu=vu)                            # appareil B
    assert r.status_code == 409 and r.json()["code"] == "conflit" and "Quiche" in r.json()["error"]
    assert _plats(pid)["1:midi"] == "Quiche"
    # Un autre créneau n'est pas gêné ; « Remplacer quand même » passe.
    assert _changer(client, pid, 1, "soir", "Quiche", vu=vu).status_code == 200
    vu2 = r.json()["vu"]
    assert _changer(client, pid, 1, "midi", "Curry", vu=vu2).status_code == 200
    assert _plats(pid) == {"1:midi": "Curry", "1:soir": "Quiche"}


def test_page_ouverte_avant_cette_version(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    assert _changer(client, pid, 1, "midi", "Quiche").status_code == 200


def test_deplacer_vers_une_case_remplie_ailleurs(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    vu = _vu(client, pid)
    _changer(client, pid, 2, "soir", "Quiche")
    corps = {"de": {"jour": 1, "moment": "midi"}, "vers": {"jour": 2, "moment": "soir"}, "vu": vu}
    assert client.post(f"/api/planning/{pid}/deplacer", json=corps).status_code == 409
    assert _plats(pid)["2:soir"] == "Quiche"


def test_repas_libre_refuse_avant_de_creer_la_recette(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    vu = _vu(client, pid)
    _changer(client, pid, 1, "midi", "Quiche")

    async def creer(**_k):
        raise AssertionError("aucune recette ne doit être créée")
    monkeypatch.setattr(main.notion, "create_recipe", creer)
    corps = {"slots": [{"jour": 1, "moment": "midi"}], "nom": "Steak", "vu": vu}
    assert client.post(f"/api/free-meal/{pid}", json=corps).status_code == 409


def test_ajout_depuis_une_fiche(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    page = client.get("/recette/q1").text
    donnees = json.loads(re.search(r'id="page-data">(.*?)</script>', page, re.S).group(1))
    vu = next(d["vu"] for d in donnees["drafts"] if d["id"] == pid)
    _changer(client, pid, 2, "midi", "Curry")
    corps = {"planning_id": pid, "jour": 2, "moment": "midi", "vu": vu}
    r = client.post("/api/recette/q1/planifier", json=corps)
    assert r.status_code == 409
    assert client.post("/api/recette/q1/planifier", json={**corps, "vu": r.json()["vu"]}).status_code == 200


def test_change_encore_pendant_l_avertissement(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    vu = _vu(client, pid)
    _changer(client, pid, 1, "midi", "Quiche")
    montre = _changer(client, pid, 1, "midi", "Poulet", vu=vu).json()
    _changer(client, pid, 1, "midi", "Curry")
    r = _changer(client, pid, 1, "midi", "Poulet", vu=montre["vu"])
    assert r.status_code == 409 and "Curry" in r.json()["error"] and _plats(pid)["1:midi"] == "Curry"


def test_dates_changees_ailleurs():
    data = {"plats": []}
    vu = conflits.empreintes("2036-01-07", data)
    e = conflits.verifier({"week_start": "2036-01-08"}, data, {"vu": vu}, [(1, "midi")])
    assert e.code == "conflit-dates" and e.statut == 409


# ── Constructeur ───────────────────────────────────────────────────────

def _enregistrer(client, pid, cases, vu, debut="2036-01-07"):
    return client.post("/construire", data={"week_start": debut, "meals": json.dumps(cases), "draft_id": str(pid),
                                            "vu": json.dumps(vu)}, follow_redirects=False)


def test_constructeur_garde_la_saisie_puis_enregistre(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    vu = _vu(client, pid)
    _changer(client, pid, 1, "midi", "Quiche")
    grille = [_case(1, "midi", P), _case(1, "soir", C), _case(2, "soir", Q)]
    r = _enregistrer(client, pid, grille, vu)
    assert r.status_code == 409 and _plats(pid) == {"1:midi": "Quiche", "1:soir": "Curry"}
    assert re.findall(r"<li>(.*?)</li>", r.text)[-1] == "Lundi midi (Quiche)"
    donnees = json.loads(re.search(r'id="page-data">(.*?)</script>', r.text, re.S).group(1))
    assert donnees["builder"] == grille and donnees["non_enregistre"] is True
    # Le formulaire ré-affiché connaît la version enregistrée : le second envoi passe.
    import html
    vu2 = json.loads(html.unescape(re.search(r'name="vu" value="(.*?)"', r.text).group(1)))
    assert _enregistrer(client, pid, grille, vu2).status_code == 303
    assert _plats(pid) == {"1:midi": "Poulet", "1:soir": "Curry", "2:soir": "Quiche"}


def test_constructeur_meme_changement_des_deux_cotes(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    vu = _vu(client, pid)
    _changer(client, pid, 1, "midi", "Quiche")
    assert _enregistrer(client, pid, [_case(1, "midi", Q), _case(1, "soir", C)], vu).status_code == 303


def test_constructeur_repas_ajoute_ailleurs_pas_efface(client, monkeypatch):
    pid = _semaine(client, monkeypatch)
    vu = _vu(client, pid)
    _changer(client, pid, 2, "soir", "Quiche")
    assert _enregistrer(client, pid, [_case(1, "midi", P), _case(1, "soir", C)], vu).status_code == 409
    assert _plats(pid)["2:soir"] == "Quiche"
