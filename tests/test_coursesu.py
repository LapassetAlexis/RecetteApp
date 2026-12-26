"""Courses U : lecture de la liste, badges et offres, rapprochement, client
MCP et remplissage du panier. Le serveur MCP et l'IA sont toujours simulés :
aucun test ne touche au vrai panier."""

import asyncio
import time

import pytest

import app.main as main
from app.services import coursesu, coursesu_historique, coursesu_panier
from app.services import coursesu_mcp as mcp
from app.services.coursesu_texte import (
    classer_historique,
    decode_offre,
    format_proche,
    prix_unitaire_effectif,
    promo_plus_interessante,
    qte_badge,
    quantite_format,
    ressemblance,
)

RAYON_LAIT = "Produits laitiers, oeufs et fromages > Laits > Laits demi-écrémés"


def produit(pid, nom, prix, unite, per="l", package="6 x 1 L", rayon=RAYON_LAIT, **kw):
    return {"pid": pid, "ean": None, "name": nom, "brand": kw.pop("brand", "PRODUIT U"), "price": prix,
            "unitPrice": {"value": unite, "per": per}, "oldPrice": None, "offer": None, "badge": None,
            "promotion": None, "package": package, "aisle": rayon, "url": None, **kw}


# ── Badges et offres ─────────────────────────────────────────────────

@pytest.mark.parametrize("badge, attendu", [
    ("FRANCE Qté : 2", 2), ("COTE D'IVOIRE Qté : 12", 12), ("Qte: 3", 3),
    ("Voir la fiche produit", None), (None, None), ("", None),
])
def test_qte_badge(badge, attendu):
    assert qte_badge(badge) == attendu


@pytest.mark.parametrize("offer, remise, carte, immediate", [
    ("20% EN €", 0.20, True, False),
    ("7 +1 offert", 0.125, False, False),
    ("2+1 OFFERT", 0.3333, False, False),
    ("-80% SUR LE 2ÈME", 0.40, False, False),
    ("-50% sur le 3eme", 0.1667, False, False),
    ("-34%", 0.34, False, True),
])
def test_decode_offre(offer, remise, carte, immediate):
    o = decode_offre(offer)
    assert o["libelle"] == offer
    assert o["remise"] == pytest.approx(remise, abs=1e-3)
    assert o["carte_u"] is carte and o["immediate"] is immediate


def test_decode_offre_carte_u_lue_dans_le_badge_et_rien_sinon():
    o = decode_offre("2+1 OFFERT", "AVANTAGE CARTE U pour un retrait jusqu'au 20/12")
    assert o["carte_u"] is True
    assert decode_offre(None, "PRIX BAS") is None
    assert decode_offre("LOT EXCEPTIONNEL")["remise"] == 0.0


def test_prix_effectif_sans_double_remise():
    # « -34% » avec prix barré : déjà dans unitPrice
    p = produit("1", "x", 2.0, 1.0, oldPrice=3.0, offer="-34%")
    assert prix_unitaire_effectif(p) == (1.0, "l")
    # offre de lot : appliquée au prix unitaire affiché
    assert prix_unitaire_effectif(produit("2", "x", 6.48, 1.08, offer="20% EN €")) == (0.864, "l")
    assert prix_unitaire_effectif({"unitPrice": None}) is None


def test_formats():
    assert quantite_format("6 x 1 L") == (6.0, "l")
    assert quantite_format("6 x 50 cl") == (3.0, "l")
    assert quantite_format("500 g") == (0.5, "kg")
    assert quantite_format("1.5 L") == (1.5, "l")
    assert quantite_format("x4 · 140 g") == (0.14, "kg")
    assert quantite_format(None) is None
    assert format_proche({"package": "6 x 1 L"}, {"package": "6 x 50 cl"})
    assert not format_proche({"package": "6 x 1 L"}, {"package": "1 L"})
    assert not format_proche({"package": "1 L"}, {"package": "1 kg"})


# ── Promo plus intéressante ──────────────────────────────────────────

