"""Remplit le calendrier de la 2.0 depuis les plannings d'une base 1.24.0.

À lancer sur une COPIE de la base (jamais sur celle de l'app en service) :

    python -m scripts.migrer_v2                          # base du conteneur (DATABASE_PATH)
    python -m scripts.migrer_v2 --base /data/copie.db
    python -m scripts.migrer_v2 --ignorer-semaine 2026-01-05    # répétable
    python -m scripts.migrer_v2 --a-blanc                # dit ce qui serait fait, n'écrit rien

Les anciennes tables ne sont pas touchées, et la relancer ne défait rien : elle
saute ce qui est déjà repris. Avant d'écrire, la base est copiée à côté
(`<base>.avant-v2`), une seule fois."""

import argparse
import asyncio
import os
import sqlite3
import sys
import tempfile
from datetime import date
from pathlib import Path

from app.config import settings
from app.database import Database
from app.services.migration_v2 import Bilan, migrer

LIBELLES = {"repris": "repris", "recouvert": "recouverts par un planning plus récent", "ignore": "ignorés",
            "brouillon": "brouillons laissés de côté", "illisible": "illisibles"}


def copier(source: str, cible: str) -> None:
    """Copie cohérente, même si un autre processus lit la base."""
    a, b = sqlite3.connect(f"file:{source}?mode=ro", uri=True), sqlite3.connect(cible)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()


async def lancer(base: str, ignorer: set[str], a_blanc: bool) -> Bilan:
    if a_blanc:
        with tempfile.TemporaryDirectory() as dossier:
            essai = os.path.join(dossier, "essai.db")
            copier(base, essai)
            return await _migrer(essai, ignorer)
    copie = base + ".avant-v2"
    if not Path(copie).exists():
        copier(base, copie)
    return await _migrer(base, ignorer)


async def _migrer(chemin: str, ignorer: set[str]) -> Bilan:
    db = Database()
    db.path = chemin
    await db.init()             # tables et colonnes manquantes
    return await migrer(chemin, ignorer)


def _semaine(texte: str) -> str:
    return date.fromisoformat(texte).isoformat()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Remplit le calendrier de la 2.0 depuis les anciens plannings.")
    p.add_argument("--base", default=settings.database_path, help="fichier SQLite (défaut : DATABASE_PATH)")
    p.add_argument("--ignorer-semaine", action="append", default=[], type=_semaine, metavar="AAAA-MM-JJ",
                   help="plannings qui commencent ce jour : gardés, mais pas repris")
    p.add_argument("--a-blanc", action="store_true", help="n'écrit rien")
    args = p.parse_args(argv)
    if not Path(args.base).is_file():
        print(f"Base introuvable : {args.base}", file=sys.stderr)
        return 2
    bilan = asyncio.run(lancer(args.base, set(args.ignorer_semaine), args.a_blanc))
    if bilan.deja:
        print(f"{bilan.deja} plannings déjà vus par une migration précédente : sautés.")
    for statut, libelle in LIBELLES.items():
        if bilan.statuts[statut]:
            print(f"{bilan.statuts[statut]} plannings {libelle}.")
    print(f"{bilan.repas} repas et {bilan.passages} liste(s) de courses ajoutés au calendrier."
          + (" À blanc : rien n'a été écrit." if args.a_blanc else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
