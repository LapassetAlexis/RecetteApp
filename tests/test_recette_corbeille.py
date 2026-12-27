"""Annuler la suppression d'une recette : page Notion et cache local reviennent."""

import asyncio
import json

import httpx
import pytest

import app.main as main
from app.services import corbeille

ING = json.dumps([{"nom": "farine", "quantite": "200", "unite": "g"}])


@pytest.fixture
def notion(client, monkeypatch):
    """Archivages demandés à Notion ; `en_panne` fait échouer le suivant."""
    etat = {"archives": {}, "en_panne": False}

    def poser(valeur):
        async def fn(page_id):
            if etat["en_panne"]:
                raise httpx.ConnectError("x")
            etat["archives"][page_id] = valeur
            return {}
        return fn
    monkeypatch.setattr(main.notion, "archive_recipe", poser(True))
    monkeypatch.setattr(main.notion, "restore_recipe", poser(False))
    asyncio.run(main.db.save_enriched("abc", "Tarte", ingredients=ING, cuisson_minutes=35, base_servings=6,
                                      nutrition='{"calories": 1}', unite="tarte"))
    return etat


def _cache(pid="abc"):
    return asyncio.run(main.db.get_enriched(pid))


def _prefs():
    return asyncio.run(main.db.get_app_prefs())


def test_supprimer_puis_annuler_rend_tout(client, notion):
    avant = _cache()
    assert client.post("/recette/abc/supprimer").json() == {"success": True}
    assert _cache() is None and notion["archives"] == {"abc": True}
    assert client.post("/recette/abc/restaurer").json() == {"success": True}
    assert _cache() == avant and notion["archives"] == {"abc": False}
    assert _prefs()["corbeille"] == []
    assert client.post("/recette/abc/restaurer").status_code == 404          # déjà fait


def test_notion_en_panne_a_la_suppression(client, notion):
    notion["en_panne"] = True
    assert client.post("/recette/abc/supprimer").status_code == 502
    assert _cache()["base_servings"] == 6 and _prefs()["corbeille"] == []


def test_notion_en_panne_a_la_restauration_on_recommence(client, notion):
    client.post("/recette/abc/supprimer")
    notion["en_panne"] = True
    assert client.post("/recette/abc/restaurer").status_code == 502
    notion["en_panne"] = False
    assert client.post("/recette/abc/restaurer").status_code == 200 and _cache()["cuisson_minutes"] == 35


def test_seulement_une_recette_supprimee_ici(client, notion):
    assert client.post("/recette/autre/restaurer").status_code == 404
    assert notion["archives"] == {}


def test_corbeille_bornee_et_autres_reglages_gardes(client, notion):
    asyncio.run(main.db.save_app_prefs({"placard": ["sel"]}))
    for i in range(corbeille.MAX + 3):
        client.post(f"/recette/r{i}/supprimer")
    prefs = _prefs()
    assert len(prefs["corbeille"]) == corbeille.MAX and prefs["corbeille"][0]["id"] == f"r{corbeille.MAX + 2}"
    assert prefs["placard"] == ["sel"]


def test_archivage_notion_aller_et_retour(monkeypatch):
    from app.notion_client import NotionClient
    recus = []

    def repondre(requete):
        recus.append((requete.method, requete.url.path, json.loads(requete.content)))
        return httpx.Response(200, json={"id": "abc"})
    c = NotionClient.__new__(NotionClient)
    c._headers = {}
    monkeypatch.setattr(c, "_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(repondre)), raising=False)
    monkeypatch.setattr(c, "invalidate_cache", lambda: None, raising=False)
    asyncio.run(c.archive_recipe("abc"))
    asyncio.run(c.restore_recipe("abc"))
    assert [(m, corps) for m, _, corps in recus] == [("PATCH", {"archived": True}), ("PATCH", {"archived": False})]


def test_enrichie_entre_temps_la_version_corrigee_revient(client, notion):
    avant = _cache()
    client.post("/recette/abc/supprimer")
    asyncio.run(main.db.save_enriched("abc", "Tarte", ingredients="[]", base_servings=4))
    assert client.post("/recette/abc/restaurer").status_code == 200
    assert _cache() == avant


def test_reponse_de_notion_perdue_la_suppression_reste_annulable(client, notion, monkeypatch):
    async def perdue(_pid):
        raise httpx.ReadTimeout("x")
    monkeypatch.setattr(main.notion, "archive_recipe", perdue)
    assert client.post("/recette/abc/supprimer").status_code == 502
    assert [e["id"] for e in _prefs()["corbeille"]] == ["abc"] and _cache()["base_servings"] == 6
