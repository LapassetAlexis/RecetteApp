"""Courses U : lecture de la liste collée (titres, repas, quantités et
unités), conversion en nombre de produits et tri par prix unitaire. Le
serveur MCP et l'IA sont simulés : aucun test ne touche au vrai panier."""

import pytest

from app.services import coursesu_mcp as mcp
from app.services.coursesu_liste import (
    analyser_liste,
    convertir_quantite,
    parse_liste,
    poids_piece,
    prix_comparable,
    trier_par_prix,
)
from tests.test_coursesu import FauxSite, _attendre, _ia, produit


@pytest.fixture
def site(client, monkeypatch):
    s = FauxSite()
    monkeypatch.setattr(mcp, "appeler", s)
    return s

def _court(lignes):
    return [{"article": x["article"], "quantite": x["quantite"]} for x in lignes]


def test_parse_liste_quantites_et_puces():
    lignes = parse_liste("- lait demi-écrémé\n2 yaourts nature\npain de mie x3\n\n* beurre (2)\n3x oeufs\n")
    assert _court(lignes) == [
        {"article": "lait demi-écrémé", "quantite": 1},
        {"article": "yaourts nature", "quantite": 2},
        {"article": "pain de mie", "quantite": 3},
        {"article": "beurre", "quantite": 2},
        {"article": "oeufs", "quantite": 3},
    ]
    assert lignes[0]["besoin"] is None and lignes[0]["texte"] == "lait demi-écrémé"


def test_parse_liste_garde_les_mesures_et_fusionne_les_doublons():
    lignes = _court(parse_liste("500 g de farine\nLait demi-écrémé\n2 lait demi ecreme\n99 bananes"))
    assert lignes[0] == {"article": "500 g de farine", "quantite": 1}
    assert lignes[1] == {"article": "Lait demi-écrémé", "quantite": 3}
    assert lignes[2] == {"article": "99 bananes", "quantite": 1}


def test_parse_liste_plafonne_a_24():
    assert _court(parse_liste("lait x20\nlait x10")) == [{"article": "lait", "quantite": 24}]


# Liste du planning telle qu'Alexis l'a collée le 17/12.
LISTE_PLANNING = """📝 Repas libres (ingrédients à acheter) :
- Soupe (dimanche soir)
- Restes (lundi soir)


— Fruits & légumes —
- Brocolis (150 g)
- Carotte (6)
- Courgettes (2)
- Navets (10)
- Oignons (2)
- Poivron rouge (1)
- Poivron vert (1)
- Tomates (3)

— Épicerie salée —
- Concentré de tomates (2 boîte)
- Nouilles chinoises (150 g)
- Pois chiches (400 g)
"""


def test_liste_du_planning_titres_repas_et_quantites():
    r = analyser_liste(LISTE_PLANNING)
    assert r["repas"] == ["Soupe (dimanche soir)", "Restes (lundi soir)"]
    assert r["ignorees"] == ["📝 Repas libres (ingrédients à acheter) :", "— Fruits & légumes —",
                             "— Épicerie salée —"]
    noms = [a["article"] for a in r["articles"]]
    assert noms == ["Brocolis", "Carotte", "Courgettes", "Navets", "Oignons", "Poivron rouge",
                    "Poivron vert", "Tomates", "Concentré de tomates", "Nouilles chinoises", "Pois chiches"]
    par_nom = {a["article"]: a for a in r["articles"]}
    assert par_nom["Brocolis"]["besoin"] == {"valeur": 0.15, "unite": "kg", "libelle": "150 g"}
    assert par_nom["Brocolis"]["rayon"] == "Fruits & légumes" and par_nom["Brocolis"]["quantite"] == 1
    assert par_nom["Carotte"]["besoin"]["unite"] == "piece" and par_nom["Carotte"]["quantite"] == 6
    assert par_nom["Navets"]["quantite"] == 10
    assert par_nom["Concentré de tomates"]["besoin"] == {"valeur": 2, "unite": "cond", "libelle": "2 boîte"}
    assert par_nom["Pois chiches"]["besoin"]["valeur"] == 0.4 and par_nom["Pois chiches"]["rayon"] == "Épicerie salée"
    assert par_nom["Carotte"]["texte"] == "Carotte (6)"


@pytest.mark.parametrize("ligne, valeur, unite", [
    ("lait (1,5 L)", 1.5, "l"), ("crème (20 cl)", 0.2, "l"), ("farine (1 kg)", 1, "kg"),
    ("oeufs (6 pièces)", 6, "piece"), ("thon (3 boîtes)", 3, "cond"), ("jambon (4 tranches)", 4, "autre"),
])
def test_unites_entre_parentheses(ligne, valeur, unite):
    b = parse_liste(ligne)[0]["besoin"]
    assert (b["valeur"], b["unite"]) == (valeur, unite)


def test_titres_varies_et_section_repas_close_par_une_ligne_vide():
    r = analyser_liste("Repas :\n- Gratin\n\n# Crèmerie\n- beurre\n-- Boulangerie --\n- pain\nLégumes :\n- poireau")
    assert r["repas"] == ["Gratin"]
    assert [(a["article"], a["rayon"]) for a in r["articles"]] == [
        ("beurre", "Crèmerie"), ("pain", "Boulangerie"), ("poireau", "Légumes")]


def P(nom, prix, unite, per="kg", package=None):
    return {"name": nom, "price": prix, "unitPrice": {"value": unite, "per": per}, "package": package}