def test_promo_retenue_seulement_au_dela_de_15_pourcent():
    choisi = produit("403997", "Lait UHT demi écrémé 6x1L", 6.0, 1.0)
    bbc = produit("7634896", "Lait Bleu Blanc Coeur 6x1L", 6.48, 1.08, offer="20% EN €")   # 0,864 €/L : -13,6 %
    lot = produit("9", "Lait X 6x1L", 6.6, 1.10, offer="-80% SUR LE 2ÈME")                  # 0,66 €/L : -34 %
    autre_rayon = produit("8", "Lait fermenté", 3.0, 0.5, offer="-80% SUR LE 2ÈME",
                          rayon="Produits laitiers > Laits > Laits frais et fermentés")
    sans_promo = produit("7", "Lait 1er prix", 5.0, 0.5)
    assert promo_plus_interessante(choisi, [bbc]) is None
    assert promo_plus_interessante(choisi, [bbc, autre_rayon, sans_promo]) is None
    p = promo_plus_interessante(choisi, [bbc, lot, autre_rayon, sans_promo])
    assert p["pid"] == "9" and p["gain"] == pytest.approx(0.34, abs=1e-3)
    assert p["offre"]["remise"] == pytest.approx(0.4)


def test_promo_ecarte_un_format_trop_different():
    choisi = produit("1", "Lait 6x1L", 6.0, 1.0)
    petit = produit("2", "Lait 50cl", 0.5, 1.0, package="50 cl", offer="2+1 OFFERT")
    assert promo_plus_interessante(choisi, [petit]) is None


# ── Ressemblance ─────────────────────────────────────────────────────

def test_ressemblance_et_historique():
    assert ressemblance("lait demi-écrémé", "Lait UHT 1/2 écrémé ALSACE LAIT") == 1.0
    assert ressemblance("lait demi-écrémé", "Citron jaune") == 0.0
    connus = [
        {"pid": "1", "libelle": "Lait UHT demi écrémé - 6 briques de 1L", "marque": "PRODUIT U", "frequence": 5},
        {"pid": "2", "libelle": "Lait demi-écrémé LAIT DE FRANCE", "marque": None, "frequence": 1},
        {"pid": "3", "libelle": "Poireau", "marque": None, "frequence": 9},
    ]
    res = classer_historique("lait demi-écrémé", connus)
    assert [p["pid"] for p in res] == ["1", "2"]
    assert res[0]["score"] == 1.0


@pytest.mark.parametrize("article, libelle, proche", [
    ("Poivron rouge", "Oignon rouge", False),
    ("Poivron vert", "Haricots verts très fins PRIX MINI - 1 kg", False),
    ("Poivron vert", "Boisson Gazeuse au Thé Glacé Citron Vert - LIPTONIC", False),
    ("Poivron vert", "Trio de poivrons U 600g", False),
    ("Tomates", "Purée de tomates PRIX MINI - brique 500g", False),
    ("Concentré de tomates", "Jus à base de concentré ananas brique 1litre", False),
    ("Pommes de terre", "Pomme Golden", False),
    ("Tomates", "Sauce tomate cuisinée nature HEINZ, 520g", False),
    ("Poivron rouge", "Mélange de légumes grillés poivrons rouges", False),
    ("Poivron rouge", "Poivron rouge", True),
    ("Poivrons rouges", "Poivron rouge", True),
    ("Tomates", "Tomate ronde PRIX MINI - Filet 1kg", True),
    ("Brocolis", "Chou brocoli", True),
    ("Oeufs", "6 œufs frais", True),
    ("Pommes de terre", "Pommes de terre de consommation 2,5kg", True),
    ("Concentré de tomates", "Double concentré de tomates 28%", True),
    ("Petits pois", "BONDUELLE Petits pois extra fins", True),
    ("Crème fraîche", "Creme fraiche epaisse", True),
])
def test_le_nom_principal_doit_correspondre(article, libelle, proche):
    assert (ressemblance(article, libelle) >= 0.5) is proche


def test_historique_hors_sujet_laisse_la_place_a_la_recherche(site, monkeypatch):
    connus = [{"pid": "7", "libelle": "Oignon rouge", "marque": None, "frequence": 3, "prix": 1.5},
              {"pid": "8", "libelle": "Haricots verts très fins", "marque": None, "frequence": 4, "prix": 1.39}]
    assert classer_historique("Poivron rouge", connus) == []
    assert classer_historique("Poivron vert", connus) == []
    site.recherche["Poivron rouge"] = [produit("31", "Poivron rouge", None, 4.99, per="kg", package=None)]
    _ia(monkeypatch, None)
    ligne = asyncio.run(coursesu.rapprocher_article("Poivron rouge", 1, connus))
    assert [c["pid"] for c in ligne["candidats"]] == ["31"]
    assert ligne["choix"] is None or ligne["choix"]["pid"] == "31"


# ── Client MCP ───────────────────────────────────────────────────────

def test_lecture_sse_et_resultat():
    corps = ('event: message\n'
             'data: {"result":{"content":[{"type":"text","text":"{\\"ok\\":1}"}]},"jsonrpc":"2.0","id":1}\n')
    assert mcp.resultat_outil(mcp.lire_reponse(corps)) == {"ok": 1}


