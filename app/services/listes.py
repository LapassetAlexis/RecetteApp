"""Les basiques d'une liste de courses, et le passage des listes de la 2.0.0 aux
noms d'articles de la 2.1. Fonctions pures : elles modifient `data` EN PLACE.

Un basique (huile, épices…) est dans la liste mais ne s'affiche que replié, « À
vérifier chez toi », tant que personne n'a dit « Il m'en faut » :
    courses_manque  noms des basiques demandés sur cette liste
    a_racheter      basiques demandés et pas trouvés, à redemander la fois suivante"""

from app.services.articles import VERSION, article, reunir
from app.services.shopping_list import _checked_set, _legacy_name, item_key, name_key
from app.text_utils import merge_ingredients


def cache(data: dict, item: dict) -> bool:
    """Basique que personne n'a demandé : pas dans le compte des articles à prendre."""
    return bool(item.get("basique")) and not item.get("reserve") \
        and name_key(item) not in (data.get("courses_manque") or [])


def demander(data: dict, noms: set[str], oui: bool = True) -> set[str]:
    """« Il m'en faut » (ou plus) pour les basiques `noms` ; renvoie ceux de cette liste."""
    ici = {name_key(i) for i in data.get("liste_courses") or [] if i.get("basique")} & noms
    if ici:
        manque = set(data.get("courses_manque") or [])
        data["courses_manque"] = sorted(manque | ici if oui else manque - ici)
    return ici


def noter_manques(data: dict, rates: set[str]) -> None:
    """« Il manque ce qui n'est pas coché » : les basiques demandés le restent."""
    data["a_racheter"] = sorted(rates & set(data.get("courses_manque") or []))


def basiques_a_racheter(termines: list[dict]) -> set[str]:
    """Basiques pas trouvés lors des passages terminés (dans l'ordre), et pas pris depuis."""
    out: set[str] = set()
    for data in termines:
        coches = _checked_set(data)
        out -= {name_key(i) for i in data.get("liste_courses") or [] if i.get("key") in coches}
        out |= set(data.get("a_racheter") or [])
    return out


# ── De la 2.0.0 à la 2.1 ────────────────────────────────────────────────


def convertir(data: dict, fige: bool) -> None:
    """Les coches, les articles masqués et les achats suivent les nouveaux noms.

    Un passage terminé garde sa liste telle qu'elle était : seuls ses achats sont
    renommés, pour ne pas racheter. Ailleurs, trois lignes d'oignons n'en font
    plus qu'une : cochée si toutes l'étaient, sinon elle rappelle ce qui est pris."""
    if data.get("articles_version") == VERSION:
        return
    data["articles_version"] = VERSION
    anciens = [i for i in data.get("liste_courses") or [] if isinstance(i, dict) and i.get("nom")]
    noms = {}
    for i in anciens:
        if a := article({"nom": i["nom"]}):
            noms[name_key(i)] = name_key(a)
    for achat in data.get("achats") or []:
        if achat.get("noms") is not None:
            traduits = [noms.get(n) or name_key(article({"nom": n}) or {"nom": n}) for n in achat["noms"]]
            achat["noms"] = list(dict.fromkeys(traduits))
    if fige or not anciens:
        return
    coches, masques, lots = _checked_set(data), set(data.get("courses_masques") or []), data.get("courses_lots") or {}

    def cochee(i: dict) -> bool:
        return i.get("key") in coches or _legacy_name(i) in coches

    gardes = [i for i in anciens if i.get("seul")]          # articles de la réserve : inchangés
    membres: dict[str, list[tuple[dict, dict]]] = {}
    for i in anciens:
        if not i.get("seul") and (a := article(i)):
            membres.setdefault(name_key(a), []).append((i, a))
    neuves, nouvelles_coches, nouveaux_masques, nouveaux_lots = [], set(), set(), {}
    for siens in membres.values():
        lignes = reunir([a for _i, a in siens])
        for ligne in lignes:
            k = ligne["key"] = item_key(ligne)
            memes = [i for i, a in siens if item_key(a) == k] or [i for i, _a in siens]
            ligne["pour"] = sorted({p for i in memes for p in i.get("pour") or []})
            ligne["rayon"] = memes[0].get("rayon")
            pris = [i for i in memes if cochee(i)]
            if len(pris) == len(memes):
                nouvelles_coches.add(k)
                nouveaux_lots[k] = max(lots.get(i.get("key"), 0) for i in memes)
            elif pris or any(i.get("deja") for i in memes):
                deja = [a for i, a in siens if i in pris] + [
                    {**a, "quantite": i["deja"][0], "unite": i["deja"][1]} for i, a in siens
                    if i in memes and i not in pris and i.get("deja")]
                somme = merge_ingredients([{"nom": ligne["nom"], "quantite": a["quantite"] or "",
                                            "unite": a["unite"] or ""} for a in deja])
                if len(somme) == 1:
                    ligne["deja"] = [somme[0]["quantite"], somme[0]["unite"]]
            if all(i.get("key") in masques for i in memes):
                nouveaux_masques.add(k)
        neuves += lignes
    extras = {e.get("key") for e in data.get("courses_extra") or []} | {i.get("key") for i in gardes}
    data["liste_courses"] = neuves + gardes
    data["courses_checked"] = sorted(nouvelles_coches | (coches & {str(k).lower() for k in extras}))
    data["courses_masques"] = sorted(nouveaux_masques | (masques & extras))
    data["courses_lots"] = nouveaux_lots | {k: n for k, n in lots.items() if k in extras}
