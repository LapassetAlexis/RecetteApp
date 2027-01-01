"""Ce que la 2.0 ajoute à la fiche d'une recette : l'avis de chacun."""

from app.deps import db
from app.services import avis, foyer, horloge, vues_corriger


async def avis_de(page_id: str, recette: dict) -> dict:
    f = await foyer.charger()
    donnes = avis.par_plat(await db.lire_avis()).get(page_id, {})
    return {**await vues_corriger.de_la_fiche(page_id, recette),
            "personnes": f["personnes"], "vos_avis": donnes, "choix_avis": avis.CHOIX,
            "effet_avis": avis.effet(donnes, {p["id"]: p["nom"] for p in f["personnes"]}),
            "etoiles_notion": avis.etoiles(recette.get("note")), "auj": horloge.aujourdhui().isoformat(),
            "ecartee": page_id in foyer.lire_ecartes(await db.get_app_prefs())["plats"]}
