"""Supprimer une recette, et revenir en arrière.

Notion garde la page (archivée) ; ce que l'app ne sait que d'ici (ingrédients
structurés, nutrition, parts) est mis de côté dans `app_prefs["corbeille"]`
avant d'être effacé. « Annuler » remet les deux en place."""

import logging
from datetime import datetime

import httpx

from app.deps import db, notion
from app.services import store

logger = logging.getLogger(__name__)
CLE = "corbeille"
MAX = 20    # dernières recettes supprimées qu'on peut restaurer


def _lire(prefs: dict) -> list[dict]:
    brut = prefs.get(CLE)
    return [e for e in brut if isinstance(e, dict) and e.get("id")] if isinstance(brut, list) else []


async def _ecrire(page_id: str, entree: dict | None) -> None:
    """Remplace (ou retire, `entree` None) l'entrée d'une recette."""
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        autres = [e for e in _lire(prefs) if e["id"] != page_id]
        await db.save_app_prefs({**prefs, CLE: ([entree] if entree else []) + autres[:MAX - 1]})


async def trouver(page_id: str) -> dict | None:
    return next((e for e in _lire(await db.get_app_prefs()) if e["id"] == page_id), None)


async def archiver(page_id: str) -> None:
    """Met le cache local de côté, puis archive la page Notion. Si Notion
    refuse, rien n'a changé ; sinon l'appelant efface le cache."""
    avant = await trouver(page_id)
    cache = await db.get_enriched(page_id) or (avant or {}).get("cache")
    await _ecrire(page_id, {"id": page_id, "le": datetime.now().isoformat(timespec="seconds"), "cache": cache})
    try:
        await notion.archive_recipe(page_id)
    except (httpx.ReadTimeout, httpx.ReadError, httpx.RemoteProtocolError):
        raise       # Notion l'a peut-être archivée quand même : on garde de quoi la rendre
    except Exception:
        await _ecrire(page_id, avant)
        raise


async def restaurer(page_id: str) -> bool:
    """Remet la recette ; False si elle n'est pas (ou plus) dans la corbeille.
    Elle n'en sort qu'à la fin : après une panne, on peut recommencer."""
    entree = await trouver(page_id)
    if not entree:
        return False
    await notion.restore_recipe(page_id)
    if isinstance(entree.get("cache"), dict):
        await db.restore_enriched(entree["cache"])
    await _ecrire(page_id, None)
    return True
