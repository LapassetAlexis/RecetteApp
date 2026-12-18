"""Fusion de recettes en double : report sur la fiche gardée, redirection
des plannings et sous-recettes, suppression de l'autre, ancien id qui mène à
la fiche gardée (fiche et API pont). Notion est simulé en mémoire."""

import asyncio
import importlib
import json
import sys

import aiosqlite
import pytest

from tests.aides import _recipe

CLE = "cle-factice-de-test"


def _main():
    return sys.modules.get("app.main") or importlib.import_module("app.main")


def _fusions():
    return sys.modules.get("app.services.fusions") or importlib.import_module("app.services.fusions")


@pytest.fixture
def notion_memoire(monkeypatch):
    """Deux fiches en double (et une recette qui utilise l'ancienne en
    sous-recette) ; les écritures Notion sont journalisées."""
    garde = {**_recipe("Poulet croustillant", id="aaaa-1111"), "tags": ["Rapide"], "image": "",
             "notion_url": "https://notion.so/garde", "url": ""}
    ancien = {**_recipe("Poulet pané", id="bbbb-2222"), "tags": ["Diet", "Rapide"], "note": "⭐⭐⭐⭐",
              "image": "https://img/pane.jpg", "url": "https://site/pane", "base": ["Volaille"]}
    autre = {**_recipe("Plat complet", id="cccc-3333"), "image": ""}
    pages = {r["id"]: r for r in (garde, ancien, autre)}
    ecrit: list[tuple] = []

    async def _get(pid):
        r = pages.get(pid)
        return dict(r) if r and not r.get("archive") else None

    async def _all(force=False):
        return [dict(r) for r in pages.values() if not r.get("archive")]

    def _journal(nom):
        async def _f(pid, *a, **k):
            ecrit.append((nom, pid, a, k))
            if nom == "archive_recipe":
                pages[pid]["archive"] = True
            return {}
        return _f

    monkeypatch.setattr(_main().notion, "get_recipe", _get)
    monkeypatch.setattr(_main().notion, "get_all_recipes", _all)
    for m in ("update_recipe_meta", "update_rating", "update_image", "update_recipe_url",
              "update_ingredients", "update_portions", "archive_recipe"):
        monkeypatch.setattr(_main().notion, m, _journal(m))
    return pages, ecrit


def _run(coro):
    return asyncio.run(coro)


async def _planning(data: dict, rows: list[tuple[str, str]]) -> int:
    return await _main().db.save_planning(
        week_start="2026-12-14", saison="", nb_personnes=4, ingredients_force="",
        data_json=json.dumps(data),
        recipes=[{"notion_id": nid, "recipe_name": nom, "repas_type": "Plat", "jour": 1, "moment": "soir"}
                 for nid, nom in rows],
    )


def test_suivre_chaine_et_boucle():
    t = {"a": "b-1", "b1": "c-2", "x": "y", "y": "x"}
    assert _fusions().suivre(t, "A") == "c-2"
    assert _fusions().suivre(t, "c-2") is None
    assert _fusions().suivre(t, "x") in ("x", "y")      # boucle : s'arrête


