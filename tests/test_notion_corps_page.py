"""Corps d'une page Notion : rien n'est coupé ni perdu (httpx.MockTransport)."""

import httpx
import pytest

from tests.test_notion_ecritures import _block, _body, _patches, _run


def _textes(req):
    return ["".join(s["text"]["content"] for s in b[b["type"]]["rich_text"]) for b in _body(req)["children"]]


def test_une_etape_longue_est_ecrite_en_entier():
    etape = "Mélanger la farine et le lait, puis laisser reposer. " * 60   # plus de 3 000 caractères
    _, reqs = _run(lambda req: httpx.Response(200, json={}),
                   lambda nc: nc.append_instructions("p1", etape))
    assert _textes(reqs[0])[-1] == etape.strip()
    segments = _body(reqs[0])["children"][-1]["numbered_list_item"]["rich_text"]
    assert all(len(s["text"]["content"]) <= 2000 for s in segments)


def test_plus_de_cent_etapes_partent_en_plusieurs_envois():
    # Notion refuse (400) plus de 100 blocs dans une même requête.
    def handler(req):
        return httpx.Response(400 if len(_body(req)["children"]) > 100 else 200, json={})
    etapes = [f"Cuire {i} minutes." for i in range(1, 131)]
    _, reqs = _run(handler, lambda nc: nc.append_instructions("p1", "\n".join(etapes)))
    assert [t for r in reqs for t in _textes(r)][1:] == etapes


def test_ingredients_en_blocs_ni_coupes_ni_refuses():
    lignes = [f"ingrédient {i} " + "x" * 250 for i in range(120)]

    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json={"icon": {"emoji": "🍰"}})
        if not req.url.path.endswith("/children"):
            return httpx.Response(400, json={"message": "Ingrédients is not a property"})
        return httpx.Response(400 if len(_body(req)["children"]) > 100 else 200, json={})
    _, reqs = _run(handler, lambda nc: nc.update_ingredients("p1", "\n".join(f"- {x}" for x in lignes)))
    envois = [r for r in _patches(reqs) if r.url.path.endswith("/children")]
    assert [t for r in envois for t in _textes(r)][1:] == lignes


def _page(blocs, append=200, delete=200):
    """Page simulée : `restants` = blocs encore présents ; `ajouts` = textes ajoutés."""
    restants, ajouts = [b["id"] for b in blocs], []

    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json={"results": blocs, "has_more": False})
        if req.method == "DELETE":
            if delete < 400:
                restants.remove(req.url.path.rsplit("/", 1)[1])
            return httpx.Response(delete, json={})
        if append < 400:
            ajouts.extend(_textes(req))
        return httpx.Response(append, json={})
    return handler, restants, ajouts


def test_ecriture_refusee_les_anciennes_etapes_restent():
    handler, restants, _ = _page([_block("numbered_list_item", "Cuire.")], append=500)
    with pytest.raises(httpx.HTTPStatusError):
        _run(handler, lambda nc: nc.rewrite_recipe_body("p1", "Rôtir."))
    assert restants == ["Cuire."]


def test_suppression_refusee_est_signalee():
    # Sans cela : « enregistré », alors que l'ancienne étape reste affichée avec la nouvelle.
    handler, _, _ = _page([_block("numbered_list_item", "Cuire.")], delete=500)
    with pytest.raises(httpx.HTTPStatusError):
        _run(handler, lambda nc: nc.rewrite_recipe_body("p1", "Rôtir."))


def test_une_suppression_refusee_n_arrete_pas_les_autres():
    # Sinon toutes les anciennes étapes restaient en double avec les nouvelles.
    normal, restants, _ = _page([_block("numbered_list_item", t) for t in ("A.", "B.", "C.")])

    def handler(req):
        if req.method == "DELETE" and req.url.path.endswith("/A."):
            return httpx.Response(500, json={})
        return normal(req)
    with pytest.raises(httpx.HTTPStatusError):
        _run(handler, lambda nc: nc.rewrite_recipe_body("p1", "Rôtir."))
    assert restants == ["A."]


def test_bloc_deja_supprime_n_est_pas_une_erreur():
    handler, _, ajouts = _page([_block("numbered_list_item", "Cuire.")], delete=404)
    _run(handler, lambda nc: nc.rewrite_recipe_body("p1", "Rôtir."))
    assert ajouts[-1] == "Rôtir."


def test_page_illisible_rien_n_est_ajoute():
    # Sinon les nouvelles étapes s'ajoutaient aux anciennes, jamais supprimées.
    def handler(req):
        return httpx.Response(500 if req.method == "GET" else 200, json={})
    reqs = []
    with pytest.raises(httpx.HTTPError):
        _run(lambda r: (reqs.append(r), handler(r))[1], lambda nc: nc.rewrite_recipe_body("p1", "Rôtir."))
    assert _patches(reqs) == []


def test_lecture_interrompue_ne_rend_pas_des_etapes_tronquees():
    # Une liste partielle ouvrait « Modifier » avec la moitié des étapes :
    # enregistrer effaçait les autres.
    def handler(req):
        if "start_cursor" in str(req.url):
            return httpx.Response(500)
        return httpx.Response(200, json={"results": [_block("numbered_list_item", "Cuire.")],
                                         "has_more": True, "next_cursor": "c2"})
    blocs, _ = _run(handler, lambda nc: nc._list_children("p1"))
    assert blocs is None


def test_titre_en_plusieurs_segments_lu_en_entier():
    # Un mot en gras dans le titre Notion le coupe en segments.
    from app.notion_client import NotionClient
    page = {"id": "p1", "properties": {"Nom": {"title": [{"plain_text": "Tarte "}, {"plain_text": "aux pommes"}]}}}
    assert NotionClient()._parse_page(page)["nom"] == "Tarte aux pommes"
