"""Routes du planning : construction depuis la grille, affichage, cycle de vie
(dupliquer, valider, supprimer) et modifications des repas."""

import json
import logging
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.config import BASE_OPTIONS, REPAS_OPTIONS
from app.deps import db, notion, templates
from app.http import ERREUR_NOTION, depuis_service, erreur, erreur_exception, lire_json, page_erreur
from app.routers.pages import aujourdhui, autour, id_semaine_courante
from app.services import conflits, restes, unites
from app.services import planning_vues as vues
from app.services.creations import place_brique, place_free_meal
from app.services.nutrition_week import _week_nutrition
from app.services.planning import (
    day_labels,
    group_week,
    mark_non_enrichis,
    nb_jours_periode,
    per_day_list,
    recipe_rows,
    week_label,
)
from app.services.planning_batch import alternatives, apply_meals_batch, parse_meal_body, resolve_meal_action
from app.services.planning_construire import (
    copy_data,
)
from app.services.planning_vues import apercu_jours, data_lisible, jours_vue, titre_court, vue_demandee
from app.services.recette_edition import lire_cache
from app.services.shopping import refresh_shopping_and_save
from app.services.shopping_list import load_shopping_view

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/planning/{planning_id}", response_class=HTMLResponse)
async def voir_planning(request: Request, planning_id: int, vue: str = ""):
    """Affiche un planning existant, sur la vue `?vue=repas|courses|nutrition`."""
    planning = await db.get_planning_with_recipes(planning_id)
    if not planning:
        return RedirectResponse(url="/")

    data = data_lisible(planning.get("data_json"))
    if data is None:
        logger.warning("Planning %s illisible (data_json mal formé) : page 422", planning_id)
        return page_erreur(request, templates, "Ce planning est illisible : ses repas sont mal formés. "
                           "Supprime-le depuis l'historique ou restaure une sauvegarde.", 422,
                           titre="Planning illisible")
    plats = data["plats"]
    vu = conflits.empreintes(planning.get("week_start", ""), data)   # avant les ajouts en mémoire

    # Repas sans ingrédients en cache (« recette pas terminée ») : avertissement.
    mark_non_enrichis(plats, set(await db.get_all_enriched_ingredients()))
    # Plats à l'unité (« 1 pizza ») : rendement lu dans le cache, pour
    # l'affichage et la nutrition (en mémoire, rien n'est écrit).
    unites.annoter(plats, await db.get_all_enriched())
    restes.annoter(plats)   # « + 2 parts pour les restes » (en mémoire aussi)

    jours = day_labels(planning.get("week_start", ""))  # libellés des 7 jours (depuis le jour 1)
    # Période affichée : jours 1..nb_jours (les jours hors période sont masqués).
    nb_jours = nb_jours_periode(data)
    week_rows, vue = group_week(plats), vue_demandee(vue)
    en_cours = await id_semaine_courante() == planning_id
    cadre = await autour(planning, nb_jours, en_cours)

    return templates.TemplateResponse(
        request,
        "planning.html",
        {   # Onglet actif : « Semaine » (ou « Courses ») en cours ou à venir, sinon « Historique ».
            **cadre, "nav_actif": vues.nav_planning(cadre["actuelle"], vue),
            "perimee": en_cours and vues.terminee(planning.get("week_start", ""), nb_jours, aujourdhui()),
            "vue": vue, "titre_court": titre_court(planning.get("week_start", ""), nb_jours),
            "jours_vue": jours_vue(week_rows, jours, nb_jours, data.get("off_meals", []),
                                   planning.get("week_start", ""), aujourdhui()),
            "planning": planning, "vu": vu,
            # Titre : jusqu'à la fin de la période, même si le dernier jour est vide.
            "titre": week_label(planning.get("week_start", ""), plats, nb_jours),
            "plats": plats,
            "day_labels": jours,
            "week_rows": week_rows,
            "week_nutrition": await _week_nutrition(plats, jours),
            "shop": await load_shopping_view(data, planning.get("week_start", "")),
            "per_day": per_day_list(planning, data),
            "off_meals": data.get("off_meals", []),
            "nb_jours": nb_jours,
            "valide": bool(planning.get("valide", 0)),
            "repas_options": REPAS_OPTIONS,
            "base_options": BASE_OPTIONS,
        },
    )


