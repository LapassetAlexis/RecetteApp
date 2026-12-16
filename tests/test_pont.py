"""API pont (MuscuApp) : clé partagée, liste, recherche tolérante, import
idempotent. Notion et l'extraction de page sont simulés ; la clé est factice."""

import json

import httpx
import pytest

import app.main as main
from app.http import ERREUR_NOTION
from app.services import pont
from tests.aides import _recipe

CLE = "cle-factice-de-test"
H = {"X-API-Key": CLE}


@pytest.fixture
def notion_factice(monkeypatch):
    """Base Notion en mémoire : `create_recipe` ajoute une page à la liste."""
    recettes = [
        _recipe("Poulet basquaise", id="p-1", url="https://www.marmiton.org/recettes/recette_poulet-basquaise_1.aspx"),
        _recipe("Gratin dauphinois", id="g-2"),
        _recipe("Crêpes de la Chandeleur", id="c-3", repas="Dessert"),
        _recipe("Sel", id="sel", nature="Ingrédient"),
    ]
    appels = {"create": 0, "extract": 0}

    async def _all(force=False):
        return list(recettes)

    async def _create(nom, url="", **kw):
        appels["create"] += 1
        page = _recipe(nom, id=f"neuf-{appels['create']}", url=url)
        recettes.append(page)
        return {"id": page["id"], "url": "https://notion.so/x"}

    async def _noop(*a, **k):
        return {}

    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.notion, "create_recipe", _create)
    for m in ("update_ingredients", "append_instructions", "update_image"):
        monkeypatch.setattr(main.notion, m, _noop)
    return recettes, appels


@pytest.fixture
def avec_cle(monkeypatch):
    monkeypatch.setattr(main.settings, "pont_api_key", CLE)
    monkeypatch.setattr(main.settings, "public_url", "https://recettes.exemple")


def _extraction(monkeypatch, appels, **info):
    async def _extract(url):
        appels["extract"] += 1
        return {"nom": "Tajine d'agneau aux pruneaux", "type_repas": "Plat", "tags": ["Mijoté"],
                "base": ["Viande"], "ingredients": ["500 g d'agneau", "200 g de pruneaux"],
                "instructions": "Dorer la viande.\nAjouter les pruneaux.",
                "image_url": "https://img.exemple/t.jpg",
                "nutrition": {"calories": 520, "proteines": 34, "glucides": 40, "lipides": 22},
                "duree_minutes": 90, "source": "jsonld", **info}
    monkeypatch.setattr(main.llm, "extract_recipe_from_url", _extract)


# ── Clé ──────────────────────────────────────────────────────────────────


def test_sans_cle_configuree_api_absente(client, notion_factice, monkeypatch):
    monkeypatch.setattr(main.settings, "pont_api_key", "")
    assert client.get("/api/pont/recettes").status_code == 404
    # même avec un en-tête : rien n'est exposé
    assert client.get("/api/pont/recettes", headers={"X-API-Key": ""}).status_code == 404
    assert client.post("/api/pont/recettes/import", headers=H, json={"url": "https://a.fr/r"}).status_code == 404


def test_cle_absente_ou_fausse_refusee(client, notion_factice, avec_cle):
    assert client.get("/api/pont/recettes").status_code == 401
    r = client.get("/api/pont/recettes", headers={"X-API-Key": "mauvaise"})
    assert r.status_code == 401 and "error" in r.json()
    assert client.get("/api/pont/recettes/recherche?q=poulet",
                      headers={"X-API-Key": CLE + "x"}).status_code == 401
    assert client.post("/api/pont/recettes/import", json={"url": "https://a.fr/r"}).status_code == 401


def test_cle_bonne_en_tete_ou_bearer(client, notion_factice, avec_cle):
    assert client.get("/api/pont/recettes", headers=H).status_code == 200
    assert client.get("/api/pont/recettes", headers={"Authorization": f"Bearer {CLE}"}).status_code == 200


def test_pont_public_pour_le_middleware_de_session():
    assert any(p.startswith("/api/pont") for p in main._PUBLIC_PREFIXES)


# ── Liste ────────────────────────────────────────────────────────────────


