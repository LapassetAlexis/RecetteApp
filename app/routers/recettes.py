"""Routes des recettes : liste, fiche, édition, ajout, ajout au planning,
notation, analyse d'URL ou de texte et enrichissement par lot."""

import asyncio
import json
import logging
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse

from app.config import BASE_OPTIONS, REPAS_OPTIONS, TAG_OPTIONS, settings
from app.deps import RATED_STATUS, db, llm, notion, templates
from app.http import (
    ERREUR_INTERNE,
    ERREUR_LLM,
    ERREUR_NOTION,
    depuis_service,
    erreur,
    erreur_exception,
    erreur_html_exception,
    lire_json,
    recette_introuvable,
)
from app.services import (
    corbeille,
    corrections,
    fiches_plats,
    fusions,
    partage_recette,
    sous_recettes,
    unites,
    vues_recette,
)
from app.services.enrichissement import enrich_all_events, enrich_many, planning_recipes
from app.services.proteines import par_part
from app.services.recette_copie import dupliquer_form
from app.services.recette_edition import (
    ajouter,
    analysis_response,
    enrichir_context,
    enrichir_enregistrer,
    lire_cache,
)
from app.services.recette_planifier import draft_choices_safe, planifier
from app.services.recettes import (
    attach_usage,
    cached_ingredients,
    detail_base_servings,
    detail_nutrition,
    etapes_ou_vide,
    form_options,
    portions_demandees,
    recipe_stats,
    recipe_usage,
    usage_label,
)

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/recettes", response_class=HTMLResponse)
async def liste_recettes(request: Request):
    """Liste toutes les recettes de la base Notion."""
    indisponible = False
    try:
        recettes = await notion.get_all_recipes()
    except Exception as e:
        logger.error(f"Erreur Notion: {e}")
        recettes, indisponible = [], True

    cache = await lire_cache()
    # Ingrédients + durée en cache (recherche par ingrédient, badge temps)
    try:
        ings_by_id = await db.get_all_enriched_ingredients()
        # Durée totale : celle des sous-recettes s'ajoute (filtre « ≤ 30 min »).
        duree_by_id = sous_recettes.durees_totales(await db.get_all_enriched_durations(), cache)
    except Exception as e:
        logger.warning(f"Lecture cache recettes échouée: {e}")
        ings_by_id, duree_by_id = {}, {}

    # Stats pour les filtres (type / base / état / tag) + usage (tri, badge)
    stats = recipe_stats(recettes, ings_by_id, duree_by_id)
    attach_usage(recettes, await recipe_usage())
    for r in recettes:
        r["proteines"] = par_part(r, cache)
    if not settings.anciens_ecrans:
        await fiches_plats.annoter_livre(recettes, cache)

    return templates.TemplateResponse(
        request,
        "recettes.html",
        {
            "recettes": recettes,
            **stats,
            "indisponible": indisponible,
            "repas_options": REPAS_OPTIONS,
            "tag_options": TAG_OPTIONS,
            "base_options": BASE_OPTIONS,
        },
    )


async def _fiche(page_id: str, portions: str | None) -> dict | None:
    """Contenu affiché d'une recette (fiche et aperçu) ; None si elle n'existe pas."""
    # Ingrédients structurés depuis le cache local
    cache = await lire_cache()
    if not settings.anciens_ecrans:     # les précisions données dans l'app comptent aussi sur la fiche
        cache = await corrections.lignes()
    cached = await db.get_enriched(page_id) if settings.anciens_ecrans else cache.get(page_id)
    ingredients = cached_ingredients(cached)
    duree = cached.get("cuisson_minutes") if cached else 0
    sous = sous_recettes.fiche(page_id, ingredients, cache, duree)
    faites = [s for s in sous["sous_recettes"] if s["ok"]]

    # Notion : la fiche, ses étapes et celles des sous-recettes, ensemble.
    recette, instructions, *etapes = await asyncio.gather(
        notion.get_recipe(page_id),
        etapes_ou_vide(notion, page_id), *(etapes_ou_vide(notion, s["id"]) for s in faites))
    if not recette:
        return None
    for s in sous["sous_recettes"]:
        s["etapes"] = etapes.pop(0) if s["ok"] else []

    # Base de portions de CETTE recette : priorité au cache, repli sur la
    # valeur Notion (Portions) lue par _parse_page, défaut 4.
    base_servings = detail_base_servings(cached, recette)
    return {
        "recette": recette,
        "ingredients": ingredients,
        "base_servings": base_servings,
        "unite": unites.rendement(cached)[0],
        "portions": portions_demandees(portions, base_servings),
        "instructions": instructions,
        "nutrition": detail_nutrition(cached, ingredients, base_servings, cache, page_id),
        "duree": duree or 0,
        "prot_sure": fiches_plats.proteines_de(recette, cache),
        **sous,
    }


