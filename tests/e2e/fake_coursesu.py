"""Serveur Courses U simulé pour les parcours e2e (modèle : `FauxSite` de
`tests/test_coursesu.py`). Remplace l'appel MCP : aucune requête ne part
vers le vrai site, rien n'est ajouté à un vrai panier, aucune commande ni
aucun créneau n'existe ici.

- recherche : lait (dont une promo « 2 + 1 offert » ≈ 26 % moins chère au
  litre), yaourts, pommes de terre, rien pour « harissa » ;
- panier en mémoire ; le produit « 6 » est indisponible (échec à l'ajout) ;
- un article contenant « expire » simule une session Courses U expirée
  (message et lien noVNC), le temps d'une recherche."""

import asyncio

from app.services import coursesu_mcp as mcp

LIEN_VNC = "http://192.0.2.1:6080/vnc.html"   # adresse de documentation (RFC 5737)


def produit(pid, nom, prix, unite, per="kg", package="1 kg", offer=None, aisle="Rayon"):
    return {"pid": pid, "ean": None, "name": nom, "brand": "PRODUIT U", "price": prix,
            "unitPrice": {"value": unite, "per": per}, "oldPrice": None, "offer": offer, "badge": None,
            "promotion": None, "package": package, "aisle": aisle, "url": None}


LAIT = "Laits > demi-écrémés"
RECHERCHE = {
    "lait demi-écrémé": [
        produit("1", "Lait UHT demi-écrémé U 6x1L", 6.48, 1.08, "l", "6 x 1 L", aisle=LAIT),
        produit("2", "Lait demi-écrémé bio U 1L", 1.35, 1.35, "l", "1 L", aisle=LAIT),
        produit("3", "Lait UHT demi-écrémé GRANDLAIT 6x1L", 7.2, 1.2, "l", "6 x 1 L", offer="2 + 1 offert", aisle=LAIT),
    ],
    "yaourts nature": [produit("4", "Yaourts nature U 16x125g", 2.45, 1.23, "kg", "16 x 125 g"),
                       produit("5", "Yaourts nature bio 4x125g", 1.9, 3.8, "kg", "4 x 125 g")],
    "pommes de terre": [produit("6", "Pommes de terre four 2,5kg", 3.2, 1.28, "kg", "2,5 kg"),
                        produit("7", "Pommes de terre vapeur 1kg", 1.6, 1.6, "kg", "1 kg")],
}
INDISPONIBLES = {"6"}


class FauxCoursesU:
    def __init__(self):
        self.panier: dict[str, int] = {}

    async def __call__(self, outil, args=None):
        args = args or {}
        if outil == "session_status":
            return {"authenticated": True, "storeId": "00000", "requestsToday": 12, "dailyCap": 300}
        if outil == "search_products":
            await asyncio.sleep(0.15)   # le vrai site espace ses réponses : la barre d'avancement a le temps de vivre
            q = str(args.get("query", "")).lower()
            if "expire" in q:
                raise mcp.CoursesuIndisponible("Session Courses U expirée : reconnecte-toi.", LIEN_VNC)
            for k, v in RECHERCHE.items():
                if k in q or q in k:
                    return {"products": [dict(p) for p in v]}
            return {"products": []}
        if outil == "get_cart":
            return {"itemCount": sum(self.panier.values()), "estimatedTotal": 18.4, "minimumOrder": 50,
                    "lines": [{"pid": k, "quantity": v, "name": f"produit {k}"} for k, v in self.panier.items()]}
        if outil == "set_cart_items":
            out = []
            for it in args.get("items") or []:
                ok = it["pid"] not in INDISPONIBLES
                if ok:
                    self.panier[it["pid"]] = it["quantity"]
                out.append({"pid": it["pid"], "name": f"produit {it['pid']}", "done": ok,
                            "note": None if ok else "Not added: the product is unavailable, unknown or out of stock."})
            return {"changes": out}
        if outil == "get_recent_purchases":
            return {"page": 1, "hasMore": False, "products": []}
        if outil == "get_orders":
            return []
        raise RuntimeError(f"outil non simulé : {outil}")


def installer() -> FauxCoursesU:
    """Branche le faux site à la place du client MCP (et sans IA)."""
    from app import config
    faux = FauxCoursesU()
    mcp.appeler = faux
    mcp.configure = lambda: True
    config.settings.deepseek_api_key = ""
    return faux
