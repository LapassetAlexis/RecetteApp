"""Fixtures communes de la suite (hors e2e, qui a son propre `tests/e2e/conftest.py`).

- `client` : TestClient de l'application sur une base SQLite temporaire, sans
  réseau Notion (`ensure_ingredients_field` neutralisé au démarrage). Chaque
  test simule ensuite les appels Notion/LLM dont il a besoin (monkeypatch).
- `aujourdhui` : fige `date.today()` dans les modules qui s'en servent, pour
  qu'un test ne dépende pas de l'heure à laquelle il tourne (ex. minuit).
"""

import os
import sys
from datetime import date

import pytest
from starlette.testclient import TestClient

# Les tests d'avant la 2.0 visent les écrans qu'elle remplace : ils restent
# allumés pour eux, jusqu'au retrait de leur code. Les écrans de la 2.0 ont les
# fixtures `client_v2` et, au navigateur, `server_v2`.
os.environ.setdefault("ANCIENS_ECRANS", "1")


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Lu à l'appel : des tests rechargent `app.main` (`tests.test_auth._reload_app`).
    main = sys.modules.get("app.main") or __import__("app.main", fromlist=["app"])
    dbpath = str(tmp_path / "t.db")
    main.db.path = dbpath
    # Les services écrivent via settings.database_path : l'aligner aussi.
    monkeypatch.setattr(main.settings, "database_path", dbpath)

    async def _noop(*a, **k):
        return True
    monkeypatch.setattr(main.notion, "ensure_ingredients_field", _noop)
    with TestClient(main.app) as c:
        yield c


# Modules qui appellent `date.today()` (importés par `from datetime import date`).
MODULES_DATE = (
    "app.database",
    "app.routers.pages",
    "app.routers.planning",
    "app.services.recette_planifier",
    "app.services.recettes",
)

JOUR_FIXE = date(2026, 11, 25)   # un mercredi


class _DateFigee(date):
    """`date` dont `today()` renvoie `JOUR_FIXE` (le reste est inchangé)."""

    @classmethod
    def today(cls):
        return cls(JOUR_FIXE.year, JOUR_FIXE.month, JOUR_FIXE.day)


@pytest.fixture
def aujourdhui(monkeypatch) -> date:
    """Fige `date.today()` au mercredi 25/11/2026 dans l'app ; renvoie ce jour."""
    import importlib
    for nom in MODULES_DATE:
        mod = importlib.import_module(nom)
        if getattr(mod, "date", None) is not None:
            monkeypatch.setattr(mod, "date", _DateFigee)
    return _DateFigee.today()


@pytest.fixture
def client_v2(client, monkeypatch):
    """Les écrans de la 2.0 : livre inventé (`tests.livre_v2`), lundi 4 janvier
    2027 à 18 h, calendrier vide. Rien ne part vers Notion."""
    import asyncio
    import json
    from datetime import datetime

    from app.services import horloge
    from tests import livre_v2
    main = sys.modules["app.main"]

    async def livre(*_a, **_k):
        return livre_v2.recettes()

    async def une(page_id):
        return next((r for r in livre_v2.recettes() if r["id"] == page_id), {"error": "inconnue"})

    async def cache():
        for i, nom, ings, minutes in livre_v2.lignes_du_cache():
            await main.db.save_enriched(i, nom, ingredients=json.dumps(ings), cuisson_minutes=minutes, base_servings=4)

    monkeypatch.setattr(main.settings, "anciens_ecrans", False)
    monkeypatch.setattr(horloge, "maintenant", lambda: datetime(2027, 1, 4, 18))
    monkeypatch.setattr(main.notion, "get_all_recipes", livre)
    monkeypatch.setattr(main.notion, "get_recipe_by_id", une, raising=False)
    asyncio.run(cache())
    return client
