"""Passage au calendrier de la 2.0, depuis une base 1.24.0.

- Les anciennes tables sont seulement LUES. Rien n'y est modifié ni effacé.
- On peut la relancer : un planning déjà repris est sauté, et un repas déjà dans
  le calendrier n'est jamais remplacé. Sur une copie fraîche, elle refait tout.
- Deux plannings le même jour : le plus récemment créé l'emporte.
- Brouillons et semaines à ignorer : notés dans le journal, pas repris.

Elle prépare aussi la semaine habituelle (qui mange quand, d'après les derniers
plannings) et reprend la liste de courses en cours, avec ses coches et son lien."""

import json
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

import aiosqlite

from app import calendrier_db
from app.database import _read_prefs, _write_prefs
from app.services import calendrier, foyer, restes, semaines
from app.services.planning import nb_jours_periode, plat_accompagnements
from app.services.repas import convives_du_repas, repas_par_creneau
from app.text_utils import clean_recipe_title

logger = logging.getLogger(__name__)

PERSONNES_MAX = 6
SEMAINE_JOURS = 70          # la semaine habituelle se lit dans les dix dernières semaines


@dataclass
class Bilan:
    """Ce que la migration a fait, pour l'afficher et le tester."""

    deja: int = 0
    statuts: Counter = field(default_factory=Counter)
    repas: int = 0
    passages: int = 0


def _data(ligne: dict) -> dict | None:
    try:
        data = json.loads(ligne["data_json"])
    except (json.JSONDecodeError, TypeError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("plats", []), list) else None


def _plat(p: dict) -> dict:
    return {"nom": clean_recipe_title(str(p.get("nom_recette") or "")), "id": str(p.get("notion_id") or "")}


def repas_du_planning(debut: date, data: dict) -> dict[str, dict]:
    """{« date:moment »: repas} d'un planning ; `nb` (convives) à la place des personnes."""
    out: dict[str, dict] = {}
    plats = [p for p in data.get("plats") or [] if isinstance(p, dict) and p.get("nom_recette")
             and p.get("moment") in calendrier.MOMENTS and isinstance(p.get("jour"), int) and 1 <= p["jour"] <= 7]

    def cle(jour: int, moment: str) -> str:
        return f"{(debut + timedelta(days=jour - 1)).isoformat()}:{moment}"

    creneaux = repas_par_creneau(plats)
    for (jour, moment), table in sorted(creneaux.items(), key=lambda c: restes.rang(c[0])):
        r = calendrier.vide()
        r["nb"], r["choisi"] = convives_du_repas(table) or 1, True
        source = restes.origine(table[0], creneaux) and restes.lien(table[0]["reste_de"])
        veille = out.get(cle(jour - 1, "midi")) if moment == "midi" and jour > 1 else None
        memes = [_plat(p) for p in table]
        if source:
            r["reste_de"] = cle(*source)
        elif veille and memes[0]["id"] and memes == veille["plats"] and not veille["duo"]:
            r["reste_de"], r["duo"] = cle(jour - 1, "midi"), True      # midis groupés : cuisiné une fois
        else:
            r["plats"] = memes
            r["cotes"] = [_plat(a) for p in table for a in plat_accompagnements(p)]
        out[cle(jour, moment)] = r
    return out


def _table(nb: int, ids: list[str]) -> dict:
    """On ne sait que le nombre : tout le foyer s'il est là en entier, sinon des
    convives sans nom (on n'invente pas qui était absent)."""
    if nb >= len(ids):
        return {"personnes": list(ids), "invites": nb - len(ids)}
    return {"personnes": [], "invites": nb}


def semaine_habituelle(repas: dict[str, dict], jour: date) -> tuple[int, dict[str, int]]:
    """(taille du foyer, {« 0:midi »: convives habituels}) d'après les plannings récents."""
    du, au = (jour - timedelta(days=SEMAINE_JOURS)).isoformat(), (jour + timedelta(days=14)).isoformat()
    recents = {k: r["nb"] for k, r in repas.items() if du <= k[:10] <= au}
    if not recents:
        return 2, {}
    taille = min(PERSONNES_MAX, Counter(recents.values()).most_common(1)[0][0])
    par_case: dict[str, Counter] = {}
    jours = {k[:10] for k in recents}
    for d in jours:                                 # un jour prévu sans ce repas : personne à table
        for m in calendrier.MOMENTS:
            par_case.setdefault(f"{date.fromisoformat(d).weekday()}:{m}", Counter())[recents.get(f"{d}:{m}", 0)] += 1
    return taille, {k: c.most_common(1)[0][0] for k, c in par_case.items()}


def _liste_en_cours(planning: dict, data: dict, debut: date, fin: date, auj: date) -> dict | None:
    """Passage qui reprend la liste d'un planning pas encore fini."""
    if fin < auj or not (data.get("liste_courses") or data.get("courses_extra")):
        return None
    cochees = set(data.get("courses_checked") or [])
    reste = [i for i in data.get("liste_courses") or [] if isinstance(i, dict) and i.get("key") not in cochees]
    # Liste pas finie : encore à faire aujourd'hui. Finie : rangée au premier jour.
    jour = max(debut, auj) if reste else min(debut, auj)
    garde = {k: data[k] for k in ("liste_courses", "courses_checked", "courses_extra", "courses_masques",
                                  "courses_lots", "share_token") if data.get(k)}
    achats = [{"cle": k, "id": p["id"], "parts": 999, "noms": None}
              for k, r in repas_du_planning(debut, data).items() for p in r["plats"] + r["cotes"] if p["id"]]
    return {"cle": jour.isoformat(), "date": jour.isoformat(), "appoint": 0, "share_token": data.get("share_token"),
            "data": {**garde, "achats": [] if reste else achats, **({} if reste else {"fait": True})}}


