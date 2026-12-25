"""Repas sans recette dans la liste de courses."""

from app.services.planning import plat_accompagnements
from app.text_utils import _normalize_form, clean_recipe_title

LIBRE_PREFIX = "libre:"   # clé de ces lignes ; elles ne sont jamais enregistrées


def repas_libres(data: dict) -> list[dict]:
    """Repas et accompagnements sans recette (« Côte de porc ») : une ligne à
    cocher par nom, avec le nombre de repas. Rien n'est enregistré : ces lignes
    suivent les repas. Les restes n'ont rien à acheter."""
    compte: dict[str, dict] = {}
    for p in data.get("plats") or []:
        if not isinstance(p, dict):
            continue
        sans = [p] if p.get("libre") else []
        sans += [a for a in plat_accompagnements(p) if a.get("libre") or not a.get("notion_id")]
        for src in sans:
            nom = clean_recipe_title(str(src.get("nom_recette") or ""))
            cle = _normalize_form(nom)
            if not cle or cle.split()[0] in ("reste", "restes"):
                continue
            compte.setdefault(cle, {"nom": nom, "key": LIBRE_PREFIX + cle, "libre": True, "repas": 0})["repas"] += 1
    return list(compte.values())
