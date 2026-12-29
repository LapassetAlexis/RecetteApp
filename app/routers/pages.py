"""Pages générales : accueil (repas du jour), constructeur, semaine en cours,
historique, service worker, santé."""

import json
import logging
from datetime import date, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.config import settings
from app.deps import BASE_DIR, db, templates
from app.routers import table
from app.services import conflits, restes, semaines, sous_recettes, unites
from app.services.accueil import date_longue, jour_vue, suite_a_prevoir
from app.services.planning import attach_label, nb_jours_periode
from app.services.planning_builder import builder_from_plats
from app.services.planning_vues import data_lisible
from app.services.shopping_list import load_shopping_view

logger = logging.getLogger(__name__)
router = APIRouter()


def _parse_id(raw: str) -> int:
    try:
        return int(raw) if raw else 0
    except (TypeError, ValueError):
        return 0


@router.get("/", response_class=HTMLResponse)
async def accueil(request: Request, draft: str = "", planning: str = "", saved: str = ""):
    """Accueil : les repas d'aujourd'hui et de demain, avec « Cuisiner ».

    Le constructeur a sa propre adresse, `/planifier`. Les anciens liens
    `/?draft=` et `/?planning=` (signets, onglets restés ouverts) y mènent."""
    if not settings.anciens_ecrans:
        return await table.aujourdhui(request)
    if draft or planning:
        cle, val = ("planning", planning) if planning else ("draft", draft)
        suite = "&saved=1" if saved else ""
        return RedirectResponse(f"/planifier?{cle}={_parse_id(val)}{suite}", status_code=303)

    today = aujourdhui()
    valides = await db.list_plannings(limit=SEMAINE_FENETRE)
    periodes = [p for p in map(semaines.periode, valides) if p]
    courant = next((p for p in valides if (per := semaines.periode(p)) and per[0] <= today <= per[1]), None)
    ctx: dict = {"libelle": date_longue(today), "planning_id": None, "jour": None, "demain": None,
                 "restants": 0, "durees": {}, "suite": None, "brouillon": None, "prochaine": None}
    data = data_lisible(courant["data_json"]) if courant else None
    if courant and data:
        cache = await db.get_all_enriched()
        unites.annoter(data["plats"], cache)
        restes.annoter(data["plats"])
        debut, nb = semaines.periode(courant)[0], nb_jours_periode(data)
        ctx |= {"planning_id": courant["id"], "jour": jour_vue(data, debut, nb, today),
                "demain": jour_vue(data, debut, nb, today + timedelta(days=1)),
                "restants": (await load_shopping_view(data, courant["week_start"]))["nb_restants"],
                "durees": sous_recettes.durees_totales(await db.get_all_enriched_durations(), cache)}
        if apres := semaines.voisines(valides, courant)["apres"]:
            ctx["prochaine"] = apres
        if suite := suite_a_prevoir(periodes, today):
            ctx["suite"] = {"libelle": date_longue(suite).lower(), "iso": suite.isoformat()}
    # Un brouillon commencé vaut mieux qu'une page blanche ; s'il concerne les
    # jours à venir, l'accueil le rappelle toujours : il reste à valider.
    ctx["brouillon"] = await brouillon_a_valider(today, sinon_dernier=not ctx["jour"])
    return templates.TemplateResponse(request, "accueil.html", ctx)


@router.get("/planifier", response_class=HTMLResponse)
async def planifier_page(request: Request, draft: str = "", planning: str = "", saved: str = "", du: str = ""):
    """Constructeur manuel de planning (grille 7 jours × 2).

    `?du=AAAA-MM-JJ` : premier jour proposé (« planifier la suite »).

    `?draft=<id>` rouvre un brouillon existant : on ré-injecte la grille du
    formulaire (stockée dans `data["builder"]`) pour l'éditer puis la mettre à
    jour. `?planning=<id>` fait de même pour N'IMPORTE QUEL planning, validé
    ou non (« ✏️ Modifier dans le constructeur ») : à l'enregistrement, une
    semaine validée le reste. `?saved=1` affiche un message « enregistré »
    (« Semaine mise à jour » pour une semaine validée)."""
    today = date.today()
    # Premier jour pas encore prévu : une semaine en cours n'est pas recouverte.
    valides = await db.list_plannings(limit=SEMAINE_FENETRE)
    week_start = semaines.premier_jour_libre(valides, today).isoformat()

    if du:
        try:
            week_start = date.fromisoformat(du).isoformat()
        except ValueError:
            pass

    # Dernier planning (lien « Voir »)
    dernier = await db.get_last_planning()
    planning_id = dernier["id"] if dernier else None

    # Réouverture d'un brouillon : on hydrate la grille depuis data["builder"].
    builder: list = []
    draft_id = ""
    vu = None
    nb_jours = 0
    valide = False
    # ?planning= : tout planning ; ?draft= : uniquement un brouillon (valide=0).
    did = _parse_id(planning) or _parse_id(draft)
    if did:
        existing = await db.get_planning_with_recipes(did)
        if existing and existing.get("valide", 0) and not _parse_id(planning):
            # `?draft=` sur une semaine validée (lien ancien, onglet resté
            # ouvert) : on la rouvre par `?planning=` plutôt qu'un constructeur vide.
            suite = "&saved=1" if saved else ""
            return RedirectResponse(url=f"/planifier?planning={did}{suite}", status_code=303)
        if existing:
            try:
                data = json.loads(existing["data_json"])
                b = data.get("builder")
                if not isinstance(b, list):
                    # Ancien planning sans grille : reconstruite depuis les plats.
                    b = builder_from_plats(
                        data.get("plats", []), data.get("off_meals"),
                        existing.get("nb_personnes") or 4,
                    )
                if isinstance(b, list):
                    builder = b
                    draft_id = str(did)
                    week_start = existing.get("week_start") or week_start
                    valide = bool(existing.get("valide", 0))
                    vu = conflits.empreintes(existing.get("week_start", ""), data)
                    # Période enregistrée (un dernier jour absent en fait partie).
                    if data.get("nb_jours"):
                        nb_jours = nb_jours_periode(data)
            except (json.JSONDecodeError, TypeError):
                pass

    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "week_start": week_start,
            "planning_id": planning_id,
            "builder": builder,
            "draft_id": draft_id,
            "vu": vu,
            "nb_jours": nb_jours,
            "valide": valide,
            "saved": bool(saved),
            "brouillon": None if did else await brouillon_a_valider(today),
            "prevues": semaines.prevues(valides, today, did),
            "convives": semaines.convives_par_jour(valides),
        },
    )


