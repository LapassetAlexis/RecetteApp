"""Propositions de repas d'une semaine réelle : lecture du catalogue, des
habitudes et de la grille (constructeur ou planning), appel de la fonction pure
`propositions.proposer`, mise en forme pour l'écran ; puis « Garder » et son
annulation sur un planning enregistré. Proposer n'écrit jamais rien."""

import json
from datetime import date, timedelta

from app.deps import db, notion
from app.services import sous_recettes, unites
from app.services.habitudes import charger
from app.services.planning import (
    nb_jours_periode,
    parse_week_start,
    per_day_list,
    plat_accompagnements,
)
from app.services.planning_builder import parse_builder_meals
from app.services.planning_construire import plats_from_cases
from app.services.profils import SOUPE, Catalogue
from app.services.propositions import cle_plat, decrire, proposer
from app.services.proteines import par_part
from app.services.repas import repas_par_creneau
from app.services.restes import lien, nom_restes
from app.services.shopping import refresh_shopping_and_save


async def lire_catalogue() -> tuple[Catalogue, dict[str, dict]]:
    """(catalogue, cache local) : recettes Notion et leurs ingrédients connus."""
    recettes = await notion.get_all_recipes()
    cache = await db.get_all_enriched()
    durees = sous_recettes.durees_totales(await db.get_all_enriched_durations(), cache)
    proteines = {r["id"]: v["g"] if v["fiable"] else None for r in recettes for v in (par_part(r, cache),)}
    return Catalogue(recettes, await db.get_all_enriched_ingredients(), durees, proteines), cache


# ── Grille → cases ──────────────────────────────────────────────────────


def cases_de_grille(meals: list, nb_jours: int, debut: date, aujourdhui: date, catalogue: Catalogue) -> list[dict]:
    """Cases du constructeur : une par repas cuisiné (les midis d'un groupe en
    forment une seule, sur son premier jour), absences et jours hors période
    exclus. Les jours passés gardent leur repas mais ne reçoivent rien."""
    actives = [c for c in parse_builder_meals(json.dumps(meals)) if c["persons"] > 0 and c["jour"] <= nb_jours]
    groupes: dict[tuple, list[dict]] = {}
    for c in sorted(actives, key=lambda c: (c["jour"], c["moment"])):
        groupes.setdefault((c["moment"], c["group"] if c["moment"] == "midi" else c["jour"]), []).append(c)
    contenus = []
    for (moment, _g), membres in groupes.items():
        plein = next((c for c in membres if c["main"]), None)
        plats = [{**it, "nom_recette": it["nom"]} for it in [plein["main"], *plein["autres"]]] if plein else []
        cotes = [{**a, "nom_recette": a["nom"]} for a in plein["accompagnements"]] if plein else []
        contenus.append((moment, [c["jour"] for c in membres], plats, cotes))
    return _cases(contenus, debut, aujourdhui, catalogue)


def cases_de_planning(data: dict, debut: date, aujourdhui: date, catalogue: Catalogue) -> list[dict]:
    """Cases d'un planning enregistré : des midis consécutifs au même plat en
    forment une seule, chaque case vide est proposée séparément."""
    repas, off = repas_par_creneau(data.get("plats") or []), set(data.get("off_meals") or [])
    contenus: list[tuple] = []
    for moment in ("midi", "soir"):
        avant = None
        for j in range(1, nb_jours_periode(data) + 1):
            plats = repas.get((j, moment), [])
            noms = [p.get("nom_recette") for p in plats]
            if plats and moment == "midi" and noms == avant:
                contenus[-1][1].append(j)
            elif plats or f"{j}:{moment}" not in off:
                contenus.append((moment, [j], plats, plat_accompagnements(plats[0]) if plats else []))
            avant = noms or None
    return _cases(contenus, debut, aujourdhui, catalogue)