def test_liste_fiches_avec_nutrition(client, notion_factice, avec_cle, monkeypatch):
    async def _cache():
        return {
            "p-1": {"notion_id": "p-1", "base_servings": 4, "ingredients": "",
                    "nutrition": json.dumps({"calories": 450.4, "proteines": 38.26,
                                             "glucides": 30, "lipides": 15})},
            "g-2": {"notion_id": "g-2", "base_servings": 2, "nutrition": "",
                    "ingredients": json.dumps([{"nom": "pomme de terre", "quantite": "500", "unite": "g"},
                                               {"nom": "creme", "quantite": "20", "unite": "cl"}])},
        }
    monkeypatch.setattr(main.db, "get_all_enriched", _cache)
    r = client.get("/api/pont/recettes", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 4
    par_id = {f["id"]: f for f in body["recettes"]}
    p = par_id["p-1"]
    assert p["titre"] == "Poulet basquaise"
    assert p["url"] == "https://recettes.exemple/recette/p-1"
    assert p["source_url"].startswith("https://www.marmiton.org/")
    assert (p["kcal"], p["proteines"], p["nutrition_source"]) == (450, 38.3, "source")
    g = par_id["g-2"]
    assert g["nutrition_source"] == "estimation" and g["kcal"] > 0 and g["proteines"] > 0
    c = par_id["c-3"]
    assert c["kcal"] is None and c["proteines"] is None and c["repas"] == ["Dessert"]
    assert par_id["sel"]["nature"] == "Ingrédient"


def test_liste_notion_en_panne(client, avec_cle, monkeypatch):
    async def _boom(force=False):
        raise httpx.ConnectError("notion down")
    monkeypatch.setattr(main.notion, "get_all_recipes", _boom)
    r = client.get("/api/pont/recettes", headers=H)
    assert r.status_code == 502 and r.json()["error"] == ERREUR_NOTION and "notion down" not in r.text


def test_liste_bug_interne_pas_notion(client, avec_cle, monkeypatch):
    """Une erreur qui ne vient ni de Notion ni du réseau n'est pas « Notion injoignable »."""
    async def _boom(force=False):
        raise AttributeError("'NoneType' object has no attribute 'lower'")
    monkeypatch.setattr(main.notion, "get_all_recipes", _boom)
    r = client.get("/api/pont/recettes", headers=H)
    assert r.status_code == 500 and r.json()["error"] != ERREUR_NOTION and "NoneType" not in r.text


# Recettes telles que `_parse_page` peut les rendre depuis de vraies pages :
# propriétés à None, absentes, ou d'un type inattendu.
RECETTES_TROUEES = [
    {"id": "vide-1", "nom": None, "url": None, "repas": None, "nature": None, "tags": None,
     "base": None, "base_servings": None},
    {"id": "vide-2"},                                               # tout absent
    {"id": "vide-3", "nom": "Soupe", "url": "", "repas": [None, "", "Entrée"], "nature": "",
     "base_servings": "abc"},
    {"id": "vide-4", "nom": 42, "url": ["x"], "repas": "Plat", "nature": 3},
    {"nom": "Sans id"},                                             # inutilisable : sautée
    {"id": None, "nom": "Id nul"},                                  # idem
    {"id": "ok-1", "nom": "Poulet basquaise", "url": "https://a.fr/p", "repas": ["Plat"]},
]

CACHE_TROUE = {
    "vide-1": {"notion_id": "vide-1", "ingredients": None, "nutrition": None, "base_servings": None},
    "vide-2": {"notion_id": "vide-2", "base_servings": 0, "nutrition": "{}",
               "ingredients": json.dumps([{"nom": "riz", "quantite": None, "unite": None},
                                          {"nom": None}, "pas un objet",
                                          {"nom": "poulet", "quantite": "2", "unite": None}])},
    "vide-3": {"notion_id": "vide-3", "nutrition": "pas du json", "ingredients": "[]"},
    "ok-1": {"notion_id": "ok-1", "base_servings": 2,
             "nutrition": json.dumps({"calories": None, "proteines": None})},
}


@pytest.fixture
def notion_troue(monkeypatch):
    async def _all(force=False):
        return [dict(r) for r in RECETTES_TROUEES]

    async def _cache():
        return CACHE_TROUE

    async def _enriched(nid):
        return CACHE_TROUE.get(nid)
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.db, "get_all_enriched", _cache)
    monkeypatch.setattr(main.db, "get_enriched", _enriched)


