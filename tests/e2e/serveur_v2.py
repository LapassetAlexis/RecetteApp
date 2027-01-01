"""Serveur des parcours de la 2.0 : livre inventé (`tests.livre_v2`), date figée,
et une base au format 1.24.0 reprise par la vraie migration.

    python -m tests.e2e.serveur_v2 <chemin_base> <port> [<maintenant ISO>]

Lancé à la main, il sert aussi aux captures d'écran : tout y est inventé."""

import asyncio
import json
import os
import sys
from datetime import datetime

MAINTENANT = "2027-01-04T18:00"         # un lundi soir : la semaine prévue finit


def plat(rid: str, jour: int, moment: str, nb: int = 2, **champs) -> dict:
    from tests import livre_v2
    nom = next(r["nom"] for r in livre_v2.recettes() if r["id"] == rid)
    return {"notion_id": rid, "nom_recette": nom, "jour": jour, "moment": moment, "persons": nb, **champs}


def ancien_planning() -> dict:
    """Semaine du 29 décembre au 4 janvier, telle que la 1.24.0 l'enregistre,
    courses faites."""
    lentilles = {"nom": "lentilles corail", "quantite": "160", "unite": "g", "key": "lentille corail|poids"}
    return {"nb_jours": 7, "liste_courses": [lentilles], "courses_checked": [lentilles["key"]], "plats": [
        plat("v02", 1, "midi"), plat("v18", 1, "soir"), plat("v15", 2, "soir"), plat("v13", 3, "midi"),
        plat("v14", 4, "soir"), plat("v06", 5, "soir"), plat("v03", 6, "midi", 4), plat("v11", 6, "soir"),
        plat("v09", 7, "soir")]}


async def preparer(chemin: str) -> None:
    from app.deps import db
    from app.services import migration_v2
    from tests import livre_brouillon, livre_v2
    await db.init()
    for i, nom, ings, minutes in livre_v2.lignes_du_cache() + livre_brouillon.lignes_du_cache():
        await db.save_enriched(i, nom, ingredients=json.dumps(ings), cuisson_minutes=minutes, base_servings=4)
    data = ancien_planning()
    pid = await db.save_planning("2026-12-29", "hiver", 2, "", json.dumps(data), recipes=[])
    await db.mark_planning_valid(pid)
    await migration_v2.migrer(chemin, auj=datetime.fromisoformat(MAINTENANT).date())


def serve(chemin: str, port: int, maintenant: str = MAINTENANT) -> None:
    os.environ.update(DATABASE_PATH=chemin, ANCIENS_ECRANS="0")
    os.environ.setdefault("MODE_ESSAI", "1")
    for var in ("NOTION_TOKEN", "DEEPSEEK_API_KEY"):
        os.environ.pop(var, None)
    import uvicorn

    import app.main as main
    from app.services import horloge
    from tests import livre_brouillon, livre_v2
    from tests.e2e.fake_notion import install
    fige = datetime.fromisoformat(maintenant)
    horloge.maintenant = lambda: fige
    install(main.notion).recettes = livre_v2.recettes() + livre_brouillon.recettes()
    asyncio.run(preparer(chemin))
    uvicorn.run(main.app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    serve(sys.argv[1], int(sys.argv[2]), *sys.argv[3:4])
