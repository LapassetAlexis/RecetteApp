"""Préparer la suite : la période à remplir, qui est là, les jours de courses, la
proposition, « Autre ». Le choix des plats est dans `moteur_semaine` (pur) ; ici on
lit la base, on place les restes et on enregistre.

Structure d'une semaine, avant tout choix de plat :
- dimanche midi est le gros plat ; son reste va au lundi ou au mardi midi, là où
  il y a le plus de monde (égalité : lundi ; mardi est la limite, 48 h) ;
- jeudi et vendredi midi partagent un même plat ;
- les soirs sont rapides, les autres midis simples."""

from datetime import date, timedelta

from app.deps import db
from app.services import avis, calendrier, fiches_plats, foyer, horloge, passages
from app.services import moteur_semaine as moteur
from app.services.pont import mots

JOURS_SEMAINE, JOURS_DEFAUT, JOURS_MIN, JOURS_MAX = 7, 4, 1, 10
JEUDI, DIMANCHE = 3, 6
RESTE_JOURS = 2             # une recette « de reste » suit son plat de deux jours au plus
SUITE_JOURS = 1             # « Préparer la suite » quand il reste ce jour et un autre


def bornes(du, nb) -> tuple[str, int]:
    """Début et durée lus dans une adresse, ramenés à des valeurs possibles."""
    auj = horloge.aujourdhui()
    debut = calendrier.lire_jour(du, auj)
    if not auj - timedelta(days=1) <= debut <= auj + timedelta(days=60):
        debut = auj
    try:
        nb = int(nb)
    except (TypeError, ValueError):
        nb = JOURS_DEFAUT
    return debut.isoformat(), max(JOURS_MIN, min(JOURS_MAX, nb))


def jours_de(du: str, nb: int) -> list[str]:
    return [calendrier.ajouter_jours(du, i) for i in range(nb)]


def debut_libre(repas: dict[str, dict]) -> str:
    """Premier jour après le dernier plat prévu ; aujourd'hui si rien n'est prévu."""
    auj = horloge.aujourdhui().isoformat()
    dernier = calendrier.dernier_jour(repas, auj)
    return calendrier.ajouter_jours(dernier, 1) if dernier else auj


def habituel(f: dict, cle: str) -> dict:
    """Un repas vide, avec les présences habituelles."""
    h = foyer.habitude(f, *calendrier.jour_moment(cle))
    return calendrier.vide(h["personnes"], h["invites"])


def initialiser(repas: dict[str, dict], f: dict, du: str, nb: int) -> None:
    """Pose, EN PLACE, les présences habituelles des repas de la période absents."""
    for jour in jours_de(du, nb):
        for m in calendrier.MOMENTS:
            place(repas, f, f"{jour}:{m}")


def fenetre(repas: dict[str, dict], du: str, nb: int) -> list[str]:
    """Les jours qui servent à juger l'équilibre : la période, et ceux prévus
    d'affilée juste avant, jusqu'à une semaine en tout."""
    jours = jours_de(du, nb)
    while len(jours) < JOURS_SEMAINE:
        avant = calendrier.ajouter_jours(jours[0], -1)
        if not any(calendrier.prevu(repas.get(f"{avant}:{m}")) for m in calendrier.MOMENTS):
            break
        jours.insert(0, avant)
    return jours


def jours_courses(f: dict, prevus: list[dict], du: str, nb: int) -> set[str]:
    """Jours de courses de la période : ceux déjà choisis, sinon l'habitude du
    foyer, sinon le premier jour, et un second passage si la période est longue."""
    jours = jours_de(du, nb)
    choisis = {p["date"] for p in prevus if not p["appoint"] and p["date"] in jours}
    if choisis:
        return choisis
    if f["courses"]:
        return {j for j in jours if date.fromisoformat(j).weekday() in f["courses"]} or {jours[0]}
    return {jours[0], jours[4]} if nb > 5 else {jours[0]}


# ── Restes et doubles ───────────────────────────────────────────────────


def place(repas: dict[str, dict], f: dict, cle: str) -> dict:
    """Le repas `cle`, avec les présences habituelles s'il n'existe pas encore."""
    if cle not in repas:
        repas[cle] = habituel(f, cle)
    return repas[cle]


