"""Ce que les repas font à la liste de courses : lignes des repas sans recette,
articles qui ne servent qu'à des repas passés, article déjà pris dont il faut
maintenant davantage. Fonctions pures."""

import math

from app.services.planning import plat_accompagnements
from app.services.sous_recettes import SEP
from app.text_utils import (
    _fmt_amount,
    _normalize_form,
    _parse_qty,
    _unit_info,
    clean_recipe_title,
    round_for_shopping,
)

LIBRE_PREFIX = "libre:"   # clé des repas sans recette ; ces lignes ne sont jamais enregistrées


def _repas_et_cotes(data: dict) -> list[tuple[int, dict, bool]]:
    """(jour, plat ou accompagnement, sans recette ?) de tout le planning."""
    out = []
    for p in data.get("plats") or []:
        if not isinstance(p, dict):
            continue
        jour = p.get("jour") if type(p.get("jour")) is int else 0
        out.append((jour, p, bool(p.get("libre"))))
        out += [(jour, a, bool(a.get("libre")) or not a.get("notion_id")) for a in plat_accompagnements(p)]
    return out


def repas_libres(data: dict, jour: int = 0) -> list[dict]:
    """Repas et accompagnements sans recette (« Côte de porc ») : une ligne à
    cocher par nom, avec le nombre de repas à partir du jour `jour`. Rien n'est
    enregistré : ces lignes suivent les repas. Les restes n'ont rien à acheter."""
    lignes: dict[str, dict] = {}
    for j, src, sans in _repas_et_cotes(data):
        nom = clean_recipe_title(str(src.get("nom_recette") or ""))
        cle = _normalize_form(nom)
        if not sans or not cle or cle.split()[0] in ("reste", "restes"):
            continue
        ligne = lignes.setdefault(cle, {"nom": nom, "key": LIBRE_PREFIX + cle, "libre": True, "repas": 0})
        ligne["repas"] += 1 if j >= jour else 0
    return list(lignes.values())


def est_passe(item: dict, data: dict, jour: int) -> bool:
    """L'article ne sert qu'à des repas d'avant le jour `jour` (1..7 ; 0 : la
    semaine n'est pas en cours). Dans le doute (recette inconnue), non."""
    if not jour:
        return False
    if item.get("libre"):
        return not item.get("repas")
    dernier: dict[str, int] = {}
    for j, src, _ in _repas_et_cotes(data):
        titre = clean_recipe_title(str(src.get("nom_recette") or ""))
        dernier[titre] = max(j, dernier.get(titre, 0))
    titres = [str(r).split(SEP)[0] for r in item.get("recettes") or []]
    return bool(titres) and all(0 < dernier.get(t, 9) < jour for t in titres)


def _mesure(quantite, unite) -> tuple[str, float] | None:
    """(famille, valeur) comparable d'une ligne à l'autre ; None sans nombre."""
    n = _parse_qty(quantite)
    if n is None:
        return None
    famille, facteur = _unit_info(str(unite or "")) or (_normalize_form(str(unite or "")), 1.0)
    return famille, n * facteur


def reporter_les_prises(data: dict, anciens: list[dict], nouveaux: list[dict]) -> list[str]:
    """Un article coché dont il faut maintenant davantage redevient à prendre,
    pour la différence (`encore`), avec ce qui est `deja` pris. Si le besoin
    redescend, il est de nouveau pris. Renvoie les noms des articles à reprendre."""
    coches = {str(c) for c in data.get("courses_checked") or []}
    avant = {i.get("key"): i for i in anciens if isinstance(i, dict)}
    a_reprendre = []
    for it in nouveaux:
        old = avant.get(it["key"])
        if not old:
            continue
        coche = it["key"] in coches
        if coche:
            # Ancienne liste enregistrée sans arrondi : 2,25 œufs pris = 3 achetés.
            achete = round_for_shopping(old)
            pris = (achete.get("quantite"), achete.get("unite"))
        else:
            pris = old.get("deja")
        a, b = _mesure(*pris) if pris else None, _mesure(it.get("quantite"), it.get("unite"))
        if not a or not b or a[0] != b[0]:
            continue
        if b[1] <= a[1] + 1e-6:
            coches.add(it["key"])
            continue
        info = _unit_info(str(it.get("unite") or ""))
        reste = b[1] - a[1]
        it["deja"], it["encore"] = list(pris), _fmt_amount(reste / info[1] if info else math.ceil(reste))
        if coche:
            coches.discard(it["key"])
            a_reprendre.append(it["nom"])
    data["courses_checked"] = sorted(coches)
    return a_reprendre
