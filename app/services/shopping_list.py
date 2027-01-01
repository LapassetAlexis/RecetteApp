"""Liste de courses partagée d'un planning : clés d'article, rangement par
rayon, coches, articles ajoutés à la main, articles masqués, placard du foyer,
vue affichable. Les écritures passent par
`store.update_planning` (verrou du planning)."""

import json
import re
import zlib

from app.categories import RAYON_ORDER, categorize, group_by_rayon
from app.services import store
from app.services.courses_lignes import cles_du_groupe, regrouper
from app.services.courses_repas import est_passe, repas_libres
from app.services.placard import get_placard
from app.services.semaines import jour_en_cours
from app.text_utils import (
    _normalize_form,
    _parse_qty,
    _unit_info,
    merge_ingredients,
    parse_ingredient_line,
    round_for_shopping,
)

# ── Liste partagée : clés d'article, coches, articles manuels, placard ──
#
# Clés stockées dans planning_data (toutes optionnelles, repli sur vide) :
#   courses_checked : clés cochées. Une ancienne coche « nom seul » (sans « | »)
#                     coche toutes les lignes de ce nom (lecture tolérante) ;
#   courses_lots    : {clé: numéro du geste qui l'a cochée} (cf. `apply_check`) ;
#   courses_extra   : articles ajoutés à la main [{nom, quantite, unite, rayon, key}] ;
#   courses_masques : clés des articles de recette masqués (« Je l'ai déjà »).
# Le placard (articles toujours à la maison) est un réglage du foyer :
# app_prefs["placard"] = [nom normalisé].

EXTRA_PREFIX = "extra:"
_EXTRA_MAX = 200            # garde-fou : nombre d'articles manuels par planning
_TEXTE_MAX = 120            # longueur max d'une saisie rapide


def item_key(item: dict) -> str:
    """Clé stable d'un article : « nom normalisé|famille d'unité ».

    Même regroupement que merge_ingredients : masses et volumes forment une
    famille (« lait|volume »), les autres unités valent pour elles-mêmes
    (« oeuf| », « sel|pincee »). Deux lignes de même nom et d'unités
    incompatibles ont donc deux clés distinctes (B7)."""
    nom = _normalize_form(str(item.get("nom") or ""))
    unite = str(item.get("unite") or "")
    qty = str(item.get("quantite") or "").strip()
    info = _unit_info(unite)
    # « quelques g » : merge_ingredients ne convertit pas, il groupe par unité.
    if info is not None and qty and _parse_qty(qty) is None:
        info = None
    return f"{nom}|{info[0] if info else _normalize_form(unite)}"


def name_key(item: dict) -> str:
    """Nom normalisé d'un article (clé du placard, indépendante de l'unité)."""
    return _normalize_form(str(item.get("nom") or ""))


def finalize_items(items: list[dict]) -> list[dict]:
    """Range chaque article de la liste générée dans son rayon et lui écrit sa clé."""
    for it in items:
        it["rayon"] = categorize(it.get("nom", ""))
        it["key"] = item_key(it)
    return items


def fmt_quantite(q) -> str:
    """Quantité affichée avec la virgule décimale française (« 1.25 » → « 1,25 »).

    Le stockage garde le point (merge_ingredients, mise à l'échelle)."""
    return re.sub(r"(?<=\d)\.(?=\d)", ",", str(q or "").strip())


def _key_of(item: dict) -> str:
    return str(item.get("key") or item_key(item))


def _legacy_name(item: dict) -> str:
    """Forme des anciennes coches : le nom en minuscules."""
    return str(item.get("nom") or "").strip().lower()


def _recipe_items(data: dict) -> list[dict]:
    return [it for it in data.get("liste_courses") or [] if isinstance(it, dict) and it.get("nom")]


def _extras(data: dict) -> list[dict]:
    return [it for it in data.get("courses_extra") or [] if isinstance(it, dict) and it.get("nom")]