def midi_du_reste(repas: dict[str, dict], f: dict, dimanche: str) -> str | None:
    """Lundi ou mardi midi, où il y a le plus de monde et où la place est libre.
    Un plat choisi par quelqu'un ne cède jamais sa place."""
    origine = f"{dimanche}:midi"
    possibles = []
    for i in (1, 2):
        cle = f"{calendrier.ajouter_jours(dimanche, i)}:midi"
        r = repas.get(cle) or habituel(f, cle)
        occupe = (r["plats"] and r["choisi"]) or (r["reste_de"] and r["reste_de"] != origine)
        if calendrier.convives(r) and not occupe:
            possibles.append((calendrier.convives(r), -i, cle))
    return max(possibles)[2] if possibles else None


def _lier(r: dict, origine: str, duo: bool) -> None:
    calendrier.liberer(r)
    r.update(reste_de=origine, duo=duo)


def placer_restes(repas: dict[str, dict], f: dict, jours: list[str], fiches: dict[str, dict]) -> None:
    """Réserve, EN PLACE, la place du reste du dimanche et du plat de deux midis."""
    for jour in jours:
        cle, wd = f"{jour}:midi", date.fromisoformat(jour).weekday()
        r = repas.get(cle)
        if not r or not calendrier.convives(r) or r["reste_de"] or horloge.passe(jour, "midi"):
            continue
        if wd == DIMANCHE:
            plat = fiches.get(r["plats"][0]["id"]) if r["plats"] else None
            if r["plats"] and not (plat and plat["reste"]):
                continue
            cible = midi_du_reste(repas, f, jour)
            for s in calendrier.suites(repas, cle):
                if s != cible:
                    calendrier.liberer(repas[s])
            if cible:
                _lier(place(repas, f, cible), cle, False)
        elif wd == JEUDI and not r["plats"]:
            lendemain = repas.get(f"{calendrier.ajouter_jours(jour, 1)}:midi")
            if lendemain and calendrier.convives(lendemain) and not calendrier.prevu(lendemain):
                _lier(lendemain, cle, True)


# ── Ce que le moteur doit savoir ────────────────────────────────────────


async def contexte(f: dict, du: str, nb: int, repas: dict[str, dict]) -> dict:
    """Avis, dernière fois de chaque plat (hors période), jours de courses."""
    lignes = await db.lire_avis()
    rates = avis.non_faits(lignes)
    jours = set(jours_de(du, nb))
    histoire = calendrier.propres(await db.lire_repas(calendrier.ajouter_jours(du, -400)))
    derniers: dict[str, str] = {}
    for cle, r in {**histoire, **repas}.items():
        jour, _ = calendrier.jour_moment(cle)
        if jour in jours or r["reste_de"]:
            continue
        for p in r["plats"]:
            k = cle_de(p)
            if (cle, k) not in rates:
                derniers[k] = max(jour, derniers.get(k, ""))
    auj = horloge.aujourdhui().isoformat()
    return {"avis": avis.par_plat(lignes), "derniers": derniers, "nb_jours": nb, "graine": du,
            "noms": {p["id"]: p["nom"] for p in f["personnes"]},
            "dates": passages.ouverts(await db.lire_passages(auj), auj),
            "ecartes": foyer.lire_ecartes(await db.get_app_prefs())}


def cle_de(plat: dict) -> str:
    """Clé d'un plat dans les avis : sa fiche, sinon les mots de son nom."""
    return plat["id"] or fiches_plats.libre(plat["nom"])["cle"]


def proposables(fiches: dict[str, dict], ecartes: dict) -> list[dict]:
    """Le livre sans les plats ni les ingrédients écartés (« Ne plus proposer »)."""
    return [f for f in fiches.values() if moteur.cle_plat(f) not in ecartes["plats"]
            and not any(i in f["noms_ingredients"] or i in f["nom"].lower() for i in ecartes["ingredients"])]


def case(repas: dict[str, dict], cle: str, ctx: dict) -> dict:
    jour, moment = calendrier.jour_moment(cle)
    r = repas[cle]
    suites = calendrier.suites(repas, cle)
    if any(repas[s]["duo"] for s in suites):
        role = "duo"
    elif suites or (moment == "midi" and date.fromisoformat(jour).weekday() == DIMANCHE):
        role = "gros"
    else:
        role = moment
    return {"cle": cle, "date": jour, "moment": moment, "role": role, "convives": calendrier.convives(r),
            "presents": [] if r["invites"] and not r["personnes"] else list(r["personnes"]),
            "delai": passages.delai(ctx["dates"], jour, moment), "repas": 1 + len(suites),
            "avant": _avant(repas, cle)}


