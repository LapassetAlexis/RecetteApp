"""Script scripts.nettoyer_etapes : dry-run sans écriture, application après
sauvegarde, recette douteuse jamais touchée, découpage, portions et durée
renseignées si vides, restauration, mode hors ligne (Notion simulé)."""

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
WRAP = [_b("w1", "paragraph", "2 Personnes    Préparation 10mn   Cuisson 9mn    470 cal"),
        _b("w2", "paragraph", "Coupez l'avocat.\n• Faites chauffer l'huile.\n• Repliez la tortilla.")]
PAGES = {"wok": WOK, "doute": DOUTE, "propre": PROPRE, "wrap": WRAP}
RECETTES = [{"id": "wok", "nom": "Wok de poulet aux légumes et nouilles", "ingredients_text": "200 g nouilles",
             "portions_notion": 4},
            {"id": "doute", "nom": "Nouilles sautées", "ingredients_text": "200 g nouilles", "portions_notion": 4},
            {"id": "propre", "nom": "Riz", "ingredients_text": "riz", "portions_notion": 4},
            {"id": "wrap", "nom": "Wrap avocat", "ingredients_text": "1 avocat", "portions_notion": None}]


def _lancer(monkeypatch, tmp_path, fn):
    monkeypatch.undo()
    reqs: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        reqs.append(req)
        parts = req.url.path.split("/")
        if req.method == "GET" and parts[-1] == "children":
            return httpx.Response(200, json={"results": PAGES[parts[-2]], "has_more": False})
        if req.method == "PATCH" and parts[-1] == "children":
            n = len(json.loads(req.content)["children"])
            return httpx.Response(200, json={"results": [{"id": f"neuf{i}"} for i in range(n)]})
        return httpx.Response(200, json={})

    async def pages(nc):
        return [dict(r) for r in RECETTES]

    orig_http = NotionClient._http

    def http(self):
        c = orig_http(self)
        if not isinstance(c._transport, httpx.MockTransport):
            self._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return self._client

    monkeypatch.setattr(ne, "_pages", pages)
    monkeypatch.setattr(NotionClient, "_http", http)
    monkeypatch.setattr("app.config.settings.database_path", str(tmp_path / "app.db"))
    return asyncio.run(fn()), reqs


def test_dry_run_liste_sans_ecrire(monkeypatch, tmp_path, capsys):
    stats, reqs = _lancer(monkeypatch, tmp_path, lambda: ne.run(False, "", tmp_path / "bk"))
    assert stats["a_nettoyer"] == 2 and stats["a_verifier"] == 1 and stats["propres"] == 1
    assert all(r.method == "GET" for r in reqs)
    assert not (tmp_path / "bk").exists()
    out = capsys.readouterr().out
    assert "− retirée   « Préparation »  (titre de section)" in out
    assert "« Mélangez soja et miel. »  →  « Pour la sauce : Mélangez soja et miel. »" in out
    assert "renumérotées : 3→1, 5→2, 6→3" in out
    assert "Nouilles sautées  [doute]  — À VÉRIFIER (non modifiée)" in out
    assert "÷ découpée" in out and "+ portions : 2 (champ vide)" in out and "+ durée : 19 min (champ vide)" in out