def test_fusion_reporte_redirige_et_supprime(client, notion_memoire):
    pages, ecrit = notion_memoire
    plat = {"jour": 1, "moment": "soir", "nom_recette": "Poulet pané", "notion_id": "bbbb-2222",
            "url": "https://site/pane", "notion_url": "https://notion.so/pane", "accompagnements": []}
    autre_plat = {"jour": 2, "moment": "midi", "nom_recette": "Plat complet", "notion_id": "cccc-3333",
                  "accompagnements": [{"nom_recette": "Poulet pané", "notion_id": "bbbb-2222", "url": "",
                                       "notion_url": ""}]}
    pid = _run(_planning({"plats": [plat, autre_plat]}, [("bbbb-2222", "Poulet pané"), ("cccc-3333", "Plat complet")]))
    _run(_main().db.save_enriched("bbbb-2222", "Poulet pané", ingredients=json.dumps(
        [{"nom": "poulet", "quantite": "600", "unite": "g"}]), base_servings=4))
    _run(_main().db.save_enriched("cccc-3333", "Plat complet", ingredients=json.dumps(
        [{"nom": "Poulet pané", "quantite": "", "unite": "", "sous_recette": {"id": "bbbb-2222", "portions": 2}}])))

    bilan = _run(_fusions().fusionner("aaaa-1111", "bbbb-2222"))

    assert set(bilan["reporte"]) == {"tags/type/base", "note", "image", "source", "ingrédients"}
    meta = next(e for e in ecrit if e[0] == "update_recipe_meta")
    assert meta[3]["tags"] == ["Rapide", "Diet"] and meta[3]["base"] == ["Volaille"]
    assert ("update_rating", "aaaa-1111", ("⭐⭐⭐⭐",), {}) in ecrit
    # Plannings : plat et accompagnement redirigés, lignes planning_recipes aussi.
    assert bilan["plannings"] == [pid]
    p = _run(_main().db.get_planning_with_recipes(pid))
    data = json.loads(p["data_json"])
    assert data["plats"][0]["notion_id"] == "aaaa-1111"
    assert data["plats"][0]["nom_recette"] == "Poulet croustillant"
    assert data["plats"][0]["notion_url"] == "https://notion.so/garde"
    assert data["plats"][1]["accompagnements"][0]["notion_id"] == "aaaa-1111"

    async def _lignes():
        async with aiosqlite.connect(_main().db.path) as c:
            return await c.execute_fetchall("SELECT notion_id, recipe_name FROM planning_recipes ORDER BY jour")
    assert _run(_lignes())[0] == ("aaaa-1111", "Poulet croustillant")
    # Sous-recette redirigée.
    assert bilan["sous_recettes"] == ["cccc-3333"]
    sr = json.loads(_run(_main().db.get_enriched("cccc-3333"))["ingredients"])[0]
    assert sr["sous_recette"]["id"] == "aaaa-1111" and sr["nom"] == "Poulet croustillant"
    # Ancienne fiche supprimée comme depuis sa page, ingrédients repris par la gardée.
    assert ("archive_recipe", "bbbb-2222", (), {}) in ecrit
    assert _run(_main().db.get_enriched("bbbb-2222")) is None
    assert "poulet" in _run(_main().db.get_enriched("aaaa-1111"))["ingredients"]
    assert _run(_fusions().cible("BBBB2222")) == "aaaa-1111"


def test_fusion_refuse_meme_fiche_ou_introuvable(client, notion_memoire):
    with pytest.raises(ValueError):
        _run(_fusions().fusionner("aaaa-1111", "aaaa1111"))
    with pytest.raises(ValueError):
        _run(_fusions().fusionner("aaaa-1111", "inconnue"))


def test_ancien_lien_de_fiche_mene_a_la_gardee(client, notion_memoire):
    _run(_fusions().fusionner("aaaa-1111", "bbbb-2222"))
    r = client.get("/recette/bbbb-2222?portions=3", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/recette/aaaa-1111?portions=3"


def test_pont_ancien_id_rend_la_fiche_gardee(client, notion_memoire, monkeypatch):
    monkeypatch.setattr(_main().settings, "pont_api_key", CLE)
    _run(_fusions().fusionner("aaaa-1111", "bbbb-2222"))
    r = client.get("/api/pont/recettes/bbbb-2222", headers={"X-API-Key": CLE})
    assert r.status_code == 200
    assert r.json()["id"] == "aaaa-1111" and r.json()["fusion_de"] == "bbbb-2222"
    r = client.post("/api/pont/recettes/ingredients", headers={"X-API-Key": CLE},
                    json={"ids": ["bbbb-2222", "zzzz"]})
    assert [x["id"] for x in r.json()["recettes"]] == ["aaaa-1111"]
    assert r.json()["inconnus"] == ["zzzz"]