def _avant(repas: dict[str, dict], cle: str) -> list[dict]:
    """Plats cuisinés juste avant ce repas, avec les mots de leur nom."""
    debut = calendrier.ajouter_jours(cle[:10], -RESTE_JOURS)
    return [{"cle": k, "nom": r["plats"][0]["nom"], "mots": mots(r["plats"][0]["nom"])}
            for k, r in sorted(repas.items()) if f"{debut}:midi" <= k < cle and r["plats"]]


def assiette_de(r: dict, fiches: dict[str, dict]) -> dict | None:
    """Fiche de l'assiette entière d'un repas ; None si un plat est inconnu."""
    if len(r["plats"]) != 1 or r["plats"][0]["id"] not in fiches:
        return None
    f = fiches[r["plats"][0]["id"]]
    for c in r["cotes"]:
        cote = fiches.get(c["id"]) or {"legumes": 0, "proteines": None, "duree": 0}
        f = moteur.avec_cote(f, cote)
    return f


def assiettes(repas: dict[str, dict], jours: list[str], fiches: dict[str, dict], sauf: set[str] = frozenset(),
              restes: bool = True) -> list[dict | None]:
    """Fiches des repas prévus sur ces jours, restes compris (sauf certains repas)."""
    out = []
    for jour in jours:
        for m in calendrier.MOMENTS:
            r = repas.get(f"{jour}:{m}")
            if not calendrier.prevu(r) or (r["reste_de"] and not restes):
                continue
            if f"{jour}:{m}" in sauf or r["reste_de"] in sauf:
                continue
            source = repas.get(r["reste_de"]) if r["reste_de"] else r
            out.append(assiette_de(source, fiches) if source else None)
    return out


def bilan(repas: dict[str, dict], jours: list[str], fiches: dict[str, dict]) -> dict:
    return moteur.bilan(assiettes(repas, jours, fiches), len(jours))


# ── Écrire la proposition ───────────────────────────────────────────────


def _poser(repas: dict[str, dict], c: dict, f: dict, garnitures: list[dict], ctx: dict, deja: set[str]) -> None:
    cote = moteur.accompagnement(f, garnitures, c, deja)
    if cote:
        deja.add(cote["id"])
    apres = moteur.origine(f, c) if f["du_reste"] else ""
    calendrier.mettre(repas[c["cle"]], [{"nom": f["nom"], "id": f["id"]}],
                      [{"nom": cote["nom"], "id": cote["id"]}] if cote else [], moteur.raison(f, c, ctx),
                      apres=apres, apres_nom=repas[apres]["plats"][0]["nom"] if apres else "")
    vus = repas[c["cle"]]["vus"]
    if f["id"] not in vus:
        vus.append(f["id"])


async def remplir(du: str, nb: int, tout: bool = False) -> tuple[dict, str]:
    """Propose un plat pour chaque repas sans plat de la période. `tout` : change
    aussi les plats que l'app avait choisis (jamais ceux choisis par quelqu'un)."""
    f = await foyer.charger()
    fiches = await fiches_plats.charger()
    jours = jours_de(du, nb)

    async def fn(repas: dict[str, dict]) -> dict:
        initialiser(repas, f, du, nb)
        evites: set[str] = set()
        if tout:
            for k in _a_venir(repas, jours):
                r = repas[k]
                if r["plats"] and not r["choisi"]:
                    evites |= {p["id"] for p in r["plats"]}
                    calendrier.liberer(r)
        placer_restes(repas, f, jours, fiches)
        autour = fenetre(repas, du, nb)
        ctx = {**await contexte(f, du, nb, repas), "nb_jours": len(autour)}
        livre = [x for x in proposables(fiches, ctx["ecartes"]) if x["id"] not in evites]
        cases = [case(repas, k, ctx) for k in _a_venir(repas, jours)
                 if calendrier.convives(repas[k]) and not calendrier.prevu(repas[k])]
        fixes = [x for x in assiettes(repas, autour, fiches, sauf={c["cle"] for c in cases}, restes=False) if x]
        choix = moteur.choisir(cases, livre, ctx, fixes)
        garnitures, deja = fiches_plats.garnitures(fiches), set()
        for c in cases:
            if c["cle"] in choix:
                _poser(repas, c, choix[c["cle"]], garnitures, ctx, deja)
        return {"remplis": len(choix), "vides": len(cases) - len(choix)}

    return await calendrier.modifier(fn, du)


