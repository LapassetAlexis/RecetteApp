"""La réserve : ce qu'on aime toujours avoir à la maison. Un réglage du foyer,
pas un stock : aucune quantité n'est comptée.

Avant de partir, on répond « Il en reste » ou « En rade ». Sans réponse, on
n'achète pas. Un article en rade va au prochain passage ; pris, il est de nouveau
là ; oublié, il revient au passage d'après."""

import re
import secrets
from datetime import date

from app.categories import RAYON_ORDER, categorize
from app.deps import db
from app.services import store
from app.text_utils import _normalize_form

CLE = "reserve"
RESTE, RADE = "reste", "rade"
MAX = 60
FRUITS = "Fruits de saison"

_DEPART = (
    ("bananes", "Bananes", "1", "régime"),
    ("fruits", FRUITS, "", ""),
    ("skyr", "Skyr ou fromage blanc 0 %", "1", "pot"),
    ("oeufs", "Œufs", "1", "boîte"),
    ("jambon", "Jambon", "1", "paquet"),
    ("rape", "Gruyère râpé", "1", "sachet"),
)

_FRUITS_DU_MOIS = (
    "clémentines, kiwis, poires", "oranges, kiwis, pommes", "pommes, kiwis, oranges", "pommes, poires, rhubarbe",
    "fraises, rhubarbe, cerises", "fraises, cerises, abricots", "pêches, abricots, melon", "prunes, pêches, melon",
    "raisin, prunes, figues", "raisin, pommes, poires", "poires, clémentines, kiwis", "clémentines, oranges, kiwis")
_MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
         "novembre", "décembre")


def lire(prefs: dict) -> list[dict]:
    """[{id, nom, quantite, unite, rayon, etat}] ; liste de départ si rien n'est réglé."""
    brut = prefs.get(CLE)
    if not isinstance(brut, list):
        brut = [{"id": i, "nom": n, "quantite": q, "unite": u} for i, n, q, u in _DEPART]
    return [{"id": str(a["id"]), "nom": str(a["nom"]), "quantite": str(a.get("quantite") or ""),
             "unite": str(a.get("unite") or ""), "etat": a.get("etat") if a.get("etat") in (RESTE, RADE) else "",
             "rayon": a["rayon"] if a.get("rayon") in RAYON_ORDER else categorize(noms(str(a["nom"]))[0])}
            for a in brut if isinstance(a, dict) and a.get("id") and a.get("nom")]


def noms(nom: str) -> list[str]:
    """« Skyr ou fromage blanc 0 % » → les deux noms : l'un ou l'autre suffit."""
    propres = [re.sub(r"\s*\d+\s*%", "", n).strip() for n in re.split(r"\s+ou\s+", nom)]
    return [n for n in propres if n] or [nom]


def cles(article: dict) -> set[str]:
    return {_normalize_form(n) for n in noms(article["nom"])}


def conseil(article: dict, jour: date) -> str:
    if article["nom"] == FRUITS:
        mois = _MOIS[jour.month - 1]
        return f"en {mois} : {_FRUITS_DU_MOIS[jour.month - 1]}"
    return "l'un ou l'autre suffit" if len(noms(article["nom"])) > 1 else ""


def quantite(article: dict) -> str:
    return f"{article['quantite']} {article['unite']}".strip()


async def charger() -> list[dict]:
    return lire(await db.get_app_prefs())


async def modifier(fn) -> list[dict]:
    """`fn(articles)` modifie la liste en place, sous le verrou des réglages."""
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        articles = lire(prefs)
        fn(articles)
        prefs[CLE] = articles[:MAX]
        await db.save_app_prefs(prefs)
        return articles


async def etat(rid: str, valeur: str) -> bool:
    """« Il en reste », « En rade », ou rien (deuxième appui)."""
    if valeur not in ("", RESTE, RADE):
        return False
    articles = await modifier(lambda a: [x.update(etat=valeur) for x in a if x["id"] == rid])
    return any(a["id"] == rid for a in articles)


async def ajouter(nom: str) -> dict | None:
    nom = " ".join(str(nom or "").split())[:60]
    if not any(c.isalpha() for c in nom):
        return None
    nouveau = {"id": "r" + secrets.token_hex(3), "nom": nom[:1].upper() + nom[1:], "quantite": "", "unite": "",
               "rayon": categorize(noms(nom)[0]), "etat": ""}

    def fn(articles: list[dict]) -> None:
        if not any(cles(a) & cles(nouveau) for a in articles):
            articles.append(nouveau)

    articles = await modifier(fn)
    return next((a for a in articles if cles(a) & cles(nouveau)), None)


async def retirer(rid: str) -> None:
    def fn(articles: list[dict]) -> None:
        articles[:] = [a for a in articles if a["id"] != rid]

    await modifier(fn)


async def apres_passage(pris: set[str]) -> None:
    """Un passage est fini : ce qui est pris est de nouveau là, le reste de la
    question est à reposer. Un article en rade pas pris reste en rade."""
    def fn(articles: list[dict]) -> None:
        for a in articles:
            if a["etat"] == RESTE or a["id"] in pris:
                a["etat"] = ""

    await modifier(fn)
