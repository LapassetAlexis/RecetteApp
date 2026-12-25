"""Page planning en trois vues (Repas · Courses · Nutrition) : titre court de
la semaine et repas rangés par jour pour la vue mobile. Fonctions pures."""

import json
from datetime import date, timedelta

from app.services.planning import day_labels, plat_accompagnements
from app.services.repas import repas_par_creneau
from app.text_utils import clean_recipe_title

_MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
VUES = ("repas", "courses", "nutrition")


def vue_demandee(vue: str | None) -> str:
    """`?vue=` lu sans confiance : une des trois vues, « repas » par défaut."""
    return vue if vue in VUES else "repas"


def _jour1(week_start: str) -> date | None:
    try:
        return date.fromisoformat(str(week_start or ""))
    except ValueError:
        return None


def titre_court(week_start: str, nb_jours: int) -> str:
    """« Semaine du 14 au 20 déc. », « Semaine du 28 déc. au 3 janv. »,
    « 17 déc. » pour un seul jour ; repli « Semaine du <date> »."""
    debut = _jour1(week_start)
    if debut is None:
        return f"Semaine du {week_start}"
    fin = debut + timedelta(days=max(1, nb_jours) - 1)
    if fin == debut:
        return f"{debut.day} {_MOIS[debut.month - 1]}"
    if (debut.month, debut.year) == (fin.month, fin.year):
        return f"Semaine du {debut.day} au {fin.day} {_MOIS[fin.month - 1]}"
    return f"Semaine du {debut.day} {_MOIS[debut.month - 1]} au {fin.day} {_MOIS[fin.month - 1]}"


def _run_du_jour(runs: list[dict], jour: int) -> dict | None:
    return next((r for r in runs if jour in r["jours"]), None)


def jours_vue(week_rows: dict, labels: list[dict], nb_jours: int, off_meals, week_start: str,
              today: date) -> dict:
    """Repas rangés par jour : {"a_venir": [jour…], "passes": [jour…]}.

    Chaque jour : {jour, long, date (« 17 »), aujourdhui, repas: [{moment,
    run | None, off}]}. Quand la période contient `today`, le jour courant
    vient en premier et les jours déjà passés sont mis à part (repliés dans
    la page). Sinon, tous les jours restent dans l'ordre."""
    debut = _jour1(week_start)
    off = set(off_meals or [])
    jours = []
    for j in range(1, max(1, min(7, nb_jours)) + 1):
        dt = debut + timedelta(days=j - 1) if debut else None
        lab = labels[j - 1] if j - 1 < len(labels) else {"long": f"Jour {j}", "date": ""}
        repas = [{"moment": m, "run": _run_du_jour(week_rows.get(m, []), j), "off": f"{j}:{m}" in off}
                 for m in ("midi", "soir")]
        jours.append({"jour": j, "long": lab["long"], "date": str(dt.day) if dt else lab.get("date", ""),
                      "iso": dt.isoformat() if dt else "", "aujourdhui": dt == today, "repas": repas})
    if not any(j["aujourdhui"] for j in jours):
        return {"a_venir": jours, "passes": []}
    i = next(k for k, j in enumerate(jours) if j["aujourdhui"])
    return {"a_venir": jours[i:], "passes": jours[:i]}


def terminee(week_start: str, nb_jours: int, today: date) -> bool:
    """La période du planning est entièrement passée."""
    debut = _jour1(week_start)
    return bool(debut) and debut + timedelta(days=max(1, nb_jours) - 1) < today


def nav_planning(en_cours: bool, vue: str) -> str:
    """Onglet actif sur la page planning (barre du bas / du haut)."""
    if not en_cours:
        return "historique"
    return "courses" if vue == "courses" else "semaine"


# ── Lecture défensive du planning stocké ──────────────────────────────────

def _repas_lisible(p) -> bool:
    return (isinstance(p, dict) and type(p.get("jour")) is int and 1 <= p["jour"] <= 7
            and p.get("moment") in ("midi", "soir") and isinstance(p.get("nom_recette"), str))


def data_lisible(raw) -> dict | None:
    """`data_json` s'il a la forme attendue (`plats` : liste de repas {jour
    1-7, moment midi|soir, nom_recette}), sinon None."""
    try:
        data = json.loads(raw or "{}")
    except (json.JSONDecodeError, TypeError):
        return None
    ok = isinstance(data, dict) and isinstance(data.setdefault("plats", []), list)
    return data if ok and all(_repas_lisible(p) for p in data["plats"]) else None


# ── Aperçu d'un planning ─────────────────────────────────────────────────


def _meal_label(repas: list[dict]) -> str:
    """Nom court d'un repas : entrée, plats, accompagnements (« Poulet + Riz »,
    « Soupe puis Quiche », « Pizza 4 fromages & Pizza reine »)."""
    nom = " & ".join(clean_recipe_title(p.get("nom_recette", "")) for p in repas)
    accs = plat_accompagnements(repas[0])
    entrees = [clean_recipe_title(a.get("nom_recette", "")) for a in accs if a.get("entree")]
    cotes = [clean_recipe_title(a.get("nom_recette", "")) for a in accs if not a.get("entree")]
    return " puis ".join([*entrees, " + ".join([nom, *cotes])])


def apercu_jours(plats: list[dict], week_start: str) -> list[dict]:
    """Aperçu compact d'une semaine : par jour portant un repas, son libellé
    court (dérivé de la date du jour 1) et le nom des repas midi et soir."""
    labels = day_labels(week_start)
    by = repas_par_creneau(plats)
    jours = []
    for d in range(1, 8):
        midi, soir = by.get((d, "midi")), by.get((d, "soir"))
        if midi or soir:
            jours.append({
                "jour": labels[d - 1]["court"],
                "midi": _meal_label(midi) if midi else "",
                "soir": _meal_label(soir) if soir else "",
            })
    return jours
