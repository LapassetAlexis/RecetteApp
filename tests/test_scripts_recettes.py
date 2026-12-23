"""Scripts ponctuels : remplir les ingrédients manquants, importer des recettes."""

import argparse
import asyncio
import json

import pytest

from app import main
from app.services.recettes import cached_ingredients
from scripts import importer_recettes, remplir_ingredients
from tests.e2e.fake_notion import install

ING = [{"nom": "poulet", "quantite": 600, "unite": "g"}, {"nom": "sel", "quantite": None, "unite": ""}]


@pytest.fixture
def base(tmp_path, monkeypatch):
    # `tests.test_auth` recharge l'app : base et client Notion partagés remis en
    # accord partout (jamais le vrai client dans un test).
    monkeypatch.setattr(main.db, "path", str(tmp_path / "t.db"))
    monkeypatch.setattr(remplir_ingredients, "db", main.db)
    for nom in ("db", "notion"):
        monkeypatch.setattr(importer_recettes, nom, getattr(main, nom))
        monkeypatch.setitem(importer_recettes.ajouter.__globals__, nom, getattr(main, nom))

    async def seed():
        await main.db.init()
        await main.db.save_enriched("vide", "Poulet vide", cuisson_minutes=25, base_servings=4)
        await main.db.save_enriched("plein", "Riz", ingredients='[{"nom": "riz", "quantite": "80", "unite": "g"}]')
        await main.db.save_enriched("deux", "Pour deux", base_servings=2)
    asyncio.run(seed())
    return tmp_path


def _json(dossier, data):
    f = dossier / "f.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    return f


def _cache():
    return asyncio.run(main.db.get_all_enriched())


# ── remplir_ingredients ──────────────────────────────────────────────────


def _remplir(base, apply):
    f = _json(base, [{"notion_id": i, "base": 4, "ingredients": ING} for i in ("vide", "plein", "deux", "nulle-part")])
    return asyncio.run(remplir_ingredients.run(f, apply, base / "sauvegardes"))


def test_remplir_a_blanc_n_ecrit_rien(base, capsys):
    avant = _cache()
    stats = _remplir(base, False)
    assert stats == {"lues": 4, "a_remplir": 1, "deja": 1, "ignorees": 2, "ecrites": 0}
    assert _cache() == avant and not (base / "sauvegardes").exists()
    sortie = capsys.readouterr().out
    assert "Poulet vide : 2 ingrédients, 35 g prot./part" in sortie
    assert "quantités pour 4 parts, recette à 2 parts" in sortie


def test_remplir_ecrit_seulement_les_vides_puis_se_relance(base):
    avant = _cache()
    assert _remplir(base, True)["ecrites"] == 1
    apres = _cache()
    assert cached_ingredients(apres["vide"])[0] == {"nom": "poulet", "quantite": "600", "unite": "g"}
    assert apres["vide"]["cuisson_minutes"] == 25 and apres["vide"]["base_servings"] == 4
    assert apres["plein"] == avant["plein"] and apres["deux"] == avant["deux"]
    [sauvegarde] = (base / "sauvegardes").iterdir()
    lignes = {r["notion_id"]: r for r in json.loads(sauvegarde.read_text(encoding="utf-8"))["enriched"]}
    assert not lignes["vide"]["ingredients"]                    # état d'avant
    assert _remplir(base, True) == {"lues": 4, "a_remplir": 0, "deja": 2, "ignorees": 2, "ecrites": 0}
    assert _cache() == apres and len(list((base / "sauvegardes").iterdir())) == 1


def test_remplir_sans_sauvegarde_n_ecrit_rien(base, monkeypatch):
    async def _boom(_db):
        raise OSError("disque plein")
    monkeypatch.setattr(remplir_ingredients, "export_all", _boom)
    avant = _cache()
    with pytest.raises(OSError):
        _remplir(base, True)
    assert _cache() == avant


@pytest.mark.parametrize("data", [
    {}, [], [{"ingredients": ING}], [{"notion_id": "a", "ingredients": []}],
    [{"notion_id": "a", "ingredients": [{"quantite": "1"}]}],
    [{"notion_id": "a", "ingredients": ING}, {"notion_id": "a", "ingredients": ING}],
])
def test_remplir_refuse_un_fichier_invalide(tmp_path, data):
    with pytest.raises(ValueError):
        remplir_ingredients.charger(_json(tmp_path, data))


# ── importer_recettes ────────────────────────────────────────────────────


def _recette(n, nom, **kw):
    return {"nom": nom, "nature": "Recette", "repas": ["Plat"], "base": ["Viande"], "tags": ["Rapide"],
            "moment": "Soir", "base_servings": 3, "rendement": "portions",
            "ingredients_manual": "600 g poulet\nsel, poivre",
            "steps": ["Couper le poulet.", "Cuire 10 min."], "duree_minutes": 20, "url": "", "image_url": "",
            "nutrition_json": "", "_info": {"numero": n}, **kw}