def _all_items(data: dict) -> list[dict]:
    return _recipe_items(data) + _extras(data) + repas_libres(data)


def _checked_set(data: dict) -> set[str]:
    return {str(c).strip().lower() for c in data.get("courses_checked") or []}


def apply_check(data: dict, item: str, checked: bool, strict: bool = False) -> bool:
    """Coche / décoche (cf. `_cocher`) et note, dans `courses_lots`, les articles
    pris par un même geste : décocher une ligne regroupée ne rend que ceux du
    dernier geste. Clé absente (listes d'avant) : lot 0."""
    avant = _checked_set(data)
    ok = _cocher(data, item, checked, strict)
    if ok and (pris := _checked_set(data) - avant):
        lots = data.get("courses_lots") or {}
        data["courses_lots"] = {**lots, **dict.fromkeys(sorted(pris), max(lots.values(), default=0) + 1)}
    return ok


def _cocher(data: dict, item: str, checked: bool, strict: bool) -> bool:
    """Coche / décoche un article dans `data` (modifié en place).

    `item` est une clé d'article. Hors mode strict, un nom seul (ancien client,
    file hors-ligne) est encore accepté et garde l'ancien comportement : il
    vaut pour toutes les lignes de ce nom. En mode strict (lien public), seule
    une clé d'article existante est acceptée. Renvoie False si refusé.

    Clé d'une ligne regroupée : chacun de ses articles, et eux seuls (un
    article arrivé depuis dans le groupe reste à prendre)."""
    item = str(item or "").strip().lower()
    if not item:
        return False
    membres = cles_du_groupe(item)
    if len(membres) > 1:
        return any([_cocher(data, k, checked, strict=True) for k in membres])
    items = _all_items(data)
    cur = _checked_set(data)
    if item in {_key_of(it) for it in items}:
        if checked:
            cur.add(item)
        else:
            cur.discard(item)
            # Une ancienne coche par nom couvrait aussi cette ligne : on la
            # remplace par les clés des AUTRES lignes de ce nom (qui restent cochées).
            for name in {_legacy_name(it) for it in items if _key_of(it) == item} & cur:
                cur.discard(name)
                cur.update(_key_of(o) for o in items
                           if _legacy_name(o) == name and _key_of(o) != item)
    elif strict or "|" in item:
        return False
    elif checked:
        cur.add(item)
    else:
        cur.discard(item)
        cur.difference_update(_key_of(it) for it in items if _legacy_name(it) == item)
    data["courses_checked"] = sorted(cur)
    return True


def purge_orphans(data: dict) -> None:
    """Retire les coches et masques qui ne correspondent plus à aucun article (B23)."""
    items = _all_items(data)
    keys = {_key_of(it) for it in items}
    names = {_legacy_name(it) for it in items}
    if data.get("courses_checked"):
        data["courses_checked"] = sorted(c for c in _checked_set(data) if c in keys or c in names)
    if data.get("courses_lots"):
        data["courses_lots"] = {k: n for k, n in data["courses_lots"].items() if k in keys}
    if data.get("courses_masques"):
        data["courses_masques"] = [m for m in data["courses_masques"] if m in keys]


def reset_checks(data: dict) -> None:
    """Nouvelle liste générée : on repart sans coche, sauf pour les articles manuels."""
    data["courses_checked"] = sorted(c for c in _checked_set(data) if c.startswith(EXTRA_PREFIX))


def make_extra(texte: str) -> dict | None:
    """Article manuel depuis une saisie rapide (« 2 l lait », « café »).

    Les parenthèses sont gardées (« Papier toilette (x6) »). Un nom sans
    aucune lettre (« 2 », « 3,5 ») est refusé : None."""
    texte = str(texte or "").strip()[:_TEXTE_MAX]
    parsed = parse_ingredient_line(texte, keep_parens=True) if texte else None
    if not parsed or not any(c.isalpha() for c in parsed.get("nom", "")):
        return None
    it = {
        "nom": parsed["nom"].strip(),
        "quantite": parsed.get("quantite", ""),
        "unite": parsed.get("unite", ""),
        "rayon": categorize(parsed["nom"]),
    }
    it["key"] = EXTRA_PREFIX + item_key(it)
    return it