@router.post("/planning/{planning_id}/dupliquer")
async def dupliquer_planning(planning_id: int):
    """Recopie un planning existant en nouveau brouillon (sans liste de courses),
    dont le jour 1 est aujourd'hui. Permet de « refaire » une semaine appréciée."""
    src = await db.get_planning_with_recipes(planning_id)
    if not src:
        return erreur("Planning introuvable", 404)
    new_data = copy_data(json.loads(src["data_json"]), src.get("nb_personnes") or 4)
    # La copie démarre aujourd'hui (jour 1), mêmes indices de jour que l'original.
    # Les brouillons multiples coexistent : on ne purge PAS les autres brouillons.
    new_id = await db.save_planning(
        week_start=date.today().isoformat(),
        saison=src.get("saison", ""),
        nb_personnes=src.get("nb_personnes", 4),
        ingredients_force=src.get("ingredients_force", ""),
        data_json=json.dumps(new_data, ensure_ascii=False),
        recipes=recipe_rows(new_data["plats"]),
    )
    return {"success": True, "planning_id": new_id}


@router.post("/planning/{planning_id}/valider")
async def valider_planning(planning_id: int):
    """Valide un brouillon de planning : il rejoint l'historique."""
    planning = await db.get_planning_with_recipes(planning_id)
    if not planning:
        return erreur("Planning introuvable", 404)
    await db.mark_planning_valid(planning_id)
    return {"success": True}


@router.post("/planning/{planning_id}/supprimer")
async def supprimer_planning(planning_id: int):
    """Supprime un planning (brouillon ou validé) et ses recettes liées."""
    planning = await db.get_planning_with_recipes(planning_id)
    if not planning:
        return erreur("Planning introuvable", 404)
    await db.delete_planning(planning_id)
    return {"success": True}


@router.get("/api/planning/{planning_id}/apercu")
async def api_planning_apercu(planning_id: int):
    """Aperçu compact d'une semaine (pour le survol dans l'historique) :
    par jour, le nom du repas midi/soir (plat + accompagnements résumés)."""
    planning = await db.get_planning_with_recipes(planning_id)
    if not planning:
        return erreur("Planning introuvable", 404)
    try:
        plats = json.loads(planning["data_json"]).get("plats", [])
    except (json.JSONDecodeError, TypeError):
        plats = []
    return {"jours": apercu_jours(plats, planning.get("week_start", ""))}


@router.post("/api/planning/{planning_id}/meals")
async def api_planning_meals(planning_id: int, request: Request):
    """Modifie PLUSIEURS créneaux en une requête, de façon atomique.

    Corps JSON :
      {"slots": [{"jour": 1-7, "moment": "midi"|"soir", "persons": int?}, ...],
       "action": "set_main" | "add_plat" | "remove_plat" | "set_parts"
                 | "add_side" | "remove_side" | "vider",
       "nom": str,            # recette (plat ou accompagnement) ; inutile pour
                              # remove_plat, set_parts et vider (repas entier)
       "index": int?,         # plat visé du repas (0 = principal, défaut)
       "parts": [int]?,       # set_parts : parts de chaque plat (1..99), [] = défaut
       "unites": [int]?,      # set_parts : unités des plats à l'unité (1..20, 0 = plat en portions)
       "remplace": str?,      # add_side : accompagnement à retirer d'abord
       "entree": true?,       # add_side : entrée du repas (soupe)
       "vu": {…}?, "forcer": true?}  # cf. `services.conflits`

    - set_main : remplace le plat principal de chaque créneau (accompagnements
      remis à zéro). Un créneau ENCORE VIDE (y compris « absent ») est créé :
      convives = `persons` du slot, sinon ceux du jour, sinon du planning.
      Sert aussi à l'ajout depuis une fiche recette (L11). Un nom inconnu du
      catalogue Notion devient un repas libre.
    - add_plat / remove_plat / set_parts : plusieurs plats sur un repas
      (deux pizzas un soir) ; les convives se répartissent sur les plats.
    - add_side / remove_side : sur des créneaux qui ont déjà un plat.

    Toutes les mutations sont appliquées en mémoire, la liste de courses est
    régénérée une fois et le planning écrit une seule fois : en cas d'erreur
    (créneau manquant, exception…), rien n'est écrit.
    Réponse : {"success": true, "liste_courses": [...], "plats": [...], "annuler": jeton} ;
    erreurs : {"error": "..."} avec un statut 400 (corps invalide),
    404 (planning ou repas introuvable), 409 (modifié ailleurs) ou 500."""
    body = await lire_json(request)
    q = parse_meal_body(body)
    if q is None:
        return erreur("Paramètres invalides (slots jour 1-7 / moment midi|soir, action, nom, index, parts)")
    creneaux = [(s["jour"], s["moment"]) for s in q["slots"]]

    try:
        # Lecture Notion hors verrou, puis relecture + mutation + écriture sous verrou.
        resolved = await resolve_meal_action(q["action"], q["nom"], q["entree"])
        res = await refresh_shopping_and_save(
            planning_id, lambda planning, data: conflits.verifier(planning, data, body, creneaux)
            or apply_meals_batch(planning, data, resolved=resolved, **q))
        return depuis_service(res, 404)
    except Exception as e:
        logger.exception("Erreur modification groupée des repas")
        return erreur_exception(e)


