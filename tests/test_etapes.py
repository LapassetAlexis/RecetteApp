"""Nettoyage des étapes (app.etapes) : titres de section, repères, numéros,
ingrédients, sous-parties et doublons ; une vraie instruction n'est jamais
retirée et le doute est signalé."""

from app.etapes import Ligne, nettoyer, nettoyer_textes


def test_titres_de_section_et_reperes_retires():
    r = nettoyer(["Ingrédients :", "400 g d'escalopes de poulet", "2 oignons", "Préparation",
                  "Étape 1", "Coupez le poulet en lamelles.", "ÉTAPE 2 :", "Faites revenir l'ail."])
    assert r.etapes == ["Coupez le poulet en lamelles.", "Faites revenir l'ail."]
    assert [x[2] for x in r.supprimees] == ["titre de section", "ligne d'ingrédient", "ligne d'ingrédient",
                                            "titre de section", "repère d'étape sans texte",
                                            "repère d'étape sans texte"]
    assert r.doutes == []


def test_numeros_et_puces_retires_sans_toucher_aux_quantites():
    r = nettoyer(["1. Coupez les légumes.", "2) Ajoutez 1.5 kg de tomates.", "Étape 3 - Mélangez.",
                  "- Servez.", "2 heures de repos au frais.", "1/2 heure au four."])
    assert r.etapes == ["Coupez les légumes.", "Ajoutez 1.5 kg de tomates.", "Mélangez.", "Servez.",
                        "2 heures de repos au frais.", "1/2 heure au four."]
    assert len(r.modifiees) == 4


def test_titres_emoji_markdown_et_infos():
    r = nettoyer(["👨‍🍳 Instructions", "## Étapes de préparation", "Pour 4 personnes",
                  "Temps de préparation : 15 min", "Cuisson : 10 min", "Cuire 10 min à feu vif."])
    assert r.etapes == ["Cuire 10 min à feu vif."]


def test_sous_parties_fusionnees_en_prefixe():
    r = nettoyer(["Pour la sauce :", "Mélangez soja et miel.", "**Cuisson des nouilles**",
                  "Faites cuire 8 minutes.", "Marinade :", "Laissez mariner 20 min."])
    assert r.etapes == ["Pour la sauce : Mélangez soja et miel.",
                        "Cuisson des nouilles : Faites cuire 8 minutes.",
                        "Marinade : Laissez mariner 20 min."]
    assert r.doutes == []
    # Idempotent : une étape déjà préfixée n'est plus prise pour un titre.
    assert nettoyer_textes(r.etapes) == r.etapes


def test_verbe_suivi_de_deux_points_reste_une_etape():
    r = nettoyer(["Préparez :", "Coupez tout.", "Dans un bol, mélangez :", "le soja et le miel."])
    assert r.etapes == ["Préparez :", "Coupez tout.", "Dans un bol, mélangez :", "le soja et le miel."]
    assert not r.change


def test_titre_sans_etape_derriere_garde_et_signale():
    r = nettoyer(["Cuire 10 min.", "Pour la décoration :"])
    assert r.etapes == ["Cuire 10 min.", "Pour la décoration :"]
    assert not r.supprimees and r.doutes


def test_doublons_suite_repetee_et_consecutif():
    r = nettoyer(["Préparation", "Coupez.", "Cuisez.", "Servez.", "Coupez.", "Cuisez.", "Servez.", "Servez."])
    assert r.etapes == ["Coupez.", "Cuisez.", "Servez."]
    assert [x[2] for x in r.supprimees].count("doublon") == 4
    assert r.doutes == []


def test_phrase_repetee_isolee_gardee_en_doute():
    r = nettoyer(["Réservez.", "Faites cuire les pâtes.", "Réservez."])
    assert r.etapes == ["Réservez.", "Faites cuire les pâtes.", "Réservez."]
    assert not r.change and r.doutes


def test_ligne_qui_ressemble_a_un_ingredient_hors_section_gardee_en_doute():
    r = nettoyer(["Coupez le poulet.", "200 g de nouilles"])
    assert r.etapes == ["Coupez le poulet.", "200 g de nouilles"]
    assert not r.change and r.doutes


def test_ingredient_connu_retire_et_doute_si_recette_sans_ingredients():
    r = nettoyer(["2 oignons", "Émincez les oignons."], ingredients=["2 oignons"])
    assert r.etapes == ["Émincez les oignons."] and not r.doutes
    r = nettoyer(["Ingrédients", "2 oignons", "Émincez les oignons."], ingredients=[])
    assert r.etapes == ["Émincez les oignons."] and r.doutes


def test_phrase_longue_sous_ingredients_gardee():
    r = nettoyer(["Ingrédients", "Faites revenir les oignons dans l'huile chaude puis ajoutez le poulet et "
                  "laissez dorer cinq minutes en remuant."])
    assert len(r.etapes) == 1 and r.doutes


def test_titres_notion_contexte_jamais_modifies():
    lignes = [Ligne("🥦 Ingrédients", titre=True, id="h1"), Ligne("sel", id="a"),
              Ligne("👨‍🍳 Instructions", titre=True, id="h2"), Ligne("Coupez.", id="b"),
              Ligne("Sauce", titre=True, id="h3"), Ligne("Mélangez.", id="c"), Ligne("Nappez.", id="d")]
    r = nettoyer(lignes)
    assert r.etapes == ["Coupez.", "Sauce : Mélangez.", "Nappez."]
    assert not r.change  # le préfixe vient d'un titre Notion : affichage seulement


def test_recette_propre_inchangee():
    etapes = ["Coupez les escalopes en lamelles.", "Ajoutez le miel, mélangez bien et servez aussitôt."]
    r = nettoyer(etapes)
    assert r.etapes == etapes and not r.change and not r.doutes
