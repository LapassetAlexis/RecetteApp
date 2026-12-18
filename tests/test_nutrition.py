"""Estimation nutritionnelle : reconnaissance des aliments, conversions en
grammes, et cas relevés par la revue nutrition des recettes."""

import pytest

from app.nutrition import _match_food, _to_grams, estimate_nutrition


def _ings(lignes):
    return [{"nom": n, "quantite": q, "unite": u} for n, q, u in lignes]


def test_to_grams_units_and_pieces():
    assert _to_grams("200", "g de pâtes") == 200
    assert _to_grams("1", "kg de farine") == 1000
    assert _to_grams("20", "cl de crème") == 200
    assert _to_grams("2", "courgettes") == 500      # 2 × 250 g
    assert _to_grams("1", "oignon") == 100
    assert _to_grams("", "huile d'olive") is None   # pas de quantité
    assert _to_grams("", "farine", "g") is None     # « g » sans nombre : poids inconnu


def test_to_grams_spoons_depend_on_food():
    assert _to_grams("2", "cuillères à café d'huile d'olive", "") == 9      # 2 × 4,5 g
    assert _to_grams("1", "cuillère à soupe de persil", "") == 15
    assert _to_grams("2", "huile", "c. à s.") == 26                         # 2 × 13 g
    assert _to_grams("8", "farine", "cuillères à soupe") == 80              # 8 × 10 g
    assert _to_grams("2", "miel", "cuillères à café") == 14
    assert _to_grams("6", "c. à soupe Huile d'olive", "") == 78            # unité en tête
    assert _to_grams("2", "cuillerées à soupe d’huile", "") == 26
    assert _to_grams("4", "huile", "cuillère\xa0àéº") == 52                 # saisie abîmée


def test_to_grams_pieces_use_food_weight():
    assert _to_grams("2", "avocats", "") == 300
    assert _to_grams("4", "œufs", "") == 220
    assert _to_grams("4", "Éuf", "unités") == 220
    assert _to_grams("3", "oeufs", "œufs") == 165
    assert _to_grams("4", "Pomme de terre", "") == 520
    assert _to_grams("2", "poireaux", "") == 300
    assert _to_grams("2", "thon", "boîtes") == 280
    assert _to_grams("1", "boule de mozzarella", "") == 125
    assert _to_grams("3", "jambon de parme", "tranche") == 60
    assert _to_grams("1", "bidule inconnu", "") is None   # pas de poids inventé


def test_to_grams_quantity_with_unit_text():
    assert _to_grams("90g", "chocolat", "g") == 90
    assert _to_grams("300 g", "épinards frais", "") == 300
    assert _to_grams("150 ml", "lait écrémé", "") == 150
    assert _to_grams("1 gousse", "ail", "") == 5
    assert _to_grams("1/2", "oignon rouge", "") == 50
    assert _to_grams("1 1/2", "oignon", "") == 150
    assert _to_grams("1", "noix Beurre", "") == 10
    assert _to_grams("4", "unités Éuf", "") == 220        # unité recollée au nom par le formulaire
    assert _to_grams("1", "Reblochon", "") == 450
    assert _to_grams("1", "pavé", "environ 300 g sans les extrémités") == 300


def test_to_grams_large_count_without_unit_is_grams():
    assert _to_grams("600", "Viande de veau", "") == 600
    assert _to_grams("800", "pommes de terre", "") == 800


def test_to_grams_clamps_absurd():
    assert _to_grams("7000", "épinards", "g") is None


@pytest.mark.parametrize("label, kcal", [
    ("g de pâtes courtes", 355),
    ("avocats", 160),
    ("œufs", 145),
    ("Bœuf haché", 200),
    ("Steak haché", 190),
    ("Viande de veau", 150),
    ("pommes de terre", 80),
    ("poireaux", 30),
    ("Maïzena", 350),
    ("petits pois", 80),
    ("chou-fleur", 25),
    ("lait de coco", 200),
    ("blancs de poulet", 110),
])
def test_match_food(label, kcal):
    assert _match_food(label)[0] == kcal


def test_match_food_zero_and_unknown():
    assert _match_food("Sel") == (0, 0, 0, 0)
    assert _match_food("Façonnage") == (0, 0, 0, 0)
    assert _match_food("cannelés") == (0, 0, 0, 0)
    assert _match_food("boeuf")[0] == 200            # « boeuf » n'est pas un œuf
    assert _match_food("truc inconnu xyz") is None