def test_session_expiree_donne_le_lien_novnc():
    texte = ('Courses U login required (no session, or the session expired). Open '
             'http://192.0.2.10:6080/vnc.html?autoconnect=1&password=abc from the local network, then click')
    rpc = {"result": {"isError": True, "content": [{"type": "text", "text": texte}]}}
    with pytest.raises(mcp.CoursesuIndisponible) as e:
        mcp.resultat_outil(rpc)
    assert e.value.lien == "http://192.0.2.10:6080/vnc.html?autoconnect=1&password=abc"
    assert "Session Courses U expirée" in e.value.message
    with pytest.raises(mcp.CoursesuErreur):
        mcp.resultat_outil({"result": {"isError": True, "content": [{"type": "text", "text": "boom"}]}})


def test_etat_session_expiree(monkeypatch):
    async def faux(outil, args=None):
        return {"state": "needs_login", "authenticated": False, "humanActionUrl": "http://192.0.2.10:6080/vnc.html?p=1",
                "message": "Courses U login required"}
    monkeypatch.setattr(mcp, "appeler", faux)
    e = asyncio.run(mcp.etat())
    assert e["ok"] is False and e["lien"] == "http://192.0.2.10:6080/vnc.html?p=1"
    assert "expirée" in e["message"]


def test_etat_sans_magasin(monkeypatch):
    async def faux(outil, args=None):
        return {"state": "ok", "authenticated": True, "storeId": None}
    monkeypatch.setattr(mcp, "appeler", faux)
    assert "Aucun magasin" in asyncio.run(mcp.etat())["message"]


# ── Faux serveur MCP ─────────────────────────────────────────────────

class FauxSite:
    """Serveur MCP simulé : recherche, historique, panier en mémoire."""

    def __init__(self, recherche=None, panier=None, indispo=()):
        self.recherche = recherche or {}
        self.panier = dict(panier or {})
        self.indispo = set(indispo)
        self.appels = []

    async def __call__(self, outil, args=None):
        self.appels.append((outil, args))
        if outil == "search_products":
            return {"products": [dict(p) for p in self.recherche.get(args["query"], [])]}
        if outil == "get_cart":
            return {"itemCount": sum(self.panier.values()), "estimatedTotal": 12.5, "minimumOrder": 50,
                    "lines": [{"pid": k, "quantity": v, "name": f"produit {k}"} for k, v in self.panier.items()]}
        if outil == "set_cart_items":
            for it in args["items"]:
                if it["pid"] not in self.indispo:
                    self.panier[it["pid"]] = it["quantity"]
            return {"changes": [{"pid": it["pid"], "name": f"produit {it['pid']}",
                                 "done": it["pid"] not in self.indispo,
                                 "note": "Not added: the product is unavailable, unknown or out of stock."
                                 if it["pid"] in self.indispo else None} for it in args["items"]]}
        if outil == "get_recent_purchases":
            return {"page": 1, "hasMore": False, "products": [produit("1", "Lait UHT demi écrémé 6x1L", 6.0, 1.0)]}
        if outil == "get_orders":
            return [{"id": "100", "date": "2026-12-09"}, {"id": "99", "date": "2026-11-27"}]
        if outil == "get_order":
            return {"lines": [produit("1", "Lait UHT demi écrémé 6x1L", 6.0, 1.0, badge="FRANCE Qté : 2"),
                              produit("5", "Banane", None, 0.99, per="kg", package=None, badge="Qté : 3")]}
        raise AssertionError(f"outil inattendu {outil}")


@pytest.fixture
def site(client, monkeypatch):
    s = FauxSite()
    monkeypatch.setattr(mcp, "appeler", s)
    return s


def _suivi():
    return {"avancement": ""}


def test_import_historique_quantites_et_idempotence(site):
    r = asyncio.run(coursesu_historique.importer_historique(_suivi(), 10))
    assert r["commandes_importees"] == 2 and r["produits"] == 2
    connus = {p["pid"]: p for p in asyncio.run(coursesu.produits_connus())}
    assert connus["1"]["frequence"] == 2 and connus["1"]["quantite_totale"] == 4
    assert connus["1"]["dernier_achat"] == "2026-12-09"
    assert connus["5"]["prix"] is None and connus["5"]["unite_per"] == "kg"
    r2 = asyncio.run(coursesu_historique.importer_historique(_suivi(), 10))
    assert r2["commandes_importees"] == 0
    assert {p["pid"]: p for p in asyncio.run(coursesu.produits_connus())}["1"]["frequence"] == 2


