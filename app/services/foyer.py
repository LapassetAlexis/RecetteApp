"""Le foyer : qui mange, la semaine habituelle, les jours de courses et ce qu'on
ne veut plus se voir proposer. Tout est un réglage de la base (`app_prefs`), rien
n'est écrit dans le code : les noms par défaut sont « Personne 1 », « Personne 2 »."""

import re
import secrets
from datetime import date

from app.deps import db
from app.services import store
from app.text_utils import _normalize_form

CLE, ECARTES = "foyer", "ecartes"
MOMENTS = ("midi", "soir")
PERSONNES_MAX, NOM_MAX, INVITES_MAX = 10, 20, 20
PORTIONS = (0.5, 0.75, 1, 1.25, 1.5, 1.75, 2)       # appétit d'une personne, 1 par défaut


def _defaut(nb: int = 2) -> list[dict]:
    return [{"id": f"p{i}", "nom": f"Personne {i}", "sub": "", "portion": 1} for i in range(1, nb + 1)]


def lire(prefs: dict) -> dict:
    """{personnes, semaine: {« 0:midi »: [ids]}, courses: [jours de la semaine] ou None}."""
    brut = prefs.get(CLE) if isinstance(prefs.get(CLE), dict) else {}
    personnes = [{"id": str(p["id"]), "nom": str(p.get("nom") or "?")[:NOM_MAX], "sub": str(p.get("sub") or ""),
                  "portion": lire_portion(p.get("portion"))}
                 for p in brut.get("personnes") or [] if isinstance(p, dict) and p.get("id")] or _defaut()
    ids = [p["id"] for p in personnes]
    semaine = brut.get("semaine") if isinstance(brut.get("semaine"), dict) else {}
    courses = brut.get("courses")
    return {
        "personnes": [{**p, "initiale": p["nom"][:1].upper(), "rang": i % 4} for i, p in enumerate(personnes)],
        "semaine": {f"{j}:{m}": [i for i in semaine.get(f"{j}:{m}", ids) if i in ids]
                    for j in range(7) for m in MOMENTS},
        "courses": sorted({j for j in courses if j in range(7)}) if isinstance(courses, list) and courses else None,
    }


MOTS_PORTION = {0.5: "½ portion", 0.75: "¾ portion", 1: "1 portion", 1.25: "1 ¼ portion", 1.5: "1 ½ portion",
                1.75: "1 ¾ portion", 2: "2 portions"}


def lire_portion(valeur) -> float:
    try:
        n = float(valeur)
    except (TypeError, ValueError):
        return 1
    return n if n in PORTIONS else 1


def portions(foyer: dict) -> dict[str, float]:
    return {p["id"]: p["portion"] for p in foyer["personnes"]}


async def charger() -> dict:
    return lire(await db.get_app_prefs())


async def modifier(fn) -> dict:
    """Applique `fn(foyer)` sous le verrou des réglages puis enregistre."""
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        foyer = lire(prefs)
        fn(foyer)
        prefs[CLE] = {
            "personnes": [{k: p[k] for k in ("id", "nom", "sub", "portion")} for p in foyer["personnes"]],
            "semaine": foyer["semaine"], "courses": foyer["courses"] or [],
        }
        await db.save_app_prefs(prefs)
        return lire(prefs)


async def regler_personnes(lignes: list[dict]) -> str | None:
    """Remplace la liste des personnes ({id?, nom, portion?}). Les avis d'une personne
    retirée restent en base. Renvoie un message si la liste est refusée."""
    propres, vus = [], set()
    for lg in lignes:
        nom = " ".join(str(lg.get("nom") or "").split())[:NOM_MAX]
        if not nom:
            continue
        if nom.lower() in vus:
            return "Deux personnes ont le même nom."
        vus.add(nom.lower())
        propres.append({"id": str(lg.get("id") or ""), "nom": nom, "portion": lg.get("portion")})
    if not propres:
        return "Il faut au moins une personne."
    if len(propres) > PERSONNES_MAX:
        return f"Au plus {PERSONNES_MAX} personnes."

    def fn(foyer: dict) -> None:
        connues = {p["id"]: p for p in foyer["personnes"]}
        nouvelles = []
        for p in propres:
            if p["id"] in connues:
                garde = connues[p["id"]]
                nouvelles.append({**garde, "nom": p["nom"], "portion": garde["portion"] if p["portion"] is None
                                  else lire_portion(p["portion"])})
            else:
                nouvelles.append({"id": "p" + secrets.token_hex(3), "nom": p["nom"], "sub": "",
                                  "portion": lire_portion(p["portion"])})
        ajoutees = [p["id"] for p in nouvelles if p["id"] not in connues]
        for ids in foyer["semaine"].values():
            ids.extend(ajoutees)
        foyer["personnes"] = nouvelles

    await modifier(fn)
    return None


async def relier_compte(personne: str, sub: str) -> bool:
    """« C'est moi » : le compte connecté donne son avis pour cette personne."""
    if not sub:
        return False

    def fn(foyer: dict) -> None:
        for p in foyer["personnes"]:
            if p["sub"] == sub:
                p["sub"] = ""
            if p["id"] == personne:
                p["sub"] = sub

    await modifier(fn)
    return True


def habitude(foyer: dict, jour: str, moment: str) -> dict:
    """Présences par défaut d'un repas : la semaine habituelle de ce jour."""
    return {"personnes": list(foyer["semaine"][f"{date.fromisoformat(jour).weekday()}:{moment}"]), "invites": 0}


def compter(repas: dict, ids: list[str], plus: int) -> None:
    """Une personne de plus ou de moins à table. Le foyer d'abord, les invités
    ensuite ; on retire dans l'ordre inverse."""
    la = [i for i in ids if i in repas["personnes"]]
    if plus > 0:
        if absents := [i for i in ids if i not in la]:
            la = [i for i in ids if i in la or i == absents[0]]
        else:
            repas["invites"] = min(INVITES_MAX, repas["invites"] + 1)
    elif repas["invites"]:
        repas["invites"] -= 1
    else:
        la = la[:-1]
    repas["personnes"] = la


# ── « Ne plus proposer » ────────────────────────────────────────────────


def lire_ecartes(prefs: dict) -> dict[str, list[str]]:
    brut = prefs.get(ECARTES) if isinstance(prefs.get(ECARTES), dict) else {}
    return {k: [str(x) for x in brut.get(k) or []] for k in ("plats", "ingredients")}


async def ecarter(genre: str, valeur: str, oui: bool) -> bool:
    """Écarte (ou reprend) un plat, par sa clé, ou un ingrédient, par son nom."""
    valeur = valeur.strip() if genre == "plats" else _normalize_form(valeur)
    if genre not in ("plats", "ingredients") or not re.search(r"\w", valeur):
        return False
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        listes = lire_ecartes(prefs)
        listes[genre] = sorted((set(listes[genre]) | {valeur}) if oui else (set(listes[genre]) - {valeur}))
        prefs[ECARTES] = listes
        await db.save_app_prefs(prefs)
    return True
