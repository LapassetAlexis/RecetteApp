"""Corriger une semaine : déplacer ou échanger un repas, retirer un repas
entier, et revenir en arrière (« Annuler » dans le message affiché après une
modification). Rien n'est lu en base ici : tout se fait EN MÉMOIRE, l'appelant
écrit (`shopping.refresh_shopping_and_save`).

Annuler : chaque modification garde l'état d'avant dans `data["annulation"]`,
avec l'empreinte des repas d'après (le « jeton »). On ne revient en arrière que
si les repas ont encore cette empreinte : une modification faite entre-temps,
depuis un autre téléphone par exemple, n'est jamais écrasée."""

import copy
import hashlib
import json

from app.services.planning import nb_jours_periode, per_day_list, plat_accompagnements
from app.services.repas import convives_du_repas, repartir, repas_par_creneau

CLES = ("plats", "off_meals", "nb_jours")
LISTES = ("courses_checked", "courses_masques")


def _creneau(v) -> tuple[int, str] | None:
    if not isinstance(v, dict) or v.get("moment") not in ("midi", "soir"):
        return None
    jour = v.get("jour")
    return (jour, v["moment"]) if type(jour) is int and 1 <= jour <= 7 else None


def _cle(creneau: tuple) -> str:
    return f"{creneau[0]}:{creneau[1]}"


def creneaux(body: dict) -> list[tuple[int, str]]:
    """Créneaux valides d'un déplacement : départ et arrivée."""
    return [c for c in (_creneau(body.get("de")), _creneau(body.get("vers"))) if c]


def deplacer(planning: dict, data: dict, body: dict) -> str | None:
    """Déplace le repas `de` vers le créneau `vers` ; s'il est occupé, les deux
    repas s'échangent. Renvoie un message d'erreur, ou None.

    Un repas garde ses convives, sauf s'il avait simplement ceux de son jour :
    il prend alors ceux du jour d'arrivée. Les restes liés à un repas déplacé
    le suivent (`reste_de`)."""
    de, vers = _creneau(body.get("de")), _creneau(body.get("vers"))
    if not de or not vers or de == vers:
        return "Choisis un autre créneau"
    plats = data.setdefault("plats", [])
    repas, jours = repas_par_creneau(plats), per_day_list(planning, data)
    if de not in repas:
        return "Ce repas n'est plus au planning"
    data["nb_jours"] = nb_jours_periode(data)   # vider le dernier jour ne raccourcit pas la semaine
    for source, cible in ((de, vers), (vers, de)):
        meal = repas.get(source, [])
        for p in meal:
            p["jour"], p["moment"] = cible
        if meal and convives_du_repas(meal) == jours[source[0] - 1]:
            repartir(meal, jours[cible[0] - 1])
    liens = {_cle(de): _cle(vers), _cle(vers): _cle(de)}
    for p in plats:
        if p.get("reste_de") in liens:
            p["reste_de"] = liens[p["reste_de"]]
    plats.sort(key=lambda p: (p.get("jour", 0), p.get("moment") != "midi"))
    data["nb_jours"] = nb_jours_periode(data)
    if "off_meals" in data:
        data["off_meals"] = [o for o in data["off_meals"] or [] if o != _cle(vers)]
    return None


def vider(data: dict, slots: list[dict]) -> str | None:
    """Retire tout le repas de chaque créneau : la case redevient libre."""
    vises = {(s["jour"], s["moment"]) for s in slots}
    if vises - set(repas_par_creneau(data.get("plats") or [])):
        return "Repas non trouvé dans le planning"
    data["nb_jours"] = nb_jours_periode(data)
    data["plats"] = [p for p in data["plats"] if (p.get("jour"), p.get("moment")) not in vises]
    return None


def empreinte(data: dict) -> str:
    """Résumé des repas d'un planning : ce qui est prévu, quand, pour combien.
    Les détails relus dans la fiche (étiquettes, photo…) n'y entrent pas."""
    vue = [[p.get(k) for k in ("jour", "moment", "nom_recette", "notion_id", "persons", "parts", "unites", "reste_de")]
           + [[a.get("nom_recette"), bool(a.get("entree"))] for a in plat_accompagnements(p)]
           for p in data.get("plats") or []]
    texte = json.dumps([vue, sorted(data.get("off_meals") or [])], ensure_ascii=False)
    return hashlib.sha256(texte.encode()).hexdigest()[:16]


def photo(data: dict) -> dict:
    """État des repas et des coches avant une modification."""
    return copy.deepcopy({k: data[k] for k in CLES + LISTES if k in data})


def retenir(data: dict, avant: dict) -> str:
    """Garde l'état d'avant (une seule modification en arrière) ; renvoie le jeton.
    Pour les courses, seulement ce que la modification a fait perdre."""
    jeton = empreinte(data)
    data["annulation"] = {"jeton": jeton, **{k: avant[k] for k in CLES if k in avant},
                          **{k: [c for c in avant.get(k) or [] if c not in (data.get(k) or [])] for k in LISTES}}
    return jeton


def annuler(data: dict, jeton) -> str | None:
    """Remet les repas d'avant la dernière modification."""
    avant = data.get("annulation") or {}
    if not jeton or avant.get("jeton") != jeton or empreinte(data) != jeton:
        return "La semaine a changé depuis : rien n'a été annulé."
    for k in CLES:
        data.pop(k, None)
        if k in avant:
            data[k] = avant[k]
    for k in LISTES:
        if avant.get(k):
            data[k] = sorted({*(data.get(k) or []), *avant[k]})
    del data["annulation"]
    return None
