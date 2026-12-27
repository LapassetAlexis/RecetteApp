"""Tous les contrôles en une commande, en parallèle :

    .venv/bin/python scripts/tester.py            # ruff, tests unitaires, parcours navigateur
    .venv/bin/python scripts/tester.py --rapide   # sans les parcours navigateur

Une ligne par contrôle quand tout passe. En cas d'échec : les tests en échec,
leur erreur, et le chemin du journal complet. Code de sortie 1 si un contrôle
échoue."""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
LIGNES_MAX = 40


def controles(rapide: bool) -> dict[str, list[str]]:
    """{nom: commande}. Les processeurs sont partagés entre les deux suites."""
    coeurs = os.cpu_count() or 2
    pytest = [sys.executable, "-m", "pytest", "-q", "--tb=short", "-W", "ignore", "-p", "no:cacheprovider"]
    out = {
        "ruff": [sys.executable, "-m", "ruff", "check", "app", "tests", "scripts"],
        "unitaires": [*pytest, "-n", str(max(1, coeurs if rapide else coeurs // 2))],
    }
    if not rapide:
        out["navigateur"] = [*pytest, "-m", "e2e", "-n", str(max(1, min(6, coeurs // 2)))]
    return out


def extrait(journal: str) -> list[str]:
    """Ce qui suffit pour comprendre un échec : erreurs et tests concernés."""
    lignes = [x for x in journal.splitlines() if re.match(r"(E  |FAILED|ERROR|tests/\S+:\d+: )", x)]
    return [x[:200] for x in (lignes or journal.splitlines())[-LIGNES_MAX:]]


def main() -> int:
    p = argparse.ArgumentParser(description="Lance ruff, les tests unitaires et les parcours navigateur.")
    p.add_argument("--rapide", action="store_true", help="sans les parcours navigateur")
    dossier = Path(tempfile.mkdtemp(prefix="recette-tests-"))
    debut = time.monotonic()
    lances = {}
    for nom, commande in controles(p.parse_args().rapide).items():
        with open(dossier / f"{nom}.log", "w") as journal:
            lances[nom] = subprocess.Popen(commande, cwd=RACINE, stdout=journal, stderr=subprocess.STDOUT)
    rates = 0
    try:
        for nom, proc in lances.items():
            code = proc.wait()
            chemin = dossier / f"{nom}.log"
            texte = chemin.read_text(encoding="utf-8", errors="replace")
            print(f"{'ok   ' if code == 0 else 'ÉCHEC'} {nom} : {(texte.strip().splitlines() or [''])[-1]}")
            if code:
                rates += 1
                print("\n".join(extrait(texte)), f"\nJournal : {chemin}")
    finally:
        for proc in lances.values():
            if proc.poll() is None:
                proc.terminate()
    print(f"{'Tout passe' if not rates else f'{rates} contrôle(s) en échec'} en {time.monotonic() - debut:.0f} s")
    return 1 if rates else 0


if __name__ == "__main__":
    sys.exit(main())