def test_estimate_confiance_levels():
    good = estimate_nutrition(_ings([("g de pâtes", "200", ""), ("g de boeuf", "100", "")]), 2)
    assert good["confiance"] == "Bonne"
    bad = estimate_nutrition(_ings([("g de pâtes", "200", ""), ("machin inconnu", "1", ""),
                                    ("truc bidule", "1", "")]), 2)
    assert bad["confiance"] == "Mauvaise"


def test_zero_foods_count_as_recognised():
    n = estimate_nutrition(_ings([("g de pâtes", "100", ""), ("sel", "", ""), ("poivre", "", "")]), 1)
    assert n["matched"] == 3 and n["confiance"] == "Bonne"
    assert n["calories"] == 355


def test_estimate_nutrition_per_portion():
    n = estimate_nutrition(_ings([("g de pâtes", "200", ""), ("g de boeuf", "100", "")]), servings=2)
    assert n["calories"] == round((355 * 2 + 200) / 2)
    assert n["proteines"] == round((12.5 * 2 + 19) / 2, 1)
    assert n["source"] == "estimation"


def test_estimate_nutrition_no_match():
    assert estimate_nutrition([{"nom": "machin inconnu", "quantite": "1", "unite": ""}], 4) is None
    assert estimate_nutrition(_ings([("sel", "", "")]), 4) is None
    assert estimate_nutrition([], 4) is None


# ── Cas de la revue nutrition ────────────────────────────────────────────


def test_avocat_farci_counts_the_avocados():
    n = estimate_nutrition(_ings([
        ("avocats", "2", ""), ("thon au naturel", "100", "g"), ("tomates cerises", "2", ""),
        ("oignon", "1", ""), ("sauce au yaourt", "2", "c. à s."), ("Sel et poivre", "", ""),
    ]), 2)
    assert 300 <= n["calories"] <= 360          # revue : 329 kcal
    assert n["total"] == n["matched"]


def test_mini_quiche_thon_lipids_are_sane():
    # Affiché avant : 3136 kcal et 247 g de lipides par part (cuillères comptées 100 g).
    n = estimate_nutrition(_ings([
        ("thon", "2", "boîtes"), ("oignon", "2", "petits"), ("lait écrémé", "200", "ml"),
        ("yaourt", "4", ""), ("oeufs", "6", ""), ("farine", "8", "cuillères à soupe"),
        ("gruyère allégé", "240", "g"), ("huile d'olive", "8", "cuillères à café"),
        ("sel", "", ""), ("poivre", "", ""),
    ]), 4)
    assert 560 <= n["calories"] <= 690          # revue : 622 kcal
    assert n["lipides"] < 40


def test_tajine_de_veau_units_in_label():
    # Affiché avant : 1032 kcal / 3,8 g de protéines.
    n = estimate_nutrition(_ings([
        ("Viande de veau", "600", "g"), ("Carotte", "3", ""), ("Oignon", "3", ""),
        ("Pomme de terre", "4", ""), ("Poivron rouge", "1", ""), ("Courgette", "1", ""),
        ("Tomate", "1", ""), ("bouquet Coriandre", "0.5", ""), ("c. à soupe Ras el-hanout", "1", ""),
        ("c. à soupe Huile d'olive", "6", ""), ("verre Eau", "0.5", ""), ("Sel poivre", "", ""),
    ]), 6)
    assert 350 <= n["calories"] <= 430          # revue : 392 kcal
    assert n["proteines"] > 20


def test_tartiflette_parasite_pepper_line_is_harmless():
    n = estimate_nutrition(_ings([
        ("Pomme de terre", "1.5", "kg"), ("Lardons fumés", "150", "g"), ("Reblochon", "1", ""),
        ("Oignon", "3", ""), ("Crème fraîche", "20", "cl"), ("Ail", "2", "gousse"),
        ("c. à soupe Huile", "1", ""), ("noix Beurre", "1", ""), ("Sel", "", ""), ("Poivre", "1.5", "kg"),
    ]), 6)
    assert n["proteines"] > 20                  # reblochon reconnu
    assert n["matched"] == n["total"]
