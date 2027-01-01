"""Plats inventés dont les fiches sont écrites comme dans la vraie vie : trois
noms pour les oignons, des quantités restées dans le nom, des basiques. Servent
aux tests de la 2.1 et à la base d'essai `base_2_0_0.sql`."""

from tests.livre_v2 import _i

BROUILLONS = [
    ("w01", "Tourte de l'aviateur", 25, ["Viande"], ["Rapide"],
     [_i("Oignon jaune", 2), _i("lardons \"selon préférence\"", 200, "g"), _i("Œufs", 2), _i("Jaunes d'œufs", 2),
      _i("Unité cube de bouillon de volaille", 1), _i("Quelques brins de ciboulette"),
      _i("huile d'olive", 2, "c. à s."), _i("sel"), _i("poivre + 5 baies"), _i("moutarde de Dijon", 1, "c. à s."),
      _i("lait", 20, "cl")]),
    ("w02", "Marmite du phare", 25, ["Viande"], ["Rapide"],
     [_i("Unité oignon", 1), _i("Oignon rouge", 1), _i("filets de poulet", 500, "g"), _i("Bouillon de légumes", 1),
      _i("blancs d'œufs", 3), _i("farine", 50, "g"), _i("paprika", 1, "c. à c."), _i("eau", 1, "l")]),
    ("w03", "Poêlée du port", 20, ["Viande"], ["Rapide"],
     [_i("oignons", 2), _i("escalope de poulet", 400, "g"), _i("Gros œufs", 4), _i("paprika", 1, "c. à c.")]),
]


def recettes() -> list[dict]:
    commun = {"url": "", "notion_url": "", "note": "", "etat": "", "moment": "", "image": ""}
    return [{**commun, "id": i, "nom": n, "repas": ["Plat"], "base": b, "tags": t, "nature": "Recette"}
            for i, n, _d, b, t, _ in BROUILLONS]


def lignes_du_cache() -> list[tuple[str, str, list[dict], int]]:
    return [(i, n, ings, d) for i, n, d, _b, _t, ings in BROUILLONS]
