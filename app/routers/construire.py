"""Enregistrement du constructeur de semaine (POST /construire)."""

import json
import logging

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from app.deps import db, templates
from app.http import erreur, externe
from app.services import conflits, store
from app.services.planning import parse_week_start, recipe_rows
from app.services.planning_construire import (
    editable_planning,
    json_or_none,
    merge_existing_data,
    periode_saisie,
    planning_from_builder,
)

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/construire")
async def construire(
    request: Request,
    week_start: str = Form(""),
    meals: str = Form(""),
    action: str = Form("valider"),
    draft_id: str = Form(""),
    nb_jours: str = Form(""),
    vu: str = Form(""),
):
    """Construit un planning À LA MAIN depuis la grille du formulaire.

    Le champ caché `meals` (JSON) porte les cases de la semaine :
    [{jour 1-7, moment midi|soir, persons (0 = absent), group (midis),
      main {notion_id, nom, nature} | null,
      accompagnements [{notion_id, nom}, ...]}].
    Cases sans `main` ou avec persons <= 0 → ignorées. Les midis d'un même
    groupe partagent le repas du 1er midi rempli du groupe (même couleur =
    même plat). On sauvegarde un BROUILLON + sa liste de courses
    (cf. `planning_from_builder`).

    `week_start` : date du jour 1 (AAAA-MM-JJ) ; vide ou invalide → formulaire
    ré-affiché avec la saisie, rien n'est créé ; absent → 400.
    `action` :
      - « valider » (défaut) → redirige vers la page planning (flux existant) ;
      - « brouillon » → reste en mode brouillon, redirige vers `/planifier?draft=<id>`.
    `draft_id` (optionnel) : si fourni, on MET À JOUR ce planning (sous son
    verrou) au lieu d'en créer un nouveau. Les brouillons multiples
    coexistent (aucune purge). Une semaine validée rouverte (`/planifier?planning=<id>`)
    reste validée, et « brouillon » renvoie alors vers `/planifier?planning=<id>`.
    `nb_jours` (1..7) : durée de la période choisie dans le constructeur
    (un dernier jour absent reste dans la période) ; sinon, dernier jour à convives.
    `vu` : empreinte des repas à l'ouverture (`services.conflits`). Si un repas
    changé ailleurs entre-temps allait être remplacé, rien n'est écrit : la
    saisie est ré-affichée avec la liste de ces repas, et enregistrer à nouveau
    la fait passer."""
    if not week_start and "week_start" not in await request.form():
        return erreur("Paramètres invalides", 400)

    existing = await editable_planning(draft_id)

    def _error(message: str, status: int = 400, **contexte):
        # On repasse la grille saisie (builder) + le draft_id pour ne pas perdre
        # la saisie de l'utilisateur en cas d'erreur.
        return templates.TemplateResponse(request, "index.html", {
            "error": message,
            "week_start": week_start,
            "builder": json_or_none(meals) or [],
            "draft_id": draft_id,
            "nb_jours": periode_saisie(nb_jours),
            "valide": bool(existing and existing.get("valide", 0)),
            "saved": False,
            "non_enregistre": True,
            "vu": conflits.lire_vu(vu),
            **contexte,
        }, status_code=status)

    debut = parse_week_start(week_start)
    if not debut:
        return _error("Date de début invalide (format AAAA-MM-JJ attendu).")
    try:
        built = await planning_from_builder(meals, nb_jours)
        if built is None:
            return _error("Aucun repas renseigné. Choisis au moins un plat principal.")
        data, nb_personnes = built

        # Mise à jour d'un planning existant (draft_id valide) plutôt que
        # création d'un nouveau : les autres clés de data_json sont gardées.
        planning_id = 0
        if existing:
            def merge(planning: dict, old: dict) -> store.NoWrite | None:
                enregistre = planning.get("week_start", "")
                if ailleurs := conflits.ecarts(enregistre, old, conflits.lire_vu(vu), debut, data):
                    return store.NoWrite({"conflit": ailleurs, "vu": conflits.empreintes(enregistre, old)})
                merged = merge_existing_data(planning, data)
                old.clear()
                old.update(merged)
                return None

            written, refus = await store.update_planning(
                existing["id"], merge, recipes=True,
                week_start=debut, nb_personnes=nb_personnes,
            )
            if refus:
                return _error("", 409, **refus)
            planning_id = existing["id"] if written is not None else 0
        if not planning_id:
            existing = None
            planning_id = await db.save_planning(
                week_start=debut, saison="", nb_personnes=nb_personnes,
                ingredients_force="", data_json=json.dumps(data, ensure_ascii=False),
                recipes=recipe_rows(data["plats"]),
            )

        if action == "brouillon":
            # On RESTE dans le constructeur pré-rempli (semaine validée : elle
            # le reste, on la rouvre par ?planning=).
            param = "planning" if existing and existing.get("valide", 0) else "draft"
            return RedirectResponse(url=f"/planifier?{param}={planning_id}&saved=1", status_code=303)
        return RedirectResponse(url=f"/planning/{planning_id}", status_code=303)

    except Exception as e:
        logger.exception("Erreur lors de la construction du planning")
        return _error("Enregistrement impossible : réessaie dans un instant.", 502 if externe(e) else 500)
