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


# ── 2e revue du coach : unités inconnues, confiance, conditionnements, fautes ──


def test_unite_inconnue_non_chiffree_et_confiance_baisse():
    """Muffins WW : « 1 pt » d'œufs et de farine n'est plus compté 0 en
    silence ; les deux lignes sont listées et la confiance tombe."""
    muffins = _ings([("œufs", "1", "pt"), ("farine", "1", "pt"), ("lait écrémé", "120", "ml"),
                     ("huile d'olive", "0.5", "cuillère à café"), ("levure chimique", "0.25", "sachet"),
                     ("jambon blanc dégraissé", "50", "g"), ("gruyère allégé", "40", "g"),
                     ("sel", "", ""), ("poivre", "", "")])
    r = estimate_nutrition(muffins, 4)
    assert r["non_chiffres"] == ["œufs : unité « pt » inconnue", "farine : unité « pt » inconnue"]
    assert r["confiance"] == "Mauvaise"
    corrige = estimate_nutrition(_ings([("œufs", "55", "g"), ("farine", "60", "g")]) + muffins[2:], 4)
    assert corrige["non_chiffres"] == [] and corrige["confiance"] == "Bonne"
    assert abs(corrige["calories"] - 129) <= 129 * 0.15


def test_ingredient_calorique_sans_quantite_baisse_la_confiance():
    """Chakchouka : courgettes et huile sans quantité → plus « Bonne »."""
    base = [("Coulis de tomate bio Mutti", "400", "g"), ("Oignon nouveau", "1", ""), ("Ail", "1", "gousse"),
            ("Paprika", "1", "c. à c."), ("Sucre roux en poudre", "1", "c. à c."),
            ("Tiges de basilic effeuillées", "", ""), ("Tiges de persil", "", ""), ("Oeufs", "4", ""),
            ("Sel", "", ""), ("Poivre", "", "")]
    avant = estimate_nutrition(_ings(base + [("Courgettes", "", ""), ("Huile d'olive", "", "")]), 4)
    assert avant["confiance"] == "Mauvaise"
    assert avant["non_chiffres"] == ["Courgettes : sans quantité", "Huile d'olive : sans quantité"]
    # « c. à s. » sans nombre : une cuillère supposée, et dit
    une = estimate_nutrition(_ings(base + [("Courgettes", "", ""), ("Huile d'olive", "", "c. à s.")]), 4)
    assert une["confiance"] == "Moyenne" and une["non_chiffres"] == ["Courgettes : sans quantité"]
    assert une["hypotheses"] == ["Huile d'olive : sans quantité, 1 c. à s. supposé = 13 g"]
    apres = estimate_nutrition(_ings(base + [("Courgettes", "400", "g"), ("Huile d'olive", "20", "g")]), 4)
    assert apres["confiance"] == "Bonne" and apres["non_chiffres"] == []
    assert abs(apres["calories"] - 180) <= 180 * 0.15


def test_sachet_de_fromage_pese_son_conditionnement():
    assert _to_grams("1", "fromages à pizza", "sachet") == 150
    assert _to_grams("1", "fromages à pizza", "paquet") == 150
    assert _to_grams("1", "paquets de lasagnes", "") == 300     # libellé « paquets de » : pièce connue
    assert _to_grams("1", "lardons", "paquet") == 200
    assert _to_grams("0.5", "spaghetti", "paquet") == 250
    assert _to_grams("1", "sucre vanillé", "sachet") == 7.5      # pièce connue, inchangé
    assert _to_grams("1", "bidule", "sachet") is None
    r = estimate_nutrition(_ings([("fromages à pizza", "1", "sachet"), ("farine", "250", "g")]), 2)
    assert r["hypotheses"] == ["fromages à pizza : 1 sachet = 150 g (conditionnement courant de 150 g)"]