def test_apply_sauvegarde_ecrit_les_recettes_sures_puis_restaure(monkeypatch, tmp_path):
    stats, reqs = _lancer(monkeypatch, tmp_path, lambda: ne.run(True, "", tmp_path / "bk"))
    assert stats["ecrites"] == 2
    ecritures = [r for r in reqs if r.method != "GET"]
    touches = {r.url.path.split("/")[-1] for r in ecritures}
    assert touches == {"p0", "p1", "n1", "n2", "n3", "w1", "w2", "children", "wrap"}  # rien sur doute/propre
    patch_n3 = next(r for r in ecritures if r.url.path.endswith("/n3"))
    assert json.loads(patch_n3.content)["numbered_list_item"]["rich_text"][0]["text"]["content"] \
        == "Pour la sauce : Mélangez soja et miel."
    # Découpage : 1er morceau réécrit sur place, la suite insérée juste après.
    insert = next(r for r in ecritures if r.url.path.endswith("/wrap/children"))
    corps = json.loads(insert.content)
    assert corps["after"] == "w2"
    assert [c["paragraph"]["rich_text"][0]["text"]["content"] for c in corps["children"]] == [
        "Faites chauffer l'huile.", "Repliez la tortilla."]
    portions = next(r for r in ecritures if r.url.path.endswith("/pages/wrap"))
    assert json.loads(portions.content) == {"properties": {"Portions": {"number": 2}}}

    async def duree():
        from app.database import Database
        return await Database().get_enriched("wrap")
    cache, _ = _lancer(monkeypatch, tmp_path, duree)
    assert cache["cuisson_minutes"] == 19 and cache["base_servings"] == 2

    [sauvegarde] = list((tmp_path / "bk").glob("etapes-*.json"))
    data = json.loads(sauvegarde.read_text())
    wok = next(r for r in data["recettes"] if r["id"] == "wok")
    assert wok["blocs"] == WOK and set(wok["operations"]["supprimer"]) == {"p0", "p1", "n2"}
    assert "operations" not in next(r for r in data["recettes"] if r["id"] == "doute")
    wrap = next(r for r in data["recettes"] if r["id"] == "wrap")
    assert wrap["operations"]["ajoutes"] == ["neuf0", "neuf1"] and wrap["operations"]["cache_cree"]

    async def rest():
        return await ne.restaurer(NotionClient(), sauvegarde)
    n, reqs2 = _lancer(monkeypatch, tmp_path, rest)
    assert n == 2
    corps2 = {r.url.path.split("/")[-1]: json.loads(r.content or b"{}") for r in reqs2}
    assert {k for k, v in corps2.items() if v.get("archived") is False} == {"p0", "p1", "n2", "w1"}
    assert corps2["n3"]["numbered_list_item"]["rich_text"][0]["text"]["content"] == "Mélangez soja et miel."
    assert {r.url.path.split("/")[-1] for r in reqs2 if r.method == "DELETE"} == {"neuf0", "neuf1"}
    assert corps2["wrap"] == {"properties": {"Portions": {"number": None}}}
    cache, _ = _lancer(monkeypatch, tmp_path, duree)
    assert cache is None  # ligne de cache créée par le nettoyage : retirée


def test_export_puis_dry_run_hors_ligne(monkeypatch, tmp_path, capsys):
    fichier = tmp_path / "pages.json"
    _lancer(monkeypatch, tmp_path, lambda: ne.exporter(fichier))
    assert len(json.loads(fichier.read_text())["recettes"]) == 4
    monkeypatch.undo()
    stats = asyncio.run(ne.run(True, "wok", tmp_path / "bk", depuis=fichier))
    assert stats["lues"] == 1 and stats["a_nettoyer"] == 1 and stats["ecrites"] == 0
    assert not (tmp_path / "bk").exists()


def test_portions_et_duree_deja_renseignees_non_ecrites():
    plan = ne.planifier({"id": "x", "nom": "x"}, WRAP, ["1 avocat"], portions_notion=None,
                        cache={"base_servings": 4, "cuisson_minutes": 15})
    assert plan.portions is None and plan.minutes is None
    assert plan.notes == ["portions lues : 2, non écrites (déjà 4)", "durée lue : 19 min, non écrite (déjà 15 min)"]


def test_ecrire_json_cree_le_dossier_absent(tmp_path):
    cible = tmp_path / "data" / "backups" / "export.json"
    ne._ecrire_json(cible, {"ok": 1})
    assert json.loads(cible.read_text(encoding="utf-8")) == {"ok": 1}
