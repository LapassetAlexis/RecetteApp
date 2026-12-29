"""Les courses par passage au magasin.

Chaque article va au passage qui lui convient :
- ce qui se garde part au premier passage ;
- le frais attend le dernier passage où il tient jusqu'au repas ;
- un midi n'attend pas les courses du jour même, s'il y a un passage avant ;
- ce qui ne tient nulle part va dans un petit appoint, le jour du repas.

Un passage terminé (« Courses faites », ou la date est passée) ne bouge plus.
Ce qu'il a déjà acheté n'est pas racheté, même si le plat change de jour.

Un passage garde sa liste sous la même forme qu'un ancien planning : coches,
articles à la main, placard et lien public sont ceux de `shopping_list`."""

import copy
from datetime import date, timedelta

from app.deps import db
from app.services import articles as noms_articles
from app.services import calendrier, corrections, foyer, horloge, listes, reserve
from app.services.aliments import LONGUE, garde
from app.services.courses_repas import reporter_les_prises
from app.services.shopping import collect_shopping
from app.services.shopping_list import finalize_items, load_shopping_view, name_key, purge_orphans
from app.services.unites import rendement
from app.text_utils import scale_ingredients

SEC_JOURS = 8               # on n'achète pas le sec plus d'une semaine à l'avance
MEMOIRE_JOURS = 21


def fige(p: dict, auj: str) -> bool:
    return bool(p["data"].get("fait")) or p["date"] < auj


def ouverts(passages: list[dict], auj: str) -> list[str]:
    """Dates des passages encore à faire, appoints exclus."""
    return sorted(p["date"] for p in passages if not p["appoint"] and not fige(p, auj))


def ecart(avant: str, apres: str) -> int:
    return (date.fromisoformat(apres) - date.fromisoformat(avant)).days


def choisir(dates: list[str], jour: str, moment: str, tient: int) -> str | None:
    """Date du passage où acheter un article qui se garde `tient` jours."""
    avant = [d for d in dates if d <= jour]
    if tient >= LONGUE:
        return next((d for d in avant if ecart(d, jour) <= SEC_JOURS), avant[-1] if avant else None)
    bons = [d for d in avant if ecart(d, jour) <= tient]
    if moment == "midi" and any(d < jour for d in bons):
        bons = [d for d in bons if d < jour]
    return bons[-1] if bons else None


def delai(dates: list[str], jour: str, moment: str) -> int | None:
    """Jours entre le dernier passage utile et ce repas (None : aucun avant)."""
    d = choisir(dates, jour, moment, LONGUE - 1)
    return ecart(d, jour) if d else None


def cle(jour: str, appoint: bool = False) -> str:
    return ("a" if appoint else "") + jour


def nouveau(jour: str, appoint: bool = False) -> dict:
    return {"cle": cle(jour, appoint), "date": jour, "appoint": appoint, "jeton": "", "data": {}}


# ── Calcul ──────────────────────────────────────────────────────────────


