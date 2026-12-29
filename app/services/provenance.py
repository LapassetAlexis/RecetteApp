"""Pour quel plat, et quel jour, on achète chaque article d'une liste de courses."""

from app.deps import db
from app.services import calendrier


async def plats(p: dict) -> dict[str, dict[str, list[str]]]:
    """{article: {repas: [plats qui s'en servent]}}, d'après ce que ce passage achète."""
    achats = p["data"].get("achats") or []
    if not achats:
        return {}
    cles = [a["cle"] for a in achats]
    repas = calendrier.propres(await db.lire_repas(min(cles)[:10], max(cles)[:10]))
    out: dict[str, dict[str, list[str]]] = {}
    for a in achats:
        r = repas.get(a["cle"])
        nom = next((x["nom"] for x in r["plats"] + r["cotes"] if x["id"] == a["id"]), "") if r else ""
        for n in (a["noms"] or []) if nom else ():
            out.setdefault(n, {}).setdefault(a["cle"], []).append(nom)
    return out


def detail(a: dict, plats: dict[str, list[str]] | None = None) -> str:
    """« pour Carbonara (mer. 6) », « 4 tranches pour Croque-monsieur (ven. 9), 1 paquet
    en réserve ». Le jour seul quand le plat n'est plus connu."""
    def quoi(cle: str) -> str:
        jour, noms = calendrier.jour_court(cle[:10]), (plats or {}).get(cle)
        return f"{' et '.join(noms)} ({jour})" if noms else jour

    jours = ", ".join(dict.fromkeys(quoi(k) for k in a.get("pour") or []))
    if a.get("seul"):
        return "pour la réserve" + (f" · {a['conseil']}" if a.get("conseil") else "")
    if a.get("reserve_qte"):
        besoin = a["qte"].replace(a["reserve_qte"], "").strip(" +")
        return f"{besoin} pour {jours}, {a['reserve_qte']} en réserve".strip()
    return f"pour {jours}" if jours else "ajouté à la main" if a.get("extra") else ""
