"""L'historique : les semaines passées, de la plus récente à la plus ancienne."""

from datetime import date, timedelta

from app.deps import db
from app.services import avis, calendrier, foyer, horloge, semaine

PAGE = 8                    # semaines montrées d'un coup


async def semaines(nb: int) -> tuple[list[dict], bool]:
    """([{du, titre, repas: [{quand, nom, id, avis, rate, brouillon}]}], s'il y en a d'autres).
    Un reste n'est pas répété : il est avec le plat dont il vient."""
    repas = calendrier.propres(await db.lire_repas("", horloge.aujourdhui().isoformat()))
    lignes = await db.lire_avis()
    ici, rates = avis.par_repas(lignes), avis.non_faits(lignes)
    noms = {p["id"]: p["nom"] for p in (await foyer.charger())["personnes"]}
    out: dict[str, dict] = {}
    for cle, r in repas.items():
        jour, moment = calendrier.jour_moment(cle)
        if not r["plats"] or not horloge.passe(jour, moment):
            continue
        d = date.fromisoformat(jour)
        lundi = (d - timedelta(days=d.weekday())).isoformat()
        dimanche = calendrier.ajouter_jours(lundi, 6)
        s = out.setdefault(lundi, {"du": lundi, "repas": [],
                                   "titre": f"{calendrier.periode(lundi, dimanche)} {dimanche[:4]}"})
        for p in r["plats"]:
            k = semaine.cle_de(p)
            donnes = ici.get((cle, k), {})
            s["repas"].append({
                "quand": f"{calendrier.jour_court(jour)} {moment}", "nom": p["nom"], "id": p["id"],
                "rate": (cle, k) in rates, "brouillon": r["brouillon"],
                "avis": [f"{noms[i]} {avis.SYMBOLES[a]}" for i, a in donnes.items()
                         if i in noms and a != avis.PAS_FAIT]})
    toutes = [out[k] for k in sorted(out, reverse=True)]
    return toutes[:nb], len(toutes) > nb