@pytest.fixture
def faux(base, monkeypatch):
    """Notion simulé ; le vrai client retrouve ses méthodes après le test."""
    avant = dict(vars(main.notion))
    fake = install(main.notion)
    yield fake
    vars(main.notion).clear()
    vars(main.notion).update(avant)


RECETTES = [_recette(1, "Poulet minute"), _recette(2, "Curry DE LENTILLES !"), _recette(5, "Poulet au citron")]


def test_importer_a_blanc(base, faux):
    n = len(faux.recettes)
    bilan = asyncio.run(importer_recettes.run(_json(base, RECETTES)))
    assert bilan["a_creer"] == ["1. Poulet minute", "5. Poulet au citron"] and not bilan["creees"]
    assert len(faux.recettes) == n
    # Titre reconnu malgré la casse et la ponctuation ; page Notion sans ingrédients dans l'app.
    assert bilan["a_completer"] == ["2. Curry DE LENTILLES !"]


def test_importer_cree_les_numeros_choisis_puis_saute(base, faux):
    f = _json(base, RECETTES)
    assert asyncio.run(importer_recettes.run(f, True, [5]))["creees"] == ["5. Poulet au citron"]
    [page] = [r for r in faux.recettes if r["nom"] == "Poulet au citron"]
    ligne = _cache()[page["id"]]
    assert (ligne["base_servings"], ligne["cuisson_minutes"], ligne["unite"]) == (3, 20, "")
    assert [i["nom"] for i in cached_ingredients(ligne)] == ["poulet", "sel", "poivre"]
    bilan = asyncio.run(importer_recettes.run(f, True, [1, 5]))
    assert bilan["creees"] == ["1. Poulet minute"] and bilan["deja"] == ["5. Poulet au citron"]
    assert len({r["nom"] for r in faux.recettes}) == len(faux.recettes)


def test_importer_reprend_apres_une_coupure(base, faux, monkeypatch):
    f = _json(base, RECETTES)
    vrai = main.db.save_enriched

    async def _coupure(*a, **k):
        raise asyncio.CancelledError
    monkeypatch.setattr(main.db, "save_enriched", _coupure)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(importer_recettes.run(f, True, [1, 5]))     # page 1 créée, puis arrêt brutal
    monkeypatch.setattr(main.db, "save_enriched", vrai)
    bilan = asyncio.run(importer_recettes.run(f, True, [1, 5]))
    assert bilan["a_completer"] == ["1. Poulet minute"] and bilan["creees"] == ["5. Poulet au citron"]
    assert [r["nom"] for r in faux.recettes].count("Poulet minute") == 1


def test_importer_page_pas_encore_listee_par_notion(base, faux, monkeypatch):
    f = _json(base, RECETTES)
    liste = faux.recettes[:]

    async def _retard(force=False):
        return liste
    monkeypatch.setattr(main.notion, "get_all_recipes", _retard)
    assert asyncio.run(importer_recettes.run(f, True, [1]))["creees"]
    assert asyncio.run(importer_recettes.run(f, True, [1]))["deja"] == ["1. Poulet minute"]


def test_importer_echec_notion(base, faux, monkeypatch):
    f = _json(base, RECETTES)
    creer = main.notion.create_recipe

    async def _une_sur_deux(nom="", **k):
        if nom == "Poulet minute":
            raise RuntimeError("502")
        return await creer(nom=nom, **k)
    monkeypatch.setattr(main.notion, "create_recipe", _une_sur_deux)
    bilan = asyncio.run(importer_recettes.run(f, True, [1, 5]))
    assert bilan["echecs"] == ["1. Poulet minute"] and bilan["creees"] == ["5. Poulet au citron"]

    async def _boom(force=False):
        raise RuntimeError("Notion KO")
    monkeypatch.setattr(main.notion, "get_all_recipes", _boom)
    n = len(faux.recettes)
    with pytest.raises(RuntimeError):                            # titres illisibles : rien n'est créé
        asyncio.run(importer_recettes.run(f, True))
    assert len(faux.recettes) == n


@pytest.mark.parametrize("data,numeros", [
    ({}, None), ([_recette(1, "")], None), ([_recette(1, "A"), _recette(2, "a !")], None),
    ([_recette(1, "A", tags=["Inconnu"])], None), ([_recette(1, "A", ingredients_manual="")], None),
    ([_recette(1, "A")], [1, 9]),
])
def test_importer_refuse_un_fichier_invalide(tmp_path, data, numeros):
    with pytest.raises(ValueError):
        importer_recettes.charger(_json(tmp_path, data), numeros)


def test_importer_numeros_et_plages():
    assert importer_recettes._numeros("1-3, 5,7-8") == [1, 2, 3, 5, 7, 8]
    for faux_ in ("a", "3-1", "1-"):
        with pytest.raises(argparse.ArgumentTypeError):
            importer_recettes._numeros(faux_)