@pytest.mark.parametrize("ligne, prod, quantite, detail", [
    ("Carotte (6)", P("Carotte PRIX MINI - Sachet 2kg", 2.29, 1.15), 1, "6 carotte ≈ 900 g → 1 × 2 kg"),
    ("Brocolis (150 g)", P("Chou brocoli", None, 3.99), 1, "150 g ≈ 1 brocoli (≈ 500 g pièce)"),
    ("Navets (10)", P("Navet", 1.75, 3.49), 3, "10 navets ≈ 1,5 kg → 3 × 500 g"),
    ("Courgettes (2)", P("Courgette", 1.02, 3.79), 2, "2 courgettes ≈ 500 g → 2 × 270 g"),
    ("Tomates (3)", P("Tomate ronde - Filet 1kg", 2.49, 2.49), 1, "3 tomates ≈ 360 g → 1 × 1 kg"),
    ("Poivron rouge (1)", P("Poivron rouge", None, 4.99), 1, "1 poivron rouge : 1 pièce(s), au poids"),
    ("Concentré de tomates (2 boîte)", P("Double concentré de tomates boite 1/2 440g", 1.19, 2.71), 2,
     "2 boîte → 2"),
    ("Nouilles chinoises (150 g)", P("Nouilles chinoises TANO, 250g", 1.85, 7.4), 1, "150 g → 1 × 250 g"),
    ("Pois chiches (400 g)", P("Pois chiches - Boîte 530g", 1.21, 2.29), 1, "400 g → 1 × 530 g"),
    ("Pois chiches (800 g)", P("Pois chiches - Boîte 530g", 1.21, 2.29), 2, "800 g → 2 × 530 g"),
    ("Bananes (6)", P("Banane - Bouquet 5 fruits", None, 0.2, per="pce"), 6, ""),
    ("Jambon (4 tranches)", P("Jambon x4 160g", 2.5, 15.6), 1, "« 4 tranches » non converti : 1, à ajuster"),
])
def test_conversion_en_nombre_de_produits(ligne, prod, quantite, detail):
    a = parse_liste(ligne)[0]
    assert convertir_quantite(a["article"], a["besoin"], prod, a["quantite"]) == {
        "quantite": quantite, "detail": detail}


def test_poids_piece_sur_le_nom_principal_seulement():
    assert poids_piece("Pommes de terre") == ("pomme de terre", 0.15)
    assert poids_piece("Poivron vert") == ("poivron", 0.2)
    assert poids_piece("Concentré de tomates") is None


def test_tri_par_prix_unitaire():
    vues = [
        {"pid": "a", "prix_effectif": {"value": 2.5, "per": "kg"}, "deja_achete": True},
        {"pid": "b", "prix_effectif": None, "prix_unite": None, "prix": 1.0, "format": None, "libelle": "X"},
        {"pid": "c", "prix_effectif": {"value": 0.2, "per": "pce"}},
        {"pid": "d", "prix_effectif": {"value": 1.15, "per": "kg"}},
        {"pid": "e", "prix_effectif": None, "prix_unite": None, "prix": 2.0, "libelle": "Y 500 g"},
    ]
    assert [v["pid"] for v in trier_par_prix(vues)] == ["d", "a", "e", "c", "b"]
    assert prix_comparable(vues[4]) == (4.0, "kg")



# ── Parcours API ────────────────────────────────────────────────────

def test_api_liste_du_planning_sans_titres_ni_repas(client, site, monkeypatch):
    site.recherche["Carotte"] = [
        produit("11", "Carotte bio - Sachet 1kg", 2.4, 2.4, per="kg", package=None, rayon="Légumes"),
        produit("12", "Carotte PRIX MINI - Sachet 2kg", 2.29, 1.15, per="kg", package=None, rayon="Légumes"),
        produit("13", "Carottes râpées", 1.5, None, per="", package=None, rayon="Légumes"),
    ]
    _ia(monkeypatch, None)
    tid = client.post("/api/coursesu/rapprocher", json={"texte": LISTE_PLANNING}).json()["tache"]
    t = _attendre(client, tid)
    r = t["resultat"]
    assert r["repas"] == ["Soupe (dimanche soir)", "Restes (lundi soir)"] and len(r["ignorees"]) == 3
    assert [x["article"] for x in r["lignes"]][:2] == ["Brocolis", "Carotte"] and len(r["lignes"]) == 11
    searched = [a["query"] for o, a in site.appels if o == "search_products"]
    assert not any("Fruits" in q or "Soupe" in q or "Repas" in q for q in searched)
    carotte = r["lignes"][1]
    assert [c["pid"] for c in carotte["candidats"]] == ["12", "11", "13"]
    assert carotte["candidats"][0]["prix_comparable"] == {"value": 1.15, "per": "kg"}
    assert carotte["candidats"][0]["conversion"] == {"quantite": 1, "detail": "6 carotte ≈ 900 g → 1 × 2 kg"}
    assert carotte["candidats"][1]["conversion"]["quantite"] == 1
    assert carotte["besoin"]["unite"] == "piece" and carotte["texte"] == "Carotte (6)"


def test_api_recherche_triee_et_convertie(client, site):
    site.recherche["navet"] = [produit("21", "Navet botte", 2.9, 5.8, per="kg", package=None),
                               produit("22", "Navet", 1.75, 3.49, per="kg", package=None)]
    r = client.post("/api/coursesu/rechercher", json={"q": "navet", "ligne": "Navets (10)"}).json()
    assert [p["pid"] for p in r["produits"]] == ["22", "21"]
    assert r["produits"][0]["conversion"]["quantite"] == 3
