"""Ce qu'affichent les écrans des repas : aujourd'hui, le calendrier, « Préparer la
suite » et la fiche d'un repas. Lecture seule : ouvrir une page n'écrit rien."""

import logging
from urllib.parse import quote, urlencode

from app.deps import db
from app.services import avis, brouillon, calendrier, fiches_plats, foyer, horloge, passages, periodes, reserve, semaine
from app.services.calendrier import jour_court, jour_long
from app.services.restes import NOM as RESTES

logger = logging.getLogger(__name__)

AVIS_JOURS, AVIS_JOURS_MAX = 14, 120
SUITE_RESTE = 2             # « Préparer la suite » : deux jours prévus ou moins
ETAPES = (("avis", "Noter"), ("semaine", "Jours"), ("repas", "Repas"))


async def lire(du: str = "") -> dict:
    """Tout ce dont un écran de repas a besoin. Notion en panne : les repas
    s'affichent quand même, avec les noms gardés en base (`indisponible`)."""
    auj = horloge.aujourdhui().isoformat()
    depuis = min(du or auj, calendrier.ajouter_jours(auj, -AVIS_JOURS))
    try:
        fiches, indisponible = await fiches_plats.charger(), False
    except Exception as e:
        logger.error("Livre de recettes illisible : %s", type(e).__name__)
        fiches, indisponible = {}, True
    return {"auj": auj, "foyer": await foyer.charger(), "fiches": fiches, "indisponible": indisponible,
            "repas": calendrier.propres(await db.lire_repas(depuis)), "passages": await db.lire_passages(depuis),
            "avis": await db.lire_avis()}


# ── Un repas ────────────────────────────────────────────────────────────


def adresses(repas: dict[str, dict], cle: str, portions: dict[str, float] | None = None) -> list[dict]:
    """Fiches du repas, au bon nombre de parts : [{nom, id, parts, recette, cuisine}]."""
    recettes = [(p, n) for p, n in calendrier.parts(repas, cle, portions) if p["id"]]
    avec = ",".join(f"{p['id']}:{n}" for p, n in recettes)
    return [{"nom": p["nom"], "id": p["id"], "parts": n,
             "recette": f"/recette/{quote(p['id'])}?portions={n}",
             "cuisine": f"/recette/{quote(p['id'])}/cuisine?" + urlencode(
                 {"portions": n, **({"avec": avec} if len(recettes) > 1 else {})})}
            for p, n in recettes]


def _dessin(plats: list[dict], fiches: dict[str, dict]) -> dict:
    if not plats:
        return {}
    return fiches.get(plats[0]["id"]) or fiches_plats.libre(plats[0]["nom"])


def un_repas(m: dict, cle: str) -> dict:
    """Un repas prêt à afficher. `etat` : personne, vide, plat, reste."""
    repas, gens = m["repas"], {p["id"]: p for p in m["foyer"]["personnes"]}
    jour, moment = calendrier.jour_moment(cle)
    r = repas.get(cle)
    if r is None:
        h = foyer.habitude(m["foyer"], jour, moment)
        r = calendrier.vide(h["personnes"], h["invites"])
    source_cle = r["reste_de"] or cle
    source = repas.get(source_cle) if r["reste_de"] else r
    plats, cotes = (source["plats"], source["cotes"]) if source else ([], [])
    nom = " + ".join(p["nom"] for p in plats) or "Reste"
    f = semaine.assiette_de(source, m["fiches"]) if source and plats else None
    v = {
        "cle": cle, "jour": jour, "moment": moment, "court": f"{jour_court(jour)} {moment}",
        "long": f"{jour_long(jour, True)}, {moment}", "nb": calendrier.convives(r),
        "gens": [gens[i] for i in r["personnes"] if i in gens], "invites": r["invites"],
        "nom": nom, "avec": [c["nom"] for c in cotes], "plats": plats, "raison": r["raison"],
        "dessin": _dessin(plats, m["fiches"]), "minutes": f["duree"] if f else 0,
        "proteines": f["proteines"] if f else None, "fiche": bool(f), "legumes": f["legumes"] if f else None,
        "passe": horloge.passe(jour, moment), "choisi": r["choisi"],
        "brouillon": bool(source and source["brouillon"]), "duo": r["duo"], "origine": "",
        "liens": adresses(repas, source_cle, foyer.portions(m["foyer"])) if source and plats else [],
    }
    if v["proteines"] is not None and any(p["portion"] != 1 for p in v["gens"]):
        v["chacun"] = [{"nom": p["nom"], "g": round(v["proteines"] * p["portion"])} for p in v["gens"]]
    if r["reste_de"]:
        origine = calendrier.jour_moment(r["reste_de"])[0]
        v["etat"], v["origine"] = "reste", r["reste_de"]
        if r["duo"]:
            v["raison"] = f"Le même plat que {jour_long(origine)}"
        else:
            v["nom"] = f"Reste : {nom}"
            v["raison"] = (f"Cuisiné {jour_long(origine)}, rien à acheter" if horloge.passe(*calendrier.jour_moment(
                r["reste_de"])) else f"Acheté et cuisiné avec {jour_long(origine)}")
    else:
        v["etat"] = "plat" if plats else "vide" if v["nb"] else "personne"
    v["suites"] = [f"{jour_long(s[:10])} {s[11:]}" for s in calendrier.suites(repas, cle)]
    if v["suites"]:
        v["raison"] = f"Aussi pour {' et '.join(v['suites'])}"
    v["etirables"] = calendrier.etirables(repas, cle)
    return v


