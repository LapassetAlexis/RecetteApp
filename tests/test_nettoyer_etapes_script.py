"""Script scripts.nettoyer_etapes : dry-run sans écriture, application après
sauvegarde, recette douteuse jamais touchée, restauration (Notion simulé)."""

import asyncio
import json

import httpx

from app.notion_client import NotionClient
from scripts import nettoyer_etapes as ne


def _b(bid, t, txt):
    return {"id": bid, "type": t, t: {"rich_text": [{"type": "text", "plain_text": txt, "text": {"content": txt},
                                                     "annotations": {"bold": False}}]}}


WOK = [_b("p0", "paragraph", "Préparation"), _b("p1", "paragraph", "Étape 1"),
       _b("n1", "numbered_list_item", "1. Coupez le poulet en lamelles."),
       _b("n2", "numbered_list_item", "Pour la sauce :"),
       _b("n3", "numbered_list_item", "Mélangez soja et miel."),
       _b("n4", "numbered_list_item", "Servez aussitôt.")]
DOUTE = [_b("d1", "paragraph", "Préparation"), _b("d2", "paragraph", "200 g de nouilles"),
         _b("d3", "paragraph", "Cuire.")]
PROPRE = [_b("c1", "numbered_list_item", "Cuire.")]
PAGES = {"wok": WOK, "doute": DOUTE, "propre": PROPRE}
RECETTES = [{"id": "wok", "nom": "Wok de poulet aux légumes et nouilles", "ingredients_text": "200 g nouilles"},
            {"id": "doute", "nom": "Nouilles sautées", "ingredients_text": "200 g nouilles"},
            {"id": "propre", "nom": "Riz", "ingredients_text": "riz"}]


def _lancer(monkeypatch, tmp_path, fn):
    monkeypatch.undo()
    reqs: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        reqs.append(req)
        parts = req.url.path.split("/")
        if req.method == "GET" and parts[-1] == "children":
            return httpx.Response(200, json={"results": PAGES[parts[-2]], "has_more": False})
        return httpx.Response(200, json={})

    async def fetch(self):
        return RECETTES

    orig_http = NotionClient._http

    def http(self):
        c = orig_http(self)
        if not isinstance(c._transport, httpx.MockTransport):
            self._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return self._client

    monkeypatch.setattr(NotionClient, "_fetch_all_recipes", fetch)
    monkeypatch.setattr(NotionClient, "_http", http)
    monkeypatch.setattr("app.config.settings.database_path", str(tmp_path / "absent" / "x.db"))
    return asyncio.run(fn()), reqs


def test_dry_run_liste_sans_ecrire(monkeypatch, tmp_path, capsys):
    stats, reqs = _lancer(monkeypatch, tmp_path, lambda: ne.run(False, "", tmp_path / "bk"))
    assert stats["a_nettoyer"] == 1 and stats["a_verifier"] == 1 and stats["propres"] == 1
    assert all(r.method == "GET" for r in reqs)
    assert not (tmp_path / "bk").exists()
    out = capsys.readouterr().out
    assert "− retirée   « Préparation »  (titre de section)" in out
    assert "« Mélangez soja et miel. »  →  « Pour la sauce : Mélangez soja et miel. »" in out
    assert "renumérotées : 3→1, 5→2, 6→3" in out
    assert "Nouilles sautées  [doute]  — À VÉRIFIER (non modifiée)" in out


def test_apply_sauvegarde_puis_ecrit_seulement_la_recette_sure(monkeypatch, tmp_path):
    stats, reqs = _lancer(monkeypatch, tmp_path, lambda: ne.run(True, "", tmp_path / "bk"))
    assert stats["ecrites"] == 1
    ecritures = [r for r in reqs if r.method != "GET"]
    touches = {r.url.path.split("/")[-1] for r in ecritures}
    assert touches == {"p0", "p1", "n1", "n2", "n3"}  # rien sur « doute » ni « propre »
    patch_n3 = next(r for r in ecritures if r.url.path.endswith("/n3"))
    assert json.loads(patch_n3.content)["numbered_list_item"]["rich_text"][0]["text"]["content"] \
        == "Pour la sauce : Mélangez soja et miel."
    [sauvegarde] = list((tmp_path / "bk").glob("etapes-*.json"))
    data = json.loads(sauvegarde.read_text())
    wok = next(r for r in data["recettes"] if r["id"] == "wok")
    assert wok["blocs"] == WOK and set(wok["operations"]["supprimer"]) == {"p0", "p1", "n2"}
    assert "operations" not in next(r for r in data["recettes"] if r["id"] == "doute")

    # Restauration : blocs retirés désarchivés, textes d'origine remis.
    async def rest():
        nc = NotionClient()
        return await ne.restaurer(nc, sauvegarde)
    n, reqs2 = _lancer(monkeypatch, tmp_path, rest)
    assert n == 1
    unarch = {r.url.path.split("/")[-1] for r in reqs2 if json.loads(r.content).get("archived") is False}
    assert unarch == {"p0", "p1", "n2"}
    remis = next(r for r in reqs2 if r.url.path.endswith("/n3"))
    assert json.loads(remis.content)["numbered_list_item"]["rich_text"][0]["text"]["content"] \
        == "Mélangez soja et miel."


def test_filtre_par_nom(monkeypatch, tmp_path):
    stats, _ = _lancer(monkeypatch, tmp_path, lambda: ne.run(False, "wok", tmp_path / "bk"))
    assert stats["lues"] == 1
