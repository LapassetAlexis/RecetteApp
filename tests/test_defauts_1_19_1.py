"""Défauts corrigés en 1.19.1 : créations Notion interrompues, enrichissement,
import par URL, liste Courses U longue, cache des recettes. Aucun appel réseau."""

import asyncio
import json

import httpx
import pytest

import app.llm_client as L
import app.main as main
from app.notion_client import NotionClient
from app.services import coursesu
from app.services.backup import ingredients_from_text
from app.services.enrichissement import enrich_one
from app.text_utils import parse_ingredient_line
from tests.aides import _case, _construire, _recipe


def _async(valeur=None):
    async def f(*a, **k):
        return valeur
    return f


# ── Création depuis la semaine ───────────────────────────────────────────


@pytest.mark.parametrize("url, corps", [
    ("free-meal", {"nom": "Steak", "ingredients": "200 g de steak"}),
    ("brique", {"nom": "Steak", "slot": "plat", "base": ["Viande"]}),
])
def test_creation_interrompue_ne_laisse_pas_de_recette_orpheline(client, monkeypatch, url, corps):
    """Notion crée la fiche puis refuse les ingrédients : la fiche est archivée.
    Sinon chaque nouvel essai ajoutait un doublon au livre de recettes."""
    poulet, archives = _recipe("Poulet", id="p1"), []
    monkeypatch.setattr(main.notion, "get_all_recipes", _async([poulet]))
    monkeypatch.setattr(main.notion, "create_recipe", _async({"id": "neuve", "url": ""}))

    async def _refus(*a, **k):
        raise httpx.ConnectError("coupé")

    async def _archive(pid):
        archives.append(pid)
    monkeypatch.setattr(main.notion, "update_ingredients", _refus)
    monkeypatch.setattr(main.notion, "archive_recipe", _archive)
    pid = _construire(client, [_case(1, "soir", poulet, persons=2)])
    r = client.post(f"/api/{url}/{pid}", json={"jour": 1, "moment": "soir", **corps})
    assert r.json().get("error")
    assert archives == ["neuve"]


# ── Enrichissement par lot ───────────────────────────────────────────────


def test_enrichissement_extrait_pour_les_portions_de_la_recette(client, monkeypatch):
    """Recette réglée sur 6 portions : des quantités pour 4 rangées sous une
    base de 6 donnaient des courses trop faibles d'un tiers."""
    demandes = []

    async def _extrait(nom, url="", nb_personnes=4):
        demandes.append(nb_personnes)
        return {"ingredients": [{"nom": "riz", "quantite": "600", "unite": "g"}]}
    monkeypatch.setattr(main.llm, "extract_ingredients", _extrait)
    monkeypatch.setattr(main.notion, "update_ingredients", _async({}))
    asyncio.run(main.db.save_enriched("r6", "Risotto", base_servings=6))
    recette = {"id": "r6", "nom": "Risotto", "url": "https://exemple.test/risotto"}
    assert asyncio.run(enrich_one(recette)) == "enriched"
    assert demandes == [6]


def test_enrichissement_garde_le_lien_de_sous_recette_dans_notion(client, monkeypatch):
    """La copie Notion sert à restaurer la base : sans la mention
    « (sous-recette, n portions) », le lien vers la pâte était perdu."""
    ecrits = []

    async def _ecrit(nid, texte):
        ecrits.append(texte)
    monkeypatch.setattr(main.notion, "update_ingredients", _ecrit)
    ings = [{"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": 4}},
            {"nom": "mozzarella", "quantite": "200", "unite": "g"}]
    asyncio.run(main.db.save_enriched("pz", "Pizza", ingredients=json.dumps(ings)))
    asyncio.run(enrich_one({"id": "pz", "nom": "Pizza"}))
    relus = ingredients_from_text(ecrits[0], {"pâte à pizza": "pp"})
    assert relus[0].get("sous_recette") == {"id": "pp", "portions": 4}


# ── Import par URL ───────────────────────────────────────────────────────


def test_page_inaccessible_aucune_recette_inventee(monkeypatch):
    """L'IA était interrogée sans texte ni nom (« utilise tes connaissances sur
    cette recette ») : sa réponse ne pouvait être qu'une invention."""
    llm = L.LLMClient()
    monkeypatch.setattr(L, "_safe_fetch_html", _async(""))

    async def _ia(*a, **k):
        return json.dumps({"nom": "Tarte inventée", "ingredients": ["3 pommes"]})
    monkeypatch.setattr(llm, "_chat", _ia)
    r = asyncio.run(llm.extract_recipe_from_url("https://exemple.test/404"))
    assert r["nom"] == "" and r["ingredients"] == [] and r["source"] == "error"