async def migrer(chemin: str, ignorer: set[str] = frozenset(), auj: date | None = None) -> Bilan:
    """Remplit le calendrier depuis `planning_history`, en une transaction."""
    auj = auj or date.today()
    bilan = Bilan()
    async with aiosqlite.connect(chemin) as db:
        db.row_factory = aiosqlite.Row
        await db.executescript(calendrier_db.SCHEMA)
        faits = {r[0] for r in await db.execute_fetchall("SELECT planning_id FROM calendrier_migration")}
        lignes = [dict(r) for r in await db.execute_fetchall(
            "SELECT id, week_start, valide, data_json FROM planning_history ORDER BY created_at, id")]
        bilan.deja = len(faits)
        calendrier_neuf: dict[str, dict] = {}
        origine: dict[str, int] = {}                 # jour → planning qui l'occupe
        journal: dict[int, tuple[str, str]] = {}
        listes: dict[str, dict] = {}
        for ligne in lignes:
            if ligne["id"] in faits:
                continue
            data, per = _data(ligne), semaines.periode(ligne)
            if data is None or per is None:
                journal[ligne["id"]] = ("illisible", "")
            elif not ligne["valide"]:
                journal[ligne["id"]] = ("brouillon", "")
            elif ligne["week_start"] in ignorer:
                journal[ligne["id"]] = ("ignore", f"semaine du {ligne['week_start']}")
            else:
                debut, fin = per[0], per[0] + timedelta(days=nb_jours_periode(data) - 1)
                jours = {(debut + timedelta(days=i)).isoformat() for i in range((fin - debut).days + 1)}
                calendrier_neuf = {k: r for k, r in calendrier_neuf.items() if k[:10] not in jours}
                calendrier_neuf |= repas_du_planning(debut, data)
                origine |= dict.fromkeys(jours, ligne["id"])
                journal[ligne["id"]] = ("repris", f"{debut} au {fin}")
                if passage := _liste_en_cours(ligne, data, debut, fin, auj):
                    listes[passage["cle"]] = passage
        for pid, (statut, detail) in journal.items():
            if statut == "repris" and pid not in origine.values():
                journal[pid] = ("recouvert", detail)

        prefs = await _read_prefs(db)
        taille, habituels = semaine_habituelle(calendrier_neuf, auj)
        if foyer.CLE not in prefs and calendrier_neuf:
            gens = foyer._defaut(max(1, taille))
            ids = [p["id"] for p in gens]
            prefs[foyer.CLE] = {"personnes": gens, "courses": [],
                                "semaine": {k: ids[:nb] for k, nb in habituels.items()}}
            await _write_prefs(db, prefs)
        ids = [p["id"] for p in foyer.lire(prefs)["personnes"]]
        for r in calendrier_neuf.values():
            r |= _table(r.pop("nb"), ids)
        calendrier_neuf = calendrier.propres(calendrier_neuf)
        for r in calendrier_neuf.values():          # origine recouverte par un planning plus récent
            source = calendrier_neuf.get(r["reste_de"])
            if r["reste_de"] and not (source and source["plats"]):
                r.update(reste_de="", duo=False, plats=[{"nom": restes.NOM, "id": ""}])
        for k, r in calendrier_neuf.items():
            jour, moment = calendrier.jour_moment(k)
            cur = await db.execute("INSERT OR IGNORE INTO calendrier_repas (date, moment, data_json) VALUES (?, ?, ?)",
                                   (jour, moment, json.dumps(r, ensure_ascii=False)))
            bilan.repas += cur.rowcount
        for p in listes.values():
            cur = await db.execute(
                "INSERT OR IGNORE INTO calendrier_passages (cle, date, appoint, share_token, data_json) "
                "VALUES (:cle, :date, :appoint, :share_token, :data)",
                {**p, "data": json.dumps(p["data"], ensure_ascii=False)})
            bilan.passages += cur.rowcount
        for pid, (statut, detail) in journal.items():
            await db.execute("INSERT INTO calendrier_migration (planning_id, statut, detail) VALUES (?, ?, ?)",
                             (pid, statut, detail))
            bilan.statuts[statut] += 1
        await db.commit()
    logger.info("Calendrier rempli : %s repas, plannings %s", bilan.repas, dict(bilan.statuts))
    return bilan


async def a_faire(chemin: str) -> bool:
    """Des plannings attendent-ils encore d'être repris ?"""
    async with aiosqlite.connect(chemin) as db:
        lignes = await db.execute_fetchall(
            "SELECT 1 FROM planning_history WHERE valide = 1 AND id NOT IN "
            "(SELECT planning_id FROM calendrier_migration) LIMIT 1")
    return bool(list(lignes))
