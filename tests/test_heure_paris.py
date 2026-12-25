"""« Aujourd'hui » change à minuit, heure de Paris : le fuseau vient du Dockerfile.
Ce qui est enregistré ou comparé (dates SQLite) reste en UTC."""

import asyncio
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app import main
from app.services import semaines

DOCKERFILE = (Path(__file__).parent.parent / "Dockerfile").read_text(encoding="utf-8")


@pytest.fixture
def horloge(monkeypatch):
    """Fuseau de l'image, et heure UTC choisie par le test (`date.today()` lit `time.time`)."""
    fuseau = re.search(r"^ENV TZ=(\S+)", DOCKERFILE, re.M)
    with monkeypatch.context() as m:
        m.setenv("TZ", fuseau.group(1) if fuseau else "UTC")
        time.tzset()
        yield lambda *utc: m.setattr(time, "time", lambda: datetime(*utc, tzinfo=UTC).timestamp())
    time.tzset()


def _semaine(debut: str) -> int:
    async def go():
        plats = [{"jour": j, "moment": "soir", "nom_recette": f"Plat {j}", "notion_id": f"p{j}", "persons": 3}
                 for j in range(1, 8)]
        pid = await main.db.save_planning(debut, "", 3, "", json.dumps({"plats": plats, "nb_jours": 7}), [])
        await main.db.mark_planning_valid(pid)
        return pid
    return asyncio.run(go())


@pytest.mark.parametrize("lundi, avant, apres, veille, jour", [
    # hiver (UTC+1) : minuit à Paris = 23 h UTC la veille
    ("2026-12-21", (2026, 12, 23, 22, 59), (2026, 12, 23, 23, 1), "Mercredi 23 décembre", "Jeudi 24 décembre"),
    # été (UTC+2) : minuit à Paris = 22 h UTC la veille
    ("2027-07-05", (2027, 7, 7, 21, 59), (2027, 7, 7, 22, 1), "Mercredi 7 juillet", "Jeudi 8 juillet"),
])
def test_accueil_et_courses_changent_de_jour_a_minuit_a_paris(client, horloge, lundi, avant, apres, veille, jour):
    _semaine(lundi)
    horloge(*avant)
    page = client.get("/").text
    assert veille in page and jour not in page
    assert semaines.jour_en_cours({"nb_jours": 7}, lundi) == 3
    horloge(*apres)
    page = client.get("/").text
    assert jour in page and veille not in page
    assert semaines.jour_en_cours({"nb_jours": 7}, lundi) == 4


def test_dates_enregistrees_toujours_en_utc(client, horloge):
    pid = _semaine("2026-12-21")
    cree = asyncio.run(main.db.get_planning_with_recipes(pid))["created_at"]
    ecart = datetime.now(UTC) - datetime.strptime(cree, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    assert abs(ecart.total_seconds()) < 60


def test_image_fournit_le_fuseau():
    """Sans tzdata, TZ est ignoré en silence : la construction doit s'arrêter."""
    assert re.search(r"apt-get install[^&]*\btzdata\b", DOCKERFILE)
    assert "test -f /usr/share/zoneinfo/Europe/Paris" in DOCKERFILE
