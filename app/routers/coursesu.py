"""Page « Courses U » (/coursesu) et son API (/api/coursesu/...).

Derrière la connexion par session comme le reste de l'app (le préfixe
`/courses/` du partage public n'est pas concerné). Les opérations longues
renvoient un identifiant de tâche que la page suit par
`GET /api/coursesu/taches/<id>`. Une seule opération à la fois : le serveur
Courses U traite de toute façon les requêtes une par une."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.deps import templates
from app.http import erreur, lire_json
from app.services import coursesu
from app.services import coursesu_mcp as mcp
from app.services.coursesu_liste import lire_ligne, trier_par_prix

router = APIRouter()

_OCCUPE = "Une opération Courses U est déjà en cours : attends qu'elle se termine."


@router.get("/coursesu", response_class=HTMLResponse)
async def page(request: Request):
    return templates.TemplateResponse(request, "coursesu.html", {"configure": mcp.configure()})


@router.get("/api/coursesu/etat")
async def etat():
    session = await mcp.etat() if mcp.configure() else {
        "ok": False, "lien": None, "magasin": None,
        "message": "Courses U n'est pas configuré (COURSESU_MCP_URL et COURSESU_MCP_TOKEN)."}
    return {**session, "historique": await coursesu.statistiques(), "occupe": coursesu.occupe()}


@router.post("/api/coursesu/historique")
async def importer(request: Request):
    body = await lire_json(request)
    try:
        n = int(body.get("commandes", 10))
    except (TypeError, ValueError):
        return erreur("Nombre de commandes invalide")
    n = max(0, min(n, coursesu.MAX_COMMANDES))
    if coursesu.occupe():
        return erreur(_OCCUPE, 409)
    return {"tache": coursesu.lancer("historique", lambda s: coursesu.importer_historique(s, n))}


@router.post("/api/coursesu/rapprocher")
async def rapprocher(request: Request):
    body = await lire_json(request)
    texte = str(body.get("texte") or "")
    if not texte.strip():
        return erreur("Liste vide : un article par ligne.")
    if coursesu.occupe():
        return erreur(_OCCUPE, 409)
    return {"tache": coursesu.lancer("rapprocher", lambda s: coursesu.rapprocher(s, texte))}


@router.post("/api/coursesu/rechercher")
async def rechercher(request: Request):
    """Recherche libre (bouton « Chercher » d'une ligne). `ligne` : texte
    d'origine de la ligne (« Carotte (6) ») pour convertir la quantité selon
    chaque produit trouvé. Résultats du moins cher au plus cher au kg / L."""
    body = await lire_json(request)
    q = str(body.get("q") or "").strip()
    if len(q) < 2:
        return erreur("Recherche trop courte")
    if coursesu.occupe():
        return erreur(_OCCUPE, 409)
    try:
        res = await mcp.appeler("search_products", {"query": q[:100], "limit": 10})
    except mcp.CoursesuIndisponible as e:
        return _indispo(e)
    except mcp.CoursesuErreur:
        return erreur("Courses U a répondu par une erreur.", 502)
    connus = {p["pid"] for p in await coursesu.produits_connus()}
    article = lire_ligne(str(body.get("ligne") or "")[:200])
    nom, besoin, defaut = (article["article"], article["besoin"], article["quantite"]) if article else ("", None, 1)
    return {"produits": trier_par_prix([
        coursesu._vue({**p, "pid": str(p.get("pid")), "deja_achete": str(p.get("pid")) in connus},
                      nom, besoin, defaut)
        for p in res.get("products") or []])}


def _indispo(e: mcp.CoursesuIndisponible) -> JSONResponse:
    """503 avec le message et, s'il existe, le lien noVNC local."""
    return JSONResponse({"error": e.message, "code": "coursesu_indisponible", "lien": e.lien},
                        status_code=503)


@router.post("/api/coursesu/remplir")
async def remplir(request: Request):
    """Ajoute au panier les lignes validées : [{article, pid, quantite, libelle}]."""
    body = await lire_json(request)
    lignes = body.get("lignes")
    if not isinstance(lignes, list) or not lignes:
        return erreur("Aucune ligne validée.")
    lignes = [lg for lg in lignes if isinstance(lg, dict) and str(lg.get("pid") or "").isdigit()]
    if not lignes:
        return erreur("Aucune ligne validée avec un produit.")
    if len(lignes) > coursesu.MAX_LIGNES_PANIER:
        return erreur(f"Trop de lignes (au plus {coursesu.MAX_LIGNES_PANIER}).")
    if coursesu.occupe():
        return erreur(_OCCUPE, 409)
    tid = coursesu.lancer("remplir", lambda s: coursesu.remplir_panier(s, lignes))
    coursesu.tache(tid)["confirme"] = body.get("confirme") is True
    return {"tache": tid}


@router.post("/api/coursesu/recu")
async def recu(request: Request):
    """La page a affiché le compte rendu de cet envoi. Répétable sans effet."""
    await coursesu.compte_rendu_recu(str((await lire_json(request)).get("envoi") or ""))
    return {"success": True}


@router.post("/api/coursesu/correspondances")
async def correspondances(request: Request):
    """Enregistre des choix sans toucher au panier."""
    body = await lire_json(request)
    lignes = body.get("lignes")
    if not isinstance(lignes, list):
        return erreur("Lignes attendues.")
    return {"enregistrees": await coursesu.enregistrer_correspondances(
        [lg for lg in lignes if isinstance(lg, dict)])}


@router.get("/api/coursesu/taches/{tid}")
async def suivre(tid: str):
    t = coursesu.tache(tid)
    if not t:
        return erreur("Tâche introuvable (l'app a peut-être redémarré).", 404)
    # Page ouverte avant la 1.20.0, qui ne confirme pas : lire le résultat suffit.
    if t["nom"] == "remplir" and t["etat"] == "fini" and not t["confirme"]:
        await coursesu.compte_rendu_recu(t["resultat"]["envoi"])
    return t
