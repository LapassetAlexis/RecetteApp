"""API « pont » pour les autres applis (MuscuApp) : fiches courtes des
recettes, recherche tolérante par nom et import idempotent depuis une URL.
Les ingrédients (liste de courses) sont dans `app.services.pont_ingredients`.

Sans HTTP : le routeur `app.routers.pont` gère la clé et les statuts."""

import asyncio
import json
import logging
import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import urlsplit

from app.config import recipe_nature, recipe_types, settings
from app.deps import db, llm, notion
from app.services.recette_edition import ajouter
from app.services.recettes import cached_ingredients, detail_base_servings, detail_nutrition
from app.text_utils import clean_recipe_title, normalize_title_case, split_instructions

logger = logging.getLogger(__name__)

# Score minimal d'un résultat de recherche, et score à partir duquel le
# premier résultat est donné comme « meilleur » (correspondance sûre).
SEUIL_RESULTAT = 0.6
SEUIL_MEILLEUR = 0.8

# Mots sans poids dans un titre de recette (articles, liaisons).
_MOTS_VIDES = frozenset({
    "a", "au", "aux", "d", "de", "des", "du", "en", "et", "l", "la", "le", "les",
    "un", "une", "avec", "sa", "son", "ses", "sur", "pour", "facon", "maison", "recette",
})

# Un import à la fois : deux appels simultanés pour la même URL ne créent
# pas deux pages.
_import_lock = asyncio.Lock()


class ImportImpossible(Exception):
    """Import refusé ou échoué ; `status` est le statut HTTP à renvoyer."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.message = message   # rédigé ici, sans détail interne : affichable
        self.status = status


# ── Normalisation ────────────────────────────────────────────────────────


def normaliser(texte: str) -> str:
    """Minuscules, sans accents ni ponctuation, suffixe de site retiré."""
    s = clean_recipe_title(str(texte or "")).lower().replace("œ", "oe").replace("æ", "ae")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _racine(mot: str) -> str:
    """Pluriel simple retiré (carottes → carotte, gâteaux → gateau)."""
    return mot[:-1] if len(mot) > 3 and mot[-1] in "sx" else mot


def mots(texte: str) -> frozenset[str]:
    """Mots significatifs d'un titre, normalisés : l'ordre ne compte pas."""
    return frozenset(_racine(m) for m in normaliser(texte).split() if m not in _MOTS_VIDES)


def _proches(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.85)


def score(requete: frozenset[str], titre: frozenset[str]) -> float:
    """Ressemblance de deux ensembles de mots, entre 0 et 1.

    Le plus haut de : un Dice sur les mots (deux mots proches, comme une
    faute de frappe, comptent comme communs) et le ratio de similarité des
    mots triés (fautes réparties sur tout le titre)."""
    if not requete or not titre:
        return 0.0
    if requete == titre:
        return 1.0
    communs = min(sum(any(_proches(m, n) for n in titre) for m in requete),
                  sum(any(_proches(n, m) for m in requete) for n in titre))
    dice = 2 * communs / (len(requete) + len(titre))
    ratio = SequenceMatcher(None, " ".join(sorted(requete)), " ".join(sorted(titre))).ratio()
    return round(max(dice, ratio), 3)


def cle_url(url: str) -> str:
    """Clé de comparaison d'une URL de recette : hôte sans « www. » ni schéma,
    chemin sans « / » final ; requête et ancre ignorées (suivi, partage)."""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    hote = (parts.hostname or "").lower().removeprefix("www.")
    if not hote:
        return ""
    return hote + parts.path.rstrip("/")


# ── Fiches ───────────────────────────────────────────────────────────────


def lien_public(page_id: str) -> str:
    return f"{settings.public_url}/recette/{page_id}"


def chaine(valeur) -> str:
    """Chaîne d'un champ Notion ou du cache : None, absent ou non texte → ""."""
    return valeur.strip() if isinstance(valeur, str) else ""


def _nombre(valeur) -> float | None:
    try:
        return None if valeur is None or isinstance(valeur, bool) else float(valeur)
    except (TypeError, ValueError):
        return None


def fiche(recette: dict, cached: dict | None, cache: dict | None = None) -> dict:
    """Fiche courte d'une recette : identité, liens et nutrition par portion.

    Tolère les propriétés Notion vides ou absentes (titre, URL, nature,
    repas, portions) et un cache incomplet : la valeur manquante devient ""
    ou null. Seul l'id est indispensable (ValueError sinon)."""
    page_id = chaine(recette.get("id"))
    if not page_id:
        raise ValueError("recette sans id")
    cached = cached if isinstance(cached, dict) else None
    ingredients = cached_ingredients(cached)
    # `cache` (toutes les recettes) : kcal et protéines incluent les sous-recettes.
    nutri = detail_nutrition(cached, ingredients, detail_base_servings(cached, recette),
                             cache=cache, recette_id=page_id) or {}
    kcal = _nombre(nutri.get("calories"))
    proteines = _nombre(nutri.get("proteines"))
    repas = recette.get("repas")
    return {
        "id": page_id,
        "titre": chaine(recette.get("nom")),
        "url": lien_public(page_id),
        "source_url": chaine(recette.get("url")),
        "nature": chaine(recipe_nature(recette)) or "Recette",
        "repas": [t for t in recipe_types({"repas": repas}) if isinstance(t, str) and t],
        "kcal": round(kcal) if kcal is not None else None,
        "proteines": round(float(proteines), 1) if proteines is not None else None,
        "nutrition_source": (chaine(nutri.get("source")) or None) if kcal is not None else None,
    }