@router.get("/recette/{page_id}", response_class=HTMLResponse)
async def detail_recette(request: Request, page_id: str, portions: str | None = None):
    """Fiche détail : ingrédients (Cooklang, portions ajustables) + instructions.
    `?portions=` (lien depuis un repas du planning) ouvre la fiche à ces parts."""
    try:
        garde = await fusions.cible(page_id)
        if garde:  # fiche fusionnée dans une autre : on y mène
            suite = "?" + urlencode({"portions": portions}) if portions else ""
            return RedirectResponse(url=f"/recette/{quote(garde)}{suite}", status_code=302)
        fiche = await _fiche(page_id, portions)
        if not fiche:
            return recette_introuvable(request)
        return templates.TemplateResponse(
            request,
            "recette_detail.html",
            {
                **fiche,
                "usage_label": usage_label((await recipe_usage()).get(page_id)),
                "drafts": await draft_choices_safe(),
                "partagee": bool(await partage_recette.jeton_de(page_id)),
                **(await vues_recette.avis_de(page_id, fiche["recette"]) if not settings.anciens_ecrans else {}),
                "restaurable": bool(fiche["recette"].get("archive") and await corbeille.trouver(page_id)),
            },
        )
    except Exception as e:
        logger.exception("Erreur détail recette")
        return erreur_html_exception(request, e)


@router.get("/recette/{page_id}/apercu", response_class=HTMLResponse)
async def apercu_recette(request: Request, page_id: str, portions: str | None = None):
    """Fragment HTML de la fiche (photo, temps, protéines, ingrédients, étapes),
    ouvert par-dessus le planning en cours sans le quitter."""
    try:
        fiche = await _fiche(await fusions.cible(page_id) or page_id, portions)
        if not fiche:
            return recette_introuvable(request)
        return templates.TemplateResponse(request, "partials/_recette_apercu.html", fiche)
    except Exception as e:
        logger.exception("Erreur aperçu recette")
        return erreur_html_exception(request, e)


@router.get("/recette/{page_id}/enrichir", response_class=HTMLResponse)
async def enrichir_page(request: Request, page_id: str, url: str = "", refetch: int = 0):
    """Étape 1 : formulaire d'édition pré-rempli avec les données enregistrées
    (cache local + Notion), sans appel à la source. `?refetch=1` ou `?url=`
    (« Extraire ») ré-extrait depuis la source ; une recette sans ingrédient en
    cache mais avec une URL est extraite automatiquement."""
    recette = await notion.get_recipe(page_id)
    if not recette:
        return recette_introuvable(request)
    ctx = await enrichir_context(recette, page_id, url=url, refetch=bool(refetch))
    return templates.TemplateResponse(request, "enrichir.html", ctx)


@router.post("/recette/{page_id}/enrichir")
async def enrichir_submit(
    request: Request,
    page_id: str,
    nom: str = Form(""),
    repas: list[str] = Form([]),
    tags: list[str] = Form([]),
    base: list[str] = Form([]),
    nature: str = Form("Recette"),
    moment: str | None = Form(None),
    etat: str | None = Form(None),
    ingredients_text: str = Form(""),
    steps: list[str] = Form([]),
    image_url: str = Form(""),
    nutrition_json: str = Form(""),
    duree_minutes: int = Form(0),
    base_servings: int = Form(4),
    rendement: str = Form("portions"),
    unite_nom: str = Form(""),
    source_url: str = Form(""),
    sous_recettes: str = Form(""),
):
    """Étape 2 : applique les changements validés à la recette Notion + cache.
    En cas d'échec Notion, le formulaire est ré-affiché avec toute la saisie."""
    recette = await notion.get_recipe(page_id)
    if not recette:
        return RedirectResponse(url="/recettes", status_code=303)
    # FastAPI donne None pour un champ vidé comme pour un champ absent : vidé
    # (« Moment » effacé) il vaut "", absent il ne change rien.
    recus = await request.form()
    moment = "" if moment is None and "moment" in recus else moment
    etat = "" if etat is None and "etat" in recus else etat
    erreur = await enrichir_enregistrer(page_id, recette, {
        "nom": nom, "repas": repas, "tags": tags, "base": base, "nature": nature,
        "moment": moment, "etat": etat, "ingredients_text": ingredients_text, "steps": steps,
        "image_url": image_url, "nutrition_json": nutrition_json, "duree_minutes": duree_minutes,
        "base_servings": base_servings, "rendement": rendement, "unite_nom": unite_nom,
        "source_url": source_url, "sous_recettes": sous_recettes,
    })
    if erreur:
        return templates.TemplateResponse(request, "enrichir.html", erreur)
    return RedirectResponse(url=f"/recette/{page_id}", status_code=303)


