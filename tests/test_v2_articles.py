"""2.1 : des lignes de recettes aux articles qu'on achète."""

import pytest

from app.services.articles import article, nettoyer, noms_du_placard, reunir


def _i(nom, quantite="", unite="", recette="A"):
    return {"nom": nom, "quantite": quantite, "unite": unite, "recette": recette}


@pytest.mark.parametrize("brut, nom, quantite, unite", [
    (("Unité oignon", "1"), "oignons", "1", ""),
    (("Quelques brins de ciboulette",), "ciboulette", "", ""),
    (('lardons "selon préférence"', "200", "g"), "lardons", "200", "g"),
    (("dl de lait", "3"), "lait", "3", "dl"),
    (("500g de cerises",), "cerises", "500", "g"),
    (("&oelig;ufs", "2"), "œufs", "2", ""),
    (("jus de citron", "2", "c. à s."), "citrons", "1", ""),
    (("tours de moulin de poivre au goût", "3"), "poivre", "", ""),
    (("petits pois", "300", "g"), "petits pois", "300", "g"),
    (("saumon fumé", "4", "tranche"), "saumon fumé", "4", "tranche"),
    (("tomates pelées", "1", "boîte"), "tomates pelées ou concassées", "1", "boîte"),
    (("crème de soja", "20", "cl"), "crème de soja", "20", "cl"),
    (("beurre de cacahuète", "50", "g"), "beurre de cacahuète", "50", "g")])
def test_noms_nettoyes(brut, nom, quantite, unite):
    a = article(_i(*brut))
    assert (a["nom"], a["quantite"], a["unite"]) == (nom, quantite, unite)


def test_eau_et_lignes_vides_de_sens():
    assert nettoyer([_i("eau tiède", "20", "cl"), _i("Pour la farce")]) == []
    assert article(_i("eau gazeuse"))


@pytest.mark.parametrize("nom, basique", [
    ("huile d'olive", True), ("farine complète", True), ("paprika", True), ("moutarde de Dijon", True),
    ("cube de bouillon de volaille", True), ("ail en poudre", True), ("levure fraîche", False), ("ail", False),
    ("beurre", False), ("poivrons rouges", False), ("riz", False)])
def test_basiques(nom, basique):
    assert article(_i(nom))["basique"] is basique


def test_oignons_sur_une_ligne():
    [o] = reunir(nettoyer([_i("Oignon jaune", "3"), _i("unité oignon", "1", recette="B"), _i("oignon rouge", "2")]))
    assert (o["nom"], o["quantite"], o["precision"], o["recettes"]) == ("oignons", "6", "dont 2 rouges", ["A", "B"])
    [r] = reunir(nettoyer([_i("oignons rouges", "2")]))
    assert r["precision"] == "rouges"


def test_jaunes_et_blancs_viennent_des_memes_oeufs():
    [o] = reunir(nettoyer([_i("jaunes d'œufs", "2"), _i("blancs d'oeufs", "3"), _i("Œufs", "4")]))
    assert (o["nom"], o["quantite"]) == ("œufs", "7")


def test_ce_qui_ne_se_confond_pas():
    lignes = reunir(nettoyer([_i("tomates", "3"), _i("tomates cerises", "250", "g"), _i("sauce tomate", "1", "pot"),
                              _i("jambon cru", "4"), _i("jambon blanc", "2")]))
    assert len(lignes) == 5


def test_placard_d_avant():
    assert "bouillon" in noms_du_placard(["cube de bouillon de volaille"])
    assert "oignon" not in noms_du_placard(["oignon rouge"])


@pytest.mark.parametrize("nom,rayon", [
    ("haricots verts surgelés", "Surgelés"), ("sardines", "Épicerie salée"), ("pâte à pizza", "Pain & boulangerie"),
    ("flocons d'avoine", "Épicerie sucrée"), ("feuilles de lasagne", "Épicerie salée"), ("maïs", "Épicerie salée"),
    ("aiguillettes de canard", "Viande & poisson"), ("piments", "Épicerie salée")])
def test_rayon_du_magasin(nom, rayon):
    from app.categories import categorize
    assert categorize(nom) == rayon