def _cases(contenus: list[tuple], debut: date, aujourdhui: date, catalogue: Catalogue) -> list[dict]:
    jours_de = {(j, m): plats for m, jours, plats, _c in contenus for j in jours}

    def _profil(p: dict) -> dict:
        return catalogue.trouver(p.get("nom_recette") or "", p.get("notion_id") or "")

    cases = []
    for moment, jours, plats, cotes in contenus:
        repas = None
        if plats:
            reste_de = plats[0].get("reste_de") or ""
            source = jours_de.get(lien(reste_de)) or [] if reste_de else plats
            repas = decrire([_profil(p) for p in source or plats], [_profil(a) for a in cotes if not a.get("entree")],
                            next((_profil(a) for a in cotes if a.get("entree")), None), reste_de)
        jour = debut + timedelta(days=jours[0] - 1)
        cases.append({"cle": f"{jours[0]}:{moment}", "moment": moment, "jours": jours, "date": jour,
                      "repas": repas, "proposer": jour >= aujourdhui})
    return sorted(cases, key=lambda c: (c["jours"][0], c["moment"]))


# ── Mise en forme ───────────────────────────────────────────────────────


def _item(p: dict, cache: dict) -> dict:
    """Profil → item du constructeur {notion_id, nom, nature, libre[, unite]}."""
    it = {"notion_id": p["notion_id"], "nom": p["nom"], "nature": p["nature"], "libre": not p["notion_id"]}
    unite, _parts = unites.rendement(cache.get(p["notion_id"]))
    return {**it, "unite": unite} if unite else it


def _proteines(plats: list[dict], cotes: list[dict], cache: dict) -> str:
    """« 61 g prot. » par part ; « ~ » si un élément est inconnu ou douteux ;
    vide si le plat lui-même est inconnu."""
    des_plats = [par_part({"id": p["notion_id"]}, cache) for p in plats]
    des_cotes = [par_part({"id": p["notion_id"]}, cache) for p in cotes]
    if not des_plats or any(v["g"] is None for v in des_plats):
        return ""
    total = sum(v["g"] for v in des_plats) / len(des_plats) + sum(v["g"] or 0 for v in des_cotes)
    return f"{'' if all(v['fiable'] for v in [*des_plats, *des_cotes]) else '~'}{round(total)} g prot."


def en_clair(cle: str, repas: dict, cases: dict[str, dict], cache: dict) -> dict:
    """Proposition prête à afficher et à garder telle quelle."""
    entree = [{**_item(repas["entree"], cache), "entree": True}] if repas["entree"] else []
    if repas["reste_de"]:
        main = {"notion_id": "", "nom": nom_restes([p["nom"] for p in repas["plats"]]), "nature": "Restes",
                "libre": False, "reste_de": repas["reste_de"]}
    else:
        main = _item(repas["plats"][0], cache)
    cotes = [_item(a, cache) for a in repas["accompagnements"]]
    manges = [*repas["accompagnements"], *repas.get("cotes_source", []), *([repas["entree"]] if entree else [])]
    # Un nom par plat, avec sa fiche : chacun ouvre la sienne.
    noms = [{"nom": "Soupe" if x["nom"] == SOUPE else x["nom"], "notion_id": x["notion_id"]}
            for x in (*entree, main, *cotes)]
    return {"id": repas["id"], "plat": cle_plat(repas["id"]), "jours": cases[cle]["jours"], "avec": repas["avec"],
            "tour": repas["tour"], "main": main, "accompagnements": entree + cotes, "noms": noms,
            "texte": " · ".join(n["nom"] for n in noms),
            "proteines": _proteines(repas["plats"], manges, cache)}


