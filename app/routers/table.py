"""Les écrans de la 2.0 : aujourd'hui, repas, « Préparer la suite », réglages.
Lecture seule ; les écritures sont dans `table_api` et `table_courses`."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.deps import db, templates
from app.http import erreur_html
from app.services import avis, brouillon, calendrier, foyer, historique, horloge, semaine, vues_repas
from app.services.fiches_plats import assiette

router = APIRouter()
templates.env.globals["assiette"] = assiette

PASSE_MAX = 1500        # jours visibles en remontant le calendrier


def page(request: Request, gabarit: str, ctx: dict) -> HTMLResponse:
    return templates.TemplateResponse(request, f"table/{gabarit}.html", ctx)


async def aujourdhui(request: Request) -> HTMLResponse:
    """Page « / » (route dans `pages`)."""
    return page(request, "aujourdhui", await vues_repas.aujourdhui())


@router.get("/repas", response_class=HTMLResponse)
async def repas(request: Request, du: str = ""):
    """Le calendrier, sans coupure entre deux semaines. `?du=` : premier jour montré."""
    auj = horloge.aujourdhui()
    debut = calendrier.lire_jour(du, auj)
    if abs((debut - auj).days) > PASSE_MAX:
        debut = auj
    d = debut.isoformat()
    m = await vues_repas.lire(calendrier.ajouter_jours(d, -7))
    fin = max(calendrier.dernier_jour(m["repas"], d) or d, calendrier.ajouter_jours(d, 6))
    nb = min(14, (calendrier.lire_jour(fin) - debut).days + 1)
    liste = semaine.jours_de(d, nb)
    return page(request, "repas", {
        **m, "du": d, "jours": vues_repas.jours(m, d, nb), "bilan": vues_repas.bilan(m, liste),
        "periode": calendrier.periode(d, liste[-1]), "avant": calendrier.ajouter_jours(d, -7),
        "apres": calendrier.ajouter_jours(d, 7), "ici": d == m["auj"], "en_cours": brouillon.periode(m["repas"])})


@router.get("/repas/historique", response_class=HTMLResponse)
async def anciennes_semaines(request: Request, n: int = historique.PAGE):
    """Les semaines passées ; `?n=` : combien."""
    n = max(historique.PAGE, min(n, 500))
    liste, encore = await historique.semaines(n)
    return page(request, "historique", {"semaines": liste, "suivant": n + historique.PAGE if encore else 0})


# ── Un repas, en feuille par-dessus la page ─────────────────────────────


def _repas_demande(request: Request, cle: str):
    propre = calendrier.lire_cle(cle)
    return propre or erreur_html(request, 404, "Repas introuvable", "Cette adresse ne mène à aucun repas.")


@router.get("/repas/{cle}/fiche", response_class=HTMLResponse)
async def fiche(request: Request, cle: str):
    propre = _repas_demande(request, cle)
    if not isinstance(propre, str):
        return propre
    m = await vues_repas.lire(cle.split(":")[0])
    r = vues_repas.un_repas(m, propre)
    autres = [v for k in sorted(m["repas"]) if k != propre and not horloge.passe(*calendrier.jour_moment(k))
              and (v := vues_repas.un_repas(m, k))["etat"] in ("plat", "vide")] if r["etat"] == "plat" else []
    aussi = [vues_repas.un_repas(m, k) for k in sorted(
        [*r["etirables"], *calendrier.suites(m["repas"], propre)], key=lambda k: (k < propre, k))
             if not horloge.passe(*calendrier.jour_moment(k))]
    ecartes = foyer.lire_ecartes(await db.get_app_prefs())["plats"]
    return page(request, "_fiche", {"r": r, "aussi": aussi, "autres": autres[:20], "indisponible": m["indisponible"],
                                    "ecartes": ecartes, "cles": [semaine.cle_de(p) for p in r["plats"]]})


@router.get("/repas/{cle}/presence", response_class=HTMLResponse)
async def presence(request: Request, cle: str):
    propre = _repas_demande(request, cle)
    if not isinstance(propre, str):
        return propre
    m = await vues_repas.lire(cle.split(":")[0])
    r = vues_repas.un_repas(m, propre)
    return page(request, "_presence", {"r": r, "personnes": m["foyer"]["personnes"],
                                       "presents": [p["id"] for p in r["gens"]]})


@router.get("/repas/{cle}/choisir", response_class=HTMLResponse)
async def choisir(request: Request, cle: str):
    propre = _repas_demande(request, cle)
    if not isinstance(propre, str):
        return propre
    m = await vues_repas.lire(cle.split(":")[0])
    plats = sorted((f for f in m["fiches"].values() if f["repas"] or f["garniture"]), key=lambda f: f["nom"].lower())
    return page(request, "_choisir", {"r": vues_repas.un_repas(m, propre), "plats": plats,
                                      "indisponible": m["indisponible"]})


# ── Préparer la suite ───────────────────────────────────────────────────


@router.get("/preparer")
async def preparer(request: Request):
    m = await vues_repas.lire()
    if b := brouillon.periode(m["repas"]):
        return RedirectResponse(f"/preparer/repas?du={b['du']}&nb={b['nb']}", status_code=303)
    qui = vues_repas.personne_active(m["foyer"], request.session)
    encore = any(x["reste_a_noter"] for x in vues_repas.a_noter(m, qui, vues_repas.AVIS_JOURS))
    return RedirectResponse("/preparer/avis" if encore else "/preparer/semaine", status_code=303)


@router.get("/preparer/avis", response_class=HTMLResponse)
async def preparer_avis(request: Request, qui: str = "", jours: int = vues_repas.AVIS_JOURS):
    nb = max(vues_repas.AVIS_JOURS, min(jours, vues_repas.AVIS_JOURS_MAX))
    m = await vues_repas.lire(calendrier.ajouter_jours(horloge.aujourdhui().isoformat(), -nb))
    qui = vues_repas.personne_active(m["foyer"], request.session, qui)
    plats = vues_repas.a_noter(m, qui, nb)
    return page(request, "avis", {
        **m, "etapes": vues_repas.ETAPES, "etape": "avis", "qui": qui, "plats": plats, "choix": avis.CHOIX,
        "reste": sum(x["reste_a_noter"] for x in plats), "nb_jours": nb, "max_jours": vues_repas.AVIS_JOURS_MAX})


@router.get("/preparer/semaine", response_class=HTMLResponse)
async def preparer_semaine(request: Request, du: str = "", nb: str = ""):
    p = await vues_repas.preparer(du, nb)
    return page(request, "semaine", {**p, "etape": "semaine", "jours": vues_repas.jours(p, p["du"], p["nb"]),
                                     "explique": vues_repas.explique_courses(p)})


@router.get("/preparer/repas", response_class=HTMLResponse)
async def preparer_repas(request: Request, du: str = "", nb: str = ""):
    p = await vues_repas.preparer(du, nb)
    autour = semaine.fenetre(p["repas"], p["du"], p["nb"])
    return page(request, "propositions", {**p, "etape": "repas", "jours": vues_repas.jours(p, p["du"], p["nb"]),
                                          "bilan": vues_repas.bilan(p, autour), "bilan_jours": len(autour)})


# ── Réglages ────────────────────────────────────────────────────────────


@router.get("/reglages", response_class=HTMLResponse)
async def reglages(request: Request):
    f = await foyer.charger()
    ecartes = foyer.lire_ecartes(await db.get_app_prefs())
    noms = {}
    if ecartes["plats"]:
        noms = {semaine.moteur.cle_plat(x): x["nom"] for x in (await vues_repas.lire())["fiches"].values()}
    return page(request, "reglages", {
        "portions": [(v, foyer.MOTS_PORTION[v]) for v in foyer.PORTIONS], "foyer": f,
        "sub": str(request.session.get("sub") or ""), "jours_semaine": calendrier.JOURS,
        "ecartes": [{"genre": "plats", "valeur": k, "nom": noms.get(k, k)} for k in ecartes["plats"]]
        + [{"genre": "ingredients", "valeur": i, "nom": i} for i in ecartes["ingredients"]]})
