"""Profil d'un plat pour les habitudes et les propositions de repas : clé
stable de son nom, base (viande, poisson…), légume et féculent déjà présents,
plat simple du soir, soir plaisir, plat qui laisse un reste. Fonctions pures.

La base et les tags Notion priment ; sinon on déduit du nom et des
ingrédients. Un plat dont on ne sait rien ne bloque aucune règle."""

import re
from datetime import date

from app.config import SAISON_TAGS, recipe_base, recipe_nature, recipe_types
from app.nutrition import _norm
from app.services.pont import mots
from app.text_utils import clean_recipe_title

SOUPE, RESTES = "Soupe de légumes maison", "Restes"

# Façons d'écrire un même plat en texte libre → nom de sa fiche. Comparées sur
# les mots du titre (accents, pluriel et petits mots ignorés).
_FAMILLES = {frozenset(m.split()): nom for nom, formes in {
    SOUPE: ("soupe", "soupe legume"),
    "Côte de porc": ("cote porc",),
    "Croque-monsieur": ("croque", "croque monsieur", "croq monsieur"),
    "Crêpes": ("crepe",),
    "Pizza": ("pizza", "pizette", "pizzette"),
    "Japonais": ("japonai", "jap", "sushi", "sushi kit", "truc japonai"),
}.items() for m in formes}

_BASES = {
    "Viande": "agneau bacon boeuf bolognaise boudin canard chorizo coppa dinde jambon kebab lapin lardon merguez "
              "poulet porc saucisse saucisson steak veau volaille chipolata bresaola carbonara raclette",
    "Poisson": "anchois cabillaud colin crevette lieu maquereau moule poisson poulpe sardine saumon thon truite "
               "sushi japonai",
    "Œuf": "oeuf omelette",
    "Végé": "lentille pois chiche tofu falafel feta",
}
_BASES = {b: frozenset(v.split()) for b, v in _BASES.items()}
_LEGUMES = frozenset(
    "artichaut asperge aubergine brocoli butternut carotte celeri champignon chou courge courgette crudite endive "
    "epinard fenouil haricot legume mache navet petit poireau poivron potimarron potiron ratatouille roquette "
    "salade tomate concombre".split())
_FECULENTS = frozenset(
    "ble boulgour burger brioche buns cannelloni couscous crepe crozet feuillete frite galette gnocchi lasagne "
    "lentille macaroni naan nouille pain patate pate pita pizza polenta puree quinoa ravioli ravioles riz "
    "semoule spaghetti tagliatelle terre tortilla vermicelle wrap baguette quiche tarte bruschetta tartine "
    "croque".split())
_PLAISIR = frozenset("pizza burger croque crepe raclette fondue japonai sushi flammekueche tartiflette nem".split())
_SIMPLES = frozenset(
    "bruschetta croque jambon oeuf omelette quiche sardine tartine wrap quesadilla galette tarte flan".split())
# Plats qui se ressemblent trop pour revenir dans la même semaine (premier trouvé).
_GENRES = {g: frozenset(m.split()) for g, m in {
    "tarte": "quiche tarte flan clafoutis feuillete flammekueche",
    "tartine": "bruschetta tartine crostini crostinnis",
    "pizza": "pizza",
    "burger": "burger bagel sandwich croque",
    "crepe": "crepe galette pancake gaufre rosti",
    "wrap": "wrap fajita enchilada quesadilla pita",
    "pates": "pate spaghetti spaghettis lasagne bolognaise cannelloni cannellonis carbonara gnocchi nouille crozet "
             "ramen tagliatelle macaroni ravioli ravioles",
    "roti": "roti",
}.items()}
# Se cuisine en quantité et se réchauffe, même sans le tag « Mijoté ».
_LOTS = frozenset("couscous lasagne cannelloni chili curry tajine ragout blanquette bolognaise parmentier lentille "
                  "bourguignon basquaise rougail colombo pot-au-feu gratin".split())
VIANDES = frozenset("agneau boeuf canard dinde jambon oeuf porc poulet saucisse saumon steak thon truite veau".split())
# Se fait au four : jamais pour quelqu'un qui déjeune seul.
_FOUR = re.compile(r"\bfours?\b|\broti(e?s?|r)\b|gratin|lasagne|cannelloni|quiche|\btarte|tourte|clafoutis|\bflans?\b"
                   r"|pizza|papillote|\bcakes?\b|parmentier|crumble|moussaka|\btians?\b|souffle|feuillete|\bfarci|muffin"
                   r"|flammekueche|tartiflette|croziflette")