def jours(m: dict, du: str, nb: int) -> list[dict]:
    """Les jours d'une période : [{jour, titre, courses, midi, soir}]."""
    courses = {p["date"] for p in m["passages"] if not p["appoint"]}
    return [{"jour": j, "titre": jour_long(j, j.endswith("-01")), "court": jour_court(j), "auj": j == m["auj"],
             "passe": j < m["auj"], "courses": j in courses,
             **{x: un_repas(m, f"{j}:{x}") for x in calendrier.MOMENTS}} for j in semaine.jours_de(du, nb)]


def bilan(m: dict, liste: list[str]) -> list[dict]:
    """Le résumé d'une période : [{titre, texte, attention}] ; [] si rien n'est prévu."""
    if m["indisponible"]:
        return []
    b = semaine.bilan(m["repas"], liste, m["fiches"])
    if not b["repas"]:
        return []

    def compte(n: int, inconnus: int) -> str:
        return f"{n} repas sur {b['repas']}" + (f", {inconnus} à vérifier" if inconnus else "")

    tous = b["legumes"] == b["repas"]
    return [
        {"titre": "Protéines, 25 g ou plus", "texte": compte(b["proteines"], b["a_verifier"]), "attention": False},
        {"titre": "Légumes", "texte": "à chaque repas" if tous else compte(b["legumes"], b["legumes_inconnus"]),
         "attention": False},
        {"titre": "Poisson", "texte": f"{b['poisson']} fois, dont {b['gras']} gras" if b["poisson"] else "pas prévu",
         "attention": b["poisson"] < b["but"]["poisson"] or b["gras"] < b["but"]["gras"]},
        {"titre": "Légumes secs", "texte": f"{b['legsec']} repas" if b["legsec"] else "pas prévus",
         "attention": b["legsec"] < b["but"]["legsec"]},
    ]


# ── Aujourd'hui ─────────────────────────────────────────────────────────


async def aujourdhui() -> dict:
    m = await lire()
    auj = m["auj"]
    demain = calendrier.ajouter_jours(auj, 1)
    a_table = [un_repas(m, f"{auj}:{x}") for x in calendrier.MOMENTS]
    reste = [r for r in a_table if not r["passe"]]
    en_cours = brouillon.periode(m["repas"])
    dernier = calendrier.dernier_jour({k: r for k, r in m["repas"].items() if not r["brouillon"]}, auj)
    restants = passages.ecart(auj, dernier) + 1 if dernier else 0
    prochain = passages.prochain(m["passages"], auj)
    rade = sum(a["etat"] == reserve.RADE for a in await reserve.charger())
    debut = calendrier.ajouter_jours(dernier, 1) if dernier else auj
    return {
        **m, "titre": jour_long(auj, True).capitalize(), "suivant": reste[0] if reste else None,
        "ensuite": reste[1:], "demain": [un_repas(m, f"{demain}:{x}") for x in calendrier.MOMENTS],
        "suite": {"du": debut, "texte": calendrier.periode(debut, calendrier.ajouter_jours(
            debut, max(1, periodes.duree(m["foyer"], m["passages"], debut) - 1))),
                  "vide": not dernier} if restants <= SUITE_RESTE and not en_cours else None,
        "en_cours": en_cours,
        "prochain": {**await passages.vue(prochain), "jour": jour_long(prochain["date"])} if prochain else None,
        "rade": rade,
        "a_noter": len([x for x in a_noter(m, "", AVIS_JOURS) if x["reste_a_noter"]]),
        "sous_titre": ("Jour de courses" if prochain and prochain["date"] == auj and not prochain["appoint"]
                       else ("Un brouillon t'attend" if en_cours else "La suite est à préparer") if not dernier
                       else "Dernier jour prévu" if dernier == auj else f"Prévu jusqu'à {jour_long(dernier)}"),
    }


# ── Avis ────────────────────────────────────────────────────────────────


