"""Fusion de recettes en double.

`fusionner(garde, ancien)` garde une fiche et supprime l'autre sans rien
perdre : ce qui manque à la fiche gardée (tags, type, note, image, source,
ingrédients) y est reporté, les plannings (passés, à venir, brouillons) et
les sous-recettes qui pointaient vers l'ancienne fiche pointent vers la
gardée, puis l'ancienne est supprimée comme depuis sa fiche (page Notion
archivée, cache local purgé).

L'ancien id reste connu (réglage `fusions` : {clé de l'ancien id: id gardé}) :
l'API pont et l'adresse `/recette/<ancien id>` mènent à la fiche gardée, pour
les liens déjà enregistrés ailleurs (MuscuApp, favoris)."""

import json
import logging

import aiosqlite

from app.deps import db, notion
from app.services import store
from app.services.shopping import ingredients_to_text

logger = logging.getLogger(__name__)

_MAX_SAUTS = 5


def cle(page_id) -> str:
    """Id comparable : sans tirets, en minuscules (Notion accepte les deux)."""
    return str(page_id or "").strip().replace("-", "").lower()


def lire(prefs: dict) -> dict[str, str]:
    """{clé de l'ancien id: id gardé}, {} si aucune fusion."""
    fusions = prefs.get("fusions")
    return {cle(k): str(v) for k, v in fusions.items() if k and v} if isinstance(fusions, dict) else {}


async def table() -> dict[str, str]:
    try:
        return lire(await db.get_app_prefs())
    except Exception as e:
        logger.warning("Lecture des fusions impossible : %s", e)
        return {}


def suivre(fusions: dict[str, str], page_id) -> str | None:
    """Id de la fiche gardée pour `page_id`, en suivant les fusions en
    chaîne ; None si `page_id` n'a pas été fusionné."""
    cible, vus = None, set()
    k = cle(page_id)
    while k in fusions and k not in vus and len(vus) < _MAX_SAUTS:
        vus.add(k)
        cible = fusions[k]
        k = cle(cible)
    return cible


async def cible(page_id) -> str | None:
    return suivre(await table(), page_id)


def _rediriger(noeud, ancien: str, garde: dict) -> int:
    """Remplace en place l'ancien id par la fiche gardée dans une structure
    de planning (plats, accompagnements, brouillons…). Renvoie le nombre de
    références modifiées."""
    n = 0
    if isinstance(noeud, dict):
        if cle(noeud.get("notion_id")) == cle(ancien):
            noeud["notion_id"] = garde["id"]
            for champ in ("nom_recette", "nom"):
                if champ in noeud:
                    noeud[champ] = garde["nom"]
            if "notion_url" in noeud:
                noeud["notion_url"] = garde.get("notion_url") or ""
            if "url" in noeud:
                noeud["url"] = garde.get("url") or ""
            n += 1
        for v in noeud.values():
            n += _rediriger(v, ancien, garde)
    elif isinstance(noeud, list):
        for v in noeud:
            n += _rediriger(v, ancien, garde)
    return n


async def _rediriger_plannings(ancien: str, garde: dict) -> list[int]:
    """Plannings dont un repas pointait vers l'ancienne fiche (réécrits sous
    le verrou du planning, lignes `planning_recipes` comprises)."""
    async with aiosqlite.connect(db.path) as c:
        rows = await c.execute_fetchall("SELECT id, data_json FROM planning_history ORDER BY id")
    touches = []
    for pid, raw in rows:
        if cle(ancien) not in (raw or "").replace("-", "").lower():
            continue

        def _fn(_planning, data):
            return _rediriger(data, ancien, garde) or store.NoWrite(0)

        _, n = await store.update_planning(pid, _fn, recipes=True)
        if n:
            touches.append(pid)
    return touches