@router.post("/api/recette/{page_id}/planifier")
async def api_planifier(page_id: str, request: Request):
    """Ajoute la recette à un brouillon depuis sa fiche.

    JSON : {planning_id (id d'un brouillon, ou "new"), jour 1-7, moment
    midi|soir, date AAAA-MM-JJ (nouveau brouillon), persons (optionnel)}.
    Le plat du créneau est créé ou remplacé, la liste de courses régénérée."""
    body = await lire_json(request)
    try:
        return depuis_service(await planifier(page_id, body))
    except Exception as e:
        logger.exception("Erreur ajout au planning")
        return erreur_exception(e)


@router.post("/recette/{page_id}/supprimer")
async def supprimer_recette(page_id: str):
    """Supprime une recette : archive la page Notion + purge le cache local, mis
    de côté pour « Annuler ». Renvoie du JSON (appelée depuis la fiche)."""
    try:
        await corbeille.archiver(page_id)
    except Exception:
        logger.exception("Erreur suppression recette (Notion)")
        return erreur("Impossible de supprimer la recette : Notion est injoignable.", 502)
    try:
        await db.delete_enriched(page_id)
    except Exception:
        logger.exception("Erreur suppression recette (cache)")
        return erreur(ERREUR_INTERNE, 500)
    return {"success": True}


@router.post("/recette/{page_id}/restaurer")
async def restaurer_recette(page_id: str):
    """Annule une suppression faite dans l'app (les 20 dernières)."""
    try:
        if not await corbeille.restaurer(page_id):
            return erreur("Recette introuvable dans les suppressions récentes.", 404)
    except Exception as e:
        logger.exception("Erreur restauration recette")
        return erreur_exception(e, "Rien n'est restauré : Notion est injoignable, réessaie.")
    return {"success": True}


@router.get("/ajouter", response_class=HTMLResponse)
async def ajouter_page(request: Request, dupliquer: str = ""):
    """Page pour ajouter une recette (lien, texte ou à la main).
    `?dupliquer=<id>` (« Dupliquer » de la fiche) ouvre « À la main » avec
    tous les champs de cette recette ; rien n'est créé avant « Enregistrer »."""
    if dupliquer:
        recette = await notion.get_recipe(dupliquer)
        if not recette:
            return recette_introuvable(request)
        return templates.TemplateResponse(request, "ajouter.html", await dupliquer_form(recette, dupliquer))
    return templates.TemplateResponse(
        request,
        "ajouter.html",
        {**form_options(), **sous_recettes.formulaire_ctx("", [], await lire_cache()),
         "success": None, "error": None, "form": None},
    )


@router.post("/ajouter-recette")
async def ajouter_recette(
    request: Request,
    url: str = Form(""),
    nom: str = Form(""),
    repas: list[str] = Form([]),
    tags: list[str] = Form([]),
    base: list[str] = Form([]),
    nature: str = Form("Recette"),
    moment: str = Form(""),
    base_servings: int = Form(4),
    rendement: str = Form("portions"),
    unite_nom: str = Form(""),
    ingredients_manual: str = Form(""),
    sous_recettes: str = Form(""),
    steps: list[str] = Form([]),
    image_url: str = Form(""),
    etat: str = Form(""),
    duree_minutes: int = Form(0),
    nutrition_json: str = Form(""),
    copie_de: str = Form(""),
    copie_nom: str = Form(""),
):
    """Ajoute une recette depuis une URL ou manuellement (ou une copie). En cas d'erreur, le
    formulaire est ré-affiché à l'étape 2 avec toutes les valeurs saisies."""
    ctx = await ajouter({
        "url": url, "nom": nom, "repas": repas, "tags": tags, "base": base, "nature": nature,
        "moment": moment, "base_servings": base_servings, "ingredients_manual": ingredients_manual,
        "rendement": rendement, "unite_nom": unite_nom,
        "sous_recettes": sous_recettes,
        "steps": steps, "image_url": image_url, "etat": etat, "duree_minutes": duree_minutes,
        "nutrition_json": nutrition_json, "copie_de": copie_de, "copie_nom": copie_nom,
    })
    return templates.TemplateResponse(request, "ajouter.html", ctx)


