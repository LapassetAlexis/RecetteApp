"""Une semaine en préparation est un brouillon : ses repas sont dans le calendrier,
à leur date, mais n'entrent dans les courses qu'une fois validés (« Ça nous va »).
Un brouillon jamais validé ne compte ni dans les avis ni comme un plat mangé."""

from app.services import calendrier, horloge, semaine

GESTES = {"garder": "Gardé en brouillon. Il n'est pas dans les courses.",
          "valider": "C'est validé, les courses suivent.", "jeter": "Brouillon jeté."}


def periode(repas: dict[str, dict]) -> dict | None:
    """Le brouillon à reprendre : {du, nb, plats, texte} ; None s'il n'y a rien à venir."""
    cles = [k for k, r in repas.items() if r["brouillon"] and not horloge.passe(*calendrier.jour_moment(k))]
    plats = sum(bool(repas[k]["plats"]) for k in cles)
    if not plats:
        return None
    du, au = min(cles)[:10], max(cles)[:10]
    return {"du": du, "nb": min(semaine.JOURS_MAX, calendrier.nb_jours(du, au)), "plats": plats,
            "texte": calendrier.periode(du, au) if du != au else calendrier.jour_long(du, True).capitalize()}


async def changer(geste: str, du: str, nb: int) -> tuple[dict, str]:
    """`garder` : ces repas sortent des courses. `valider` : ils y entrent.
    `jeter` : les plats du brouillon sont retirés, ceux déjà validés restent."""
    def fn(repas: dict[str, dict]) -> dict:
        for k in semaine.a_venir(repas, semaine.jours_de(du, nb)):
            r = repas[k]
            if geste == "jeter" and r["brouillon"]:
                calendrier.liberer(r)
            r["brouillon"] = geste == "garder"
        return {"message": GESTES[geste]}

    return await calendrier.modifier(fn, du)