def a_noter(m: dict, qui: str, nb_jours: int) -> list[dict]:
    """Plats déjà mangés, du plus récent au plus ancien, avec les avis donnés.
    `reste_a_noter` : `qui` (ou quelqu'un, si vide) n'a encore rien dit de ce plat."""
    noms = {p["id"]: p["nom"] for p in m["foyer"]["personnes"]}
    depuis = calendrier.ajouter_jours(m["auj"], -nb_jours)
    plats, par_repas, rates = avis.par_plat(m["avis"]), avis.par_repas(m["avis"]), avis.non_faits(m["avis"])
    out, vus = [], set()
    for cle in sorted(m["repas"], reverse=True):
        r = m["repas"][cle]
        jour, moment = calendrier.jour_moment(cle)
        if jour < depuis or r["reste_de"] or r["brouillon"] or not horloge.passe(jour, moment):
            continue
        for p in r["plats"]:
            k = semaine.cle_de(p)
            if k in vus or p["nom"] == RESTES:      # le même plat plus tôt : une seule question
                continue
            vus.add(k)
            ici = par_repas.get((cle, k), {})
            connus = {**plats.get(k, {}), **ici}
            attendus = [qui] if qui else list(noms)
            out.append({"cle": cle, "plat": k, "nom": p["nom"], "jour": f"{jour_long(jour)} {moment}",
                        "mien": connus.get(qui, ""), "effet": avis.effet(connus, noms),
                        "autres": [f"{noms[i]} {avis.SYMBOLES[a]}" for i, a in connus.items()
                                   if i in noms and i != qui],
                        "reste_a_noter": (cle, k) not in rates and not any(i in connus for i in attendus)})
    return out


def personne_active(f: dict, session: dict, demande: str = "") -> str:
    """Qui donne son avis : la personne choisie, sinon celle du compte, sinon la première."""
    ids = [p["id"] for p in f["personnes"]]
    if demande in ids:
        return demande
    if session.get("qui") in ids:
        return session["qui"]
    sub = str(session.get("sub") or "")
    return next((p["id"] for p in f["personnes"] if sub and p["sub"] == sub), ids[0])


# ── Préparer la suite ───────────────────────────────────────────────────


async def preparer(du: str | None, nb) -> dict:
    """La période à préparer, présences habituelles comprises (en mémoire seulement)."""
    m = await lire()
    if not du and (b := brouillon.periode(m["repas"])):     # on reprend où on en était
        du, nb = b["du"], nb or b["nb"]
    d, _ = semaine.bornes(du or semaine.debut_libre(m["repas"]), nb)
    d, n = semaine.bornes(d, nb or periodes.duree(m["foyer"], m["passages"], d))
    m["repas"] = dict(m["repas"])
    semaine.initialiser(m["repas"], m["foyer"], d, n)
    m["repas"] = calendrier.propres(m["repas"])
    en_cours = any(m["repas"][k]["brouillon"] and calendrier.prevu(m["repas"][k])
                   for k in semaine.a_venir(m["repas"], semaine.jours_de(d, n)))
    fin = calendrier.ajouter_jours(d, n - 1)
    courses = periodes.jours_courses(m["foyer"], m["passages"], d, n)
    return {**m, "du": d, "nb": n, "fin": fin, "premier": min({d, *courses}),
            "periode": calendrier.periode(d, fin) if n > 1 else jour_long(d, True),
            "liste": semaine.jours_de(d, n), "etapes": ETAPES, "en_brouillon": en_cours,
            "courses": courses}


def explique_courses(p: dict) -> dict:
    """Ce que donnent les jours de courses choisis, et le reste du dimanche."""
    choisis = sorted(p["courses"] - {p["fin"]} or p["courses"])      # le dernier jour : les suivantes
    lignes = [{"jour": jour_long(j), "quoi": "le frais de la suite" if i else
               "tout ce qui se garde, et le frais des premiers jours" if choisis[1:] else "tout pour ces jours-là"}
              for i, j in enumerate(choisis)]
    avant = [jour_long(j) for j in p["liste"] if j < choisis[0]] if choisis else []
    trous = []
    for j in p["liste"]:
        d = passages.delai(choisis, j)
        if d is not None and d > 4:
            trous.append(jour_long(j))
    dimanche = next((j for j in p["liste"] if calendrier.lire_jour(j).weekday() == semaine.DIMANCHE), None)
    gros = None
    if dimanche and calendrier.convives(p["repas"][f"{dimanche}:midi"]):
        cible = semaine.midi_du_reste(p["repas"], p["foyer"], dimanche)
        gros = {"nb": calendrier.convives(p["repas"][f"{dimanche}:midi"]),
                "cible": jour_long(cible[:10]) if cible else "", "apres": bool(cible and cible[:10] > p["fin"])}
    return {"lignes": lignes, "avant": avant, "loin": trous, "gros": gros}
