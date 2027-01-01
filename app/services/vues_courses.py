"""Ce qu'affiche l'écran des courses : les passages, la liste ouverte et la réserve."""

from app.deps import db
from app.services import brouillon, calendrier, horloge, passages, reserve
from app.services.placard import get_placard

MONTRES_JOURS = 3           # un passage terminé reste consultable quelques jours


def _titre(p: dict) -> str:
    return "Appoint" if p["appoint"] else calendrier.jour_long(p["date"]).capitalize()


async def courses(cle: str = "") -> dict:
    """Les passages à montrer, et la liste de celui demandé (le prochain par défaut)."""
    auj = horloge.aujourdhui().isoformat()
    tous = [p for p in await db.lire_passages(calendrier.ajouter_jours(auj, -MONTRES_JOURS))]
    prochain = passages.prochain(tous, auj)
    ouvert = next((p for p in tous if p["cle"] == cle), None) or prochain or (tous[-1] if tous else None)
    vues = [await passages.vue(p) for p in tous]
    onglets = [{"cle": v["cle"], "titre": _titre(v), "ouvert": bool(ouvert) and v["cle"] == ouvert["cle"],
                "sous": (calendrier.jour_court(v["date"]) + " · " if v["appoint"] else "")
                + ("fait" if v["fige"] else f"{v['restants']} à prendre" if v["restants"] else "rien à prendre")}
               for v in vues]
    vue = next((v for v in vues if ouvert and v["cle"] == ouvert["cle"]), None)
    principal = next(iter(passages.ouverts(tous, auj)), "")
    return {
        "onglets": onglets, "p": vue, "titre": _titre(vue) if vue else "", "auj": auj,
        "min_jour": auj, "en_cours": brouillon.periode(await calendrier.lire(auj)),
        "placard": await get_placard(),
        # La réserve part au prochain passage : on ne la demande que là.
        "reserve": [{**a, "conseil": reserve.conseil(a, horloge.aujourdhui()), "qte": reserve.quantite(a)}
                    for a in await reserve.charger()] if vue and vue["cle"] == principal else None,
    }
