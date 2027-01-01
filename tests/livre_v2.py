"""Livre de recettes inventé pour les tests de la 2.0 : assez de plats pour
remplir une semaine équilibrée. Aucune donnée réelle."""


def _i(nom, quantite="", unite=""):
    return {"nom": nom, "quantite": str(quantite), "unite": unite}


# (id, nom, minutes, base Notion, tags, ingrédients pour 4)
PLATS = [
    ("v01", "Blanquette de dinde aux carottes", 90, ["Viande"], ["Mijoté"],
     [_i("sauté de dinde", 600, "g"), _i("carottes", 600, "g"), _i("riz", 280, "g"), _i("crème", 20, "cl")]),
    ("v02", "Chili aux haricots rouges", 60, ["Viande"], ["Mijoté"],
     [_i("boeuf haché", 400, "g"), _i("haricots rouges", 480, "g"), _i("poivrons", 400, "g"), _i("riz", 240, "g")]),
    ("v03", "Bourguignon aux carottes", 150, ["Viande"], ["Mijoté"],
     [_i("boeuf", 600, "g"), _i("carottes", 600, "g"), _i("pommes de terre", 800, "g")]),
    ("v04", "Curry de pois chiches aux épinards", 35, ["Végé"], ["Mijoté"],
     [_i("pois chiches", 600, "g"), _i("épinards", 500, "g"), _i("skyr", 300, "g"), _i("riz complet", 260, "g")]),
    ("v05", "Parmentier aux lentilles", 50, ["Végé"], ["Gratin"],
     [_i("lentilles vertes", 320, "g"), _i("carottes", 500, "g"), _i("pommes de terre", 800, "g"),
      _i("gruyère râpé", 100, "g")]),
    ("v06", "Colin au citron et épinards", 20, ["Poisson"], ["Rapide"],
     [_i("dos de colin", 600, "g"), _i("épinards", 600, "g"), _i("citron", 1), _i("riz", 240, "g")]),
    ("v07", "Saumon au four et brocolis", 25, ["Poisson"], ["Rapide"],
     [_i("pavés de saumon", 500, "g"), _i("brocolis", 640, "g"), _i("quinoa", 240, "g")]),
    ("v08", "Omelette aux champignons", 15, ["Œuf"], ["Rapide"],
     [_i("oeufs", 10), _i("champignons", 400, "g"), _i("gruyère râpé", 100, "g"), _i("pain complet", 240, "g")]),
    ("v09", "Soupe de lentilles corail", 25, ["Végé"], ["Soupe"],
     [_i("lentilles corail", 320, "g"), _i("carottes", 500, "g"), _i("chèvre frais", 160, "g")]),
    ("v10", "Escalopes de dinde au paprika et petits pois", 20, ["Viande"], ["Rapide"],
     [_i("escalopes de dinde", 500, "g"), _i("petits pois surgelés", 500, "g"), _i("semoule", 240, "g")]),
    ("v11", "Nouilles sautées au tofu", 20, ["Végé"], ["Wok"],
     [_i("tofu", 500, "g"), _i("carottes", 400, "g"), _i("nouilles", 280, "g"), _i("oeufs", 3)]),
    ("v12", "Pizza jambon et crudités", 30, ["Viande"], ["Pizza"],
     [_i("pâte à pizza", 600, "g"), _i("jambon", 160, "g"), _i("mozzarella", 250, "g"), _i("carottes", 400, "g")]),
    ("v13", "Salade tiède de poulet aux haricots verts", 25, ["Viande"], ["Salade"],
     [_i("filets de poulet", 500, "g"), _i("haricots verts", 600, "g"), _i("pommes de terre", 700, "g")]),
    ("v14", "Pâtes aux poireaux et petits pois", 20, [], ["Pâtes"],
     [_i("pâtes complètes", 360, "g"), _i("poireaux", 600, "g"), _i("petits pois surgelés", 300, "g"),
      _i("parmesan", 100, "g")]),
    ("v15", "Salade de lentilles aux œufs", 15, ["Œuf"], ["Sur le pouce"],
     [_i("lentilles vertes", 240, "g"), _i("oeufs", 8), _i("betteraves", 480, "g")]),
    ("v16", "Sardines et crudités", 10, ["Poisson"], ["Sur le pouce"],
     [_i("sardines", 400, "g"), _i("carottes", 480, "g"), _i("pain complet", 240, "g")]),
    ("v17", "Poulet aux poivrons", 55, ["Viande"], ["Mijoté"],
     [_i("cuisses de poulet", 700, "g"), _i("poivrons", 600, "g"), _i("tomates", 400, "g"), _i("riz", 240, "g")]),
    ("v18", "Truite aux courgettes", 25, ["Poisson"], [],
     [_i("filets de truite", 520, "g"), _i("courgettes", 700, "g"), _i("boulgour", 240, "g")]),
    # Fiches incomplètes, comme il y en a toujours.
    ("v19", "Gratin du voisin", 40, [], [], []),
    ("v20", "Steak grillé", 10, ["Viande"], ["Rapide"], [_i("steaks", 480, "g")]),
    ("v21", "Tajine sans quantités", 60, ["Viande"], ["Mijoté"], [_i("agneau"), _i("carottes", 600, "g")]),
]
GARNITURES = [("g01", "Haricots verts à l'ail", 15, [_i("haricots verts surgelés", 600, "g")]),
              ("g02", "Poêlée de champignons", 15, [_i("champignons", 600, "g")])]


def recettes() -> list[dict]:
    """Recettes au format de `notion.get_all_recipes`."""
    commun = {"url": "", "notion_url": "", "note": "", "etat": "", "moment": "", "image": ""}
    return ([{**commun, "id": i, "nom": n, "repas": ["Plat"], "base": b, "tags": t, "nature": "Recette"}
             for i, n, _d, b, t, _ in PLATS]
            + [{**commun, "id": i, "nom": n, "repas": [], "base": ["Légume"], "tags": [], "nature": "Ingrédient"}
               for i, n, _d, _ in GARNITURES])


def lignes_du_cache() -> list[tuple[str, str, list[dict], int]]:
    """(id, nom, ingrédients, minutes) à enregistrer dans la base locale."""
    return [(i, n, ings, d) for i, n, d, _b, _t, ings in PLATS] + [(i, n, ings, d) for i, n, d, ings in GARNITURES]