def test_fautes_courantes_des_libelles():
    assert _match_food("galette de sarasin") == _match_food("galette de sarrasin") is not None
    assert _to_grams("1", "galette de sarasin", "") == 95
    assert _to_grams("2", "morceau de fromage a Raclette", "") == 50
    assert _to_grams("2", "fromage à raclette", "tranches") == 50
    assert _to_grams("3", "Éufs", "") == 165
    assert _match_food("mozarella") == _match_food("mozzarella")
    assert _match_food("emmenthal râpé") == _match_food("emmental")
    assert _match_food("neufchâtel") != _match_food("œufs")   # « euf » au milieu d'un mot : intact


def test_galette_raclette_proche_du_coach():
    galette = _ings([("galette de sarrasin", "95", "g"), ("fromage à raclette", "50", "g"),
                     ("Champignons de Paris", "50", "g"), ("Oignon", "30", "g"), ("jambon", "40", "g"),
                     ("Salade (mâche)", "30", "g")])
    r = estimate_nutrition(galette, 1)
    assert abs(r["calories"] - 399) <= 399 * 0.15
    assert abs(r["proteines"] - 26.9) <= 26.9 * 0.15


def test_aliments_des_recettes_sans_ingredients():
    # Reconnus et pesés, unité dans le champ ou dans le libellé.
    assert _to_grams("8", "feuilles de brick", "") == 136 == _to_grams("8", "brick", "feuilles")
    assert _to_grams("20", "noix de cajou", "") == 30           # « noix » : l'aliment, pas l'unité
    assert _to_grams("2", "noix de cajou", "poignées") == 60
    assert _to_grams("16", "cerneaux de noix", "") == 40
    assert _to_grams("2", "chocolat noir", "carrés") == 16 == _to_grams("2", "carrés de chocolat noir", "")
    assert _to_grams("1", "noix de beurre", "") == 10            # l'unité « noix » marche toujours
    assert _match_food("poulpe")[1] == 15
    assert _match_food("mélange de légumes surgelés")[1] == 2
    assert _match_food("bouillon de légumes") == _match_food("jus de pois chiches") == (0, 0, 0, 0)
    assert _match_food("épices guacamole") == (0, 0, 0, 0)
    assert _match_food("graines de courge")[1] == 30 and _match_food("courge")[1] == 1


def test_une_tranche_n_est_pas_le_pain_entier():
    assert _to_grams("2", "pain complet", "tranche") == 80 == _to_grams("2", "pain complet", "tranche(s)")
    assert _to_grams("1", "pain complet", "") == 200
    assert _to_grams("3", "baguette", "tranches") == 45 and _to_grams("1", "baguette", "") == 250
    assert _to_grams("2", "jambon", "tranche") == 80


def test_gnocchis_viande_maigre_thon_et_soja_sucre():
    assert _match_food("gnocchis")[1] == 4.5                     # pas des pâtes sèches (12,5)
    assert _match_food("viande hachée 5%") == _match_food("boeuf 5 % MG") == (130, 21, 0, 5)
    assert _match_food("viande hachée 15%") == _match_food("viande hachée")
    assert _match_food("steaks de thon") == _match_food("thon")
    assert _match_food("sauce soja sucrée") == (250, 3, 58, 0)


def test_sardines_egouttees():
    assert _match_food("sardines à l'huile d'olive") == _match_food("sardines") == (200, 25, 0, 11)
    assert _to_grams("1", "boîte de sardines à l'huile", "") == _to_grams("1", "sardines", "boîte") == 95
    assert _to_grams("4", "sardines", "") == 100
    assert estimate_nutrition(_ings([("sardines", "95", "g")]), 1)["proteines"] == pytest.approx(23.8, abs=0.1)


def test_graines_de_sesame_en_decor_ne_font_pas_douter():
    r = estimate_nutrition(_ings([("poulet", "400", "g"), ("graines de sésame", "", "")]), 4)
    assert r["doutes"] == [] and r["non_chiffres"] == ["graines de sésame : sans quantité"]
