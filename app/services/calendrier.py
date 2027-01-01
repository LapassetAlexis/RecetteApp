"""Le calendrier des repas : une ligne par vraie date et par moment, sans
« planning » autour. Un reste peut donc tomber dans la semaine suivante.

Un repas :
    personnes  identifiants de ceux qui mangent (cf. `foyer`)
    invites    nombre d'invités en plus
    plats      [{nom, id (Notion, vide si écrit à la main), acheter?}]
    cotes      accompagnements, même forme
    reste_de   « 2026-01-04:midi » : on mange ce qui a été cuisiné ce jour-là
    duo        le même plat, prévu pour deux repas (deux midis, ou étiré à la main)
    apres      recette « du reste de … » : le repas dont elle se sert (apres_nom : son plat)
    raison     pourquoi ce plat ; choisi : par quelqu'un, pas par l'app
    brouillon  en préparation : pas encore dans les courses (cf. `brouillon`)
    vus        plats déjà montrés par « Autre »

Un reste n'a pas de plat à lui : il suit son repas d'origine, et ses parts sont
achetées avec lui. Si l'origine disparaît, la place se libère (`relier`)."""

import copy
import math
import re
import secrets
from contextlib import asynccontextmanager
from datetime import date, timedelta

from app.deps import db
from app.services import foyer, horloge, store

RESTE_JOURS = 2             # un reste se mange deux jours après son plat, au plus tard
MEMOIRE_JOURS = 10
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre")
MOMENTS = foyer.MOMENTS


# ── Dates ───────────────────────────────────────────────────────────────


def lire_jour(valeur, defaut: date | None = None) -> date | None:
    try:
        return date.fromisoformat(str(valeur or ""))
    except ValueError:
        return defaut


def lire_cle(valeur) -> str | None:
    """« 2026-01-05:midi » si c'est bien un repas, None sinon."""
    jour, _, moment = str(valeur or "").partition(":")
    d = lire_jour(jour)
    return f"{d.isoformat()}:{moment}" if d and moment in MOMENTS else None


def jour_moment(cle: str) -> tuple[str, str]:
    jour, _, moment = cle.partition(":")
    return jour, moment


def ajouter_jours(jour: str, n: int) -> str:
    return (date.fromisoformat(jour) + timedelta(days=n)).isoformat()


def _numero(d: date) -> str:
    return "1er" if d.day == 1 else str(d.day)


def jour_court(jour: str) -> str:
    d = date.fromisoformat(jour)
    return f"{JOURS[d.weekday()][:3]}. {_numero(d)}"


def jour_long(jour: str, mois: bool = False) -> str:
    d = date.fromisoformat(jour)
    return f"{JOURS[d.weekday()]} {_numero(d)}" + (f" {MOIS[d.month - 1]}" if mois else "")


def periode(du: str, au: str) -> str:
    """« Du mardi 5 au lundi 11 janvier »."""
    memes = du[:7] == au[:7]
    return f"Du {jour_long(du, not memes)} au {jour_long(au, True)}"


def nb_jours(du: str, au: str) -> int:
    return (date.fromisoformat(au) - date.fromisoformat(du)).days + 1


# ── Repas ───────────────────────────────────────────────────────────────


def vide(personnes: list[str] | None = None, invites: int = 0) -> dict:
    return {"personnes": list(personnes or []), "invites": invites, "plats": [], "cotes": [], "reste_de": "",
            "duo": False, "apres": "", "apres_nom": "", "raison": "", "choisi": False, "brouillon": False, "vus": []}


def propres(lignes: dict[str, dict]) -> dict[str, dict]:
    """Complète les champs absents, et les remet dans l'ordre du temps."""
    return {k: {**vide(), **lignes[k]} for k in sorted(lignes)}     # « midi » passe avant « soir »


def convives(r: dict) -> int:
    return len(r["personnes"]) + max(0, int(r["invites"] or 0))


def prevu(r: dict | None) -> bool:
    return bool(r and (r["plats"] or r["reste_de"]))


def suites(repas: dict[str, dict], cle: str) -> list[str]:
    """Repas qui finissent les restes de `cle`."""
    return [k for k, r in repas.items() if r["reste_de"] == cle]


