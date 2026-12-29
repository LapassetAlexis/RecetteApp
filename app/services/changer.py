"""« Autre » : changer un plat, ou plusieurs d'un coup, sans déséquilibrer la semaine.
Le choix est dans `moteur_semaine` (pur) ; un plat déjà montré ne revient pas tout de suite."""

from app.services import calendrier, fiches_plats, foyer, horloge, semaine
from app.services import moteur_semaine as moteur


def periode_autour(repas: dict[str, dict], cle: str) -> tuple[str, int]:
    """Les sept jours qui servent à juger l'équilibre autour d'un repas : ceux
    qui sont prévus d'affilée, au plus trois avant."""
    jour, _ = calendrier.jour_moment(cle)
    debut = jour
    for i in (1, 2, 3):
        avant = calendrier.ajouter_jours(jour, -i)
        if not any(calendrier.prevu(repas.get(f"{avant}:{m}")) for m in calendrier.MOMENTS):
            break
        debut = avant
    return debut, semaine.JOURS_SEMAINE


async def autre(cle: str, du: str = "", nb: int = 0) -> tuple[dict, str]:
    """« Autre » : un nouveau plat pour ce repas, qui garde la semaine équilibrée."""
    f = await foyer.charger()
    fiches = await fiches_plats.charger()

    async def fn(repas: dict[str, dict]) -> dict:
        r = semaine.place(repas, f, cle)
        if r["reste_de"] or not calendrier.convives(r) or horloge.passe(*calendrier.jour_moment(cle)):
            return {"error": "Ce repas ne peut pas être changé."}
        d, n = (du, nb) if du else periode_autour(repas, cle)
        jours = semaine.fenetre(repas, d, n)
        ctx = {**await semaine.contexte(f, d, n, repas), "nb_jours": len(jours)}
        c = semaine.case(repas, cle, ctx)
        actuels = {p["id"] for p in r["plats"]}
        fixes = [x for x in semaine.assiettes(repas, jours, fiches, sauf={cle}, restes=False) if x]
        livre = semaine.proposables(fiches, ctx["ecartes"])
        choisi = moteur.autre(c, livre, ctx, fixes, set(r["vus"]) | actuels)
        if not choisi and r["vus"]:             # tout a été montré : on recommence
            r["vus"] = []
            choisi = moteur.autre(c, livre, ctx, fixes, actuels)
        if not choisi:
            return {"error": "Pas d'autre idée qui convient. Choisis un plat toi-même."}
        r["vus"] = sorted({*r["vus"], *(i for i in actuels if i)})
        cotes = {x["id"] for k, v in repas.items() if k != cle for x in v["cotes"]}
        avant = semaine.bilan(repas, jours, fiches)
        semaine.poser(repas, c, choisi, fiches_plats.garnitures(fiches), ctx, cotes)
        return {"message": moteur.message(avant, semaine.bilan(repas, jours, fiches))}

    return await calendrier.modifier(fn, cle.split(":")[0])


def _changeable(repas: dict[str, dict], cle: str) -> bool:
    r = repas.get(cle)
    return bool(r and r["plats"] and calendrier.convives(r)) and not horloge.passe(*calendrier.jour_moment(cle))


async def plusieurs(cles: list[str], du: str = "", nb: int = 0) -> tuple[dict, str]:
    """De nouveaux plats pour tous ces repas, choisis ensemble. Sans idée pour l'un
    d'eux, son plat reste."""
    f = await foyer.charger()
    fiches = await fiches_plats.charger()

    async def fn(repas: dict[str, dict]) -> dict:
        voulus = sorted({c for c in cles if _changeable(repas, c)})
        if not voulus:
            return calendrier.refus("Aucun de ces plats ne peut être changé.")
        d, au = voulus[0][:10], voulus[-1][:10]
        jours = semaine.fenetre(repas, *((du, nb) if du else (d, calendrier.nb_jours(d, au))))
        ctx = {**await semaine.contexte(f, jours[0], len(jours), repas), "nb_jours": len(jours)}
        cases = [semaine.case(repas, c, ctx) for c in voulus]
        actuels = {p["id"] for c in voulus for p in repas[c]["plats"] if p["id"]}
        vus = {i for c in voulus for i in repas[c]["vus"]} | actuels
        fixes = [x for x in semaine.assiettes(repas, jours, fiches, sauf=set(voulus), restes=False) if x]
        livre = [x for x in semaine.proposables(fiches, ctx["ecartes"]) if x["id"] not in actuels]
        choix = moteur.choisir(cases, [x for x in livre if x["id"] not in vus], ctx, fixes)
        if len(choix) < len(cases):             # tout a été montré : on recommence
            choix = moteur.choisir(cases, livre, ctx, fixes)
            vus = actuels
        if not choix:
            return calendrier.refus("Pas d'autre idée qui convient. Choisis les plats toi-même.")
        avant = semaine.bilan(repas, jours, fiches)
        garnitures = fiches_plats.garnitures(fiches)
        deja = {x["id"] for k, r in repas.items() if k not in choix for x in r["cotes"]}
        for c in cases:
            if c["cle"] in choix:
                repas[c["cle"]]["vus"] = sorted(vus)
                semaine.poser(repas, c, choix[c["cle"]], garnitures, ctx, deja)
        n, reste = len(choix), len(cases) - len(choix)
        texte = f"{n} plat{'s' if n > 1 else ''} changé{'s' if n > 1 else ''}. "
        texte += f"Pas d'autre idée pour {reste}. " if reste else ""
        return {"message": texte + moteur.message(avant, semaine.bilan(repas, jours, fiches)).removeprefix("Changé. ")}

    return await calendrier.modifier(fn, min(cles)[:10])