def test_jsonld_ingredients_en_texte_simple():
    """`recipeIngredient` en texte : lu lettre par lettre, il donnait « 3 », « p », « o »…"""
    html = ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"Recipe",'
            '"name":"Tarte","recipeIngredient":"3 pommes"}</script>')
    assert L._extract_jsonld_recipe(html)["ingredients"] == ["3 pommes"]


@pytest.mark.parametrize("ip", ["100.64.0.1", "::ffff:192.168.1.1", "::ffff:100.100.1.1", "192.0.0.8"])
def test_adresses_non_publiques_refusees(monkeypatch, ip):
    """100.64.0.0/10 (réseau privé type Tailscale) passait pour une adresse publique."""
    monkeypatch.setattr(L.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 0))])
    assert asyncio.run(L._is_public_http_url("https://piege.test/")) is False


@pytest.mark.parametrize("ip", ["93.184.216.34", "2606:2800:220:1::1"])
def test_adresses_publiques_acceptees(monkeypatch, ip):
    monkeypatch.setattr(L.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 0))])
    assert asyncio.run(L._is_public_http_url("https://site.test/")) is True


def test_attente_imposee_par_l_ia_bornee(monkeypatch):
    """« Retry-After: 3600 » laissait la page tourner une heure."""
    llm, attentes = L.LLMClient(), []
    monkeypatch.setattr(L.settings, "deepseek_api_key", "sk-test")

    async def _limite(*a, **k):
        req = httpx.Request("POST", "http://x")
        raise httpx.HTTPStatusError("429", request=req, response=httpx.Response(
            429, headers={"Retry-After": "3600"}, request=req))

    async def _dort(s):
        attentes.append(s)
    monkeypatch.setattr(llm, "_chat_deepseek", _limite)
    monkeypatch.setattr(L.asyncio, "sleep", _dort)
    with pytest.raises(L.LLMError):
        asyncio.run(llm._chat("s", "u"))
    assert attentes and max(attentes) <= 30


# ── Courses U ────────────────────────────────────────────────────────────


def test_liste_longue_aucun_article_perdu(monkeypatch):
    """Au-delà de 40 articles, la fin de la liste disparaissait sans un mot."""
    cherches = []

    async def _cherche(article, quantite, *a):
        cherches.append(article)
        return {"article": article, "choix": {"pid": "1"}, "candidats": [{"pid": "1"}]}
    monkeypatch.setattr(coursesu, "produits_connus", _async([]))
    monkeypatch.setattr(coursesu, "rapprocher_article", _cherche)
    liste = "\n".join(f"- article{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(45))
    r = asyncio.run(coursesu.rapprocher({}, liste))
    assert len(r["lignes"]) == 45
    assert len(cherches) == 40                                   # pas de recherche en plus
    assert all(lg["choix"] is None for lg in r["lignes"][40:])   # à choisir à la main


# ── Cache des recettes ───────────────────────────────────────────────────


def test_lecture_commencee_avant_une_ecriture_n_est_pas_gardee(monkeypatch):
    """Une lecture lente, partie avant l'ajout d'une recette, remettait
    l'ancienne liste en cache : la recette manquait pendant une minute."""
    async def go():
        nc, catalogue, depart = NotionClient(), ["ancienne"], asyncio.Event()

        async def _lit():
            vu = list(catalogue)
            depart.set()
            await asyncio.sleep(0.01)
            return vu
        nc._fetch_all_recipes = _lit
        lecture = asyncio.create_task(nc.get_all_recipes())
        await depart.wait()
        catalogue.append("nouvelle")
        nc.invalidate_cache()
        await lecture
        return await nc.get_all_recipes()
    assert asyncio.run(go()) == ["ancienne", "nouvelle"]


# ── Quantités ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ligne, attendu", [
    ("1 000 g de farine", ("farine", "1000", "g")),
    ("1 000 grammes de farine", ("farine", "1000", "g")),
    ("1 000 gr de farine", ("farine", "1000", "g")),
    ("1\u202f500 ml de lait", ("lait", "1500", "ml")),
    ("farine : 1 000 g", ("farine", "1000", "g")),
    ("1 1/2 l de lait", ("lait", "1.5", "l")),
    ("2 125 g de mozzarella", ("125 g de mozzarella", "2", "")),   # deux boules : inchangé
    ("1 200", ("200", "1", "")),
])
def test_espace_des_milliers(ligne, attendu):
    """« 1 000 g de farine » devenait 1 × « 000 g de farine »."""
    i = parse_ingredient_line(ligne)
    assert (i["nom"], i["quantite"], i["unite"]) == attendu
