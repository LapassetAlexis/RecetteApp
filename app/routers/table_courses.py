"""Les courses de la 2.0 : un passage au magasin, sa liste et la réserve. La
liste et ses coches suivent les règles de `shopping_list`, comme avant."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.deps import db
from app.http import erreur, lire_json
from app.routers.table import page
from app.services import calendrier, horloge, listes, passages, reserve, vues_courses
from app.services.courses_partage import share_action
from app.services.placard import reprendre as reprendre_du_placard
from app.services.placard import set_placard
from app.services.shopping_list import (
    add_extra,
    apply_check,
    recipe_item_name,
    remove_extra,
    set_masque,
)

router = APIRouter()
ABSENT = "Ces courses n'existent plus. Recharge la page."
GESTES = ("masquer", "remettre", "retirer", "placard", "demander", "suffit")


def _ok(message: str = "", **champs) -> dict:
    return {"ok": True, "message": message, "annuler": "", **champs}


@router.get("/courses", response_class=HTMLResponse)
async def courses(request: Request, passage: str = ""):
    return page(request, "courses", await vues_courses.courses(passage))


@router.get("/reserve", response_class=HTMLResponse)
async def rade(request: Request):
    """« Il n'y en a plus… », en feuille depuis l'accueil."""
    jour = horloge.aujourdhui()
    return page(request, "_rade", {"reserve": [{**a, "conseil": reserve.conseil(a, jour)}
                                               for a in await reserve.charger()]})


@router.post("/api/passages")
async def ajouter(request: Request):
    """Un jour de courses en plus : {"jour": "2026-01-05"}."""
    d = calendrier.lire_jour((await lire_json(request)).get("jour"))
    ecart = (d - horloge.aujourdhui()).days if d else -1
    if not 0 <= ecart <= 60:
        return erreur("Choisis un jour à venir.")
    jour = d.isoformat()
    async with calendrier.verrou():
        if not await db.lire_passage(passages.cle(jour)):
            await db.ecrire_passages([passages.nouveau(jour)])
            await passages.recalculer()
    return _ok(f"Courses prévues {calendrier.jour_long(jour)}.", aller=f"/courses?passage={jour}")


@router.get("/api/passages/{cle}/etat")
async def etat(cle: str):
    """Coches et empreinte de la liste, comme /courses/{jeton}/etat."""
    p = await db.lire_passage(cle)
    if not p:
        return erreur(ABSENT, 404)
    shop = (await passages.vue(p))["shop"]
    return {"checked": shop["checked"], "version": shop["version"]}


@router.post("/api/passages/{cle}/check")
async def cocher(cle: str, request: Request):
    corps = await lire_json(request)
    p, ok = await passages.changer(cle, lambda d: apply_check(
        d, str(corps.get("item") or ""), corps.get("checked") is True, strict=True))
    if p is None:
        return erreur(ABSENT, 404)
    return _ok() if ok else erreur("Article inconnu", 400, "inconnu")


@router.post("/api/passages/{cle}/extra")
async def article(cle: str, request: Request):
    """Un article à la main : {"texte": "2 l lait"}."""
    texte = str((await lire_json(request)).get("texte") or "")
    p, item = await passages.changer(cle, lambda d: add_extra(d, texte))
    if p is None:
        return erreur(ABSENT, 404)
    return _ok(f"{item['nom'].capitalize()} : ajouté.") if item else erreur("Écris le nom de l'article.")


@router.post("/api/passages/{cle}/article")
async def geste(cle: str, request: Request):
    """{"key", "geste"} : masquer (« Je l'ai déjà »), remettre, retirer (article
    à la main), placard (« Toujours à la maison »), et pour un basique : demander
    (« Il m'en faut »), suffit (« J'en ai »)."""
    corps = await lire_json(request)
    key, quoi = str(corps.get("key") or ""), corps.get("geste")
    if quoi not in GESTES:
        return erreur("Geste inconnu")
    if quoi == "placard":
        p = await db.lire_passage(cle)
        nom = recipe_item_name(p["data"], key) if p else None
        if not nom:
            return erreur("Article introuvable", 404)
        await set_placard(nom, True)
        return _ok("Il ne sera plus demandé.")

    def fn(d: dict) -> bool:
        if quoi == "retirer":
            return remove_extra(d, key)
        if quoi in ("demander", "suffit"):
            nom = recipe_item_name(d, key)
            return bool(nom and listes.demander(d, {nom}, quoi == "demander"))
        return set_masque(d, key, quoi == "masquer")

    p, ok = await passages.changer(cle, fn)
    if p is None or not ok:
        return erreur("Article introuvable", 404)
    return _ok("Rangé dans « Déjà à la maison », en bas de la liste." if quoi == "masquer" else "")


@router.post("/api/placard/reprendre")
async def reprendre(request: Request):
    """Un article du placard est de nouveau demandé : {"nom"}."""
    if not await reprendre_du_placard(str((await lire_json(request)).get("nom") or "")):
        return erreur("Article introuvable", 404)
    return _ok("Il sera de nouveau demandé.")


@router.post("/api/passages/{cle}/partager")
async def partager(cle: str, request: Request):
    """Lien public de cette liste ; {"action": "revoquer"} le coupe."""
    action = str((await lire_json(request)).get("action") or "")
    if action not in ("", "revoquer", "regenerer"):
        return erreur("Action inconnue")

    def fn(data: dict) -> bool:
        share_action(data, action)
        return True

    p, _ = await passages.changer(cle, fn)
    if p is None:
        return erreur(ABSENT, 404)
    return _ok("" if p["jeton"] else "Le lien ne marche plus.", url=f"/courses/{p['jeton']}" if p["jeton"] else None)


@router.post("/api/passages/{cle}/fait")
async def fait(cle: str, request: Request):
    """« Courses faites ». {"racheter": true} : ce qui n'est pas coché part au passage suivant."""
    if not await passages.terminer(cle, (await lire_json(request)).get("racheter") is True):
        return erreur(ABSENT, 404)
    return _ok("C'est rangé. Ce qui est acheté ne sera pas racheté.")


@router.post("/api/passages/{cle}/reporter")
async def reporter(cle: str, request: Request):
    d = calendrier.lire_jour((await lire_json(request)).get("jour"))
    refus = await passages.reporter(cle, d.isoformat()) if d else "Choisis un jour."
    if refus:
        return erreur(refus, 409)
    return _ok(f"Courses {calendrier.jour_long(d.isoformat())}.", aller=f"/courses?passage={d.isoformat()}")


# ── Réserve ─────────────────────────────────────────────────────────────


@router.post("/api/reserve")
async def regler_reserve(request: Request):
    """{"id", "etat": "reste"|"rade"|""}, {"nom": texte} pour ajouter, ou
    {"id", "retirer": true}."""
    corps = await lire_json(request)
    rid, message = str(corps.get("id") or ""), ""
    if corps.get("nom"):
        a = await reserve.ajouter(str(corps["nom"]))
        if not a:
            return erreur("Écris le nom de l'article.")
        message = f"{a['nom']} : dans la réserve."
    elif corps.get("retirer") is True:
        await reserve.retirer(rid)
    elif not await reserve.etat(rid, str(corps.get("etat") or "")):
        return erreur("Article introuvable", 404)
    await passages.rafraichir()
    return _ok(message)
