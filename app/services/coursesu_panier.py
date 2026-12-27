"""Courses U : remplissage du panier avec les lignes validées.

Les quantités envoyées à `set_cart_items` sont absolues : on ajoute ce qui
est voulu à ce que le panier contient déjà. Le compte rendu se lit dans le
panier relu après coup, pas dans ce qui a été envoyé. Jamais de commande ni
de créneau.

Remplissage interrompu (coupure, app redémarrée, page fermée avant le compte
rendu) puis relancé : ce que le panier contenait avant le premier envoi est
noté dans `app_prefs["coursesu_remplissage"]`. La relance repart de là, pas du
panier déjà en partie rempli : rien n'est ajouté deux fois. La note d'un
produit s'efface quand son compte rendu est arrivé jusqu'à la page."""

from datetime import datetime, timedelta

from app.deps import db
from app.services import coursesu_mcp as mcp
from app.services import store
from app.services.coursesu_historique import enregistrer_correspondances
from app.services.coursesu_texte import QUANTITE_MAX

LOT_PANIER = 30   # maximum d'articles par appel set_cart_items
CLE_JOURNAL = "coursesu_remplissage"
JOURNAL_JOURS = 3   # au-delà, une relance est un nouvel achat


# ── Panier ───────────────────────────────────────────────────────────

def _quantites(panier: dict) -> dict[str, int]:
    return {str(lg.get("pid")): int(lg.get("quantity") or 0) for lg in panier.get("lines") or []}


def _lire_journal(prefs: dict) -> dict[str, dict]:
    """{pid: {"avant": quantité, "le": date}} des remplissages sans compte rendu."""
    brut = prefs.get(CLE_JOURNAL)
    limite = (datetime.now() - timedelta(days=JOURNAL_JOURS)).isoformat()
    return {pid: n for pid, n in (brut if isinstance(brut, dict) else {}).items()
            if isinstance(n, dict) and type(n.get("avant")) is int and str(n.get("le") or "") > limite}


async def _noter(notes: dict[str, int]) -> None:
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        le = datetime.now().isoformat(timespec="seconds")
        prefs[CLE_JOURNAL] = {**_lire_journal(prefs), **{p: {"avant": n, "le": le} for p, n in notes.items()}}
        await db.save_app_prefs(prefs)


async def compte_rendu_recu(resultat: dict) -> None:
    """La page a le compte rendu : les produits bien au panier ne sont plus notés
    (les redemander en ajoute). Un échec le reste, pour repartir du même point."""
    faits = {x["pid"] for x in [*resultat["ajoutes"], *resultat["deja"]]}
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        journal = _lire_journal(prefs)
        reste = {pid: n for pid, n in journal.items() if pid not in faits}
        if reste == prefs.get(CLE_JOURNAL, {}):
            return
        prefs.pop(CLE_JOURNAL, None)
        if reste:
            prefs[CLE_JOURNAL] = reste
        await db.save_app_prefs(prefs)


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
    journal = _lire_journal(await db.get_app_prefs())
    # Départ d'un remplissage interrompu ; moins si un produit a été retiré depuis.
    depart = {pid: min(journal[pid]["avant"], avant.get(pid, 0)) if pid in journal else avant.get(pid, 0)
              for pid in {str(lg["pid"]) for lg in lignes}}
    demandes = preparer_panier(lignes, depart)
    deja = [d for d in demandes if d["pid"] in journal and avant.get(d["pid"], 0) >= d["quantity"]]
    demandes = [d for d in demandes if d not in deja]   # jamais une quantité plus basse que celle du panier
    await _noter(depart)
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
            "deja": [{"pid": d["pid"], "libelle": noms.get(d["pid"])} for d in deja],
            "panier": {"articles": panier.get("itemCount"), "total": panier.get("estimatedTotal"),
                       "minimum": panier.get("minimumOrder"), "lignes": len(panier.get("lines") or [])}}


def _raison(note: str | None) -> str:
    n = note or ""
    if "unavailable" in n or "out of stock" in n:
        return "Indisponible ou en rupture."
    if "Capped" in n:
        return "Quantité limitée par le site."
    return n or "Non ajouté (raison inconnue)."
