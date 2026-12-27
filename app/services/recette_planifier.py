"""Ajout d'une recette au planning depuis sa fiche : brouillons proposés par
la modale « Ajouter au planning », semaines validées pas encore finies, brouillon neuf d'un jour, placement dans un
créneau (une seule écriture du planning, sous son verrou)."""

import json
import logging
from datetime import date, timedelta

from app.deps import BASE_SERVINGS, db, notion
from app.services import conflits
from app.services.planning import attach_label, day_labels, nb_jours_periode
from app.services.planning_batch import apply_meals_batch
from app.services.planning_vues import terminee, titre_court
from app.services.recettes import positive
from app.services.repas import repas_par_creneau
from app.services.shopping import refresh_shopping_and_save

logger = logging.getLogger(__name__)

MOMENT_ORDER = {"midi": 0, "soir": 1}


def draft_choices(drafts: list[dict]) -> list[dict]:
    """Brouillons proposés par la modale « Ajouter au planning » : libellé,
    jours (dérivés du jour 1) et créneaux déjà occupés {"jour:moment": nom}."""
    out: list[dict] = []
    for d in drafts:
        attach_label(d)
        try:
            data = json.loads(d.get("data_json") or "{}")
        except (json.JSONDecodeError, TypeError):
            data = {}
        occupied = {f"{j}:{m}": " & ".join(p.get("nom_recette", "") for p in repas)
                    for (j, m), repas in repas_par_creneau(data.get("plats") or []).items()}
        days = [{"jour": j["jour"], "label": f"{j['long']} {j['date']}".strip()}
                for j in day_labels(d.get("week_start", ""))]
        out.append({"id": d["id"], "label": d["label"], "days": days, "occupied": occupied,
                    "vu": conflits.empreintes(d.get("week_start", ""), data)})
    return out


def _nb_jours(planning: dict) -> int:
    try:
        return nb_jours_periode(json.loads(planning.get("data_json") or "{}"))
    except (json.JSONDecodeError, TypeError, AttributeError):
        return 7


def semaine_choices(valides: list[dict], today: date) -> list[dict]:
    """Semaines validées pas encore finies, la plus proche d'abord : mêmes
    clés que `draft_choices`, plus `valide`, sans les jours déjà passés."""
    out = []
    for p in sorted(valides, key=lambda p: p.get("week_start") or ""):
        debut, nb = p.get("week_start") or "", _nb_jours(p)
        if not debut or terminee(debut, nb, today):
            continue
        (c,) = draft_choices([p])
        jour1 = date.fromisoformat(debut)
        c["days"] = [d for d in c["days"] if d["jour"] <= nb and jour1 + timedelta(days=d["jour"] - 1) >= today]
        out.append({**c, "label": titre_court(debut, nb), "valide": True})
    return out


async def draft_choices_safe() -> list[dict]:
    """Semaines validées en cours ou à venir, puis brouillons ; liste vide si la
    base est illisible."""
    try:
        return (semaine_choices(await db.list_plannings(limit=20), date.today())
                + draft_choices(await db.list_drafts()))
    except Exception as e:
        logger.warning(f"Lecture des brouillons échouée: {e}")
        return []


async def new_draft(start: str, persons: int) -> int:
    """Crée un brouillon vide d'un jour démarrant le `start` (AAAA-MM-JJ)."""
    data = {"plats": [], "liste_courses": [], "per_day": ",".join([str(persons)] * 7),
            "off_meals": [], "builder": [], "nb_jours": 1}
    return await db.save_planning(
        week_start=start, saison="", nb_personnes=persons, ingredients_force="",
        data_json=json.dumps(data, ensure_ascii=False), recipes=[],
    )


async def planifier(page_id: str, body: dict) -> dict:
    """Place une recette dans une semaine (brouillon, ou validée et pas
    finie) : `planning_id` + `jour` (1-7) +
    `moment`, ou (`planning_id` absent ou « new ») un nouveau brouillon d'un
    jour démarrant à `date` (AAAA-MM-JJ, défaut aujourd'hui). Le plat du
    créneau est créé ou remplacé (même règle que POST /api/planning/{id}/meals,
    action set_main), puis la liste de courses et la grille du constructeur
    sont régénérées : une seule écriture du planning, sous son verrou.

    Le brouillon neuf n'est créé qu'une fois les paramètres et la recette
    validés, et il est supprimé si l'écriture échoue.

    Retourne {success, planning_id, url} ou {error}."""
    moment = body.get("moment")
    if moment not in MOMENT_ORDER:
        return {"error": "Moment invalide (midi ou soir)"}
    nouveau = body.get("planning_id") in (None, "", "new")
    try:
        jour = 1 if nouveau else int(body.get("jour"))
        start = date.fromisoformat(body.get("date") or date.today().isoformat()) if nouveau else None
        planning_id = 0 if nouveau else int(body.get("planning_id"))
    except (TypeError, ValueError):
        return {"error": "Paramètres invalides (brouillon, jour 1 à 7, date AAAA-MM-JJ)"}
    if not 1 <= jour <= 7:
        return {"error": "Jour invalide (1 à 7)"}

    recette = await notion.get_recipe(page_id)
    if not recette:
        return {"error": "Recette introuvable"}

    slot = {"jour": jour, "moment": moment, "persons": positive(body.get("persons"), 0)}
    if nouveau:
        planning_id = await new_draft(start.isoformat(), positive(body.get("persons"), BASE_SERVINGS))

    def mutate(planning: dict, data: dict) -> str | None:
        if planning.get("valide") and terminee(planning.get("week_start"), nb_jours_periode(data), date.today()):
            return "Cette semaine est terminée : choisis-en une autre."
        return conflits.verifier(planning, data, body, [(jour, moment)]) or apply_meals_batch(
            planning, data, [slot], "set_main", recette["nom"], resolved=recette)

    try:
        res = await refresh_shopping_and_save(planning_id, mutate)
    except Exception:
        if nouveau:
            await db.delete_planning(planning_id)
        raise
    if res.get("error"):
        if nouveau:
            await db.delete_planning(planning_id)
        return {"error": "Semaine introuvable" if res["error"] == "Planning introuvable"
                else res["error"]}
    planning = await db.get_planning_with_recipes(planning_id) or {}
    # Entrée à jour de la modale (créneaux occupés, nouveau brouillon).
    ligne = {"id": planning_id, "week_start": planning.get("week_start", ""),
             "data_json": planning.get("data_json") or "{}"}
    valide = bool(planning.get("valide"))
    draft = (semaine_choices([ligne], date.today()) if valide else draft_choices([ligne]))[0]
    return {"success": True, "planning_id": planning_id, "draft": draft, "a_reprendre": res["a_reprendre"],
            "annuler": "" if nouveau else res["annuler"],
            "url": f"/planning/{planning_id}" if valide else f"/planifier?draft={planning_id}"}