# Nombre de semaines validées examinées pour trouver celle en cours.
SEMAINE_FENETRE = 60


def planning_en_cours(plannings: list[dict], today: date) -> dict | None:
    """Planning validé dont la période contient `today` (le plus récemment
    créé si plusieurs), sinon le plus récent de la liste, sinon None.
    `plannings` est trié du plus récent au plus ancien (`list_plannings`)."""
    for p in plannings:
        per = semaines.periode(p)
        if per and per[0] <= today <= per[1]:
            return p
    return plannings[0] if plannings else None


def aujourdhui() -> date:
    """Date du jour (vraie date, même dans les tests e2e qui figent celle du
    routeur planning pour la duplication)."""
    return date.today()


async def id_semaine_courante() -> int | None:
    """Id du planning que désigne « Cette semaine » (onglet « Semaine »)."""
    p = planning_en_cours(await db.list_plannings(limit=SEMAINE_FENETRE), date.today())
    return p["id"] if p else None


async def brouillon_a_valider(today: date, sinon_dernier: bool = False) -> dict | None:
    """Dernier brouillon pas encore passé ({id, debut, titre}), à défaut le
    dernier tout court si `sinon_dernier`."""
    drafts = await db.list_drafts()
    choisi = next((d for d in drafts if (per := semaines.periode(d)) and per[1] >= today),
                  drafts[0] if drafts and sinon_dernier else None)
    return {"id": choisi["id"], "debut": choisi.get("week_start") or "",
            "titre": semaines.titre(choisi)} if choisi else None


async def autour(planning: dict, nb_jours: int, en_cours: bool) -> dict:
    """Ce qui entoure un planning affiché : semaines voisines (validé), semaine
    qu'il recouvrirait (brouillon), et s'il est en cours ou encore à venir."""
    valides = await db.list_plannings(limit=SEMAINE_FENETRE)
    per, valide = semaines.periode(planning), bool(planning.get("valide"))
    voisines = semaines.voisines(valides, planning) if valide else {}
    if valide and not voisines["apres"] and (b := await brouillon_a_valider(aujourdhui())):
        if b["debut"] > str(planning.get("week_start") or ""):
            voisines["apres"] = {**b, "a_valider": True}
    return {"voisines": voisines,
            "recouvre": None if valide else semaines.recouvre(valides, planning, aujourdhui()),
            "actuelle": en_cours or bool(valide and per and per[0] > aujourdhui())}


VUES_PLANNING = ("repas", "courses", "nutrition")


@router.get("/semaine")
async def semaine_courante(vue: str = ""):
    """« Cette semaine » : planning validé en cours, à défaut le plus récent,
    à défaut l'accueil, qui propose de planifier. `?vue=courses` (onglet
    « Courses ») ouvre directement la vue demandée du planning."""
    pid = await id_semaine_courante()
    if not pid:
        return RedirectResponse("/", status_code=303)
    suite = f"?vue={vue}" if vue in VUES_PLANNING else ""
    return RedirectResponse(f"/planning/{pid}{suite}", status_code=303)


@router.get("/coursesu")
async def ancienne_page_courses_u():
    """Page retirée en 1.24.0 : un ancien favori mène à la liste de courses."""
    return RedirectResponse("/semaine?vue=courses", status_code=303)


HISTORIQUE_PAGE = 20


@router.get("/historique", response_class=HTMLResponse)
async def historique(request: Request, n: int = HISTORIQUE_PAGE):
    """Liste les plannings précédents (validés) et les brouillons en cours.

    `?n=<nombre>` : nombre de semaines validées affichées (« Voir plus » ajoute
    une page de 20). On en lit une de plus pour savoir s'il en reste."""
    n = max(HISTORIQUE_PAGE, min(n, 1000))
    lus = await db.list_plannings(limit=n + 1)
    plannings = [attach_label(p) for p in lus[:n]]
    drafts = [attach_label(p) for p in await db.list_drafts(limit=20)]
    return templates.TemplateResponse(
        request,
        "historique.html",
        {"plannings": plannings, "drafts": drafts,
         "next_n": n + HISTORIQUE_PAGE if len(lus) > n else 0},
    )


@router.get("/sw.js")
async def service_worker():
    """Sert le service worker depuis la racine (scope = tout le site)."""
    return FileResponse(
        str(BASE_DIR / "static" / "sw.js"),
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@router.get("/health")
async def health():
    return {"status": "ok", "app": settings.app_title}