_PATES_FOUR = re.compile(r"pates? (brisee|feuilletee|sablee|a pizza)|lasagne|cannelloni")
# « … du reste de poulet » : la recette n'existe qu'après le plat d'origine.
_DU_RESTE = re.compile(r"\brestes? (?:de |du |des |d['’] ?)(?:la |l['’] ?)?(.+)", re.IGNORECASE)
_CUISINE_RESTES = re.compile(r"\brestes?\b|\bbouillon.repas\b", re.IGNORECASE)
_SANS_RESTE = frozenset("steak cote poisson crevette sardine brochette tartare plancha crepe".split())


def origine_du_reste(nom: str) -> frozenset[str]:
    """Ce qu'il faut avoir cuisiné avant (« saumon »). Vide : pas une recette de reste."""
    trouve = _DU_RESTE.search(nom or "")
    if not trouve:
        return frozenset()
    m = mots(trouve.group(1))
    return frozenset(m & VIANDES) or frozenset(m)


EXCLUS_REPAS = frozenset({"Dessert", "Boisson", "Apéro", "Goûter", "Petit dej"})
_SAISONS = ("Hiver", "Hiver", "Printemps", "Printemps", "Printemps", "Été",
            "Été", "Été", "Automne", "Automne", "Automne", "Hiver")   # même découpage que builder.js


def saison(jour: date) -> str:
    """Saison (tag Notion) d'une date."""
    return _SAISONS[jour.month - 1]


def famille(nom: str) -> str | None:
    """Fiche désignée par un titre libre (« soupe », « Croq Monsieur »,
    « Reste flan »), None si ce n'est pas une forme connue."""
    m = mots(nom)
    if re.match(r"\s*restes?\b", nom or "", re.IGNORECASE):
        return RESTES
    return _FAMILLES.get(m)


def cle(nom: str) -> str:
    """Clé stable d'un plat : les mots de son titre (« Crepes » = « Crêpes »)."""
    return " ".join(sorted(mots(famille(nom) or nom)))


def meme_plat(a: str, b: str) -> bool:
    """Deux clés désignent le même plat, ou une variante (« cuisse de poulet »
    et « cuisses de poulet & légumes rôtis »)."""
    ma, mb = set(a.split()), set(b.split())
    return bool(ma and mb) and (ma <= mb or mb <= ma)