def _a_venir(repas: dict[str, dict], jours: list[str]) -> list[str]:
    return [k for j in jours for m in calendrier.MOMENTS if (k := f"{j}:{m}") in repas and not horloge.passe(j, m)]


def periode_autour(repas: dict[str, dict], cle: str) -> tuple[str, int]:
    """Les sept jours qui servent à juger l'équilibre autour d'un repas : ceux
    qui sont prévus d'affilée, au plus trois avant."""
    jour, _ = calendrier.jour_moment(cle)
    debut = jour
    for i in (1, 2, 3):
        avant = calendrier.ajouter_jours(jour, -i)
        if not any(calendrier.prevu(repas.get(f"{avant}:{m}")) for m in calendrier.MOMENTS):
            break
        debut = avant
    return debut, JOURS_SEMAINE


async def autre(cle: str, du: str = "", nb: int = 0) -> tuple[dict, str]:
    """« Autre » : un nouveau plat pour ce repas, qui garde la semaine équilibrée."""
    f = await foyer.charger()
    fiches = await fiches_plats.charger()

    async def fn(repas: dict[str, dict]) -> dict:
        r = place(repas, f, cle)
        if r["reste_de"] or not calendrier.convives(r) or horloge.passe(*calendrier.jour_moment(cle)):
            return {"error": "Ce repas ne peut pas être changé."}
        d, n = (du, nb) if du else periode_autour(repas, cle)
        jours = fenetre(repas, d, n)
        ctx = {**await contexte(f, d, n, repas), "nb_jours": len(jours)}
        c = case(repas, cle, ctx)
        actuels = {p["id"] for p in r["plats"]}
        fixes = [x for x in assiettes(repas, jours, fiches, sauf={cle}, restes=False) if x]
        livre = proposables(fiches, ctx["ecartes"])
        choisi = moteur.autre(c, livre, ctx, fixes, set(r["vus"]) | actuels)
        if not choisi and r["vus"]:             # tout a été montré : on recommence
            r["vus"] = []
            choisi = moteur.autre(c, livre, ctx, fixes, actuels)
        if not choisi:
            return {"error": "Pas d'autre idée qui convient. Choisis un plat toi-même."}
        r["vus"] = sorted({*r["vus"], *(i for i in actuels if i)})
        cotes = {x["id"] for k, v in repas.items() if k != cle for x in v["cotes"]}
        avant = bilan(repas, jours, fiches)
        _poser(repas, c, choisi, fiches_plats.garnitures(fiches), ctx, cotes)
        return {"message": moteur.message(avant, bilan(repas, jours, fiches))}

    return await calendrier.modifier(fn, cle.split(":")[0])


async def choisir(cle: str, nom: str, page_id: str, acheter: bool = False) -> tuple[dict, str]:
    """Un plat choisi par quelqu'un : une fiche du livre, ou un simple nom."""
    f = await foyer.charger()
    fiches = await fiches_plats.charger() if page_id else {}
    if page_id and page_id not in fiches:
        return {"error": "Recette introuvable"}, ""
    nom = fiches[page_id]["nom"] if page_id else " ".join(nom.split())[:80]
    if not any(c.isalpha() for c in nom):
        return {"error": "Écris le nom du plat."}, ""

    def fn(repas: dict[str, dict]) -> dict:
        r = place(repas, f, cle)
        if not calendrier.convives(r):
            r["personnes"] = [p["id"] for p in f["personnes"]]
        plat = {"nom": nom, "id": page_id, **({"acheter": True} if acheter and not page_id else {})}
        calendrier.mettre(r, [plat], raison="", choisi=True)
        if page_id and not fiches[page_id]["reste"]:        # ne se garde pas : pas de reste à réserver
            for s in calendrier.suites(repas, cle):
                calendrier.liberer(repas[s])
        return {"message": f"{nom} : c'est noté, les courses suivent."}

    return await calendrier.modifier(fn, cle.split(":")[0])
