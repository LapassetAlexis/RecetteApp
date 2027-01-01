"""Les plats du livre tels que le moteur les lit : temps, contenu de l'assiette,
protéines sûres, garde des ingrédients. Et l'assiette dessinée de chaque plat."""

import math
import re
import zlib

from app.deps import db, notion
from app.nutrition import _norm
from app.services import aliments, avis, corrections, saisons, sous_recettes
from app.services.avis import etoiles
from app.services.profils import Catalogue, famille
from app.services.profils import profil as profil_plat
from app.services.proteines import par_part
from app.services.recettes import cached_ingredients, detail_base_servings


def _present(c: dict, groupe: str, seuil: int) -> bool:
    return c["groupes"].get(groupe, 0) >= seuil or groupe in c["sans_poids"]


def fiche(p: dict, recette: dict, cached: dict | None, cache: dict, duree: int, prot: dict) -> dict:
    """Une fiche du moteur. `p` : profil (`profils.profil`)."""
    ings = cached_ingredients(cached)
    if any(sous_recettes.lien(i) for i in ings):
        ings = sous_recettes.developper(ings, cache, chemin=(recette["id"],))
    parts = detail_base_servings(cached, recette)
    c = aliments.contenu(ings, parts)
    gras = _present(c, "poisson_gras", 50)
    return {
        **{k: p[k] for k in ("cle", "nom", "bases", "piece", "legume", "garniture", "soupe", "plaisir", "genre",
                             "simple", "reste", "lot", "repas", "moment", "saisons", "four", "du_reste")},
        "id": p["notion_id"], "nature": p["nature"], "duree": duree, "nb_ingredients": len(ings), "vide": not ings,
        "legumes": c["legumes"], "groupes": c["groupes"], "garde": c["garde"] if ings else aliments.SEC,
        "proteines": aliments.proteines_sures(prot, c), "gras": gras,
        "poisson": gras or _present(c, "poisson", 50) or (not ings and "Poisson" in p["bases"]),
        "legsec": _present(c, "legsec", 30), "etoiles": etoiles(recette.get("note")),
        "noms_ingredients": " ".join(_norm(i["nom"]) for i in ings),
        "mois": saisons.mois_du_plat(recette["nom"], ings, parts, p["froid"], p["saisons"]),
        "couleurs": couleurs(p, ings),
    }


_CHAMPS = ("id", "nom", "base", "tags", "nature", "repas", "moment", "etat", "note", "base_servings")
_lues: tuple[int, dict[str, dict]] | None = None        # (empreinte de ce qui a servi, fiches)


async def charger() -> dict[str, dict]:
    """{notion_id: fiche} de tout le livre. Les fiches sont calculées une fois,
    puis gardées tant que ni Notion, ni le cache local, ni une correction ne
    change : à lire seulement."""
    global _lues
    recettes = await notion.livre()
    cache = await corrections.lignes()
    # Seulement les champs lus : d'autres écrans en ajoutent aux mêmes recettes.
    empreinte = hash((repr([[r.get(c) for c in _CHAMPS] for r in recettes]), repr(cache)))
    if _lues is None or _lues[0] != empreinte:
        _lues = empreinte, _calculer(recettes, cache)
    return dict(_lues[1])


def _calculer(recettes: list[dict], cache: dict[str, dict]) -> dict[str, dict]:
    durees = sous_recettes.durees_totales(
        {k: int(c["cuisson_minutes"]) for k, c in cache.items() if (c.get("cuisson_minutes") or 0) > 0}, cache)
    noms = {k: " ".join(i["nom"] for i in cached_ingredients(c)).lower() for k, c in cache.items()}
    livre = Catalogue(recettes, noms, durees)
    return {r["id"]: fiche(livre.par_id(r["id"]), r, cache.get(r["id"]), cache, durees.get(r["id"], 0),
                           par_part(r, cache)) for r in recettes}


def proteines_de(recette: dict, cache: dict, prot: dict | None = None) -> float | None:
    """Protéines par part si elles sont sûres ; None : « à vérifier »."""
    cached = cache.get(recette["id"])
    ings = cached_ingredients(cached)
    if any(sous_recettes.lien(i) for i in ings):
        ings = sous_recettes.developper(ings, cache, chemin=(recette["id"],))
    return aliments.proteines_sures(prot or par_part(recette, cache),
                                    aliments.contenu(ings, detail_base_servings(cached, recette)))


async def annoter_livre(recettes: list[dict], cache: dict) -> None:
    """Pour la liste des recettes : protéines sûres seulement, et les avis du
    foyer (à défaut, les anciennes étoiles) pour trier « Mieux notées »."""
    donnes = avis.par_plat(await db.lire_avis())
    points = {avis.ADORE: 3, avis.CA_VA: 1, avis.NON: -4}
    for r in recettes:
        r["proteines"] = {**r["proteines"], "fiable": proteines_de(r, cache, r["proteines"]) is not None}
        siens = list(donnes.get(r["id"], {}).values())
        r["signes_avis"] = " ".join(avis.SYMBOLES[a] for a in siens)
        r["rang_avis"] = 10 + sum(points[a] for a in siens) if siens else etoiles(r.get("note"))


def garnitures(fiches: dict[str, dict]) -> list[dict]:
    """Légumes à servir à côté : briques, ou recettes faites seulement de légumes."""
    return [f for f in fiches.values() if f["legume"] and not f["bases"] and not f["soupe"] and not f["vide"]
            and (f["garniture"] or f["nature"] == "Ingrédient") and (f["legumes"] or 0) >= aliments.LEGUMES_MIN]


