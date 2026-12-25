"""Semaines entre elles : premier jour libre, recouvrement, voisines, convives."""

import asyncio
import json
from datetime import date, timedelta

import app.main as main
from app.services import semaines
from app.services.courses_repas import repas_libres
from tests.aides import _case, _construire, _recipe

LUNDI = date(2026, 12, 21)
TARTE = _recipe("Tarte", id="tarte")


def _p(pid, debut, nb=7, per_day=""):
    return {"id": pid, "week_start": debut.isoformat(), "nb_personnes": 3,
            "data_json": json.dumps({"plats": [], "nb_jours": nb, "per_day": per_day})}


def test_premier_jour_libre_apres_les_semaines_qui_se_suivent():
    v = [_p(1, LUNDI), _p(2, LUNDI + timedelta(days=7), 3)]
    assert semaines.premier_jour_libre(v, LUNDI + timedelta(days=4)) == LUNDI + timedelta(days=10)
    assert semaines.premier_jour_libre([], LUNDI) == LUNDI


def test_recouvre_a_partir_d_aujourd_hui_seulement():
    v = [_p(1, LUNDI)]
    vendredi = LUNDI + timedelta(days=4)
    assert semaines.recouvre(v, _p(9, vendredi), vendredi)["titre"] == "Semaine du 21 au 27 déc."
    assert semaines.recouvre(v, _p(9, LUNDI + timedelta(days=7)), vendredi) is None
    assert semaines.recouvre(v, _p(9, LUNDI), LUNDI + timedelta(days=8)) is None   # déjà passé


def test_voisines():
    v = [_p(3, LUNDI + timedelta(days=7)), _p(2, LUNDI), _p(1, LUNDI - timedelta(days=7))]
    autour = semaines.voisines(v, v[1])
    assert (autour["avant"]["id"], autour["apres"]["id"]) == (1, 3)
    assert semaines.voisines(v, v[0])["apres"] is None


def test_convives_suivent_le_vrai_jour():
    # Période du mercredi au mardi : 4 convives le samedi et le dimanche.
    v = [_p(1, LUNDI + timedelta(days=2), 7, "3,3,3,4,4,3,2")]
    assert semaines.convives_par_jour(v) == [3, 2, 3, 3, 3, 4, 4]
    assert semaines.convives_par_jour([]) is None


def test_repas_sans_recette_regroupes_sans_les_restes():
    plats = [{"nom_recette": "Côte de porc", "libre": True, "accompagnements": [{"nom_recette": "Semoule"}]},
             {"nom_recette": "Côte de porc", "libre": True}, {"nom_recette": "Restes", "libre": True},
             {"nom_recette": "Curry", "notion_id": "c"}]
    assert [(x["nom"], x["repas"]) for x in repas_libres({"plats": plats})] == [("Côte de porc", 2), ("Semoule", 1)]


def test_planifier_ne_recouvre_pas_la_semaine_validee(client, monkeypatch, aujourdhui):
    async def _all():
        return [TARTE]
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    debut = aujourdhui - timedelta(days=2)
    cases = [_case(1, "midi", main=TARTE), _case(5, "midi", main=TARTE)]
    pid = _construire(client, cases, week_start=debut.isoformat())
    asyncio.run(main.db.mark_planning_valid(pid))
    html = client.get("/planifier").text
    libre = (debut + timedelta(days=5)).isoformat()
    assert f'name="week_start" value="{libre}"' in html
    # Un brouillon posé par-dessus le dit avant de valider ; la suite, non.
    dessus = _construire(client, [_case(1, "midi", main=TARTE)], week_start=aujourdhui.isoformat())
    apres = _construire(client, [_case(1, "midi", main=TARTE)], week_start=libre)
    assert 'id="recouvre"' in client.get(f"/planning/{dessus}").text
    assert 'id="recouvre"' not in client.get(f"/planning/{apres}").text
    # Une fois validée, la semaine d'après est à une touche de Semaine et de Courses.
    asyncio.run(main.db.mark_planning_valid(apres))
    assert f'href="/planning/{apres}?vue=courses"' in client.get(f"/planning/{pid}?vue=courses").text
    assert f'href="/planning/{pid}?vue=courses"' in client.get(f"/planning/{apres}?vue=courses").text
