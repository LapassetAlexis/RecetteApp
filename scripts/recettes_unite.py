"""Passe à l'unité les pizzas (1 recette = 1 pizza) et remet d'aplomb leur
pâte, par le chemin du formulaire « Modifier » (Notion + cache local).

- Pizzas : recettes dont le nom contient « pizza », sauf la pâte (« pâte à
  pizza ») et les plats « façon pizza » (bruschetta, courgettes farcies,
  bowlcake : ce ne sont pas des pizzas). Rendement « à l'unité », unité
  « pizza », parts par unité = leur base actuelle (2) ;
- leur lien vers la pâte : une recette de pâte (500 g de farine) fait deux
  pizzas, donc chaque pizza en prend la moitié (base de la pâte ÷ 2) ;
- la pâte elle-même reste en portions (sous-recette d'une fournée de deux
  pizzas, partagée par fraction) ; elle est ré-enregistrée telle quelle, ce
  qui range « Levure boulangère sèche: 1 g » en « 1 g Levure ».

Sans `--appliquer`, affiche seulement ce qui changerait. Lancer dans le
conteneur : `docker exec -w /app -e PYTHONPATH=/app menu-planner python
scripts/recettes_unite.py [--appliquer]` (sauvegarde de la base avant)."""

import asyncio
import json
import sys

from app.deps import db, notion
from app.services import sous_recettes
from app.services.recette_edition import enrichir_context, enrichir_enregistrer
from app.services.recettes import cached_ingredients, detail_base_servings
from app.text_utils import normalize_cached_ingredient


def est_pizza(nom: str) -> bool:
    n = (nom or "").lower()
    return "pizza" in n and "pâte" not in n and "pate a pizza" not in n and "façon pizza" not in n


def est_pate(nom: str) -> bool:
    n = (nom or "").lower().replace("â", "a")
    return "pate a pizza" in n


def _lignes(ingredients: list[dict]) -> str:
    """Zone de texte du formulaire (ingrédients simples, normalisés)."""
    out = []
    for i in sous_recettes.simples(ingredients):
        for n in normalize_cached_ingredient(i):
            out.append(" ".join(x for x in (n["quantite"], n["unite"], n["nom"]) if x))
    return "\n".join(out)


async def formulaire(page_id: str, recette: dict) -> dict:
    """Saisie du formulaire « Modifier » telle qu'elle s'affiche (rien changé)."""
    ctx = await enrichir_context(recette, page_id)
    return {
        "nom": recette["nom"], "repas": recette.get("repas") or [], "tags": list(recette.get("tags") or []),
        "base": recette.get("base") or [], "nature": recette.get("nature") or "Recette",
        "moment": None, "etat": None,
        "ingredients_text": _lignes(ctx["ingredients"]),
        "steps": ctx["steps"], "image_url": "", "nutrition_json": ctx["nutrition_json"],
        "duree_minutes": ctx["duree_minutes"], "base_servings": ctx["base_servings"],
        "source_url": ctx["source_url"],
        "sous_recettes": json.dumps(ctx["sous_recettes_form"]),
        "rendement": "unite" if ctx["unite"] else "portions", "unite_nom": ctx["unite"],
    }


async def main(appliquer: bool) -> None:
    await db.init()
    cache = await db.get_all_enriched()
    pates = {rid: row for rid, row in cache.items() if est_pate(row.get("recipe_name") or "")}
    pizzas = {rid: row for rid, row in cache.items() if est_pizza(row.get("recipe_name") or "")}
    exclues = sorted(row["recipe_name"] for row in cache.values()
                     if "pizza" in (row.get("recipe_name") or "").lower() and row["notion_id"] not in pizzas)
    print("Exclues :", exclues)
    for rid, row in [*pates.items(), *pizzas.items()]:
        recette = await notion.get_recipe(rid)
        if not recette:
            print(f"!! {row['recipe_name']} : introuvable dans Notion, sautée")
            continue
        f = await formulaire(rid, recette)
        avant = dict(f)
        if rid in pizzas:
            f["rendement"], f["unite_nom"] = "unite", "pizza"
            f["base_servings"] = detail_base_servings(row, recette)
            liens = json.loads(f["sous_recettes"])
            for lien in liens:
                if lien["id"] in pates:
                    lien["portions"] = max(1, int(lien.get("base") or 4) // 2)
            f["sous_recettes"] = json.dumps(liens)
        diff = {k: (avant[k], f[k]) for k in f if avant[k] != f[k]}
        ancien = [" ".join(x for x in (i.get("quantite"), i.get("unite"), i.get("nom")) if x)
                  for i in sous_recettes.simples(cached_ingredients(row))]
        print(f"== {row['recipe_name']} ({rid})")
        print("   ingrédients :", ancien, "→", f["ingredients_text"].split("\n"))
        print("   changements :", diff or "aucun (ré-enregistrement)")
        if appliquer:
            erreur = await enrichir_enregistrer(rid, recette, f)
            print("   ", "OK" if erreur is None else f"ERREUR : {erreur.get('error')}")


if __name__ == "__main__":
    asyncio.run(main("--appliquer" in sys.argv))
