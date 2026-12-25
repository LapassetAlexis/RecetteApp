"""Semaines entre elles : période d'un planning, premier jour encore libre,
semaine précédente / suivante, jours déjà prévus. Fonctions pures sur les
lignes de `db.list_plannings` (plannings validés)."""

import json
from collections import Counter
from datetime import date, timedelta

from app.services.planning import nb_jours_periode, per_day_list
from app.services.planning_vues import titre_court


def _data(planning: dict) -> dict:
    try:
        data = json.loads(planning.get("data_json") or "{}")
    except (json.JSONDecodeError, TypeError):
        data = {}
    return data if isinstance(data, dict) else {}


def periode(planning: dict) -> tuple[date, date] | None:
    """Premier et dernier jour couverts par un planning (début + période),
    ou None si la date de début est illisible."""
    try:
        debut = date.fromisoformat(str(planning.get("week_start") or ""))
    except ValueError:
        return None
    return debut, debut + timedelta(days=nb_jours_periode(_data(planning)) - 1)


def jour_en_cours(data: dict, debut: str) -> int:
    """Rang d'aujourd'hui (1..7) dans la période ; 0 si elle n'est pas en cours."""
    try:
        jour = (date.today() - date.fromisoformat(str(debut or ""))).days + 1
    except ValueError:
        return 0
    return jour if 1 <= jour <= nb_jours_periode(data) else 0


def titre(planning: dict) -> str:
    """« Semaine du 28 déc. au 3 janv. »."""
    return titre_court(planning.get("week_start", ""), nb_jours_periode(_data(planning)))


def premier_jour_libre(valides: list[dict], jour: date) -> date:
    """Premier jour, à partir de `jour`, qu'aucune semaine validée ne couvre."""
    periodes = [p for p in map(periode, valides) if p]
    while any(a <= jour <= b for a, b in periodes):
        jour += timedelta(days=1)
    return jour


def prevues(valides: list[dict], today: date, sauf: int = 0) -> list[dict]:
    """Semaines validées pas encore finies, sauf le planning `sauf` :
    [{id, debut, fin, titre}], pour prévenir avant de les recouvrir."""
    out = [{"id": p["id"], "debut": per[0].isoformat(), "fin": per[1].isoformat(), "titre": titre(p)}
           for p in valides if p["id"] != sauf and (per := periode(p)) and per[1] >= today]
    return sorted(out, key=lambda s: s["debut"])


def recouvre(valides: list[dict], planning: dict, today: date) -> dict | None:
    """Semaine validée que ce brouillon recouvrirait à partir d'aujourd'hui, ou None."""
    per = periode(planning)
    if not per:
        return None
    debut, fin = max(per[0], today).isoformat(), per[1].isoformat()
    return next((s for s in prevues(valides, today, planning.get("id") or 0)
                 if s["debut"] <= fin and s["fin"] >= debut), None)


def voisines(valides: list[dict], planning: dict) -> dict:
    """{"avant", "apres"} : semaines validées juste avant et juste après ce
    planning ({id, titre} ou None). À date égale, la plus récente compte."""
    ici = str(planning.get("week_start") or "")
    par_debut: dict[str, dict] = {}
    for p in sorted(valides, key=lambda p: p["id"]):
        if periode(p):
            par_debut[p["week_start"]] = p
    avant = max((d for d in par_debut if d < ici), default=None)
    apres = min((d for d in par_debut if d > ici), default=None)
    return {cle: {"id": par_debut[d]["id"], "titre": titre(par_debut[d])} if d else None
            for cle, d in (("avant", avant), ("apres", apres))}


def convives_par_jour(valides: list[dict]) -> list[int] | None:
    """Convives habituels du lundi au dimanche, lus dans la dernière semaine
    validée (le vrai jour, pas sa place dans la période) ; None sans historique."""
    for p in valides:
        per = periode(p)
        if not per:
            continue
        jours = per_day_list(p, _data(p))
        connus = {(per[0] + timedelta(days=i)).weekday(): jours[i] for i in range((per[1] - per[0]).days + 1)
                  if jours[i] > 0}
        if connus:
            courant = Counter(connus.values()).most_common(1)[0][0]
            return [connus.get(j, courant) for j in range(7)]
    return None
