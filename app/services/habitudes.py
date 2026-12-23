"""« Mes habitudes » : les plats qui reviennent, calculés depuis les plannings
validés, complétés par quelques assemblages de départ et par les réglages du
foyer (`app_prefs["habitudes"]`). Fonctions pures, sauf `charger` et `regler`.

Une habitude = un plat et un moment (midi ou soir). Les repas saisis en texte
libre comptent comme les autres (« Soupe », « Restes », « croq monsieur »).

Réglages : {"soupe": bool, "restes": bool, "plats": {"clé|moment": {nom,
moment, accompagnements [noms] | null, masque, ajoute}}}. Une ancienne version
de l'app ignore cette clé et la conserve."""

from datetime import date, timedelta

from app.deps import db
from app.services import store
from app.services.planning import plat_accompagnements
from app.services.profils import RESTES, SOUPE, Catalogue, cle, famille, moitie
from app.services.repas import repas_par_creneau

MOMENTS = ("midi", "soir")
CLE_SOUPE = cle(SOUPE)
SEUIL = 2                   # fois à partir desquelles un plat est une habitude
_PLANNINGS_MAX = 200
_PLATS_MAX, _NOM_MAX, _ACCS_MAX = 200, 120, 4

# Assemblages de départ (validés par Alexis) : (plat, moment, légumes au choix,
# féculents au choix, accompagnements fixes).
_VERTS, _PDT = ("Haricots verts", "Brocolis", "Carottes"), ("Pommes de terre", "Riz")
ASSEMBLAGES = (
    ("Cuisse de poulet", "midi", _VERTS, _PDT, ()),
    ("Poulet rôti", "midi", ("Haricots verts", "Salade verte"), ("Pommes de terre",), ()),
    ("Filet de saumon", "midi", ("Haricots verts", "Épinards"), ("Riz",), ()),
    ("Steak de bœuf", "midi", ("Haricots verts", "Ratatouille"), ("Pommes de terre", "Semoule"), ()),
    ("Côte de porc", "midi", ("Ratatouille", "Carottes"), ("Semoule", "Pommes de terre"), ()),
    ("Steak haché", "midi", ("Ratatouille", "Haricots verts"), ("Pâtes", "Semoule"), ()),
    ("Sardines", "soir", (), (), ("Œufs",)),
    ("Croque-monsieur", "soir", (), (), ()),
    ("Jambon", "soir", (), (), ("Comté", "Pain complet")),
)


def reglages_lus(prefs: dict) -> dict:
    """Réglages normalisés, quelle que soit la valeur stockée."""
    brut = prefs.get("habitudes")
    brut = brut if isinstance(brut, dict) else {}
    plats = brut.get("plats")
    return {"soupe": brut.get("soupe") is not False, "restes": brut.get("restes") is not False,
            "plats": {k: v for k, v in plats.items() if isinstance(v, dict) and v.get("nom")
                      and v.get("moment") in MOMENTS} if isinstance(plats, dict) else {}}


def _cuissons(plats: list[dict], debut: date) -> list[tuple]:
    """Repas d'un planning, un par cuisson : (clé, nom, id, moment, jour, date,
    accompagnements). Des midis consécutifs au même plat comptent une fois ;
    l'entrée (soupe) compte comme un plat du soir."""
    vus: dict[tuple, int] = {}
    out = []
    for (jour, moment), repas in sorted(repas_par_creneau(plats).items(), key=lambda kv: (kv[0][0], kv[0][1])):
        accs = plat_accompagnements(repas[0])
        cotes = tuple(a["nom_recette"] for a in accs if not a.get("entree"))
        elements = [(p, cotes) for p in repas] + [(a, ()) for a in accs if a.get("entree")]
        for p, cote in elements:
            nom = str(p.get("nom_recette") or "")
            k = RESTES if p.get("reste_de") else cle(nom)
            if not k:
                continue
            suite = moment == "midi" and vus.get((k, moment)) == jour - 1
            deja = vus.get((k, moment)) == jour
            vus[(k, moment)] = jour
            if not suite and not deja:
                out.append((k, nom, p.get("notion_id") or "", moment, jour, debut + timedelta(days=jour - 1), cote))
    return out


def _nouvelle(k: str, moment: str, nom: str) -> dict:
    return {"cle": k, "moment": moment, "nom": nom, "fois": 0, "dernier": "", "premier": "", "debuts": 0,
            "moities": {}, "masque": False, "ajoute": False, "depart": False,
            "accompagnements": [], "legumes": (), "feculents": (), "fixe": False}


def calculer(plannings: list[dict], catalogue: Catalogue, avant: date) -> dict[tuple[str, str], dict]:
    """{(clé, moment): habitude} des plats mangés avant le `avant` dans les
    plannings validés : `fois`, `dernier` (AAAA-MM-JJ), `debuts` (fois où il
    ouvrait la période), `moities` (fois par moitié de l'année),
    accompagnements les plus fréquents."""
    out: dict[tuple[str, str], dict] = {}
    for p in plannings:
        try:
            debut = date.fromisoformat(str(p.get("week_start") or ""))
            repas = _cuissons(store.load(p.get("data_json")).get("plats") or [], debut)
        except (ValueError, TypeError, AttributeError, KeyError):
            continue   # planning illisible : ignoré, comme ailleurs
        premiers = {m: min((r[4] for r in repas if r[3] == m), default=0) for m in MOMENTS}
        for _k, nom, rid, moment, jour, jour_date, cotes in repas:
            if jour_date >= avant:
                continue
            plat = catalogue.trouver(nom, rid)
            k = RESTES if famille(nom) == RESTES else plat["cle"]
            h = out.setdefault((k, moment), {**_nouvelle(k, moment, RESTES if k == RESTES else plat["nom"]),
                                             "cotes": {}})
            h["fois"] += 1
            h["premier"] = min(h["premier"] or "9999", jour_date.isoformat())
            h["dernier"] = max(h["dernier"], jour_date.isoformat())
            h["debuts"] += jour == premiers[moment]
            h["moities"][moitie(jour_date)] = h["moities"].get(moitie(jour_date), 0) + 1
            for c in cotes:
                h["cotes"][c] = h["cotes"].get(c, 0) + 1
    for h in out.values():
        cotes = h.pop("cotes")
        h["accompagnements"] = [c for c, n in sorted(cotes.items(), key=lambda kv: (-kv[1], kv[0]))
                                if 2 * n >= h["fois"]][:3]
    return out


