"""L'historique : les semaines passées, de la plus récente à la plus ancienne."""

import re
from collections import Counter
from datetime import date, timedelta

from app.deps import db
from app.services import avis, calendrier, foyer, horloge, semaine

PAGE = 8                    # semaines montrées d'un coup
MOIS = ("janv.", "févr.", "mars", "avril", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")
MOTS = {c[0]: c[2] for c in avis.CHOIX}
_PAR_DEFAUT = re.compile(r"Personne \d+")       # cf. `foyer._defaut`


def titre(lundi: str) -> str:
    """« 7 au 13 déc. 2026 », « 28 déc. au 3 janv. » ; l'année si ce n'est pas la nôtre."""
    a = date.fromisoformat(lundi)
    b = a + timedelta(days=6)

    def jour(d: date, mois: bool) -> str:
        return ("1er" if d.day == 1 else str(d.day)) + (f" {MOIS[d.month - 1]}" if mois else "")

    an = f" {b.year}" if b.year != horloge.aujourdhui().year else ""
    return f"{jour(a, a.month != b.month)} au {jour(b, True)}{an}"


def _votants(lignes: list[dict], noms: dict[str, str]) -> set[str]:
    return {lg["personne"] for lg in lignes if lg["avis"] != avis.PAS_FAIT and lg["personne"] in noms}


def _resume(plats: list[dict]) -> dict:
    """La semaine en une ligne : plats faits, pas faits, jamais validés, et les avis."""
    compte = Counter(a["valeur"] for p in plats for a in p["avis"])
    return {"faits": sum(not p["rate"] and not p["brouillon"] for p in plats),
            "rates": sum(p["rate"] for p in plats),
            "brouillons": sum(p["brouillon"] and not p["rate"] for p in plats),
            "avis": [{"signe": signe, "mot": mot, "nb": compte[v]} for v, signe, mot in avis.CHOIX if compte[v]]}


async def semaines(nb: int) -> dict:
    """{semaines: [{du, titre, jours, resume}], encore, anonymes}. Un jour : {court, midi, soir},
    un moment : {plats: [{nom, id, avis, rate, brouillon}], reste: « dim. 3 »}. Les avis ne
    portent un nom que si plusieurs personnes en donnent. `anonymes` : il faudrait
    alors les distinguer, mais les noms ne sont pas réglés."""
    repas = calendrier.propres(await db.lire_repas("", horloge.aujourdhui().isoformat()))
    lignes = await db.lire_avis()
    ici, rates = avis.par_repas(lignes), avis.non_faits(lignes)
    noms = {p["id"]: p["nom"] for p in (await foyer.charger())["personnes"]}
    votants = _votants(lignes, noms)
    signer = len(votants) > 1

    def plat(cle: str, p: dict, brouillon: bool) -> dict:
        k = semaine.cle_de(p)
        return {"nom": p["nom"], "id": p["id"], "rate": (cle, k) in rates, "brouillon": brouillon,
                "avis": [{"valeur": a, "signe": avis.SYMBOLES[a], "mot": MOTS[a], "nom": noms[i] if signer else ""}
                         for i, a in ici.get((cle, k), {}).items() if i in noms and a != avis.PAS_FAIT]}

    par_semaine: dict[str, dict[str, dict]] = {}
    for cle, r in repas.items():
        jour, moment = calendrier.jour_moment(cle)
        if calendrier.prevu(r) and horloge.passe(jour, moment):
            d = date.fromisoformat(jour)
            par_semaine.setdefault((d - timedelta(days=d.weekday())).isoformat(), {})[cle] = {
                "plats": [plat(cle, p, r["brouillon"]) for p in r["plats"]],
                "reste": calendrier.jour_court(r["reste_de"][:10]) if r["reste_de"] else ""}
    lundis = sorted((k for k, x in par_semaine.items() if any(m["plats"] for m in x.values())), reverse=True)
    rien = {"plats": [], "reste": ""}
    return {
        "semaines": [{
            "du": lundi, "titre": titre(lundi),
            "jours": [{"court": calendrier.jour_court(j), **{m: par_semaine[lundi].get(f"{j}:{m}", rien)
                                                              for m in calendrier.MOMENTS}}
                      for j in semaine.jours_de(lundi, 7)],
            "resume": _resume([p for m in par_semaine[lundi].values() for p in m["plats"]]),
        } for lundi in lundis[:nb]],
        "encore": len(lundis) > nb,
        "anonymes": signer and any(_PAR_DEFAUT.fullmatch(noms[i]) for i in votants)}
