"""Liste de courses : lignes affichées. Un même ingrédient aux unités sans
conversion possible tient sur une ligne (« 3 + 150 g »). Fonctions pures."""

from collections.abc import Callable

# Même ingrédient, unités sans conversion possible (« Tomates 3 » et « Tomates
# 150 g ») : une seule ligne à l'écran, « 3 + 150 g ». Sa clé réunit celles des
# articles qu'elle regroupe ; rien n'est regroupé dans les données enregistrées.
# Une clé d'article ne contient jamais ce séparateur (ponctuation retirée).
GROUPE_SEP = "+"


def cles_du_groupe(key: str) -> list[str]:
    """Clés des articles d'une ligne : plusieurs si la ligne est regroupée."""
    key = str(key or "")
    return [k for k in key.split(GROUPE_SEP) if k] if "|" in key else [key]


def _fondre(membres: list[dict], lots: dict[str, int]) -> dict:
    """Une ligne pour plusieurs vues d'un même ingrédient : quantités mises
    côte à côte, jamais converties. Si une partie est déjà prise, la ligne ne
    porte que ce qui reste (sa clé aussi) et rappelle ce qui est pris. Tout est
    pris : sa clé est celle du dernier geste (`lots`), pour que décocher ne
    rende que ce qu'il avait pris."""
    membres = sorted(membres, key=lambda v: v["key"])
    reste = [v for v in membres if not v["checked"]]
    pris = [v for v in membres if v["checked"]] if reste else []
    lignes = reste or membres
    dernier = max(lots.get(v["key"], 0) for v in membres)
    geste = reste or [v for v in membres if lots.get(v["key"], 0) == dernier]

    def joindre(textes):
        return " + ".join(t for t in textes if t)
    return {
        **membres[0],
        "key": GROUPE_SEP.join(v["key"] for v in geste),
        "qte": joindre(v["qte"] for v in lignes),
        "checked": not reste,
        "deja_pris": joindre([*(v["qte"] for v in pris), *(v["deja_pris"] for v in lignes)]),
        "recettes": list(dict.fromkeys(r for v in membres for r in v.get("recettes") or [])),
        **({"pour": sorted({k for v in membres for k in v["pour"]})} if all("pour" in v for v in membres) else {}),
        **next(({"reserve_qte": v["reserve_qte"]} for v in membres if v.get("reserve_qte")), {}),
    }


def regrouper(vues: list[dict], nom_de: Callable[[dict], str],
              lots: dict[str, int] | None = None) -> list[dict]:
    """Un même ingrédient de recette = une ligne, quelles que soient ses unités.
    Articles manuels (ils se retirent un par un) et repas sans recette : à part."""
    groupes: dict[tuple, list[dict]] = {}
    for v in vues:
        seul = v["extra"] or v.get("libre")
        groupes.setdefault(("cle", v["key"]) if seul else ("nom", nom_de(v), v.get("raison")), []).append(v)
    lignes = [_fondre(g, lots or {}) if len(g) > 1 else g[0] for g in groupes.values()]
    return [{**v, "qte": ", ".join(x for x in (v["qte"], v["precision"]) if x)}        # « 5, dont 2 rouges »
            if v.get("precision") and not v["deja_pris"] else v for v in lignes]
