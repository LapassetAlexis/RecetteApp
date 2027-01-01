"""Placard : ingrédients toujours à la maison, réglage du foyer
(`app_prefs["placard"]`), jamais demandés dans la liste de courses."""

from app.deps import db
from app.services import store
from app.services.articles import noms_du_placard
from app.text_utils import _normalize_form


async def get_placard(articles: bool = False) -> list[str]:
    """Noms normalisés du placard (réglage du foyer), [] par défaut. `articles` :
    avec les noms d'articles de la 2.1, pour qu'un placard d'avant garde son effet."""
    placard = (await db.get_app_prefs()).get("placard")
    if not isinstance(placard, list):
        return []
    noms = sorted({_normalize_form(str(p)) for p in placard if str(p).strip()})
    return noms_du_placard(noms) if articles else noms


async def reprendre(nom: str) -> bool:
    """L'article est de nouveau demandé : retire du placard tous les noms qui le
    cachent, aussi ceux d'avant la 2.1 (« cube de bouillon » pour « bouillon »)."""
    nom = _normalize_form(nom)
    faits = [await set_placard(p, False) for p in await get_placard() if nom in noms_du_placard([p])]
    return any(faits)


async def set_placard(nom: str, present: bool) -> bool:
    """Ajoute ou retire un nom du placard, sans toucher aux autres réglages.
    Renvoie True si le placard a changé."""
    nom = _normalize_form(nom)
    if not nom:
        return False
    # Verrou des réglages : deux ajouts simultanés ne s'écrasent pas.
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        placard = set(await get_placard())
        if (nom in placard) == present:
            return False
        if present:
            placard.add(nom)
        else:
            placard.discard(nom)
        prefs["placard"] = sorted(placard)
        await db.save_app_prefs(prefs)
        return True
