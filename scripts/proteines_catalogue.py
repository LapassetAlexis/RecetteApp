"""Contrôle des protéines par part de tout le catalogue. LECTURE SEULE.

Les protéines affichées sont calculées à la volée depuis les ingrédients :
rien n'est à remplir en base. Ce script compte les recettes à la valeur
fiable et liste les autres avec leur raison, pour les compléter à la main
(bouton « Modifier » de la fiche). Il n'écrit rien, n'appelle ni Notion ni IA.

Usage (dans le conteneur) :
    python -m scripts.proteines_catalogue            # bilan + recettes à corriger
    python -m scripts.proteines_catalogue --tout     # une ligne par recette
"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from app.config import settings
from app.services.proteines import par_part
from app.text_utils import clean_recipe_title


def lire(chemin: str) -> dict[str, dict]:
    """Cache des recettes, base ouverte en lecture seule."""
    with closing(sqlite3.connect(f"{Path(chemin).resolve().as_uri()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return {r["notion_id"]: dict(r) for r in con.execute("SELECT * FROM enriched_recipes")}


def bilan(cache: dict[str, dict], tout: bool = False) -> dict[str, int]:
    stats = {"recettes": len(cache), "fiables": 0, "peu_fiables": 0, "inconnues": 0}
    for rid, ligne in sorted(cache.items(), key=lambda kv: (kv[1].get("recipe_name") or "").lower()):
        p = par_part({"id": rid}, cache)
        stats["fiables" if p["fiable"] else "inconnues" if p["g"] is None else "peu_fiables"] += 1
        if tout or not p["fiable"]:
            raison = " ; ".join(p["doutes"]) or ("" if p["fiable"] else "aucun ingrédient exploitable")
            print(f"{clean_recipe_title(ligne.get('recipe_name') or '')} : {p['libelle']}"
                  + (f" [{raison}]" if raison else ""))
    print(f"\nRecettes : {stats['recettes']} · fiables : {stats['fiables']} · peu fiables : "
          f"{stats['peu_fiables']} · inconnues : {stats['inconnues']} (lecture seule, rien n'a été écrit)")
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Bilan des protéines par part (lecture seule).")
    parser.add_argument("--tout", action="store_true", help="affiche aussi les recettes fiables")
    bilan(lire(settings.database_path), parser.parse_args().tout)


if __name__ == "__main__":
    main()
