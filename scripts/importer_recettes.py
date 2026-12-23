"""Crée dans Notion les recettes d'un fichier JSON, par la même fonction que le
formulaire « Ajouter » (`ajouter`) : page, ingrédients, étapes, durée et
portions du cache local, état « À essayer ». Aucun appel à l'IA.

Format : liste de recettes aux champs du formulaire (`nom`, `repas`, `base`,
`tags`, `moment`, `base_servings`, `ingredients_manual`, `steps`,
`duree_minutes`…). Le bloc `_info` n'est pas envoyé ; `_info.numero` sert à
choisir les recettes avec `--numeros`.

SÛRETÉ :
  - À blanc par défaut : lit les titres de Notion et affiche ce qui serait créé.
  - Un titre déjà présent (Notion ou cache local ; accents, casse et
    ponctuation ignorés) est sauté : on peut relancer après une coupure.
  - Une page présente sans ingrédients dans l'app (création coupée au milieu)
    est signalée « à compléter », jamais recréée.
  - Si les titres de Notion sont illisibles, rien n'est créé.

Usage (dans le conteneur) :
    python -m scripts.importer_recettes /data/recettes.json --numeros 1,2,5
    python -m scripts.importer_recettes /data/recettes.json --numeros 1,2,5 --apply
"""

import argparse
import asyncio
import json
import logging
from pathlib import Path

from app.config import BASE_OPTIONS, REPAS_OPTIONS, TAG_OPTIONS
from app.deps import db, notion
from app.services.pont import normaliser
from app.services.proteines import par_part
from app.services.recette_edition import ajouter, parse_lines
from app.services.sous_recettes import ingredients_du_cache

CHAMPS = ("nom", "nature", "repas", "base", "tags", "moment", "base_servings", "rendement", "unite_nom",
          "ingredients_manual", "steps", "duree_minutes", "url", "image_url", "nutrition_json")


def numero(r: dict) -> int | None:
    return (r.get("_info") or {}).get("numero")


def charger(chemin: str | Path, numeros: list[int] | None = None) -> list[dict]:
    """Recettes choisies, validées ; ValueError si le fichier, un numéro ou une
    option Notion ne va pas (rien n'est créé dans ce cas)."""
    data = json.loads(Path(chemin).read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValueError("le fichier doit être une liste de recettes")
    if numeros is not None:
        absents = sorted(set(numeros) - {numero(r) for r in data})
        if absents:
            raise ValueError(f"numéros absents du fichier : {', '.join(map(str, absents))}")
        data = [r for r in data if numero(r) in numeros]
    vus: set[str] = set()
    for r in data:
        nom = str(r.get("nom") or "").strip()
        if not nom:
            raise ValueError(f"recette sans nom (numéro {numero(r)})")
        if normaliser(nom) in vus:
            raise ValueError(f"titre en double dans le fichier : {nom}")
        vus.add(normaliser(nom))
        if not str(r.get("ingredients_manual") or "").strip() or not isinstance(r.get("steps"), list):
            raise ValueError(f"« {nom} » : ingrédients ou étapes manquants")
        for champ, options in (("repas", REPAS_OPTIONS), ("base", BASE_OPTIONS), ("tags", TAG_OPTIONS)):
            valeurs = r.get(champ) or []
            if not isinstance(valeurs, list) or set(valeurs) - set(options):
                raise ValueError(f"« {nom} » : {champ} inconnu dans l'app : {valeurs}")
    return data


async def _presentes() -> dict[str, bool]:
    """{titre normalisé: a des ingrédients dans l'app}, Notion et cache local
    (Notion peut mettre quelques secondes à lister une page tout juste créée)."""
    cache = await db.get_all_enriched()
    out = {normaliser(c.get("recipe_name") or ""): bool(ingredients_du_cache(c)) for c in cache.values()}
    for r in await notion.get_all_recipes(force=True):
        titre = normaliser(r.get("nom") or "")
        out[titre] = out.get(titre, False) or bool(ingredients_du_cache(cache.get(r["id"])))
    return out


async def run(chemin: str | Path, apply: bool = False, numeros: list[int] | None = None) -> dict[str, list[str]]:
    recettes = charger(chemin, numeros)
    presentes = await _presentes()
    bilan: dict[str, list[str]] = {"a_creer": [], "creees": [], "deja": [], "a_completer": [], "echecs": []}
    for r in recettes:
        nom = r["nom"].strip()
        etiquette = f"{numero(r)}. {nom}" if numero(r) is not None else nom
        titre = normaliser(nom)
        if titre in presentes:
            complete = presentes[titre]
            bilan["deja" if complete else "a_completer"].append(etiquette)
            print(f"= {etiquette} : déjà présente" + ("" if complete else ", mais sans ingrédients dans l'app"))
            continue
        ings = parse_lines(r["ingredients_manual"].split("\n"))
        prot = par_part({"id": "x"}, {"x": {"ingredients": json.dumps(ings), "base_servings": r.get("base_servings")}})
        print(f"+ {etiquette} : {r.get('base_servings')} parts, {len(ings)} ingrédients, "
              f"{len(r['steps'])} étapes, {prot['libelle']}")
        if not apply:
            bilan["a_creer"].append(etiquette)
            continue
        ctx = await ajouter({k: r[k] for k in CHAMPS if k in r})
        if ctx.get("success"):
            bilan["creees"].append(etiquette)
        else:
            print(f"  ! {ctx.get('error')}")
            bilan["a_completer" if ctx.get("page_id") else "echecs"].append(etiquette)

    print("\nBilan" + ("" if apply else " (à blanc, rien n'a été créé ; --apply pour créer)"))
    for cle, lib in (("a_creer", "À créer"), ("creees", "Créées"), ("deja", "Déjà présentes, sautées"),
                     ("a_completer", "À compléter à la main (bouton « Modifier » de la fiche)"),
                     ("echecs", "Non créées, relancer la même commande")):
        if bilan[cle]:
            print(f"  {lib} : {len(bilan[cle])}")
            for e in bilan[cle]:
                print(f"    - {e}")
    return bilan


def _numeros(texte: str) -> list[int]:
    """« 1,2,5 » ou « 1-20,22-25 »."""
    out: list[int] = []
    try:
        for bloc in filter(str.strip, texte.split(",")):
            debut, tiret, fin = bloc.partition("-")
            plage = range(int(debut), int(fin if tiret else debut) + 1)
            if not plage:
                raise ValueError(bloc)
            out += plage
    except ValueError as e:
        raise argparse.ArgumentTypeError("attendu : des numéros ou des plages, ex. 1,2,5 ou 1-20,22-25") from e
    return out


async def _lancer(args) -> dict[str, list[str]]:
    try:
        return await run(args.fichier, args.apply, args.numeros)
    finally:
        await notion.aclose()


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    parser = argparse.ArgumentParser(description="Crée des recettes dans Notion depuis un JSON.")
    parser.add_argument("fichier", help="JSON des recettes")
    parser.add_argument("--numeros", type=_numeros, help="recettes choisies (_info.numero), ex. 1-20,22-25 ; toutes sinon")
    parser.add_argument("--apply", action="store_true", help="crée les recettes (sinon à blanc)")
    args = parser.parse_args()
    try:
        bilan = asyncio.run(_lancer(args))
    except (OSError, ValueError) as e:
        raise SystemExit(f"Arrêt, {e}") from e
    if bilan["echecs"] or bilan["a_completer"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
