"""Courses U : remplissage du panier avec les lignes validées.

Les quantités envoyées à `set_cart_items` sont absolues : on ajoute ce qui
est voulu à ce que le panier contient déjà. Le compte rendu se lit dans le
panier relu après coup, pas dans ce qui a été envoyé. Jamais de commande ni
de créneau."""

from app.services import coursesu_mcp as mcp
from app.services.coursesu_historique import enregistrer_correspondances
from app.services.coursesu_texte import QUANTITE_MAX

LOT_PANIER = 30   # maximum d'articles par appel set_cart_items


# ── Panier ───────────────────────────────────────────────────────────

def _quantites(panier: dict) -> dict[str, int]:
    return {str(lg.get("pid")): int(lg.get("quantity") or 0) for lg in panier.get("lines") or []}


def preparer_panier(lignes: list[dict], dans_panier: dict[str, int]) -> list[dict]:
    """Lignes validées → quantités absolues à demander (déjà au panier + voulu,
    plafonné), un élément par produit."""
    voulu: dict[str, int] = {}
    for lg in lignes:
        pid = str(lg.get("pid") or "")
        if pid.isdigit():
            voulu[pid] = voulu.get(pid, 0) + max(1, int(lg.get("quantite") or 1))
    return [{"pid": pid, "quantity": min(dans_panier.get(pid, 0) + q, QUANTITE_MAX)}
            for pid, q in voulu.items()]


async def remplir_panier(suivi: dict, lignes: list[dict]) -> dict:
    """Ajoute au panier Courses U les lignes validées, puis relit le panier."""
    lignes = [lg for lg in lignes if str(lg.get("pid") or "").isdigit()]
    await enregistrer_correspondances(lignes)
    suivi["avancement"] = "Lecture du panier"
    avant = _quantites(await mcp.appeler("get_cart"))
    demandes = preparer_panier(lignes, avant)
    changements: list[dict] = []
    for i in range(0, len(demandes), LOT_PANIER):
        lot = demandes[i:i + LOT_PANIER]
        suivi["avancement"] = f"Ajout au panier : {i + len(lot)}/{len(demandes)} produits"
        res = await mcp.appeler("set_cart_items", {"items": lot})
        changements += res.get("changes") or []
    suivi["avancement"] = "Relecture du panier"
    panier = await mcp.appeler("get_cart")
    apres = _quantites(panier)
    noms = {str(lg["pid"]): lg.get("libelle") or lg.get("article") for lg in lignes}
    par_pid = {str(c.get("pid")): c for c in changements}
    ajoutes, echecs = [], []
    for d in demandes:
        pid = d["pid"]
        c = par_pid.get(pid, {})
        entree = {"pid": pid, "libelle": c.get("name") or noms.get(pid), "avant": avant.get(pid, 0),
                  "demande": d["quantity"], "apres": apres.get(pid, 0)}
        if apres.get(pid, 0) >= d["quantity"]:
            ajoutes.append(entree)
        else:
            echecs.append({**entree, "raison": _raison(c.get("note"))})
    return {"ajoutes": ajoutes, "echecs": echecs,
            "panier": {"articles": panier.get("itemCount"), "total": panier.get("estimatedTotal"),
                       "minimum": panier.get("minimumOrder"), "lignes": len(panier.get("lines") or [])}}


def _raison(note: str | None) -> str:
    n = note or ""
    if "unavailable" in n or "out of stock" in n:
        return "Indisponible ou en rupture."
    if "Capped" in n:
        return "Quantité limitée par le site."
    return n or "Non ajouté (raison inconnue)."
