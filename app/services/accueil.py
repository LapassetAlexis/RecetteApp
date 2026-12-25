"""Accueil « Aujourd'hui » : les repas du jour, ceux de demain et ce qu'il
reste à acheter, tirés du planning validé qui couvre la date. Fonctions pures :
rien n'est lu en base ni écrit ici."""

from datetime import date, timedelta

from app.services.planning import plat_accompagnements
from app.services.repas import repas_par_creneau

JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def date_longue(d: date) -> str:
    """« Vendredi 25 décembre »."""
    return f"{JOURS[d.weekday()]} {d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]}"


def _repas(repas: list[dict], jour: int, moment: str, off: set[str]) -> dict:
    """Un repas prêt à afficher : `plats` (dans l'ordre), `entrees` (soupe),
    `cotes` (accompagnements). `vide` : rien de prévu ; `absent` : personne à
    table (réglé dans le planning)."""
    accs = plat_accompagnements(repas[0]) if repas else []
    return {
        "jour": jour, "moment": moment, "vide": not repas, "absent": not repas and f"{jour}:{moment}" in off,
        "plats": repas, "entrees": [a for a in accs if a.get("entree")],
        "cotes": [a for a in accs if not a.get("entree")],
        "reste": bool(repas and repas[0].get("reste_de")),
    }


def jour_vue(data: dict, debut: date, nb_jours: int, d: date) -> dict | None:
    """{"date", "midi", "soir"} du jour `d`, ou None hors de la période."""
    jour = (d - debut).days + 1
    if not 1 <= jour <= nb_jours:
        return None
    par_creneau, off = repas_par_creneau(data.get("plats") or []), set(data.get("off_meals") or [])
    return {"date": d, "libelle": date_longue(d),
            **{m: _repas(par_creneau.get((jour, m), []), jour, m, off) for m in ("midi", "soir")}}


def suite_a_prevoir(periodes: list[tuple[date, date]], today: date) -> date | None:
    """Premier jour sans planning validé, s'il tombe dans les deux jours à
    venir : l'accueil propose alors de planifier la suite. None sinon, et None
    si aucun planning ne couvre aujourd'hui (l'accueil le dit déjà)."""
    jour = today
    while any(a <= jour <= b for a, b in periodes):
        jour += timedelta(days=1)
    return jour if today < jour <= today + timedelta(days=2) else None
