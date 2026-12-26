"""Vitesse : lectures Notion d'une fiche faites ensemble, réponses compressées."""

import asyncio
import json

import app.main as main
from tests.aides import _recipe


def _notion_qui_compte(monkeypatch):
    """Simule Notion ; renvoie la liste des nombres de lectures en cours."""
    en_cours, pics = [0], []

    def _lecture(valeur):
        async def f(page_id):
            en_cours[0] += 1
            pics.append(en_cours[0])
            await asyncio.sleep(0.01)
            en_cours[0] -= 1
            return valeur
        return f
    monkeypatch.setattr(main.notion, "get_recipe", _lecture(_recipe("Pizza", id="pz")))
    monkeypatch.setattr(main.notion, "get_recipe_instructions", _lecture(["Cuire."]))
    asyncio.run(main.db.save_enriched("pp", "Pâte", ingredients=json.dumps([{"nom": "farine"}])))
    asyncio.run(main.db.save_enriched("pz", "Pizza", ingredients=json.dumps(
        [{"nom": "Pâte", "sous_recette": {"id": "pp", "portions": 4}}])))
    return pics


def test_fiche_et_cuisine_lisent_notion_en_une_fois(client, monkeypatch):
    pics = _notion_qui_compte(monkeypatch)
    for page in ("/recette/pz", "/recette/pz/cuisine"):
        pics.clear()
        assert client.get(page).status_code == 200
        assert (len(pics), max(pics)) == (3, 3), page   # fiche, étapes, étapes de la pâte


def test_pages_et_fichiers_compresses_mais_pas_les_flux(client, monkeypatch):
    async def _vide(*a, **k):
        return []
    monkeypatch.setattr(main.notion, "get_all_recipes", _vide)
    gz = {"accept-encoding": "gzip"}
    assert client.get("/static/style.css", headers=gz).headers["content-encoding"] == "gzip"
    assert client.get("/recettes", headers=gz).headers["content-encoding"] == "gzip"
    assert "content-encoding" not in client.post("/api/enrich-all/stream", headers=gz).headers
    assert "content-encoding" not in client.get("/static/style.css", headers={"accept-encoding": ""}).headers
