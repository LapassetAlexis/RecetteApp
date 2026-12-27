"""Lien public vers UNE recette, en lecture seule.

Le jeton (128 bits, au hasard) est rangé dans `app_prefs["recettes_partagees"]`
({id de la recette: jeton}). Il n'ouvre que cette recette : pas de lien vers le
reste de l'app, et une sous-recette n'y est qu'une ligne d'ingrédient (nom et
quantité). Lien révoqué ou recette supprimée : 404."""

import asyncio
import secrets

from app.deps import db, notion
from app.services import fusions, sous_recettes, store
from app.services.recettes import (
    cached_ingredients,
    detail_base_servings,
    etapes_ou_vide,
    portions_demandees,
)
from app.text_utils import scale_ingredients

CLE = "recettes_partagees"


def _partages(prefs: dict) -> dict[str, str]:
    brut = prefs.get(CLE)
    return {str(k): v for k, v in brut.items() if isinstance(v, str) and v} if isinstance(brut, dict) else {}


def _jetons(prefs: dict, page_id: str) -> dict[str, str]:
    """Liens qui ouvrent cette fiche : le sien, et ceux des fiches fusionnées dedans."""
    connues = fusions.lire(prefs)

    def finale(pid: str) -> str:
        return fusions.cle(fusions.suivre(connues, pid) or pid)
    return {k: j for k, j in _partages(prefs).items() if finale(k) == finale(page_id)}


async def jeton_de(page_id: str) -> str | None:
    return next(iter(_jetons(await db.get_app_prefs(), page_id).values()), None)


async def partager(page_id: str) -> str:
    """Jeton du lien de cette recette, créé au premier partage."""
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        partages = _partages(prefs)
        jeton = next(iter(_jetons(prefs, page_id).values()), None)
        if not jeton:
            jeton = partages[fusions.cle(page_id)] = secrets.token_urlsafe(16)
            await db.save_app_prefs({**prefs, CLE: partages})
        return jeton


async def revoquer(page_id: str) -> None:
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        if retires := _jetons(prefs, page_id):
            restent = {k: j for k, j in _partages(prefs).items() if k not in retires}
            await db.save_app_prefs({**prefs, CLE: restent})


async def _recette_du_jeton(jeton: str) -> str | None:
    """Id de la recette partagée ; après une fusion, la fiche gardée."""
    for page_id, j in _partages(await db.get_app_prefs()).items():
        if secrets.compare_digest(j.encode(), jeton.encode()):
            return await fusions.cible(page_id) or page_id
    return None


async def vue_publique(jeton: str, portions: str | None) -> dict | None:
    """Ce que montre le lien, quantités déjà calculées ; None s'il n'est plus valide."""
    page_id = await _recette_du_jeton(jeton)
    if not page_id:
        return None
    recette, etapes = await asyncio.gather(notion.get_recipe(page_id), etapes_ou_vide(notion, page_id))
    if not recette or recette.get("archive"):
        return None
    cached = await db.get_enriched(recette["id"])
    base = detail_base_servings(cached, recette)
    parts = portions_demandees(portions, base)
    lignes = []
    for i in scale_ingredients(cached_ingredients(cached), parts / base):
        if sr := sous_recettes.lien(i):
            n = round(sr["portions"] * parts / base, 2)
            quantite = f"{n:g} portion{'s' if n > 1 else ''}".replace(".", ",")
        else:
            quantite = f"{i['quantite']} {i['unite']}".strip().replace(".", ",")
        lignes.append({"quantite": quantite, "nom": i["nom"]})
    source = str(recette.get("url") or "")
    return {
        "nom": recette["nom"], "image": recette.get("image") or "", "portions": parts,
        "duree": (cached or {}).get("cuisson_minutes") or 0, "ingredients": lignes, "etapes": etapes,
        "source": source if source.startswith(("https://", "http://")) else "",
    }
