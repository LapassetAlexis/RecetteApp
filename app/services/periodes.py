"""D'une course à l'autre : on fait les courses pour le lendemain. Celles du
mercredi servent du jeudi au jour des courses suivantes, compris. Le jour même
n'est prévu que si on le demande, ou si rien n'était prévu avant."""

from app.services import calendrier, horloge, passages, semaine


def _dates(prevus: list[dict]) -> set[str]:
    return {p["date"] for p in prevus if not p["appoint"]}


def _habituel(f: dict, jour: str) -> bool:
    return calendrier.lire_jour(jour).weekday() in (f["courses"] or ())


def premier(f: dict, prevus: list[dict], du: str) -> str:
    """Le jour des courses qui servent à partir de `du` : la veille, ou le jour
    même quand elles sont prévues là, ou quand la veille est passée."""
    veille, dates, auj = calendrier.ajouter_jours(du, -1), _dates(prevus), horloge.aujourdhui().isoformat()
    possible = veille >= auj
    if du in dates and any(p["date"] == veille and passages.fige(p, auj) for p in prevus):
        return du                           # celles de la veille sont faites
    if veille in dates or (possible and _habituel(f, veille)):
        return veille
    return du if du in dates or _habituel(f, du) or not possible else veille


def duree(f: dict, prevus: list[dict], du: str) -> int:
    """Nombre de jours de `du` aux courses suivantes, prévues ou habituelles, comprises."""
    dates, debut = _dates(prevus), premier(f, prevus, du)
    for n in range(1, semaine.JOURS_MAX + 1):
        jour = calendrier.ajouter_jours(du, n - 1)
        if jour > debut and (jour in dates or _habituel(f, jour)):
            return n
    return semaine.JOURS_DEFAUT


def jours_courses(f: dict, prevus: list[dict], du: str, nb: int) -> set[str]:
    """Jours de courses de la période : ceux déjà choisis, sinon l'habitude du
    foyer, sinon les premières, et un second passage si la période est longue."""
    debut, fin = premier(f, prevus, du), calendrier.ajouter_jours(du, nb - 1)
    connus = {d for d in _dates(prevus) if debut <= d <= fin}
    if connus - {fin} or debut in connus:
        return connus                       # le dernier jour, ce sont déjà les suivantes
    jours = [j for j in semaine.jours_de(debut, semaine.JOURS_MAX + 1) if j < fin]
    if habituels := {j for j in jours if _habituel(f, j)}:
        return habituels | connus
    return connus | {debut} | ({calendrier.ajouter_jours(debut, 4)} if nb > 5 else set())
