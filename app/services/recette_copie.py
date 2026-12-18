"""« Dupliquer » une recette : contexte du formulaire d'ajout prérempli avec
toute la recette d'origine. Lecture seule ; l'écriture se fait à
« Enregistrer », par le formulaire d'ajout habituel (`recette_edition.ajouter`)."""

import json
import logging

from app.deps import db, notion
from app.services import sous_recettes, unites
from app.services.recette_edition import lire_cache
from app.services.recettes import cached_ingredients, detail_base_servings, form_options

logger = logging.getLogger(__name__)


def _ligne_ingredient(i: dict) -> str:
    """« 200 g farine » : quantité, unité et nom d'un ingrédient du cache."""
    return " ".join(str(x).strip() for x in (i.get("quantite"), i.get("unite"), i.get("nom")) if str(x or "").strip())


async def dupliquer_form(recette: dict, page_id: str) -> dict:
    """Contexte de `ajouter.html` prérempli avec TOUTE la recette `page_id` :
    nom suffixé « (copie) », portions, ingrédients (sous-recettes comprises),
    étapes, durée, classement, état, source, image et nutrition du cache.
    Lecture seule : rien n'est écrit, ni dans Notion ni dans le cache, et la
    source n'est pas rappelée (copie fidèle de ce qui est enregistré)."""
    cached = await db.get_enriched(page_id) or {}
    ingredients = cached_ingredients(cached)
    lignes = [_ligne_ingredient(i) for i in sous_recettes.simples(ingredients)]
    texte = "\n".join(x for x in lignes if x)
    if not ingredients:
        # Cache perdu : copie texte Notion des ingrédients.
        texte = recette.get("ingredients_text") or ""
    try:
        etapes = await notion.get_recipe_instructions(page_id)
    except Exception as e:
        logger.warning(f"Étapes illisibles pour la copie de {page_id} : {e}")
        etapes = []
    nutrition = cached.get("nutrition") or ""
    form = {
        "url": recette.get("url") or "",
        "nom": f"{(recette.get('nom') or '').strip()} (copie)".strip(),
        "repas": list(recette.get("repas") or []),
        "tags": list(recette.get("tags") or []),
        "base": list(recette.get("base") or []),
        "nature": recette.get("nature") or "Recette",
        "moment": recette.get("moment") or "",
        "etat": recette.get("etat") or "",
        "base_servings": detail_base_servings(cached, recette),
        "unite": unites.rendement(cached)[0],
        "ingredients_manual": texte,
        "steps": [e for e in etapes if str(e).strip()],
        "image_url": recette.get("image") or "",
        "duree_minutes": cached.get("cuisson_minutes") or 0,
        "nutrition_json": nutrition if isinstance(nutrition, str) else json.dumps(nutrition),
    }
    liees = [i for i in ingredients if sous_recettes.lien(i)]
    return {**form_options(), **sous_recettes.formulaire_ctx("", liees, await lire_cache()),
            "success": None, "error": None, "form": form, "page_id": "",
            "copie_de": {"id": page_id, "nom": recette.get("nom") or ""}}