def parts(repas: dict[str, dict], cle: str, portions: dict[str, float] | None = None) -> list[tuple[dict, int]]:
    """[(plat ou accompagnement, parts à cuisiner)], restes compris. Plusieurs
    plats : chacun nourrit une partie de la table. `portions` : appétit de chacun
    (1 par défaut), réglé dans le foyer ; le total est arrondi au-dessus."""
    r = repas[cle]
    assiettes = sum(_assiettes(repas[k], portions or {}) for k in (cle, *suites(repas, cle)))
    total = math.ceil(assiettes - 1e-6)
    part = -(-total // len(r["plats"])) if r["plats"] else 0
    return [*((p, part) for p in r["plats"]), *((c, total) for c in r["cotes"])]


def _assiettes(r: dict, portions: dict[str, float]) -> float:
    return sum(portions.get(p, 1) for p in r["personnes"]) + max(0, int(r["invites"] or 0))


def refus(texte: str) -> dict:
    """Un geste refusé pendant l'écriture : rien n'est enregistré, le texte s'affiche."""
    return {"error": texte}


def liberer(r: dict) -> None:
    r.update(plats=[], cotes=[], reste_de="", duo=False, apres="", apres_nom="", raison="", choisi=False, vus=[])


def relier(repas: dict[str, dict]) -> None:
    """Libère, EN PLACE, les restes dont l'origine n'existe plus : plat retiré,
    repas passé après, ou devenu lui-même un reste. Personne à table : idem."""
    for r in repas.values():
        if prevu(r) and not convives(r):
            liberer(r)
    for k, r in repas.items():
        if r["reste_de"]:
            origine = repas.get(r["reste_de"])
            if origine is None and r["reste_de"] < min(repas):
                continue                    # plus vieux que ce qui est chargé
            if not origine or not origine["plats"] or origine["reste_de"] or r["reste_de"] >= k:
                liberer(r)
        elif r["apres"] and r["apres"] >= min(repas):
            origine = repas.get(r["apres"])
            if not origine or not origine["plats"] or origine["plats"][0]["nom"] != r["apres_nom"] or r["apres"] >= k:
                liberer(r)


def mettre(r: dict, plats: list[dict], cotes: list[dict] | None = None, raison: str = "",
           choisi: bool = False, apres: str = "", apres_nom: str = "") -> None:
    r.update(plats=plats, cotes=cotes or [], reste_de="", duo=False, apres=apres, apres_nom=apres_nom,
             raison=raison, choisi=choisi)


def echanger(repas: dict[str, dict], a: str, b: str) -> list[str]:
    """Échange deux repas, ou déplace le plat de `a` vers `b` s'il est libre. Les
    personnes à table restent à leur place ; les restes suivent leur plat. Renvoie
    les repas dont le reste n'a plus de sens (avant son plat, ou trop tard)."""
    champs = ("plats", "cotes", "reste_de", "duo", "apres", "apres_nom", "raison", "choisi", "vus")
    ra, rb = repas[a], repas[b]
    if not convives(rb):                        # personne n'y mangeait : on y mange, maintenant
        rb.update(personnes=list(ra["personnes"]), invites=ra["invites"])
    for c in champs:
        ra[c], rb[c] = rb[c], ra[c]
    for k, r in repas.items():
        if k not in (a, b) and r["reste_de"] in (a, b):
            r["reste_de"] = b if r["reste_de"] == a else a
        if r["apres"] in (a, b):
            r["apres"] = b if r["apres"] == a else a
    repas[b]["choisi"] = True                   # placé à la main : une nouvelle proposition n'y touche pas
    perdus = [k for k, r in repas.items() if r["reste_de"] in (a, b)
              and not r["reste_de"] < k <= f"{ajouter_jours(r['reste_de'][:10], RESTE_JOURS)}:soir"]
    for k in perdus:
        liberer(repas[k])
    for k in (a, b):
        if repas[k]["plats"] and not suites(repas, k) and perdus:
            repas[k]["raison"] = ""             # « un seul plat pour deux midis » n'est plus vrai
    return perdus


def etirables(repas: dict[str, dict], cle: str) -> list[str]:
    """Les repas à venir où le plat de `cle` peut aussi se manger : deux jours au plus
    entre celui où on le cuisine et le dernier. Ceux qui l'ont déjà n'y sont pas."""
    r = repas.get(cle)
    if not r or not r["plats"] or horloge.passe(*jour_moment(cle)):
        return []
    deja = [cle, *suites(repas, cle)]
    out = []
    for i in range(-RESTE_JOURS, RESTE_JOURS + 1):
        for m in MOMENTS:
            k = f"{ajouter_jours(cle[:10], i)}:{m}"
            tous = sorted([*deja, k])
            if (k not in deja and not horloge.passe(*jour_moment(k)) and not (r["apres"] and k <= r["apres"])
                    and nb_jours(tous[0][:10], tous[-1][:10]) <= RESTE_JOURS + 1):
                out.append(k)
    return out


def etirer(repas: dict[str, dict], cle: str, vers: str) -> str:
    """Le plat de `cle` se mange aussi à `vers` : cuisiné une fois, au premier des deux
    repas, et acheté pour tout le monde. Renvoie le plat qui était prévu à `vers`."""
    r, cible = repas[cle], repas[vers]
    avant = " + ".join(p["nom"] for p in cible["plats"])
    if not convives(cible):
        cible.update(personnes=list(r["personnes"]), invites=r["invites"])
    for s in suites(repas, vers):
        liberer(repas[s])
    liberer(cible)
    r["raison"] = ""
    if vers > cle:
        cible.update(reste_de=cle, duo=True, choisi=True)
    else:                                       # cuisiné plus tôt : le plat change de place
        for s in suites(repas, cle):
            repas[s]["reste_de"] = vers
        for x in repas.values():
            if x["apres"] == cle:
                x["apres"] = vers
        cible.update({c: r[c] for c in ("plats", "cotes", "apres", "apres_nom", "vus", "brouillon")})
        liberer(r)
        r.update(reste_de=vers, duo=True)
    r["choisi"] = cible["choisi"] = True        # une nouvelle proposition n'y touche pas
    return avant


# ── Écritures ───────────────────────────────────────────────────────────

_annulations: dict[str, dict[str, dict | None]] = {}     # en mémoire : « Annuler » vaut quelques minutes
_ANNULATIONS_MAX = 30


async def lire(du: str = "", au: str = "9999") -> dict[str, dict]:
    return propres(await db.lire_repas(du, au))


@asynccontextmanager
async def verrou():
    """Une seule écriture du calendrier et des courses à la fois."""
    async with store._lock("calendrier"):
        yield


def _sans_courses(texte: str) -> str:
    """Le message d'un geste sur un brouillon : les courses, elles, ne suivent pas."""
    court = re.sub(r",? les courses suivent\.?", "", texte, flags=re.IGNORECASE)
    return court if court == texte or court.endswith(".") else court + "."


async def modifier(fn, du: str = "") -> tuple[object, str]:
    """Applique `fn(repas)` (synchrone ou non) au calendrier depuis `du`, enregistre ce
    qui a changé et remet les courses d'accord. Renvoie (résultat, jeton « Annuler »).
    Si `fn` renvoie {"error": …}, rien n'est écrit."""
    from app.services import passages  # les courses dépendent du calendrier
    depuis = min(du or "9999", (horloge.aujourdhui() - timedelta(days=MEMOIRE_JOURS)).isoformat())
    async with verrou():
        repas = propres(await db.lire_repas(depuis))
        avant = copy.deepcopy(repas)
        res = fn(repas)
        if hasattr(res, "__await__"):
            res = await res
        if isinstance(res, dict) and res.get("error"):
            return res, ""
        relier(repas)
        change = {k: r for k, r in repas.items() if avant.get(k) != r}
        change |= {k: None for k in avant if k not in repas}
        await db.ecrire_repas(change)
        await passages.recalculer()
    if not change:
        return res, ""
    if isinstance(res, dict) and res.get("message") and all(r and r["brouillon"] for r in change.values()):
        res["message"] = _sans_courses(res["message"])
    jeton = secrets.token_urlsafe(8)
    _annulations[jeton] = {k: avant.get(k) for k in change}
    while len(_annulations) > _ANNULATIONS_MAX:
        _annulations.pop(next(iter(_annulations)))
    return res, jeton


async def annuler(jeton: str) -> bool:
    ancien = _annulations.pop(jeton, None)
    if ancien is None:
        return False

    def fn(repas: dict[str, dict]) -> None:
        for k, r in ancien.items():
            if r is None:
                repas.pop(k, None)
            else:
                repas[k] = r

    await modifier(fn, min(ancien))
    return True


async def usage() -> dict[str, dict]:
    """{id de recette: {count, last}} des repas passés ; un reste ne compte pas, un
    repas « Pas fait » non plus."""
    from app.services import avis
    auj = horloge.aujourdhui().isoformat()
    rates = avis.non_faits(await db.lire_avis())
    out: dict[str, dict] = {}
    for cle, r in propres(await db.lire_repas("", auj)).items():
        for p in [] if r["reste_de"] or r["brouillon"] else r["plats"] + r["cotes"]:
            if p["id"] and (cle, p["id"]) not in rates:
                u = out.setdefault(p["id"], {"count": 0, "last": ""})
                u["count"], u["last"] = u["count"] + 1, max(u["last"], cle[:10])
    return out


def dernier_jour(repas: dict[str, dict], auj: str) -> str | None:
    """Dernier jour où un plat est prévu ; un reste réservé plus loin ne compte pas."""
    return max((jour_moment(k)[0] for k, r in repas.items() if r["plats"] and k >= auj), default=None)