def _ia(monkeypatch, reponse):
    async def faux(article, candidats):
        return reponse
    monkeypatch.setattr(coursesu, "choisir_ia", faux)


def test_article_connu_repris_sans_ia(site, monkeypatch):
    asyncio.run(coursesu_historique.importer_historique(_suivi(), 10))
    asyncio.run(coursesu.enregistrer_correspondances([{"article": "Lait demi-écrémé", "pid": "1", "libelle": "Lait"}]))
    site.recherche["lait demi ecreme"] = [produit("1", "Lait UHT demi écrémé 6x1L", 6.0, 1.0)]

    async def interdit(*a):
        raise AssertionError("l'IA ne doit pas être appelée pour un article connu")
    monkeypatch.setattr(coursesu, "choisir_ia", interdit)
    ligne = asyncio.run(coursesu.rapprocher_article("lait demi ecreme", 2, asyncio.run(coursesu.produits_connus())))
    assert ligne["statut"] == "repris" and ligne["choix"]["pid"] == "1" and ligne["quantite"] == 2


def test_ia_sure_sur_un_produit_deja_achete(site, monkeypatch):
    asyncio.run(coursesu_historique.importer_historique(_suivi(), 10))
    site.recherche["lait demi-écrémé"] = [produit("1", "Lait UHT demi écrémé 6x1L", 6.0, 1.0),
                                          produit("2", "Lait demi-écrémé bio", 9.0, 1.5)]
    _ia(monkeypatch, {"pid": "1", "certain": True, "raison": ""})
    ligne = asyncio.run(coursesu.rapprocher_article("lait demi-écrémé", 1, asyncio.run(coursesu.produits_connus())))
    assert ligne["statut"] == "repris" and ligne["choix"]["pid"] == "1"
    assert ligne["candidats"][0]["deja_achete"] is True


def test_doute_de_l_ia_laisse_a_choisir(site, monkeypatch):
    site.recherche["yaourt"] = [produit("3", "Yaourt nature", 2.0, 2.5, per="kg"),
                                produit("4", "Yaourt vanille", 2.2, 2.7, per="kg")]
    _ia(monkeypatch, {"pid": "3", "certain": False, "raison": ""})
    ligne = asyncio.run(coursesu.rapprocher_article("yaourt", 1, []))
    assert ligne["statut"] == "a_choisir" and len(ligne["candidats"]) == 2


def test_jamais_achete_reste_a_choisir_meme_si_l_ia_est_sure(site, monkeypatch):
    site.recherche["yaourt"] = [produit("3", "Yaourt nature", 2.0, 2.5, per="kg")]
    _ia(monkeypatch, {"pid": "3", "certain": True, "raison": ""})
    ligne = asyncio.run(coursesu.rapprocher_article("yaourt", 1, []))
    assert ligne["statut"] == "a_choisir" and ligne["choix"]["pid"] == "3"


def test_introuvable(site, monkeypatch):
    _ia(monkeypatch, None)
    ligne = asyncio.run(coursesu.rapprocher_article("truc inconnu", 1, []))
    assert ligne["statut"] == "a_choisir" and ligne["choix"] is None and "Introuvable" in ligne["raison"]


def test_promo_signalee_sur_un_article_repris(site, monkeypatch):
    asyncio.run(coursesu.enregistrer_correspondances([{"article": "lait", "pid": "1", "libelle": "Lait"}]))
    site.recherche["lait"] = [produit("1", "Lait UHT demi écrémé 6x1L", 6.0, 1.0),
                              produit("9", "Lait X 6x1L", 6.6, 1.10, offer="-80% SUR LE 2ÈME")]
    ligne = asyncio.run(coursesu.rapprocher_article("lait", 1, []))
    assert ligne["statut"] == "promo" and ligne["choix"]["pid"] == "1" and ligne["promo"]["pid"] == "9"


# ── Panier (simulé) ──────────────────────────────────────────────────

def test_preparer_panier_ajoute_a_l_existant():
    lignes = [{"pid": "1", "quantite": 2}, {"pid": "2", "quantite": 1}, {"pid": "1", "quantite": 1},
              {"pid": "", "quantite": 1}]
    assert coursesu_panier.preparer_panier(lignes, {"1": 1, "3": 4}) == [
        {"pid": "1", "quantity": 4}, {"pid": "2", "quantity": 1}]
    assert coursesu_panier.preparer_panier([{"pid": "1", "quantite": 20}], {"1": 10}) == [{"pid": "1", "quantity": 24}]