def completer(calculees: dict[tuple[str, str], dict], reglages: dict, catalogue: Catalogue) -> list[dict]:
    """Habitudes calculées + assemblages de départ + réglages du foyer, les plus
    fréquentes d'abord. `legumes` / `feculents` : garnitures au choix ;
    `fixe` : accompagnements choisis à la main (ou de l'assemblage)."""
    tout = {k: dict(h) for k, h in calculees.items()}

    def _vide(k: str, moment: str, nom: str) -> dict:
        return tout.setdefault((k, moment), _nouvelle(k, moment, nom))

    for nom, moment, legumes, feculents, cotes in ASSEMBLAGES:
        plat = catalogue.trouver(nom)
        h = _vide(plat["cle"], moment, plat["nom"])
        h.update(depart=True, legumes=legumes, feculents=feculents)
        if cotes and not h["accompagnements"]:
            h.update(accompagnements=list(cotes), fixe=True)
    for r in reglages["plats"].values():
        plat = catalogue.trouver(r["nom"])
        h = _vide(plat["cle"], r["moment"], plat["nom"])
        h.update(masque=bool(r.get("masque")), ajoute=bool(r.get("ajoute")))
        if isinstance(r.get("accompagnements"), list):
            h.update(accompagnements=[str(a) for a in r["accompagnements"]], fixe=True)
    return sorted(tout.values(), key=lambda h: (-h["fois"], h["nom"].lower(), h["moment"]))


def est_habitude(h: dict) -> bool:
    return h["fois"] >= SEUIL or h["depart"] or h["ajoute"]


def de_routine(h: dict) -> bool:
    """« Soupe » et « Restes » : réglés à part, jamais proposés comme plat."""
    return h["cle"] in (RESTES, CLE_SOUPE)


# ── Lecture et réglages (base locale) ───────────────────────────────────


async def charger(catalogue: Catalogue, avant: date) -> tuple[list[dict], dict]:
    """(habitudes, réglages) du foyer, calculées sur les plannings validés."""
    reglages = reglages_lus(await db.get_app_prefs())
    plannings = await db.list_plannings(limit=_PLANNINGS_MAX)
    return completer(calculer(plannings, catalogue, avant), reglages, catalogue), reglages


def appliquer(reglages: dict, body: dict) -> str | None:
    """Applique une modification de la page « Mes habitudes » aux `reglages`
    (en place). Corps : {"soupe": bool} et / ou {"restes": bool}, ou un plat
    {nom, moment[, accompagnements, masque, ajoute, retirer]}. Renvoie un
    message d'erreur, ou None."""
    bascules = [k for k in ("soupe", "restes") if type(body.get(k)) is bool]
    for k in bascules:
        reglages[k] = body[k]
    if bascules and "nom" not in body:
        return None
    nom = " ".join(str(body.get("nom") or "").split())[:_NOM_MAX]
    moment = body.get("moment")
    if not cle(nom) or moment not in MOMENTS:
        return "Donne un nom de plat et un moment (midi ou soir)."
    cotes = body.get("accompagnements")
    if cotes is not None and not (isinstance(cotes, list) and all(isinstance(c, str) for c in cotes)):
        return "Accompagnements invalides."
    k = f"{cle(nom)}|{moment}"
    if body.get("retirer") is True:
        reglages["plats"].pop(k, None)
        return None
    if k not in reglages["plats"] and len(reglages["plats"]) >= _PLATS_MAX:
        return "Trop de plats réglés à la main."
    r = reglages["plats"].setdefault(k, {"nom": nom, "moment": moment, "masque": False, "ajoute": False,
                                         "accompagnements": None})
    for champ in ("masque", "ajoute"):
        if type(body.get(champ)) is bool:
            r[champ] = body[champ]
    if "accompagnements" in body:
        propres = [" ".join(c.split())[:_NOM_MAX] for c in cotes or []]
        r["accompagnements"] = [c for c in propres if c][:_ACCS_MAX] if cotes is not None else None
    return None


async def regler(body: dict) -> str | None:
    """Enregistre une modification, sans toucher aux autres réglages du foyer."""
    async with store.prefs_lock():
        prefs = await db.get_app_prefs()
        reglages = reglages_lus(prefs)
        erreur = appliquer(reglages, body)
        if not erreur:
            prefs["habitudes"] = reglages
            await db.save_app_prefs(prefs)
        return erreur


def en_clair(h: dict) -> dict:
    """Habitude telle que la page l'affiche."""
    dernier = date.fromisoformat(h["dernier"]) if h["dernier"] else None
    return {**{k: h[k] for k in ("cle", "nom", "moment", "fois", "masque", "ajoute", "depart", "accompagnements")},
            "legumes": [] if h["fixe"] else list(h["legumes"]),
            "feculents": [] if h["fixe"] else list(h["feculents"]),
            "dernier": f"{dernier.day:02d}/{dernier.month:02d}" if dernier else ""}
