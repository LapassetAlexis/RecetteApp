"""Courses U : quantité demandée par une ligne de la liste (« 6 », « 150 g »,
« 3 + 150 g ») → besoin. Fonctions pures."""

import math
import re

from app.services.coursesu_texte import QUANTITE_MAX, _singulier, normaliser

_QTE_UNE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*([^\d()+]*?)\s*$")
# Unités lues entre parenthèses → (base, facteur). Base « kg » / « l » : mesure ;
# « piece » : nombre de pièces ; « cond » : nombre de conditionnements (boîtes…).
_UNITES = {
    "": ("piece", 1), "p": ("piece", 1), "pc": ("piece", 1), "pce": ("piece", 1), "piece": ("piece", 1),
    "u": ("piece", 1), "unite": ("piece", 1),
    "g": ("kg", 0.001), "gr": ("kg", 0.001), "gramme": ("kg", 0.001), "kg": ("kg", 1), "kilo": ("kg", 1),
    "mg": ("kg", 0.000001),
    "ml": ("l", 0.001), "cl": ("l", 0.01), "dl": ("l", 0.1), "l": ("l", 1), "litre": ("l", 1),
}
_CONDITIONNEMENTS = {"boite", "sachet", "paquet", "pot", "bouteille", "brique", "conserve", "barquette",
                     "filet", "botte", "bocal", "canette", "lot", "rouleau", "pack", "tube", "flacon",
                     "boc", "sac", "bte", "pqt", "bt"}


def nombre_fr(v: float, decimales: int = 2) -> str:
    texte = f"{v:.{decimales}f}"
    if "." in texte:
        texte = texte.rstrip("0").rstrip(".")
    return texte.replace(".", ",")


def _cle_unite(unite: str) -> str:
    u = normaliser(unite).replace(" ", "")
    return _singulier(u) if len(u) > 3 else u


def lire_besoin(nombre: float, unite: str) -> dict:
    """(6, "") → 6 pièces ; (150, "g") → 0,15 kg ; (2, "boîte") → 2 conditionnements ;
    autre unité (« tranches », « c. à soupe ») → gardée telle quelle, non convertie."""
    u = _cle_unite(unite)
    libelle = f"{nombre_fr(nombre)} {unite}".strip()
    if u in _UNITES:
        base, facteur = _UNITES[u]
        return {"valeur": round(nombre * facteur, 6), "unite": base, "libelle": libelle}
    if u in _CONDITIONNEMENTS:
        return {"valeur": nombre, "unite": "cond", "libelle": libelle}
    return {"valeur": nombre, "unite": "autre", "libelle": libelle}


def additionner_besoins(a: dict | None, b: dict | None) -> dict | None:
    """Deux besoins du même article. Même unité : additionnés ; sinon gardés
    côte à côte (« 3 + 150 g ») : {"unite": "plusieurs", "parties": [...]}."""
    if not a or not b:
        return a or b
    parties: dict[str, dict] = {}
    for p in [*(a.get("parties") or [a]), *(b.get("parties") or [b])]:
        # « autre » (tranches, c. à soupe) : seules deux unités identiques s'ajoutent.
        cle = p["unite"] if p["unite"] != "autre" else "autre:" + re.sub(r"[\d.,\s+]+", " ", p["libelle"]).strip()
        vu = parties.get(cle)
        parties[cle] = p if vu is None else {**vu, "valeur": round(vu["valeur"] + p["valeur"], 6),
                                             "libelle": f"{vu['libelle']} + {p['libelle']}"}
    if len(parties) == 1:
        return next(iter(parties.values()))
    return {"valeur": 0, "unite": "plusieurs", "parties": list(parties.values()),
            "libelle": " + ".join(p["libelle"] for p in parties.values())}


def lire_plusieurs(texte: str) -> dict | None:
    """« 3 + 150 g » → besoin à plusieurs unités. Une partie non chiffrée
    (« quelques feuilles ») ne compte pas ; None s'il n'y en a pas d'autre."""
    besoin = None
    for morceau in texte.split("+"):
        m = _QTE_UNE.match(morceau)
        nombre = float(m.group(1).replace(",", ".")) if m else 0
        if nombre > 0:
            besoin = additionner_besoins(besoin, lire_besoin(nombre, m.group(2)))
    return besoin


def nombre_par_defaut(besoin: dict | None) -> int:
    """Pièces ou conditionnements demandés ; 1 pour un poids ou un volume."""
    if not besoin:
        return 1
    n = sum(p["valeur"] for p in besoin.get("parties") or [besoin] if p["unite"] in ("piece", "cond"))
    return max(1, min(math.ceil(n - 1e-9), QUANTITE_MAX))