def profil(nom: str, recette: dict | None = None, ingredients: str = "", duree: int = 0,
           proteines: float | None = None) -> dict:
    """Profil d'un plat. `ingredients` : noms en minuscules (cache local),
    `duree` : minutes (0 si inconnue), `proteines` : g par part (None si inconnues)."""
    r = recette or {}
    nom_ecrit = nom
    if not recette and (connue := famille(nom)):
        nom = "Soupe" if connue == SOUPE else connue
    titre = mots(famille(nom) or nom)
    contenu = titre | mots(ingredients)
    base, tags = set(recipe_base(r)), set(r.get("tags") or [])
    bases = base & set(_BASES)
    if not bases:   # le titre dit la base mieux que la liste d'ingrédients
        bases = ({b for b, m in _BASES.items() if m & titre}
                 or {b for b in ("Viande", "Poisson") if _BASES[b] & contenu})
    brique = recipe_nature(r) == "Ingrédient" or (not ingredients and not recette)
    # Pièce simple (steak, filet) : ni légume ni féculent dans l'assiette.
    piece = recipe_nature(r) == "Ingrédient"
    long = duree > 40 or bool(tags & {"Mijoté", "Copieux"})
    genre = next((g for g, m in _GENRES.items() if m & titre), "")
    soupe = "Soupe" in tags or bool({"soupe", "veloute", "potage"} & titre)
    plaisir = bool(tags & {"Pizza", "Burger", "Fun"}) or bool(_PLAISIR & titre)
    moment = {"Midi": "midi", "Soir": "soir"}.get(r.get("moment") or "", "")
    reste = (bool(recette) and not piece and not (tags & {"Pizza", "Burger", "Sandwich", "Tartines", "Soupe"})
             and not (titre & (_PLAISIR | _SIMPLES | _SANS_RESTE)) and "Poisson" not in bases)
    return {
        "cle": cle(nom), "nom": clean_recipe_title(nom), "notion_id": r.get("id", ""),
        "nature": recipe_nature(r) if recette else "Libre",
        "bases": frozenset(bases), "piece": piece,
        "legume": "Légume" in base or bool(_LEGUMES & (titre if brique else contenu)),
        "feculent": "Féculent" in base or bool(_FECULENTS & (titre if brique else contenu)),
        "vide": not ingredients,          # rien ne dit ce que contient l'assiette
        "garniture": piece and not bases,
        "soupe": soupe, "plaisir": plaisir, "genre": genre, "proteines": proteines,
        # Petit plat, crédible après une soupe.
        "leger": not (long or plaisir or soupe or genre in ("pates", "burger", "pizza")),
        "simple": not long and (0 < duree <= 30 or bool(tags & {"Rapide", "Sur le pouce", "Tartines"})
                                or bool(_SIMPLES & titre)),
        "long": long, "froid": bool(tags & {"Plat froid", "Salade"}) or "salade" in titre,
        "reste": reste, "lot": reste and (bool(tags & {"Mijoté", "Gratin"}) or bool(_LOTS & titre)),
        # Recette qui cuisine un reste (« Croquettes au reste de dinde ») : lequel.
        "cuisine_reste": VIANDES & titre if _CUISINE_RESTES.search(nom) else frozenset(),
        "du_reste": origine_du_reste(nom_ecrit),
        "four": bool(tags & {"Gratin", "Pizza"} or _FOUR.search(_norm(nom_ecrit))
                     or _PATES_FOUR.search(_norm(ingredients))),
        "repas": not (types := set(recipe_types(r))) or bool(types - EXCLUS_REPAS - {"Entrée"}),
        # Choisie pour ce moment et pas encore faite (l'état seul est mis par défaut).
        "moment": moment, "a_essayer": r.get("etat") == "À essayer" and bool(moment),
        "saisons": frozenset(tags & set(SAISON_TAGS)),
    }


def de_saison(p: dict, jour: date) -> bool:
    return not p["saisons"] or saison(jour) in p["saisons"]


def moitie(jour: date) -> str:
    """Moitié froide (automne, hiver) ou chaude de l'année."""
    return "froide" if saison(jour) in ("Automne", "Hiver") else "chaude"


class Catalogue:
    """Recettes du livre retrouvées par identifiant ou par nom, avec leur profil."""

    def __init__(self, recettes: list[dict], ingredients: dict[str, str] | None = None,
                 durees: dict[str, int] | None = None, proteines: dict[str, float | None] | None = None):
        self.recettes = {r["id"]: r for r in recettes}
        self._ings, self._durees, self._proteines = ingredients or {}, durees or {}, proteines or {}
        self._par_cle: dict[str, str] = {}
        for r in sorted(recettes, key=lambda r: (recipe_nature(r) != "Ingrédient", r["nom"], r["id"])):
            self._par_cle.setdefault(cle(r["nom"]), r["id"])
        self._profils: dict[str, dict] = {}

    def par_id(self, rid: str) -> dict | None:
        if rid not in self.recettes:
            return None
        if rid not in self._profils:
            r = self.recettes[rid]
            self._profils[rid] = profil(r["nom"], r, self._ings.get(rid, ""), self._durees.get(rid, 0),
                                       self._proteines.get(rid))
        return self._profils[rid]

    def trouver(self, nom: str, rid: str = "") -> dict:
        """Profil d'un plat : par identifiant, par nom, par brique dont le nom
        est plus long (« Steak de bœuf parfaitement cuit »), sinon texte libre."""
        k = cle(nom)
        rid = rid if rid in self.recettes else self._par_cle.get(k, "")
        if not rid and k:
            voulus = set(k.split())
            proches = [(len(c.split()), c, i) for c, i in self._par_cle.items()
                       if voulus < set(c.split()) and recipe_nature(self.recettes[i]) == "Ingrédient"]
            rid = min(proches)[2] if proches else ""
        return self.par_id(rid) or profil(nom)

    def tous(self) -> list[dict]:
        return [self.par_id(rid) for rid in sorted(self.recettes, key=lambda i: (self.recettes[i]["nom"], i))]
