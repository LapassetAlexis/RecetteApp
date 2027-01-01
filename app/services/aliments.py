"""Ce que contient l'assiette, en grammes crus par part : légumes, poisson,
légumes secs, viande rouge, charcuterie. Et combien de jours un article se garde
après l'achat. Fonctions pures, lues dans les ingrédients d'une fiche.

Rien n'est deviné : un légume sans poids donne « légumes inconnus », pas un chiffre.

Durées de garde, au réfrigérateur, comptées depuis le jour des courses :
- poisson et viande hachée : le lendemain au plus tard (Anses pour le poisson,
  Santé Canada pour la viande hachée) ; volaille : 2 jours (Santé Canada) ;
- légumes et crémerie : usage courant. La date de l'emballage passe toujours avant."""

import re

from app.categories import categorize
from app.nutrition import _aliment, _convertir, _lire, _norm

SEC = 99                    # se garde au placard ou au congélateur
LONGUE = 20                 # à partir de là, l'article part avec le sec

# Premier motif trouvé. None : ne compte dans aucun groupe.
_GROUPES = [(g, re.compile(rx)) for g, rx in (
    (None, r"bouillon|fond de (volaille|veau)|fumet|epice|\bsauce (soja|nem|worcester)|maizena|fecule|lait de"
           r"|creme de (coco|soja)|huile|vinaigre|^jus d|graisse|matiere grasse"),
    ("legsec", r"lentille|pois chiche|pois casse|haricots? (rouge|blanc|noir)|flageolet|\bfeves?\b"),
    ("charcuterie", r"jambon(?! de (poulet|dinde))|lardon|bacon|chorizo|sauciss|merguez|coppa|bresaola|boudin"
                    r"|chair a saucisse|pancetta|chipolata|poitrine fumee|rosette|salami"),
    ("poisson_gras", r"saumon|truite|sardine|maquereau|hareng"),
    ("poisson", r"cabillaud|colin|merlu|\blieu\b|\bsole\b|\bthon\b|poisson|surimi|anchois|crevette|poulpe"
                r"|\bmoules?\b|fruits de mer|calamar|saint.jacques"),
    ("volaille", r"poulet|dinde|volaille|canard|pintade"),
    ("rouge", r"boeuf|steak|\bporc\b|filet mignon|\bveau\b|agneau|viande|\bhachee?\b|paleron|pot-au-feu|jarret"),
    ("legume", r"carotte|poireau|courgette|tomate|poivron|champignon|epinard|brocoli|haricots? (vert|plat|beurre)"
               r"|haricots$|\bchoux?\b|aubergine|concombre|navet|celeri|fenouil|betterave|asperge|potiron|courge"
               r"|butternut|potimarron|petits? pois|\bmais\b|legume|laitue|salade|roquette|\bmache\b|mesclun|endive"
               r"|radis|artichaut|ratatouille|edamame|cresson|passata|coulis de tomate|crudite|panais"),
)]
_CONCENTRE = re.compile(r"concentre|sechee?s?\b")

# (motif, jours). Premier trouvé, avant le repli par rayon.
_GARDE = [(re.compile(rx), j) for rx, j in (
    (r"surgele|congele|en boite|conserve|pelees ou concassees|tomates? (pelee|concassee)"
     r"|en bocal|seche?e?s?\b|concentre|en poudre", SEC),
    (r"\bfume", 7),
    (r"sardine|maquereau|anchois|\bthon\b(?!.*(frais|rouge))", SEC),
    (r"hache|tartare|chair a saucisse", 1),
    (r"saumon|truite|cabillaud|colin|merlu|\blieu\b|\bsole\b|\bthon\b|poisson|crevette|poulpe|\bmoules?\b"
     r"|fruits de mer|calamar|saint.jacques|hareng", 1),
    (r"poulet|dinde|volaille|canard|pintade", 2),
    (r"jambon|lardon|bacon|chorizo|sauciss|merguez|coppa|bresaola|pancetta|chipolata|surimi", 6),
    (r"boeuf|steak|\bporc\b|filet mignon|\bveau\b|agneau|viande|paleron|jarret", 3),
    (r"\boe?ufs?\b|gruyere|emmental|comte|parmesan|rape\b|beurre|raclette", LONGUE),
    (r"pommes? de terre|oignon|echalote|\bail\b|courge|butternut|poti(ron|marron)|patate", LONGUE),
    (r"carotte|navet|\bchoux? (blanc|rouge|pomme)|celeri|betterave|citron|panais|orange|\bpommes?\b|gingembre", 12),
    (r"baguette", 1),
)]
_GARDE_RAYON = {"Fruits & légumes": 4, "Viande & poisson": 2, "Crémerie & œufs": 10, "Pain & boulangerie": 3}


