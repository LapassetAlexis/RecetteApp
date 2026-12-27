"""Placard : ingrédients toujours à la maison, réglage du foyer
(`app_prefs["placard"]`), jamais demandés dans la liste de courses."""

from app.deps import db
from app.services import store
from app.text_utils import _normalize_form


async def get_placard() -> list[str]:
    """Noms normalisés du placard (réglage du foyer), [] par défaut."""
    placard = (await db.get_app_prefs()).get("placard")
    if not isinstance(placard, list):
        return []
    return sorted({_normalize_form(str(p)) for p in placard if str(p).strip()})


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