def add_extra(data: dict, texte: str) -> dict | None:
    """Ajoute un article manuel ; même article déjà saisi → quantités additionnées."""
    new = make_extra(texte)
    if new is None:
        return None
    extras = _extras(data)
    same = next((e for e in extras if e.get("key") == new["key"]), None)
    if same is not None:
        total = merge_ingredients([same, new])[0]
        same["quantite"], same["unite"] = total["quantite"], total["unite"]
        new = same
    elif len(extras) >= _EXTRA_MAX:
        return None
    else:
        extras.append(new)
    data["courses_extra"] = extras
    return new


def remove_extra(data: dict, key: str) -> bool:
    extras = _extras(data)
    kept = [e for e in extras if e.get("key") != key]
    if len(kept) == len(extras):
        return False
    data["courses_extra"] = kept
    data["courses_checked"] = sorted(_checked_set(data) - {key})
    return True


def set_extra_rayon(data: dict, key: str, rayon: str) -> bool:
    """Range un article manuel dans le rayon choisi (un des RAYON_ORDER)."""
    if rayon not in RAYON_ORDER:
        return False
    extras = _extras(data)
    item = next((e for e in extras if e.get("key") == key), None)
    if item is None:
        return False
    item["rayon"] = rayon
    data["courses_extra"] = extras
    return True


def set_masque(data: dict, key: str, masque: bool) -> bool:
    """Masque (« Je l'ai déjà ») ou restaure un article issu d'une recette."""
    connues = {_key_of(it) for it in _recipe_items(data)}
    membres = [k for k in cles_du_groupe(key) if k in connues]
    if not membres:
        return False
    masques = [m for m in data.get("courses_masques") or [] if m not in membres]
    if masque:
        masques += membres
    data["courses_masques"] = masques
    return True


def recipe_item_name(data: dict, key: str) -> str | None:
    """Nom normalisé de l'article de recette `key` (None s'il n'existe pas)."""
    membres = cles_du_groupe(key)
    return next((name_key(it) for it in _recipe_items(data) if _key_of(it) in membres), None)


def _view_item(it: dict, checked: set[str], extra: bool) -> dict:
    key = _key_of(it)
    rayon = it.get("rayon") or categorize(it.get("nom", ""))
    pris = key in checked or _legacy_name(it) in checked
    en_plus = bool(it.get("encore")) and not pris   # pris en partie : seulement ce qu'il faut encore
    # Arrondi à acheter, aussi pour les articles saisis à la main et les listes
    # enregistrées avant cet arrondi (« 2,25 œufs » → 3).
    achat = round_for_shopping({**it, "quantite": it["encore"]} if en_plus else it)
    qte = fmt_quantite(achat.get("quantite"))
    qte = f"{qte} {str(it.get('unite') or '').strip()}".strip() if qte else ""
    if it.get("reserve_qte"):       # un même article pour un repas et pour la réserve (`services.passages`)
        qte = f"{qte} + {it['reserve_qte']}" if qte else it["reserve_qte"]
    return {
        **it,
        "key": key,
        "rayon": rayon if rayon in RAYON_ORDER else "Autre",
        "qte": qte,
        "checked": pris,
        "deja_pris": " ".join(fmt_quantite(x) for x in it["deja"] if x) if en_plus else "",
        "extra": extra,
    }


