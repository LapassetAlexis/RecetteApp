"""Un ingrédient aux unités différentes tient sur une ligne ; quantités à acheter arrondies."""

import pytest

from app.services.coursesu_liste import analyser_liste
from app.services.shopping_list import apply_check, purge_orphans, set_masque, shopping_view
from app.text_utils import round_for_shopping

TOMATES = "tomate|+tomate|masse"


def _data(**plus):
    return {"liste_courses": [
        {"nom": "Tomates", "quantite": "3", "unite": "", "key": "tomate|"},
        {"nom": "Tomates", "quantite": "150", "unite": "g", "key": "tomate|masse"},
        {"nom": "Riz", "quantite": "200", "unite": "g", "key": "riz|masse"}], **plus}


def _tomates(data):
    return [v for v in shopping_view(data)["articles"] if v["nom"] == "Tomates"]


def test_une_seule_ligne_sans_conversion():
    [ligne] = _tomates(_data())
    assert ligne["key"] == TOMATES and ligne["qte"] == "3 + 150 g"
    assert shopping_view(_data())["nb_total"] == 2


def test_cocher_puis_decocher_la_ligne():
    data = _data()
    assert apply_check(data, TOMATES, True, strict=True)
    assert set(data["courses_checked"]) == {"tomate|", "tomate|masse"}
    assert _tomates(data)[0]["checked"]
    assert apply_check(data, TOMATES, False, strict=True)
    assert data["courses_checked"] == [] and not _tomates(data)[0]["checked"]


def test_partie_deja_prise_gardee():
    """Les 3 tomates sont prises : il ne reste que 150 g, et cocher finit la ligne."""
    data = _data(courses_checked=["tomate|"])
    [ligne] = _tomates(data)
    assert (ligne["key"], ligne["qte"], ligne["deja_pris"], ligne["checked"]) == ("tomate|masse", "150 g", "3", False)
    apply_check(data, ligne["key"], True, strict=True)
    [ligne] = _tomates(data)
    assert ligne["checked"] and ligne["qte"] == "3 + 150 g"
    # Décochée après rechargement : seul ce que cette coche avait pris revient.
    apply_check(data, ligne["key"], False, strict=True)
    [ligne] = _tomates(data)
    assert (ligne["key"], ligne["qte"], ligne["deja_pris"], ligne["checked"]) == ("tomate|masse", "150 g", "3", False)


def test_le_dernier_geste_seulement_puis_toute_la_ligne():
    data = _data()
    apply_check(data, "tomate|masse", True, strict=True)
    apply_check(data, "tomate|", True, strict=True)
    assert _tomates(data)[0]["key"] == "tomate|"
    apply_check(data, "tomate|", False, strict=True)
    apply_check(data, "tomate|masse", False, strict=True)
    apply_check(data, TOMATES, True, strict=True)          # un seul geste : une seule clé, comme avant
    assert _tomates(data)[0]["key"] == TOMATES
    purge_orphans(data)
    assert set(data["courses_lots"]) == {"tomate|", "tomate|masse"}


def test_masquer_la_ligne_masque_les_deux():
    data = _data()
    assert set_masque(data, TOMATES, True)
    assert _tomates(data) == [] and len(shopping_view(data)["masques"]) == 1
    assert set_masque(data, TOMATES, False) and len(_tomates(data)) == 1


def test_cle_inconnue_refusee():
    data = _data()
    assert not apply_check(data, "poire|+pomme|masse", True, strict=True)
    assert not set_masque(data, "poire|+pomme|masse", True)


@pytest.mark.parametrize("quantite,unite,attendu", [
    ("2.25", "", "3"), ("2,25", "œufs", "3"), ("1.5", "unités", "2"), ("2", "œufs", "2"),
    ("0.5", "c. à s.", "0.5"), ("1.5", "pincée", "1.5"), ("0.5", "verre", "0.5"),
    ("0.5", "c. à thé", "0.5"), ("0.5", "cm", "0.5"), ("0.5", "livre", "0.5")])
def test_quantite_a_acheter(quantite, unite, attendu):
    q = round_for_shopping({"nom": "x", "quantite": quantite, "unite": unite})["quantite"]
    assert str(q).replace(",", ".") == attendu


def test_cocher_une_ligne_en_partie_prise_ne_change_pas_la_version():
    """Sinon la page publique se recharge à chaque coche."""
    pris = shopping_view(_data(courses_checked=["tomate|"]))
    tout = shopping_view(_data(courses_checked=["tomate|", "tomate|masse"]))
    assert pris["version"] == tout["version"]


@pytest.mark.parametrize("ligne,article,quantite", [
    ("Oignon (3 + quelques rondelles)", "Oignon", 3), ("Basilic (quelques feuilles + 2 pot)", "Basilic", 2)])
def test_courses_u_ignore_la_partie_non_chiffree(ligne, article, quantite):
    a = analyser_liste(ligne)["articles"][0]
    assert (a["article"], a["quantite"]) == (article, quantite)