def test_liste_tolere_les_proprietes_vides(client, avec_cle, notion_troue, caplog):
    r = client.get("/api/pont/recettes", headers=H)
    assert r.status_code == 200, r.text
    par_id = {f["id"]: f for f in r.json()["recettes"]}
    assert set(par_id) == {"vide-1", "vide-2", "vide-3", "vide-4", "ok-1"}
    assert r.json()["total"] == 5
    v1 = par_id["vide-1"]
    assert v1 == {"id": "vide-1", "titre": "", "url": "https://recettes.exemple/recette/vide-1",
                  "source_url": "", "nature": "Recette", "repas": [], "kcal": None,
                  "proteines": None, "nutrition_source": None}
    assert par_id["vide-2"]["titre"] == "" and par_id["vide-2"]["repas"] == []
    # ingrédients aux champs nuls : estimation quand même (2 poulets comptés en pièces)
    assert par_id["vide-2"]["kcal"] and par_id["vide-2"]["nutrition_source"] == "estimation"
    assert par_id["vide-3"]["repas"] == ["Entrée"] and par_id["vide-3"]["nature"] == "Recette"
    assert par_id["vide-4"]["titre"] == "" and par_id["vide-4"]["source_url"] == ""
    assert par_id["vide-4"]["nature"] == "Recette" and par_id["vide-4"]["repas"] == ["Plat"]
    assert par_id["ok-1"]["kcal"] is None and par_id["ok-1"]["source_url"] == "https://a.fr/p"


def test_fiche_inutilisable_sautee_et_journalisee(client, avec_cle, monkeypatch, caplog):
    async def _all(force=False):
        return [{"id": "bon", "nom": "Gratin"}, {"id": "mauvais", "nom": "Quiche"}]
    monkeypatch.setattr(main.notion, "get_all_recipes", _all)
    monkeypatch.setattr(main.db, "get_all_enriched", lambda: _vide())
    orig = pont.fiche

    def _fiche(r, c):
        if r.get("id") == "mauvais":
            raise TypeError("donnée inattendue")
        return orig(r, c)
    monkeypatch.setattr(pont, "fiche", _fiche)
    with caplog.at_level("WARNING", logger="app.services.pont"):
        r = client.get("/api/pont/recettes", headers=H)
    assert r.status_code == 200
    assert [f["id"] for f in r.json()["recettes"]] == ["bon"]
    assert any("mauvais" in m and "TypeError" in m for m in caplog.messages)


async def _vide():
    return {}


