"""Les mois où un plat est de saison, d'après ses légumes. Fonctions pures.

Seuls les légumes nettement saisonniers comptent, avec leurs mois de pleine
saison en France (repères courants, un peu larges). Carottes, poireaux, salade
verte ou champignons se trouvent toute l'année : ils ne limitent rien.

Un légume surgelé, en boîte, en sauce ou séché est permis toute l'année, mais
seulement si la fiche le dit. Rien n'interdit un plat choisi par quelqu'un."""

import re

from app.nutrition import _convertir, _norm

TOUTE_L_ANNEE = frozenset(range(1, 13))
PRINCIPAL = 50              # g par part : en dessous, le légume n'est qu'un détail


def _mois(debut: int, fin: int) -> frozenset[int]:
    """De `debut` à `fin` compris, en passant par janvier s'il le faut."""
    return frozenset(m for m in range(1, 13) if (debut <= m <= fin if debut <= fin else m >= debut or m <= fin))


_ETE = (
    (r"tomates?", _mois(6, 10)), (r"courgettes?", _mois(5, 10)), (r"aubergines?", _mois(6, 10)),
    (r"poivrons?", _mois(6, 10)), (r"concombres?", _mois(4, 10)), (r"haricots? (verts?|plats?|beurre)", _mois(6, 10)),
    (r"ratatouille", _mois(6, 10)), (r"petits? pois", _mois(4, 7)), (r"asperges?", _mois(3, 6)),
    (r"radis(?! noir)", _mois(3, 10)), (r"artichauts?", _mois(4, 10)), (r"melons?|pasteques?", _mois(6, 9)),
)
_HIVER = (
    (r"butternuts?|potirons?|potimarrons?|courges?", _mois(9, 3)), (r"endives?", _mois(10, 4)),
    (r"choux? de bruxelles", _mois(9, 3)), (r"panais|topinambours?|rutabagas?", _mois(9, 4)),
)
_LEGUMES = tuple((re.compile(rf"\b({rx})\b"), mois) for rx, mois in _ETE + _HIVER)
_GARDE_MANGER = re.compile(
    r"surgele|congele|boite|conserve|bocal|bocaux|pelee|concassee|coulis|passata|sauce|concentre|sechee?|confit"
    r"|\bseche?s?\b|pulpe|puree|\bjus\b|ketchup|poudre|graines?|huile|brique|marine|pesto|caviar")
_TITRES = ((re.compile(r"\bd ?'? ?ete\b|estivale?|gas?z?pacho"), _mois(6, 9)),
           (re.compile(r"\bd ?'? ?hiver\b|hivernale?"), _mois(10, 3)))
_TAGS = {"Printemps": _mois(3, 5), "Été": _mois(6, 8), "Automne": _mois(9, 11), "Hiver": _mois(12, 2)}


def _legume(texte: str) -> tuple | None:
    return next(((rx, mois) for rx, mois in _LEGUMES if rx.search(texte)), None)


def mois_du_plat(nom: str, ingredients: list[dict], parts: int, froid: bool, tags=()) -> frozenset[int]:
    """Mois où proposer ce plat. Un légume compte s'il est dans le titre, s'il pèse
    dans l'assiette, ou si le plat se mange froid (une salade de tomates reste une
    salade d'été, même avec peu de tomates)."""
    titre = _norm(nom)
    mois = TOUTE_L_ANNEE
    conserve: set[str] = set()
    for ing in ingredients:
        texte = _norm(f"{ing.get('nom', '')} {ing.get('unite') or ''}")
        trouve = _legume(texte)
        if not trouve:
            continue
        rx, permis = trouve
        if _GARDE_MANGER.search(texte):
            conserve.add(rx.pattern)
            continue
        poids = _convertir(ing.get("quantite", ""), ing.get("nom", ""), ing.get("unite") or "")[0]
        if froid or poids is None or poids / max(1, parts) >= PRINCIPAL or rx.search(titre):
            mois &= permis
    for rx, permis in _LEGUMES:     # le titre seul, quand la liste n'en parle pas
        if rx.search(titre) and rx.pattern not in conserve and not _GARDE_MANGER.search(titre):
            mois &= permis
    for rx, permis in _TITRES:
        if rx.search(titre):
            mois &= permis
    saisons = [_TAGS[t] for t in tags if t in _TAGS]
    if len(saisons) == 1 and tuple(tags) and saisons[0] in (_TAGS["Été"], _TAGS["Hiver"]):
        contraire = _TAGS["Hiver"] if saisons[0] == _TAGS["Été"] else _TAGS["Été"]
        mois -= contraire
    return mois
