"""Remplit les ingrédients des recettes qui n'en ont pas dans le cache local,
depuis un fichier JSON relu à la main. N'appelle ni Notion ni IA.

Format : [{"notion_id": "…", "base": 4, "ingredients": [{"nom", "quantite", "unite"}, …]}, …]
`base` (facultatif) = nombre de parts des quantités ; `nom` est ignoré.

SÛRETÉ :
  - À blanc par défaut : affiche ce qui serait écrit et les protéines par part.
  - Une recette qui a déjà des ingrédients n'est jamais modifiée ; on peut donc
    relancer le script. Durée, portions et nutrition ne sont pas touchées.
  - Recette absente du cache, ou `base` différente de ses portions : ignorée.
  - Un fichier invalide arrête tout avant la première écriture.
  - `--apply` exporte d'abord toute la base dans `--sauvegarde` (format de la
    page « Données », qui sait la réimporter). Sans sauvegarde, rien n'est écrit.

Usage (dans le conteneur) :
    python -m scripts.remplir_ingredients /data/ingredients.json
    python -m scripts.remplir_ingredients /data/ingredients.json --apply
"""

import argparse
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path

from app.deps import db
from app.services.backup import export_all
from app.services.proteines import par_part
from app.services.sous_recettes import base_portions, ingredients_du_cache
from app.text_utils import clean_recipe_title

PREFIX = "avant-ingredients-"


def _texte(valeur) -> str:
    return "" if valeur is None else str(valeur).strip()


def charger(chemin: str | Path) -> list[dict]:
    """Fichier validé et normalisé ; ValueError (avec l'entrée fautive) sinon."""
    data = json.loads(Path(chemin).read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("le fichier doit être une liste non vide de recettes")
    out, vus = [], set()
    for n, r in enumerate(data, 1):
        rid = _texte(r.get("notion_id")) if isinstance(r, dict) else ""
        if not rid:
            raise ValueError(f"entrée {n} : notion_id manquant")
        if rid in vus:
            raise ValueError(f"entrée {n} : notion_id en double ({rid})")
        vus.add(rid)
        ings = r.get("ingredients")
        if not isinstance(ings, list) or not ings:
            raise ValueError(f"entrée {n} ({rid}) : ingredients vide")
        lignes = []
        for i in ings:
            if not isinstance(i, dict) or not _texte(i.get("nom")):
                raise ValueError(f"entrée {n} ({rid}) : ingrédient sans nom")
            lignes.append({k: _texte(i.get(k)) for k in ("nom", "quantite", "unite")})
        out.append({"id": rid, "base": r.get("base"), "ingredients": lignes})
    return out


async def sauvegarder(dossier: Path) -> Path:
    """Export complet de la base (hors rotation de `scripts.backup`)."""
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / f"{PREFIX}{datetime.now():%Y-%m-%d-%H%M%S}.json"
    tmp = cible.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(await export_all(db), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, cible)
    return cible


async def run(chemin: str | Path, apply: bool = False, dossier: Path = Path("/data/backups")) -> dict[str, int]:
    recettes = charger(chemin)
    cache = await db.get_all_enriched()
    stats = {"lues": len(recettes), "a_remplir": 0, "deja": 0, "ignorees": 0, "ecrites": 0}
    a_ecrire = []
    for r in recettes:
        ligne = cache.get(r["id"])
        if ligne is None:
            stats["ignorees"] += 1
            print(f"? {r['id']} : absente du cache local, ignorée")
            continue
        nom = clean_recipe_title(ligne.get("recipe_name") or "")
        if ingredients_du_cache(ligne):
            stats["deja"] += 1
            print(f"= {nom} : a déjà des ingrédients, inchangée")
            continue
        if r["base"] is not None and r["base"] != base_portions(ligne):
            stats["ignorees"] += 1
            print(f"? {nom} : quantités pour {r['base']} parts, recette à {base_portions(ligne)} parts, ignorée")
            continue
        stats["a_remplir"] += 1
        texte = json.dumps(r["ingredients"], ensure_ascii=False)
        prot = par_part({"id": r["id"]}, {**cache, r["id"]: {**ligne, "ingredients": texte}})
        raison = f" [{' ; '.join(prot['doutes'])}]" if prot["doutes"] else ""
        print(f"+ {nom} : {len(r['ingredients'])} ingrédients, {prot['libelle']}{raison}")
        a_ecrire.append((r["id"], ligne["recipe_name"], texte))

    if apply and a_ecrire:
        print(f"\nSauvegarde : {await sauvegarder(dossier)}")
        for rid, nom, texte in a_ecrire:
            # Relue juste avant d'écrire : l'app a pu la remplir entre-temps.
            if ingredients_du_cache(await db.get_enriched(rid)):
                print(f"= {clean_recipe_title(nom)} : remplie entre-temps, inchangée")
                continue
            await db.save_enriched(rid, nom, ingredients=texte)
            stats["ecrites"] += 1
    print(f"\nRecettes lues : {stats['lues']} · à remplir : {stats['a_remplir']} · déjà remplies : {stats['deja']}"
          f" · ignorées : {stats['ignorees']} · "
          + (f"écrites : {stats['ecrites']}" if apply else "à blanc, rien n'a été écrit (--apply pour écrire)"))
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Remplit les ingrédients manquants du cache local.")
    parser.add_argument("fichier", help="JSON [{notion_id, base, ingredients}]")
    parser.add_argument("--apply", action="store_true", help="écrit (sinon à blanc)")
    parser.add_argument("--sauvegarde", type=Path, default=Path("/data/backups"), help="dossier de la sauvegarde")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.fichier, args.apply, args.sauvegarde))
    except (OSError, ValueError) as e:
        raise SystemExit(f"Arrêt, {e}") from e


if __name__ == "__main__":
    main()