def groupe(nom: str) -> str | None:
    n = _norm(nom)
    return next((g for g, rx in _GROUPES if rx.search(n)), None)


def garde(nom: str) -> int:
    """Jours entre l'achat et le repas que supporte cet article."""
    n = _norm(nom)
    trouve = next((j for rx, j in _GARDE if rx.search(n)), None)
    # « bouillon de poulet » n'est pas du poulet.
    if trouve is not None and trouve < LONGUE and re.search(r"bouillon|fond de|\bcubes? d|sauce|huile", n):
        return SEC
    return trouve if trouve is not None else _GARDE_RAYON.get(categorize(nom), SEC)


def contenu(ingredients: list[dict], parts: int) -> dict:
    """{groupes: {nom: g par part}, legumes: g ou None, doutes, garde} d'une fiche.

    `legumes` vaut None si on ne sait pas : aucun ingrédient, ou un légume sans
    poids alors que le reste n'atteint pas une vraie portion."""
    parts = max(1, parts)
    grammes: dict[str, float] = {}
    sans_poids: set[str] = set()
    inconnus = 0
    delai = SEC
    for ing in ingredients:
        label = ing.get("comme") or ing.get("nom", "")
        _q, _u, nom = _lire(ing.get("quantite", ""), ing.get("unite") or "", label)
        delai = min(delai, garde(nom))
        g = groupe(nom)
        if g is None:
            inconnus += _aliment(nom) is None
            continue
        poids = _convertir(ing.get("quantite", ""), label, ing.get("unite") or "")[0]
        if poids is None:
            sans_poids.add(g)
            continue
        poids *= ing.get("facteur") or 1
        if g == "legume" and _CONCENTRE.search(_norm(nom)):
            continue
        grammes[g] = grammes.get(g, 0) + poids / parts
    legumes: float | None = round(grammes.get("legume", 0))
    if not ingredients or (legumes < LEGUMES_MIN and "legume" in sans_poids):
        legumes = None
    return {"groupes": {k: round(v) for k, v in grammes.items()}, "sans_poids": sans_poids,
            "legumes": legumes, "inconnus": inconnus, "garde": delai}


LEGUMES_MIN = 75            # une portion de légumes, par part
CHAIRS = ("rouge", "volaille", "poisson", "poisson_gras", "charcuterie")
VIANDE_MAX = 250            # au-delà par part, c'est le nombre de parts de la fiche qui est faux
PROTEINES_MAX = 60


def proteines_sures(prot: dict, c: dict) -> float | None:
    """Protéines par part si on peut s'y fier, None sinon : l'écran dira « à
    vérifier ». Le calcul existant signale déjà ses doutes ; on y ajoute les
    fiches dont les poids ne tiennent pas dans une assiette."""
    g = prot.get("g")
    if g is None or not prot.get("fiable"):
        return None
    chair = sum(c["groupes"].get(k, 0) for k in CHAIRS)
    douteux = c["sans_poids"] & {*CHAIRS, "legsec"}
    if g > PROTEINES_MAX or chair > VIANDE_MAX or douteux or c["inconnus"]:
        return None
    return g