async def _rediriger_sous_recettes(ancien: str, garde: dict) -> list[str]:
    """Recettes qui utilisaient l'ancienne fiche comme sous-recette."""
    touchees = []
    for rid, row in (await db.get_all_enriched()).items():
        try:
            ings = json.loads(row.get("ingredients") or "[]")
        except (json.JSONDecodeError, TypeError):
            continue
        change = False
        for i in ings if isinstance(ings, list) else []:
            sr = i.get("sous_recette") if isinstance(i, dict) else None
            if isinstance(sr, dict) and cle(sr.get("id")) == cle(ancien):
                sr["id"] = garde["id"]
                i["nom"] = garde["nom"]
                change = True
        if change:
            await db.save_enriched(rid, row.get("recipe_name") or "", ingredients=json.dumps(ings),
                                   cuisson_minutes=row.get("cuisson_minutes"), nutrition=row.get("nutrition"),
                                   base_servings=row.get("base_servings"))
            try:
                await notion.update_ingredients(rid, ingredients_to_text(ings))
            except Exception:
                logger.exception("Fusion : copie texte des ingrédients de %s non réécrite", rid)
            touchees.append(rid)
    return touchees


async def _reporter(garde: dict, ancien: dict) -> list[str]:
    """Reporte sur la fiche gardée ce qui lui manque. Renvoie ce qui a été reporté."""
    faits = []
    tags = list(dict.fromkeys([*(garde.get("tags") or []), *(ancien.get("tags") or [])]))
    repas = garde.get("repas") or ancien.get("repas") or []
    base = list(dict.fromkeys([*(garde.get("base") or []), *(ancien.get("base") or [])]))
    if tags != (garde.get("tags") or []) or repas != (garde.get("repas") or []) or base != (garde.get("base") or []):
        await notion.update_recipe_meta(garde["id"], repas=repas, tags=tags,
                                        nature=garde.get("nature") or "Recette", base=base)
        faits.append("tags/type/base")
    if not garde.get("note") and ancien.get("note"):
        await notion.update_rating(garde["id"], ancien["note"])
        faits.append("note")
    if not garde.get("image") and ancien.get("image"):
        await notion.update_image(garde["id"], ancien["image"])
        faits.append("image")
    if not garde.get("url") and ancien.get("url"):
        await notion.update_recipe_url(garde["id"], ancien["url"])
        faits.append("source")
    cache_garde = await db.get_enriched(garde["id"]) or {}
    cache_ancien = await db.get_enriched(ancien["id"]) or {}
    if not cache_garde.get("ingredients") and cache_ancien.get("ingredients"):
        duree = cache_garde.get("cuisson_minutes") or cache_ancien.get("cuisson_minutes")
        await db.save_enriched(garde["id"], garde["nom"], ingredients=cache_ancien["ingredients"],
                               cuisson_minutes=duree,
                               nutrition=cache_garde.get("nutrition") or cache_ancien.get("nutrition"),
                               base_servings=cache_ancien.get("base_servings"),
                               unite=cache_ancien.get("unite") or "")
        await notion.update_ingredients(garde["id"], ingredients_to_text(json.loads(cache_ancien["ingredients"])))
        if cache_ancien.get("base_servings"):
            await notion.update_portions(garde["id"], int(cache_ancien["base_servings"]))
        faits.append("ingrédients")
    return faits


async def _noter_fusion(ancien_id: str, garde_id: str) -> None:
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        fusions = prefs.get("fusions") if isinstance(prefs.get("fusions"), dict) else {}
        fusions[cle(ancien_id)] = garde_id
        prefs["fusions"] = fusions
        await db.save_app_prefs(prefs)


async def fusionner(garde_id: str, ancien_id: str) -> dict:
    """Fusionne la fiche `ancien_id` dans `garde_id` (cf. module). Lève
    ValueError si une des deux fiches est introuvable ou si ce sont les mêmes."""
    if cle(garde_id) == cle(ancien_id):
        raise ValueError("Une fiche ne se fusionne pas avec elle-même.")
    garde = await notion.get_recipe(garde_id)
    ancien = await notion.get_recipe(ancien_id)
    if not garde or not ancien:
        raise ValueError("Fiche introuvable dans Notion.")
    bilan = {"garde": garde["nom"], "supprimee": ancien["nom"]}
    bilan["reporte"] = await _reporter(garde, ancien)
    bilan["plannings"] = await _rediriger_plannings(ancien["id"], garde)
    bilan["sous_recettes"] = await _rediriger_sous_recettes(ancien["id"], garde)
    await _noter_fusion(ancien["id"], garde["id"])
    # Suppression comme depuis la fiche : page Notion archivée, cache purgé.
    await notion.archive_recipe(ancien["id"])
    await db.delete_enriched(ancien["id"])
    logger.info("Fusion : « %s » → « %s » (%s)", ancien["nom"], garde["nom"], bilan)
    return bilan