def fiches(recettes: list, cache: dict[str, dict]) -> list[dict]:
    """Fiches des recettes lisibles ; une recette aux données inattendues est
    sautée et journalisée (une seule mauvaise page ne casse pas la liste)."""
    out = []
    for r in recettes:
        try:
            out.append(fiche(r, cache.get(chaine(r.get("id"))), cache))
        except Exception as e:
            rid = chaine(r.get("id")) if isinstance(r, dict) else ""
            logger.warning("Pont : recette %s sautée (données inattendues) : %s: %s",
                           rid or "?", type(e).__name__, e)
    return out


async def cache_recettes() -> dict[str, dict]:
    try:
        return await db.get_all_enriched()
    except Exception as e:
        logger.warning(f"Lecture du cache des recettes échouée: {e}")
        return {}


async def lister() -> list[dict]:
    """Toutes les recettes, triées par titre."""
    recettes = await notion.get_all_recipes()
    cache = await cache_recettes()
    return sorted(fiches(recettes, cache), key=lambda f: normaliser(f["titre"]))


async def rechercher(requete: str, limite: int = 5) -> dict:
    """Recettes dont le titre ressemble à `requete`, meilleures d'abord."""
    q = mots(requete)
    recettes = await notion.get_all_recipes()
    notes = [(score(q, mots(chaine(r.get("nom")))), r) for r in recettes if isinstance(r, dict)]
    notes = sorted((n for n in notes if n[0] >= SEUIL_RESULTAT), key=lambda n: -n[0])
    cache = await cache_recettes() if notes else {}
    resultats: list[dict] = []
    for s, r in notes:
        if len(resultats) >= limite:
            break
        resultats += [{**f, "score": s} for f in fiches([r], cache)]
    meilleur = resultats[0] if resultats and resultats[0]["score"] >= SEUIL_MEILLEUR else None
    return {"requete": requete, "resultats": resultats, "meilleur": meilleur}


# ── Import ───────────────────────────────────────────────────────────────


def _existante(recettes: list[dict], url: str, titre: str = "") -> tuple[dict, str] | None:
    """Recette déjà présente : même URL source, sinon même titre (mêmes mots)."""
    cle = cle_url(url)
    recettes = [r for r in recettes if isinstance(r, dict) and chaine(r.get("id"))]
    for r in recettes:
        if cle and cle_url(chaine(r.get("url"))) == cle:
            return r, "url"
    t = mots(titre)
    if t:
        for r in recettes:
            if mots(chaine(r.get("nom"))) == t:
                return r, "titre"
    return None


async def _reponse_existante(r: dict, doublon: str) -> dict:
    try:
        cached = await db.get_enriched(r["id"])
    except Exception:
        cached = None
    return {**fiche(r, cached), "cree": False, "doublon": doublon, "avertissement": ""}


async def importer(url: str) -> dict:
    """Importe la recette de `url` dans Notion, ou renvoie celle qui y est déjà.

    Réutilise l'extraction de l'ajout par URL (JSON-LD, sinon LLM) et la
    création du formulaire « Ajouter » (`ajouter`), puis garde la nutrition
    et la durée de la source dans le cache local. Lève `ImportImpossible`."""
    url = str(url or "").strip()
    if urlsplit(url).scheme not in ("http", "https") or not cle_url(url):
        raise ImportImpossible("URL invalide : une adresse http(s) est attendue.", 400)

    async with _import_lock:
        recettes = await notion.get_all_recipes(force=True)
        trouvee = _existante(recettes, url)
        if trouvee:
            return await _reponse_existante(*trouvee)

        try:
            info = await llm.extract_recipe_from_url(url)
        except Exception as e:
            logger.exception("Extraction échouée (pont)")
            raise ImportImpossible("Lecture de la page impossible.", 502) from e
        nom = clean_recipe_title(str(info.get("nom") or "").strip())
        nom = normalize_title_case(nom)
        if not nom:
            raise ImportImpossible("Aucune recette lisible à cette adresse.", 422)

        trouvee = _existante(recettes, "", nom)
        if trouvee:
            return await _reponse_existante(*trouvee)

        ings = info.get("ingredients") or []
        lignes = "\n".join(str(i) for i in ings) if isinstance(ings, list) else str(ings)
        ctx = await ajouter({
            "url": url, "nom": nom, "nature": "Recette", "moment": "Les deux",
            "repas": [info["type_repas"]] if info.get("type_repas") else [],
            "tags": info.get("tags") or [], "base": info.get("base") or [],
            "ingredients_manual": lignes,
            "steps": split_instructions(str(info.get("instructions") or "")),
            "image_url": info.get("image_url") or "",
        })
        page_id = ctx.get("page_id") or ""
        if not page_id:
            raise ImportImpossible(ctx.get("error") or "Création dans Notion impossible.", 502)

        nutrition = info.get("nutrition") or {}
        duree = info.get("duree_minutes")
        duree = duree if isinstance(duree, int) and duree > 0 else None
        if nutrition or duree:
            try:
                await db.save_enriched(page_id, nom, cuisson_minutes=duree,
                                       nutrition=json.dumps(nutrition) if nutrition else None)
            except Exception as e:
                logger.warning(f"Nutrition/durée non enregistrées pour {page_id}: {e}")

    recette = {"id": page_id, "nom": nom, "url": url, "nature": "Recette",
               "repas": [info["type_repas"]] if info.get("type_repas") else []}
    try:
        cached = await db.get_enriched(page_id)
    except Exception:
        cached = None
    return {**fiche(recette, cached), "cree": True, "doublon": None,
            "avertissement": ctx.get("error") or ""}