@router.post("/api/rate/{page_id}")
async def api_rate(page_id: str, request: Request):
    """Note une recette (⭐ à ⭐⭐⭐⭐⭐)."""
    data = await lire_json(request)
    note = data.get("note", "")
    # "" = retirer la note ; sinon une des 5 valeurs étoilées
    if note != "" and note not in ("⭐", "⭐⭐", "⭐⭐⭐", "⭐⭐⭐⭐", "⭐⭐⭐⭐⭐"):
        return erreur("Note invalide")
    try:
        await notion.update_rating(page_id, note)
        # Noter une recette = elle a été testée → on la sort de « À essayer ».
        warning = ""
        if note:
            try:
                await notion.update_status(page_id, RATED_STATUS)
            except Exception as e:
                logger.warning(f"Passage à « {RATED_STATUS} » échoué pour {page_id}: {e}")
                warning = (f"Note enregistrée, mais l'état n'a pas pu passer à "
                           f"« {RATED_STATUS} » (option Notion introuvable ?).")
        return {"success": True, "warning": warning}
    except Exception:
        logger.exception("Erreur notation")
        return erreur(ERREUR_NOTION, 502)


@router.post("/api/analyze-url")
async def api_analyze_url(request: Request):
    """Analyse une URL et retourne les infos extraites."""
    data = await lire_json(request)
    url = str(data.get("url") or "").strip()
    if not url:
        return erreur("URL manquante")
    try:
        # Extraction unifiée : titre, type, tags, ingrédients, instructions,
        # image — depuis la page elle-même (JSON-LD si dispo, sinon LLM).
        # Plus de second appel "à l'aveugle" qui hallucinait les ingrédients.
        info = await llm.extract_recipe_from_url(url)
        return analysis_response(info, info.get("image_url", ""), info.get("source", ""))

    except Exception:
        logger.exception("Erreur analyse URL")
        return erreur("Analyse de la page impossible : vérifie l'adresse ou réessaie plus tard.", 502)


@router.post("/api/analyze-text")
async def api_analyze_text(request: Request):
    """Structure une recette collée en texte libre (note perso, réponse d'un assistant...)."""
    data = await lire_json(request)
    text = data.get("text", "")
    if not isinstance(text, str) or not text.strip():
        return erreur("Texte manquant")
    try:
        info = await llm.extract_recipe_from_text(text)
        return analysis_response(info, "", info.get("source", "llm-text"))

    except Exception:
        logger.exception("Erreur analyse texte")
        return erreur(ERREUR_LLM, 502)


@router.post("/api/enrich-week/{planning_id}")
async def api_enrich_week(planning_id: int):
    """Relance l'enrichissement de toutes les recettes d'un planning (plats +
    accompagnements), sans toucher au reste du catalogue."""
    planning = await db.get_planning_with_recipes(planning_id)
    if not planning:
        return erreur("Planning introuvable", 404)
    try:
        plats = json.loads(planning["data_json"]).get("plats", [])
        recettes = planning_recipes(plats)
        counts = await enrich_many(recettes)
        return {"success": True, "total": len(recettes), **counts}
    except Exception as e:
        logger.exception("Erreur enrichissement semaine")
        return erreur_exception(e, ERREUR_NOTION)


async def _events_sans_detail():
    """Événements de `enrich_all_events`, l'événement `error` ramené à un
    message générique (le détail de l'exception est déjà dans les logs)."""
    async for ev in enrich_all_events():
        if ev.startswith("event: error"):
            ev = f"event: error\ndata: {json.dumps({'error': ERREUR_INTERNE}, ensure_ascii=False)}\n\n"
        yield ev


@router.post("/api/enrich-all/stream")
async def api_enrich_all_stream(request: Request):
    """Enrichit toutes les recettes en streamant la progression (SSE lu par
    `fetch` en flux dans `js/recettes-liste.js`).

    L'action écrit dans Notion : POST seulement, et un formulaire HTML
    (`Accept: text/html`) est refusé (405) ; seul un client de flux la lance."""
    if "text/html" in request.headers.get("accept", ""):
        return erreur("Action à lancer depuis la page Recettes.", 405)
    return StreamingResponse(_events_sans_detail(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
    })