async def _besoins(repas: dict[str, dict], cache: dict, portions: dict[str, float]) -> tuple[list[dict], list[str]]:
    """[{cle, date, moment, id, parts, ings}] des repas à cuisiner, dans l'ordre."""
    out, sans = [], []
    for k, r in repas.items():
        jour, moment = calendrier.jour_moment(k)
        if not r["plats"] or r["reste_de"] or not calendrier.convives(r) or horloge.passe(jour, moment):
            continue
        for p, parts in calendrier.parts(repas, k, portions):
            besoin = {"cle": k, "date": jour, "moment": moment, "id": p["id"], "parts": parts}
            if not p["id"]:
                if p.get("acheter"):
                    out.append({**besoin, "ings": [{"nom": p["nom"], "quantite": "", "unite": "", "recette": ""}]})
                continue
            plat = {"nom_recette": p["nom"], "notion_id": p["id"], "jour": 1, "moment": moment, "persons": parts}
            unite, parts_unite = rendement(cache.get(p["id"]))
            if unite:
                plat["unites"] = max(1, -(-parts // parts_unite))
            ings, inconnus = await collect_shopping([plat], [], parts, cache)
            sans += [n for n in inconnus if n not in sans]
            out.append({**besoin, "ings": noms_articles.nettoyer(ings)})
    return out, sans


def _deja_achete(besoin: dict, achats: list[dict]) -> list[dict]:
    """Ingrédients encore à acheter, compte tenu des passages terminés."""
    lot = next((a for a in achats if a["cle"] == besoin["cle"] and a["id"] == besoin["id"] and besoin["id"]), None)
    lot = lot or next((a for a in achats if besoin["id"] and a["id"] == besoin["id"] and not a.get("pris")), None)
    if not lot:
        return besoin["ings"]
    lot["pris"] = True
    reste = []
    for i in besoin["ings"]:
        if lot["noms"] is not None and name_key(i) not in lot["noms"]:
            reste.append(i)
        elif besoin["parts"] > lot["parts"]:
            reste += scale_ingredients([i], (besoin["parts"] - lot["parts"]) / besoin["parts"])
    return reste


def _repartir(besoins: list[dict], dates: list[str], achats: list[dict]) -> dict[str, dict]:
    """{clé de passage: {ings, pour: {nom: [repas]}, achats}}."""
    listes: dict[str, dict] = {}
    appoints: list[str] = []
    for b in besoins:
        for i in _deja_achete(b, achats):
            tient = garde(i["nom"])
            d = choisir(dates, b["date"], b["moment"], tient)
            if d:
                k = cle(d)
            else:
                a = choisir(appoints, b["date"], "soir", tient)
                if not a:
                    a = b["date"]
                    appoints = sorted({*appoints, a})
                k = cle(a, True)
            liste = listes.setdefault(k, {"ings": [], "pour": {}, "achats": {}})
            liste["ings"].append(i)
            pour = liste["pour"].setdefault(name_key(i), [])
            if b["cle"] not in pour:
                pour.append(b["cle"])
            achat = liste["achats"].setdefault(f"{b['cle']}|{b['id']}", {
                "cle": b["cle"], "id": b["id"], "parts": b["parts"], "noms": []})
            if name_key(i) not in achat["noms"]:
                achat["noms"].append(name_key(i))
    return listes


def _avec_reserve(articles: list[dict], rade: list[dict], jour: date) -> None:
    """Ajoute, EN PLACE, les articles en rade ; un article déjà là pour un repas
    n'est pas répété : la même ligne porte les deux quantités."""
    for a in rade:
        meme = next((i for i in articles if name_key(i) in reserve.cles(a)), None)
        if meme:
            meme["reserve"], meme["reserve_qte"] = a["id"], reserve.quantite(a) or "un peu plus"
        else:
            articles.append({"nom": a["nom"], "quantite": a["quantite"], "unite": a["unite"], "rayon": a["rayon"],
                             "key": f"reserve|{a['id']}", "reserve": a["id"], "seul": True, "pour": [],
                             "conseil": reserve.conseil(a, jour)})


async def recalculer() -> None:
    """Met les listes d'accord avec les repas et la réserve. À appeler sous le
    verrou du calendrier (`calendrier.modifier` le fait)."""
    auj = horloge.aujourdhui()
    iso = auj.isoformat()
    passages = await db.lire_passages((auj - timedelta(days=MEMOIRE_JOURS)).isoformat())
    avant = {p["cle"]: copy.deepcopy(p) for p in passages}
    for p in passages:
        listes.convertir(p["data"], fige(p, iso))
    await _cloturer(passages, iso)
    repas = calendrier.propres(await db.lire_repas(iso))
    besoins, sans = await _besoins(repas, await corrections.lignes(), foyer.portions(await foyer.charger()))
    achats = [dict(a) for p in passages if fige(p, iso) for a in p["data"].get("achats") or []]
    dates = ouverts(passages, iso)
    a_prendre = _repartir(besoins, dates, achats)
    manquent = listes.basiques_a_racheter([p["data"] for p in passages if fige(p, iso)])
    en_rade = [a for a in await reserve.charger() if a["etat"] == reserve.RADE]

    par_cle = {p["cle"]: p for p in passages}
    for k in a_prendre:                                 # appoints qui viennent d'apparaître
        par_cle.setdefault(k, nouveau(k.lstrip("a"), k.startswith("a")))
    retirer = []
    for k, p in par_cle.items():
        if fige(p, iso):
            continue
        liste = a_prendre.get(k, {"ings": [], "pour": {}, "achats": {}})
        articles = finalize_items(noms_articles.reunir(liste["ings"]))
        for i in articles:
            i["pour"] = liste["pour"].get(name_key(i), [])
        if dates and k == cle(dates[0]):
            _avec_reserve(articles, en_rade, auj)
        data = p["data"]
        reporter_les_prises(data, data.get("liste_courses") or [], articles)
        data |= {"articles_version": noms_articles.VERSION, "liste_courses": articles,
                 "achats": list(liste["achats"].values()),
                 "sans_ingredients": sans if dates and k == cle(dates[0]) else []}
        manquent -= listes.demander(data, manquent)
        purge_orphans(data)
        if p["appoint"] and all(listes.cache(data, i) for i in articles) and not data.get("courses_extra"):
            retirer.append(k)
    changes = [p for k, p in par_cle.items() if k not in retirer and p != avant.get(k)]
    if changes or any(k in avant for k in retirer):
        await db.ecrire_passages(changes, [k for k in retirer if k in avant])


async def _cloturer(passages: list[dict], auj: str) -> None:
    """Une seule fois par passage terminé : la réserve prise est de nouveau là."""
    for p in passages:
        if fige(p, auj) and not p["data"].get("clos"):
            p["data"]["clos"] = True
            if not p["appoint"]:
                coches = set(p["data"].get("courses_checked") or [])
                await reserve.apres_passage({i["reserve"] for i in p["data"].get("liste_courses") or []
                                             if i.get("reserve") and i.get("key") in coches})


# ── Écritures ───────────────────────────────────────────────────────────


async def changer(cle_passage: str, fn, recalcul: bool = False):
    """Applique `fn(data)` à un passage, sous verrou. Renvoie (passage, résultat),
    ou (None, None) s'il n'existe pas. Rien n'est écrit si `fn` renvoie une valeur fausse."""
    async with calendrier.verrou():
        p = await db.lire_passage(cle_passage)
        if not p:
            return None, None
        res = fn(p["data"])
        if res:
            p["jeton"] = p["data"].get("share_token") or ""
            await db.ecrire_passages([p])
            if recalcul:
                await recalculer()
                p = await db.lire_passage(cle_passage) or p
        return p, res


async def rafraichir() -> None:
    async with calendrier.verrou():
        await recalculer()


def _confier(data: dict, a: dict) -> None:
    """Un passage est retiré : ses articles à la main et son lien vont à un autre."""
    for x in a.get("courses_extra") or []:
        if not any(e.get("key") == x.get("key") for e in data.get("courses_extra") or []):
            data.setdefault("courses_extra", []).append(x)
            if x.get("key") in (a.get("courses_checked") or []):
                data["courses_checked"] = sorted({*(data.get("courses_checked") or []), x["key"]})
    if a.get("share_token") and not data.get("share_token"):
        data["share_token"] = a["share_token"]


async def regler_jours(du: str, au: str, jours: set[str]) -> None:
    """Les jours de courses d'une période (sous le verrou, sans recalcul). Un
    passage terminé reste. Un passage retiré confie ses articles à la main et son
    lien public au jour choisi le plus proche."""
    auj = horloge.aujourdhui().isoformat()
    presents = {p["date"]: p for p in await db.lire_passages(du) if p["date"] <= au and not p["appoint"]}
    retires = [p for d, p in presents.items() if d not in jours and not fige(p, auj)]
    gardes = {d: presents.get(d) or nouveau(d) for d in sorted(jours) if d in presents or d >= auj}
    ecrire = {d: p for d, p in gardes.items() if d not in presents}
    ouvertes = [d for d, p in gardes.items() if not fige(p, auj)]
    for p in retires:
        if ouvertes and (p["data"].get("courses_extra") or p["jeton"]):
            d = min(ouvertes, key=lambda x: abs(ecart(x, p["date"])))
            _confier(gardes[d]["data"], p["data"])
            gardes[d]["jeton"] = gardes[d]["data"].get("share_token") or ""
            ecrire[d] = gardes[d]
    await db.ecrire_passages(list(ecrire.values()), [p["cle"] for p in retires])


async def reporter(cle_passage: str, jour: str) -> str | None:
    """Fait ce passage un autre jour, avec sa liste et ses coches. Renvoie un
    message si ce n'est pas possible."""
    auj = horloge.aujourdhui()
    async with calendrier.verrou():
        p = await db.lire_passage(cle_passage)
        if not p or p["appoint"] or fige(p, auj.isoformat()):
            return "Ces courses ne peuvent plus changer de jour."
        if not auj.isoformat() <= jour <= (auj + timedelta(days=60)).isoformat():
            return "Choisis un jour à venir."
        if jour != p["date"]:
            if await db.lire_passage(cle(jour)):
                return "Il y a déjà des courses ce jour-là."
            await db.ecrire_passages([{**p, "cle": cle(jour), "date": jour}], [p["cle"]])
            await recalculer()
    return None


async def terminer(cle_passage: str, racheter: bool = False) -> bool:
    """« Courses faites » : la liste ne bouge plus. `racheter` : ce qui n'est pas
    coché n'a pas été pris, il part au passage suivant."""
    def fn(data: dict) -> bool:
        if racheter:
            coches = set(data.get("courses_checked") or [])
            rates = {name_key(i) for i in data.get("liste_courses") or [] if i.get("key") not in coches
                     and i.get("key") not in (data.get("courses_masques") or []) and not listes.cache(data, i)}
            listes.noter_manques(data, rates)
            for a in data.get("achats") or []:
                if a["noms"] is not None:
                    a["noms"] = [n for n in a["noms"] if n not in rates]
        data["fait"] = True
        return True

    return (await changer(cle_passage, fn, recalcul=True))[0] is not None


# ── Lecture ─────────────────────────────────────────────────────────────


async def lire(du: str = "") -> list[dict]:
    return await db.lire_passages(du)


def prochain(passages: list[dict], auj: str) -> dict | None:
    """Le passage à ouvrir : l'appoint du jour, sinon le premier encore à faire."""
    a_faire = [p for p in passages if not fige(p, auj)]
    return next((p for p in a_faire if p["date"] == auj), a_faire[0] if a_faire else None)


async def vue(p: dict) -> dict:
    """La liste d'un passage, prête à afficher, avec la raison de chaque article."""
    shop = await load_shopping_view(p["data"])
    for a in shop["articles"] + shop["masques"] + shop["basiques"]:
        a["detail"] = detail(a)
    auj = horloge.aujourdhui().isoformat()
    return {**p, "shop": shop, "fige": fige(p, auj), "nb": shop["nb_total"], "restants": shop["nb_restants"],
            "sans_ingredients": p["data"].get("sans_ingredients") or [], "passe": p["date"] < auj}


async def par_jeton(jeton: str) -> dict | None:
    """Le passage qu'ouvre un lien public, prêt à afficher ; None si aucun."""
    p = await db.lire_passage(jeton=jeton)
    return await vue(p) if p else None


def detail(a: dict) -> str:
    """« pour jeu. 8, ven. 9 », « 4 tranches pour ven. 9, 1 paquet en réserve »."""
    jours = ", ".join(dict.fromkeys(calendrier.jour_court(k.split(":")[0]) for k in a.get("pour") or []))
    if a.get("seul"):
        return "pour la réserve" + (f" · {a['conseil']}" if a.get("conseil") else "")
    if a.get("reserve_qte"):
        besoin = a["qte"].replace(a["reserve_qte"], "").strip(" +")
        return f"{besoin} pour {jours}, {a['reserve_qte']} en réserve".strip()
    return f"pour {jours}" if jours else "ajouté à la main" if a.get("extra") else ""