def libre(nom: str) -> dict:
    """Fiche d'un plat écrit à la main : on n'en sait que le nom."""
    p = profil_plat(famille(nom) or nom)
    return {"id": "", "cle": p["cle"], "nom": nom, "duree": 0, "proteines": None, "couleurs": couleurs(p, []),
            "soupe": p["soupe"], "reste": p["reste"], "garde": aliments.SEC}


# ── L'assiette dessinée : légumes à gauche, protéines et féculent à droite ──

_VERT, _ORANGE = "#4d8a3d", "#e07b28"
_LEGUMES = (("carotte|potiron|potimarron|butternut|courge |courges", _ORANGE), ("tomate|poivron", "#c8452e"),
            ("betterave|chou rouge", "#96386a"), ("aubergine", "#5b3a63"), ("champignon", "#b08d62"),
            ("chou-fleur|endive|navet|celeri|fenouil", "#cfd3a4"), ("poireau|courgette|concombre", "#8db35a"))
_PROTEINES = (("saumon|truite", "#ee8f68"), ("oeuf|omelette", "#f0bd3c"), ("jambon|lardon|bacon", "#e79a94"),
              ("poisson|colin|cabillaud|thon|sardine|crevette", "#d9cdb8"), ("lentille|pois chiche|haricots? rouge",
              "#8a5a2c"), ("poulet|dinde", "#d39a5d"), ("tofu|feta|mozza|chevre|fromage", "#f0e2bd"))
_FECULENTS = (("pomme de terre|pommes de terre|frite|gratin", "#edcf7c"), ("riz", "#efe6c8"),
              ("quinoa|boulgour|complet|sarrasin", "#c9a46a"), ("pain|tartine|croque|burger|pizza|tarte|quiche",
              "#d9a860"), ("semoule|couscous", "#efd98f"))


def _couleur(table: tuple, texte: str, defaut: str) -> str:
    return next((c for rx, c in table if re.search(rx, texte)), defaut)


def couleurs(p: dict, ingredients: list[dict]) -> list[str]:
    texte = _norm(p["nom"]) + " " + " ".join(_norm(i["nom"]) for i in ingredients)
    viande = "#7a4030" if "Viande" in p["bases"] else "#e2a93a"
    return [_couleur(_LEGUMES, texte, _VERT), _couleur(_PROTEINES, texte, viande),
            _couleur(_FECULENTS, texte, "#e9c66b")]


def assiette(plat: dict | None, taille: int = 84) -> str:
    """SVG décoratif, toujours le même pour un même plat (caché des lecteurs d'écran)."""
    plat = plat or {}
    teintes = plat.get("couleurs") or [_VERT, "#d39a5d", "#e9c66b"]
    etat = zlib.crc32(str(plat.get("cle") or plat.get("nom") or "").encode())

    def hasard() -> float:
        nonlocal etat
        etat = (etat * 1103515245 + 12345) & 0x7FFFFFFF
        return etat / 0x7FFFFFFF

    def point(a: float, b: float, r: float) -> tuple[float, float]:
        t, d = math.radians(a + (b - a) * hasard()), 5 + r * math.sqrt(hasard())
        return round(50 + d * math.cos(t), 1), round(50 + d * math.sin(t), 1)

    dessin = []
    if plat.get("soupe"):
        dessin.append(f'<circle cx="50" cy="50" r="32" fill="{teintes[0]}"/>'
                      '<path d="M32 48c8-12 24-10 30 0s-10 16-18 8" fill="none"'
                      ' stroke="#fff3d6" stroke-width="3.5" stroke-linecap="round"/>')
        for _ in range(10):
            x, y = point(0, 360, 21)
            dessin.append(f'<circle cx="{x}" cy="{y}" r="1.5" fill="{_VERT if teintes[0] != _VERT else "#e4f0df"}"/>')
    else:
        for _ in range(30):
            x, y = point(98, 262, 26)
            dessin.append(f'<circle cx="{x}" cy="{y}" r="{3.4 + hasard() * 2.4:.1f}" fill="{teintes[0]}"'
                          ' stroke="#000" stroke-opacity=".16" stroke-width=".8"/>')
        for _ in range(38):
            x, y = point(12, 82, 27)
            dessin.append(f'<ellipse cx="{x}" cy="{y}" rx="3" ry="1.7" fill="{teintes[2]}" stroke="#5a3c00"'
                          f' stroke-opacity=".3" stroke-width=".6" transform="rotate({int(hasard() * 180)} {x} {y})"/>')
        dessin.append(f'<path d="M54 46c-2-14 6-25 17-22 11 2 14 14 8 20-6 5-20 8-25 2z" fill="{teintes[1]}"'
                      ' stroke="#000" stroke-opacity=".25" stroke-width="1.4"/><path d="M61 40c1-6 5-10 10-10"'
                      ' fill="none" stroke="#fff" stroke-opacity=".6" stroke-width="2.4" stroke-linecap="round"/>')
    return (f'<svg class="ass" width="{taille}" height="{taille}" viewBox="0 0 100 100" aria-hidden="true">'
            '<circle cx="50" cy="51.5" r="47" fill="#35203a" fill-opacity=".18"/><circle cx="50" cy="49.5" r="47"'
            ' fill="#fff" stroke="#d8cbb0" stroke-width="1.2"/><circle cx="50" cy="49.5" r="36" fill="#fbf8f0"'
            f' stroke="#e8dec8"/>{"".join(dessin)}</svg>')