def test_recherche_tolere_les_proprietes_vides(client, avec_cle, notion_troue):
    r = client.get("/api/pont/recettes/recherche", params={"q": "poulet basquaise"}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["meilleur"]["id"] == "ok-1"
    r = client.get("/api/pont/recettes/recherche", params={"q": "soupe"}, headers=H)
    assert r.json()["meilleur"]["id"] == "vide-3"


def test_import_tolere_les_proprietes_vides(client, avec_cle, notion_troue, monkeypatch):
    appels = {"extract": 0}
    _extraction(monkeypatch, appels, nom="Soupe")
    r = client.post("/api/pont/recettes/import", headers=H, json={"url": "https://b.fr/soupe"})
    assert r.status_code == 200, r.text
    assert (r.json()["id"], r.json()["doublon"]) == ("vide-3", "titre")


# ── Recherche ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("q", [
    "Poulet basquaise", "poulet BASQUAISE", "basquaise poulet", "Poulet à la basquaise",
    "poulet basquaise - Marmiton", "Poulets basquaises", "poulet basquiase",
])
def test_recherche_tolerante(client, notion_factice, avec_cle, q):
    r = client.get("/api/pont/recettes/recherche", params={"q": q}, headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["meilleur"] and body["meilleur"]["id"] == "p-1", body
    assert body["meilleur"]["url"] == "https://recettes.exemple/recette/p-1"


def test_recherche_accents(client, notion_factice, avec_cle):
    r = client.get("/api/pont/recettes/recherche", params={"q": "crepes chandeleur"}, headers=H)
    assert r.json()["meilleur"]["id"] == "c-3"


def test_recherche_sans_resultat(client, notion_factice, avec_cle):
    r = client.get("/api/pont/recettes/recherche", params={"q": "Poulet curry coco"}, headers=H)
    body = r.json()
    assert body["meilleur"] is None
    assert all(x["score"] >= pont.SEUIL_RESULTAT for x in body["resultats"])


def test_recherche_q_obligatoire(client, notion_factice, avec_cle):
    assert client.get("/api/pont/recettes/recherche", headers=H).status_code == 400


def test_score_unitaire():
    assert pont.score(pont.mots("Gâteau au chocolat"), pont.mots("chocolat gateaux")) == 1.0
    assert pont.score(pont.mots("Gratin dauphinois"), pont.mots("Gratin de pâtes")) < pont.SEUIL_RESULTAT
    assert pont.score(pont.mots(""), pont.mots("x")) == 0.0


def test_cle_url():
    a = pont.cle_url("https://www.Marmiton.org/recettes/r_1.aspx?utm_source=x#top")
    assert a == pont.cle_url("http://marmiton.org/recettes/r_1.aspx/") == "marmiton.org/recettes/r_1.aspx"
    assert pont.cle_url("pas une url") == ""


# ── Import ───────────────────────────────────────────────────────────────


def test_import_cree_puis_idempotent(client, notion_factice, avec_cle, monkeypatch):
    recettes, appels = notion_factice
    _extraction(monkeypatch, appels)
    url = "https://www.750g.com/tajine-d-agneau-aux-pruneaux-r1234.htm"

    r = client.post("/api/pont/recettes/import", json={"url": url}, headers=H)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["cree"] is True and body["doublon"] is None and body["avertissement"] == ""
    assert body["id"] == "neuf-1"
    assert body["url"] == "https://recettes.exemple/recette/neuf-1"
    assert body["titre"] == "Tajine d'agneau aux pruneaux"
    assert body["source_url"] == url
    # nutrition de la source gardée dans le cache local
    assert (body["kcal"], body["proteines"]) == (520, 34.0)
    assert appels == {"create": 1, "extract": 1}

    # même URL (variante www/suivi) : la recette existante, sans extraction ni création
    r2 = client.post("/api/pont/recettes/import", headers=H,
                     json={"url": "https://750g.com/tajine-d-agneau-aux-pruneaux-r1234.htm?utm=x"})
    assert r2.status_code == 200
    b2 = r2.json()
    assert (b2["cree"], b2["doublon"], b2["id"]) == (False, "url", "neuf-1")
    assert appels == {"create": 1, "extract": 1}


def test_import_url_deja_presente(client, notion_factice, avec_cle, monkeypatch):
    _, appels = notion_factice
    _extraction(monkeypatch, appels)
    r = client.post("/api/pont/recettes/import", headers=H,
                    json={"url": "https://www.marmiton.org/recettes/recette_poulet-basquaise_1.aspx"})
    assert r.status_code == 200
    assert (r.json()["id"], r.json()["doublon"]) == ("p-1", "url")
    assert appels == {"create": 0, "extract": 0}


def test_import_titre_deja_present(client, notion_factice, avec_cle, monkeypatch):
    _, appels = notion_factice
    _extraction(monkeypatch, appels, nom="GRATIN DAUPHINOIS")
    r = client.post("/api/pont/recettes/import", headers=H,
                    json={"url": "https://www.cuisineaz.com/recettes/gratin-dauphinois-1.aspx"})
    assert r.status_code == 200
    assert (r.json()["id"], r.json()["doublon"], r.json()["cree"]) == ("g-2", "titre", False)
    assert appels["create"] == 0


@pytest.mark.parametrize("corps", [{}, {"url": ""}, {"url": "ftp://a.fr/x"}, {"url": "javascript:alert(1)"}])
def test_import_url_invalide(client, notion_factice, avec_cle, corps):
    assert client.post("/api/pont/recettes/import", json=corps, headers=H).status_code == 400


def test_import_page_illisible(client, notion_factice, avec_cle, monkeypatch):
    _, appels = notion_factice
    _extraction(monkeypatch, appels, nom="", ingredients=[], source="error")
    r = client.post("/api/pont/recettes/import", json={"url": "https://a.fr/r"}, headers=H)
    assert r.status_code == 422 and appels["create"] == 0


def test_import_notion_en_panne(client, notion_factice, avec_cle, monkeypatch):
    _, appels = notion_factice
    _extraction(monkeypatch, appels)

    async def _boom(*a, **k):
        raise RuntimeError("secret interne")
    monkeypatch.setattr(main.notion, "create_recipe", _boom)
    r = client.post("/api/pont/recettes/import", json={"url": "https://a.fr/r"}, headers=H)
    assert r.status_code == 502 and "secret interne" not in r.text
