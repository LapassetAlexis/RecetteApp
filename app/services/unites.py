"""Recettes comptées à l'unité (pizza, gâteau, quiche…). Fonctions pures.

Une recette a un rendement :
- en portions (défaut, historique) : ses quantités valent pour
  `base_servings` parts, et un plat de N parts la met à l'échelle N ÷ base ;
- à l'unité : la colonne `unite` du cache porte le nom de l'unité (« pizza »)
  et la recette entière fait UNE unité ; `base_servings` vaut alors le nombre
  de parts d'une unité (1 pizza = 2 parts), qui sert à la nutrition par part.

Un plat d'une recette à l'unité se règle en unités (`unites`, entier >= 1,
défaut 1) : la liste de courses compte unités × recette, quel que soit le
nombre de convives. Ses parts (`persons`) gardent leur sens (qui mange) pour
la répartition et les accompagnements."""

from app.services.repas import entier

UNITES_MAX = 20


def rendement(cached: dict | None) -> tuple[str, int]:
    """(nom de l'unité, parts par unité) d'une ligne du cache ; nom vide =
    recette en portions."""
    if not cached:
        return "", 0
    unite = str(cached.get("unite") or "").strip()
    if not unite:
        return "", 0
    return unite, entier(cached.get("base_servings")) or 1


def nb_unites(plat: dict) -> int:
    """Unités prévues d'un plat à l'unité (1 par défaut, borné)."""
    return min(UNITES_MAX, entier(plat.get("unites")) or 1)


def pluriel(unite: str, n: int) -> str:
    """« pizza » → « pizzas » à partir de 2 (mots en s/x/z invariables)."""
    unite = (unite or "").strip()
    if n > 1 and unite and unite[-1].lower() not in "sxz":
        return unite + "s"
    return unite


def libelle(n: int, unite: str) -> str:
    """« 1 pizza », « 2 pizzas »."""
    return f"{n} {pluriel(unite, n)}"


def annoter(plats: list[dict], cache: dict[str, dict]) -> None:
    """Reporte sur chaque plat, EN PLACE, le rendement de sa recette : un plat
    d'une recette à l'unité porte `unite` (nom), `parts_unite` et `unites`
    (défaut 1) ; un plat en portions les perd (recette repassée en portions).
    Les accompagnements ne sont pas concernés."""
    for p in plats:
        if not isinstance(p, dict):
            continue
        unite, parts = rendement(cache.get(p.get("notion_id") or ""))
        if unite:
            p["unite"] = unite
            p["parts_unite"] = parts
            p["unites"] = nb_unites(p)
        else:
            for k in ("unite", "parts_unite", "unites"):
                p.pop(k, None)


def parts_mangees(plat: dict) -> int:
    """Parts que pèse un plat dans la nutrition d'un repas : unités × parts
    par unité pour un plat à l'unité, sinon ses parts."""
    if plat.get("unite"):
        return nb_unites(plat) * (entier(plat.get("parts_unite")) or 1)
    return entier(plat.get("persons"))


def unite_saisie(f: dict) -> str | None:
    """Nom de l'unité saisi dans un formulaire recette (champs `rendement` et
    `unite_nom`) : "" pour une recette en portions, « pièce » si l'unité est
    cochée sans nom, None si le formulaire ne porte pas le rendement (rien à
    changer)."""
    if f.get("rendement") is None:
        return None
    if f["rendement"] != "unite":
        return ""
    return " ".join(str(f.get("unite_nom") or "").split())[:30] or "pièce"


def vers_item(src: dict, it: dict) -> None:
    """Plat à l'unité : nom de l'unité (« pizza », pour l'affichage) et nombre
    d'unités prévues (1..UNITES_MAX) reportés de `src` sur l'item `it` du
    constructeur."""
    unite = str(src.get("unite") or "").strip()[:30]
    if unite:
        it["unite"] = unite
    n = entier(src.get("unites"))
    if n > 0:
        it["unites"] = min(n, UNITES_MAX)