@router.get("/api/alternatives/{planning_id}")
async def api_alternatives(planning_id: int, tous: int = 0):
    """Retourne les recettes disponibles non utilisées dans ce planning
    (`?tous=1` : y compris celles déjà au planning, pour « Ajouter un plat »)."""
    planning = await db.get_planning_with_recipes(planning_id)
    if not planning:
        return erreur("Planning introuvable", 404)
    used_names = set() if tous else {r["recipe_name"] for r in planning.get("recipes", [])
                                    if r.get("repas_type") != "Entrée"}   # une soupe revient chaque soir
    try:
        # Toutes les recettes Notion (briques comprises), hors celles déjà prises.
        recettes = await notion.get_all_recipes()
    except Exception:
        logger.exception("Erreur récupération alternatives")
        return erreur(ERREUR_NOTION, 502)
    return {"alternatives": alternatives(recettes, used_names, await lire_cache())}


@router.post("/api/free-meal/{planning_id}")
async def api_free_meal(planning_id: int, request: Request):
    """Crée une recette minimale « repas libre » (nom + quelques ingrédients)
    puis la place dans un ou plusieurs créneaux du planning. Utile pour un plat
    qui n'existe pas encore en base (ex. « Steak + haricots verts »).

    JSON attendu : {slots:[{jour, moment}, …] | jour:int + moment:str,
    nom:str, ingredients:str} (ingredients = une ligne par ingrédient).
    Plusieurs créneaux (case fusionnée) : une seule recette créée, un seul
    enregistrement ; rien n'est écrit si un créneau manque."""
    body = await lire_json(request)
    try:
        return depuis_service(await place_free_meal(planning_id, body))
    except Exception as e:
        logger.exception("Erreur repas libre")
        return erreur_exception(e)


@router.post("/api/brique/{planning_id}")
async def api_brique(planning_id: int, request: Request):
    """Crée une « brique » (composant simple : steak, œuf, riz…) et la place
    dans un ou plusieurs créneaux du planning, en plat OU en accompagnement.

    Une brique = recette de Nature « Ingrédient » + une/des Base(s), dont
    l'ingrédient de courses est elle-même (son propre nom). Exclue de la
    génération auto mais réutilisable manuellement.

    JSON attendu : {slots:[{jour, moment}, …] | jour:int + moment:str,
    slot:"plat"|"accompagnement", nom:str, base:list[str], quantite:str,
    unite:str}. Plusieurs créneaux : une seule brique créée, un seul
    enregistrement ; rien n'est écrit si un créneau manque.
    """
    body = await lire_json(request)
    try:
        return depuis_service(await place_brique(planning_id, body))
    except Exception as e:
        logger.exception("Erreur brique")
        return erreur_exception(e)
