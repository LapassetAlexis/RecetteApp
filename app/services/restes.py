"""« Restes de… » : repas lié à celui dont il finit les restes. Fonctions pures.

Un plat de restes porte `reste_de` = « jour:moment » du repas d'origine (ex.
« 3:midi »), sans recette propre (`notion_id` vide) ni statut de repas libre :
- son nom suit le repas d'origine (« Restes de Couscous ») ;
- il n'ajoute aucun plat aux courses : ses parts s'ajoutent à celles du repas
  d'origine (plats et accompagnements, pas l'entrée) ;
- sa nutrition est celle d'une part du repas d'origine.

Une ancienne version de l'app y lit un simple titre sans recette. Les « Restes »
saisis en texte libre (anciens plannings) n'ont pas de lien : rien ne change
pour eux."""

import re

from app.services.repas import entier, parts_par_defaut, repas_par_creneau
from app.text_utils import clean_recipe_title

NOM = "Restes"
_LIEN = re.compile(r"([1-7]):(midi|soir)")


def lien(v) -> tuple[int, str] | None:
    """Créneau (jour, moment) d'un lien « 3:midi », None s'il est illisible."""
    m = _LIEN.fullmatch(v) if isinstance(v, str) else None
    return (int(m[1]), m[2]) if m else None


def rang(creneau: tuple) -> tuple[int, bool]:
    """Ordre des repas dans la semaine : le midi avant le soir."""
    return entier(creneau[0]), creneau[1] == "soir"


def nom_restes(noms: list[str]) -> str:
    """« Restes de Couscous », « Restes d'Enchiladas », « Restes » sans nom."""
    nom = " & ".join(clean_recipe_title(n) for n in noms if n)
    if not nom:
        return NOM
    return f"{NOM} d'{nom}" if nom[0].lower() in "aâàeéèêiîoôuyœ" else f"{NOM} de {nom}"


def origine(plat: dict, repas: dict[tuple, list[dict]]) -> list[dict] | None:
    """Repas d'origine d'un plat de restes ; None s'il n'y en a plus : créneau
    vide, pas antérieur, ou qui finit lui-même des restes."""
    source = lien(plat.get("reste_de"))
    if not source or rang(source) >= rang((plat.get("jour"), plat.get("moment"))):
        return None
    meal = repas.get(source)
    return meal if meal and not any(p.get("reste_de") for p in meal) else None


def relier(plats: list[dict]) -> None:
    """Met à jour, EN PLACE, les plats de restes : nom du repas d'origine, ou
    simple repas libre « Restes » si ce repas n'existe plus."""
    repas = repas_par_creneau(plats)
    trouves = [(p, origine(p, repas)) for p in plats if p.get("reste_de")]
    for p, source in trouves:
        if source:
            p["nom_recette"], p["libre"] = nom_restes([s.get("nom_recette", "") for s in source]), False
        else:
            p.pop("reste_de")
            p["nom_recette"], p["libre"] = NOM, True


def parts_en_plus(plats: list[dict]) -> dict[tuple, int]:
    """{(jour, moment) d'origine: parts à cuisiner en plus pour les restes}."""
    repas = repas_par_creneau(plats)
    out: dict[tuple, int] = {}
    for p in plats:
        if p.get("reste_de") and origine(p, repas):
            source = lien(p["reste_de"])
            out[source] = out.get(source, 0) + (entier(p.get("persons")) or 1)
    return out


def annoter(plats: list[dict]) -> None:
    """Pose `parts_restes` (en mémoire, pour l'affichage et les courses) sur les
    plats des repas dont on garde des restes : parts en plus de chaque plat."""
    plus = parts_en_plus(plats)
    for creneau, meal in repas_par_creneau(plats).items():
        for p in meal:
            p.pop("parts_restes", None)
            if creneau in plus:
                p["parts_restes"] = parts_par_defaut(plus[creneau], len(meal))
