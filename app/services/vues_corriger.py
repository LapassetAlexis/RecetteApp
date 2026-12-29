"""« Préciser les fiches » : une question à la fois, d'abord sur les plats cuisinés
ou prévus. La réponse reste dans l'app (cf. `corrections`)."""

from app.deps import db, notion
from app.services import calendrier, corrections, fiches_plats, horloge, passages
from app.text_utils import clean_recipe_title

RECENT_JOURS = 60


async def _au_menu() -> list[str]:
    """Fiches prévues, dans l'ordre, puis cuisinées ces deux derniers mois."""
    auj = horloge.aujourdhui().isoformat()
    repas = await calendrier.lire(calendrier.ajouter_jours(auj, -RECENT_JOURS))
    a_venir = [k for k in repas if k[:10] >= auj]
    ordre = a_venir + sorted((k for k in repas if k[:10] < auj), reverse=True)
    return list(dict.fromkeys(p["id"] for k in ordre for p in repas[k]["plats"] + repas[k]["cotes"] if p["id"]))


async def _lire() -> tuple[dict, dict, dict, dict]:
    recettes = {r["id"]: r for r in await notion.livre()}
    return recettes, await db.get_all_enriched(), await db.lire_corrections(), await fiches_plats.charger()


def _a_preciser(recettes: dict, brutes: dict, faites: dict, fiches: dict) -> dict[str, list[dict]]:
    """{id: questions} des plats dont les protéines ne sont pas sûres."""
    out = {}
    for rid, f in fiches.items():
        if (f["repas"] or f["garniture"]) and f["proteines"] is None:
            if q := corrections.questions(recettes[rid], brutes.get(rid), faites.get(rid)):
                out[rid] = q
    return out


async def page(plat: str = "") -> dict | None:
    """La question à montrer ; None si le plat demandé n'existe pas."""
    recettes, brutes, faites, fiches = await _lire()
    if plat and plat not in fiches:
        return None
    a_preciser = _a_preciser(recettes, brutes, faites, fiches)
    menu = [i for i in await _au_menu() if i in a_preciser]
    autres = sorted((i for i in a_preciser if i not in menu), key=lambda i: fiches[i]["nom"].lower())
    ordre = menu + autres
    rid = plat or next(iter(ordre), "")
    questions = corrections.questions(recettes[rid], brutes.get(rid), faites.get(rid)) if rid else []
    return {
        "plat": {"id": rid, "nom": clean_recipe_title(recettes[rid]["nom"]), "proteines": fiches[rid]["proteines"],
                 "faites": corrections.resume(faites.get(rid), brutes.get(rid))} if rid else None,
        "question": questions[0] if questions else None, "encore": len(questions), "seul": bool(plat),
        "au_menu": len(menu), "au_livre": len(ordre),
        "suivant": next((i for i in ordre if i != rid), ""),
    }


async def repondre(plat: str, question: str, valeur) -> str | None:
    """Enregistre une réponse. Renvoie le message à montrer ; None : refusée."""
    recettes, brutes, faites, _fiches = await _lire()
    q = next((q for q in corrections.questions(recettes.get(plat) or {}, brutes.get(plat), faites.get(plat))
              if q["id"] == question), None)
    if not q or not (c := corrections.repondre(brutes[plat], faites.get(plat), q, valeur)):
        return None
    await db.ecrire_corrections(plat, c)
    if valeur in ("", None):
        return "On laisse comme ça."
    await passages.rafraichir()
    g = (await fiches_plats.charger())[plat]["proteines"]
    return "C'est noté." if g is None else f"C'est noté : {round(g)} g de protéines par part."


async def oublier(plat: str) -> None:
    """Revient à la fiche d'origine."""
    await db.ecrire_corrections(plat, None)
    await passages.rafraichir()


async def de_la_fiche(page_id: str, recette: dict) -> dict:
    """Pour la fiche d'une recette : ce qui a été précisé, et s'il reste une question."""
    brute, c = await db.get_enriched(page_id), (await db.lire_corrections()).get(page_id)
    return {"precisions": corrections.resume(c, brute), "a_preciser": bool(corrections.questions(recette, brute, c))}