def shopping_view(data: dict, placard: list[str] | None = None, jour: int = 0) -> dict:
    """État affichable de la liste de courses d'un planning :
    - `articles` : lignes visibles (recettes + articles manuels), triées par nom,
      chacune avec sa clé, sa quantité affichée (`qte`) et son état coché ; un
      ingrédient aux unités différentes tient sur une ligne (`regrouper`) ;
    - `checked` : clés cochées, celles des lignes et celles de leurs articles
      (une page ouverte avant un regroupement reconnaît les siennes) ;
    - `basiques` : huile, épices… à vérifier chez soi, hors du compte (cf. `listes`) ;
    - `masques` : lignes masquées ou au placard ; `passes` : pas prises, repas d'avant `jour` ;
    - `version` : empreinte des lignes visibles (change si la liste change, pas
      quand on coche) pour que la page publique sache qu'elle doit se recharger."""
    checked = _checked_set(data)
    masques = set(data.get("courses_masques") or [])
    placard_set = set(placard or [])
    demandes = set(data.get("courses_manque") or [])
    visibles, caches, basiques = [], [], []
    for it in _recipe_items(data):
        v = _view_item(it, checked, extra=False)
        if v["key"] in masques:
            caches.append({**v, "raison": "masque"})
        elif name_key(it) in placard_set:
            caches.append({**v, "raison": "placard"})
        elif it.get("basique") and not it.get("reserve") and name_key(it) not in demandes:
            basiques.append(v)
        else:
            visibles.append(v)
    visibles += [_view_item(e, checked, extra=True) for e in _extras(data)]
    visibles += [{**_view_item(e, checked, False), "qte": f"{e['repas']} repas" * (e["repas"] > 1)}
                 for e in repas_libres(data, jour)]
    passes = [v for v in visibles if not v["checked"] and not v["extra"] and est_passe(v, data, jour)]
    cles_cochees = [v["key"] for v in visibles if v["checked"]]
    visibles = [v for v in visibles if v not in passes]
    # Avant regroupement : la clé d'une ligne en partie prise change quand on la coche.
    empreinte = json.dumps(sorted([v["key"], v["qte"]] for v in visibles), ensure_ascii=False)
    visibles = regrouper(visibles, name_key, data.get("courses_lots"))
    passes, caches = regrouper(passes, name_key), regrouper(caches, name_key)
    visibles.sort(key=lambda v: _normalize_form(v["nom"]))
    visibles = [{**v, "ord": i} for i, v in enumerate(visibles)]
    pris = [v for v in visibles if v["checked"]]
    return {
        "genere": bool(data.get("liste_courses")),
        "articles": visibles,
        "par_rayon": group_by_rayon(visibles),
        "pris": pris,
        "masques": caches,
        "basiques": sorted(regrouper(basiques, name_key), key=lambda v: _normalize_form(v["nom"])),
        "passes": passes,
        "checked": list(dict.fromkeys([*(v["key"] for v in pris), *cles_cochees])),
        "nb_total": len(visibles),
        "nb_restants": len(visibles) - len(pris),
        "version": zlib.crc32(empreinte.encode("utf-8")),
        # Page planning : partage, taille du placard, rayons d'un article manuel.
        "partage": bool(data.get("share_token")),
        "jeton": data.get("share_token") or "",
        "nb_placard": len(placard or []),
        "rayons": RAYON_ORDER,
    }


async def load_shopping_view(data: dict, debut: str = "") -> dict:
    """shopping_view avec le placard, pour une période qui commence le `debut`."""
    return shopping_view(data, await get_placard("articles_version" in data), jour_en_cours(data, debut))


async def mutate_planning_data(planning_id: int, fn):
    """Lit le data_json d'un planning, applique `fn(data)` puis enregistre si `fn`
    renvoie une valeur vraie, sous le verrou du planning (`store.update_planning`) :
    deux coches simultanées (page publique + page planning) ne s'écrasent pas.

    Renvoie (data, résultat de fn), ou (None, None) si le planning n'existe pas."""
    def _fn(_planning: dict, data: dict):
        res = fn(data)
        return res if res else store.NoWrite(res)

    return await store.update_planning(planning_id, _fn)