async def proposer_semaine(body: dict, aujourdhui: date) -> dict:
    """{"propositions": {clé: proposition}, "soupe": item} pour la grille du
    constructeur ({week_start, nb_jours, meals}) ou un planning enregistré
    ({planning_id}), ou {"error"}. `affichees` et `vues` : cf. `proposer`."""
    planning = None
    if body.get("planning_id") is not None:
        pid = body["planning_id"]
        planning = await db.get_planning_with_recipes(pid) if type(pid) is int else None
        if not planning:
            return {"error": "Planning introuvable"}
    debut = parse_week_start(planning["week_start"] if planning else body.get("week_start"))
    if not debut:
        return {"error": "Date de début invalide"}
    debut = date.fromisoformat(debut)
    catalogue, cache = await lire_catalogue()
    if planning:
        cases = cases_de_planning(json.loads(planning["data_json"]), debut, aujourdhui, catalogue)
    else:
        nb, meals = body.get("nb_jours"), body.get("meals")
        cases = cases_de_grille(meals if isinstance(meals, list) else [],
                                nb if type(nb) is int and 1 <= nb <= 7 else 7, debut, aujourdhui, catalogue)
    habitudes, reglages = await charger(catalogue, debut)
    affichees, vues = body.get("affichees"), body.get("vues")
    out = proposer(cases, habitudes, catalogue, reglages,
                   {k: str(v) for k, v in affichees.items()} if isinstance(affichees, dict) else None,
                   {k: [str(x) for x in v] for k, v in vues.items() if isinstance(v, list)}
                   if isinstance(vues, dict) else None)
    par_cle = {c["cle"]: c for c in cases}
    soupe = _item(catalogue.trouver(SOUPE), cache)
    return {"propositions": {k: en_clair(k, r, par_cle, cache) for k, r in out.items()},
            "soupe": {**soupe, "entree": True}}


# ── « Garder » sur un planning enregistré, et annulation ────────────────


def _noms(plats: list[dict]) -> list[str]:
    return [n for p in plats for n in (p["nom_recette"], *(a["nom_recette"] for a in plat_accompagnements(p)))]


async def garder(planning_id: int, body: dict) -> dict:
    """Pose des repas dans des cases VIDES du planning, en une écriture : tout
    ou rien. Corps : {"repas": [{jour, moment, main, accompagnements}],
    "annuler": bool}. Avec `annuler`, retire ces mêmes repas s'ils n'ont pas
    changé depuis. Réponse standard des repas, ou {"error"}."""
    brut = body.get("repas")
    cases = parse_builder_meals(json.dumps([{**c, "persons": 1, "group": c.get("jour")} for c in brut
                                            if isinstance(c, dict)])) if isinstance(brut, list) else []
    creneaux = [(c["jour"], c["moment"]) for c in cases]
    if not cases or len(cases) != len(brut) or len(set(creneaux)) != len(cases) or not all(c["main"] for c in cases):
        return {"error": "Paramètres invalides (repas : jour 1-7, moment midi|soir, main)"}
    by_id = {r["id"]: r for r in await notion.get_all_recipes()}

    def mutate(planning: dict, data: dict) -> str | None:
        plats = data.setdefault("plats", [])
        poses = repas_par_creneau(plats)
        if body.get("annuler") is True:
            for c in cases:
                attendu = [c["main"]["nom"], *(a["nom"] for a in c["accompagnements"])]
                if _noms(poses.get((c["jour"], c["moment"]), [])) != attendu:
                    return "Un de ces repas a changé depuis : rien n'est annulé."
            data["plats"] = [p for p in plats if (p.get("jour"), p.get("moment")) not in creneaux]
            return None
        if any(k in poses for k in creneaux):
            return "Une de ces cases est déjà remplie : recharge la page."
        off = set(data.get("off_meals") or [])
        if any(f"{j}:{m}" in off or j > nb_jours_periode(data) for j, m in creneaux):
            return "Une de ces cases n'est pas dans la période du planning."
        convives = per_day_list(planning, data)
        plats.extend(plats_from_cases([{**c, "persons": convives[c["jour"] - 1] or 1} for c in cases], by_id))
        plats.sort(key=lambda p: (p.get("jour", 0), p.get("moment") != "midi"))
        return None

    return await refresh_shopping_and_save(planning_id, mutate)