def test_remplir_panier_compte_rendu_et_correspondances(site):
    site.panier = {"1": 1}
    site.indispo = {"2"}
    lignes = [{"article": "lait", "pid": "1", "quantite": 2, "libelle": "Lait"},
              {"article": "beurre", "pid": "2", "quantite": 1, "libelle": "Beurre"}]
    r = asyncio.run(coursesu.remplir_panier(_suivi(), lignes))
    envoyes = [a for o, a in site.appels if o == "set_cart_items"]
    assert envoyes == [{"items": [{"pid": "1", "quantity": 3}, {"pid": "2", "quantity": 1}]}]
    assert [x["pid"] for x in r["ajoutes"]] == ["1"] and r["ajoutes"][0]["apres"] == 3
    assert r["echecs"][0]["pid"] == "2" and "Indisponible" in r["echecs"][0]["raison"]
    assert r["panier"]["articles"] == 3
    assert asyncio.run(coursesu.correspondance("Beurre"))["pid"] == "2"
    assert not any(o in ("place_order", "book_slot", "prepare_order") for o, _ in site.appels)


# ── Routes ───────────────────────────────────────────────────────────

def _attendre(client, tid):
    for _ in range(100):
        t = client.get(f"/api/coursesu/taches/{tid}").json()
        if t["etat"] != "en_cours":
            return t
        time.sleep(0.02)
    raise AssertionError("tâche jamais terminée")


def test_page_et_etat_non_configure(client, monkeypatch):
    monkeypatch.setattr(main.settings, "coursesu_mcp_url", "")
    r = client.get("/coursesu")
    assert r.status_code == 200 and "Courses U n'est pas configuré" in r.text
    e = client.get("/api/coursesu/etat").json()
    assert e["ok"] is False and e["historique"] == {"produits": 0, "commandes": 0, "correspondances": 0}


def test_parcours_api_rapprocher_puis_remplir(client, site, monkeypatch):
    site.recherche["beurre doux"] = [produit("2", "Beurre doux 250g", 2.5, 10.0, per="kg", package="250 g")]
    _ia(monkeypatch, None)
    tid = client.post("/api/coursesu/rapprocher", json={"texte": "beurre doux x2"}).json()["tache"]
    t = _attendre(client, tid)
    assert t["etat"] == "fini"
    ligne = t["resultat"]["lignes"][0]
    assert ligne["statut"] == "a_choisir" and ligne["quantite"] == 2

    tid = client.post("/api/coursesu/remplir", json={"lignes": [
        {"article": "beurre doux", "pid": "2", "quantite": 2, "libelle": "Beurre"}]}).json()["tache"]
    t = _attendre(client, tid)
    assert t["etat"] == "fini" and t["resultat"]["ajoutes"][0]["apres"] == 2


def test_api_session_expiree_rend_le_lien(client, monkeypatch):
    async def expire(outil, args=None):
        raise mcp.CoursesuIndisponible("Session Courses U expirée", "http://192.0.2.10:6080/vnc.html?p=1")
    monkeypatch.setattr(mcp, "appeler", expire)
    tid = client.post("/api/coursesu/historique", json={"commandes": 3}).json()["tache"]
    t = _attendre(client, tid)
    assert t["etat"] == "erreur" and t["lien"].endswith("vnc.html?p=1")
    r = client.post("/api/coursesu/rechercher", json={"q": "lait"})
    assert r.status_code == 503 and r.json()["lien"].endswith("vnc.html?p=1")


def test_api_remplit_une_liste_de_plus_de_40_articles(client, site):
    """La fin d'une longue liste est affichée : elle doit aussi pouvoir partir."""
    lignes = [{"article": f"a{i}", "pid": str(i), "quantite": 1, "libelle": f"A{i}"} for i in range(1, 46)]
    r = client.post("/api/coursesu/remplir", json={"lignes": lignes})
    assert r.status_code == 200
    assert len(_attendre(client, r.json()["tache"])["resultat"]["ajoutes"]) == 45
    trop = [{"pid": str(i)} for i in range(1, coursesu.MAX_LIGNES_PANIER + 2)]
    assert client.post("/api/coursesu/remplir", json={"lignes": trop}).status_code == 400


def test_api_refuse_les_corps_invalides(client):
    assert client.post("/api/coursesu/rapprocher", json={"texte": "  "}).status_code == 400
    assert client.post("/api/coursesu/remplir", json={"lignes": [{"pid": "abc"}]}).status_code == 400
    assert client.get("/api/coursesu/taches/inconnue").status_code == 404
