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


def test_courte_etape_repetee_gardee_sans_doute():
    # Recette Thermomix : refermer le couvercle avant chaque cuisson est une
    # vraie étape répétée.
    etapes = ["Mettre l'oignon dans le bol.", "Ajoutez le couvercle avec le gobelet doseur",
              "Mixer 5 sec/vitesse 5.", "Ajouter 20 g d'huile dans le bol.",
              "Ajoutez le couvercle avec le gobelet doseur", "Cuire 2 min/100°C/vitesse 1.",
              "Ajouter 30 g de farine dans le bol.", "Ajoutez le couvercle avec le gobelet doseur",
              "Cuire 2 min/100°C/vitesse 1."]
    r = nettoyer(etapes)
    assert r.etapes == etapes and not r.change and not r.doutes


def test_doublon_exact_long_retire():
    longue = "Faites revenir les oignons dans l'huile chaude puis ajoutez le poulet émincé."
    r = nettoyer([longue, "Salez.", longue])
    assert r.etapes == [longue, "Salez."]


def test_ligne_qui_ressemble_a_un_ingredient_hors_section_gardee_en_doute():
    r = nettoyer(["Coupez le poulet.", "200 g de nouilles"])
    assert r.etapes == ["Coupez le poulet.", "200 g de nouilles"]
    assert not r.change and r.doutes


def test_ingredient_connu_retire_et_doute_si_recette_sans_ingredients():
    r = nettoyer(["2 oignons", "Émincez les oignons."], ingredients=["2 oignons"])
    assert r.etapes == ["Émincez les oignons."] and not r.doutes
    r = nettoyer(["Ingrédients", "2 oignons", "Émincez les oignons."], ingredients=[])
    assert r.etapes == ["Émincez les oignons."] and r.doutes


def test_phrase_sous_ingredients_gardee():
    # Une consigne sous « Ingrédients » (titre « Préparation » absent) est gardée.
    r = nettoyer(["Ingrédients", "Faites revenir les oignons dans l'huile chaude puis ajoutez le poulet et "
                  "laissez dorer cinq minutes en remuant."])
    assert len(r.etapes) == 1 and not r.doutes
    # Une phrase sans consigne : gardée aussi, mais signalée.
    r = nettoyer(["Ingrédients", "Les volailles bio donnent un goût plus prononcé."])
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


# ── Cas relevés sur les vraies recettes (dry-run du 19/12) ───────────────


def test_lignes_d_info_retirees_et_lues():
    r = nettoyer(["Pour 4 personnes•Temps de préparation : 25 minutes•Temps de cuisson : 15 minutes.",
                  "Coupez le poulet."])
    assert r.etapes == ["Coupez le poulet."]
    assert r.infos["portions"] == 4 and r.infos["minutes"] == 40
    r = nettoyer(["1 Personnes    Préparation 5mn   Cuisson 5mn    384 cal"])
    assert r.etapes == [] and r.infos["portions"] == 1 and r.infos["minutes"] == 10 and not r.doutes
    r = nettoyer(["Préparation : 20 m,", "10 minutes (préparation)", "2 heure (infusion)\ufffc", "4 personnes\ufffc",
                  "50 Kcal / 250 ml *", "Rincez les citrons."])
    assert r.etapes == ["Rincez les citrons."]
    assert "minutes" not in r.infos  # préparation seule : durée totale inconnue
    # Une consigne avec une durée n'est pas une ligne d'info.
    assert nettoyer(["Cuisson : 10 min à feu vif en remuant.", "2 heures de repos au frais."]).etapes == [
        "Cuisson : 10 min à feu vif en remuant.", "2 heures de repos au frais."]


def test_puces_collees_decoupees():
    r = nettoyer(["Coupez l'avocat. Cassez les oeufs.\n• Dans une poêle, faites chauffer l'huile.\n"
                  "• Repliez la tortilla."])
    assert r.etapes == ["Coupez l'avocat. Cassez les oeufs.", "Dans une poêle, faites chauffer l'huile.",
                        "Repliez la tortilla."]
    assert r.decoupees == {0: r.etapes}


def test_texte_de_blog_legendes_et_mentions_retires():
    lignes = [
        "Voici la recette du Gâteau Léger au Skyr. Ce gâteau léger et moelleux est facile et rapide à préparer.",
        "Meringue chocolat, tête meringuée au chocolat… Je ne sais pas sous quel nom vous la trouvez près de "
        "chez vous mais cette pâtisserie portait un autre nom quand j’étais gamine.",
        "tête de nègre", "boule meringue chocolat", "Àpfeleìerkiechle",
        "Préchauffer le four à 180°C.",
        "Pour cette recette j'ai utilisé le moule tablette qui n'existe plus, bénéficiez de 4 carrés en plus 😜",
        "Dans une assiette, déposer les épinards puis le jambon ( je les ai découennés au préalable) en lamelles.",
        "Répartir la préparation dans des cocottes, pour ma part j'ai utilisé le moule 12 petites tablettes.",
        "©Azurita/istock", "Photographies et textes non libres de droit - Amandine Cooking ©", "4K+Save",
        "Weight Watchers: 2SP le cheesecake (avec du carré frais)", "Partagez",
        "Alors, elles s’appellent comment chez vous ? Dites moi ça en commentaire 😉",
    ]
    r = nettoyer(lignes)
    assert r.etapes == [
        "Préchauffer le four à 180°C.",
        "Dans une assiette, déposer les épinards puis le jambon ( je les ai découennés au préalable) en lamelles.",
        "Répartir la préparation dans des cocottes, pour ma part j'ai utilisé le moule 12 petites tablettes.",
    ]
    assert not r.doutes


def test_section_hors_recette_sous_un_titre_notion():
    r = nettoyer([Ligne("Coupez.", id="a"), Ligne("Vous aimerez aussi", titre=True, id="h"),
                  Ligne("Mini cannelés aux poireaux et parmesan", id="b")])
    assert r.etapes == ["Coupez."]


def test_titre_ingredients_long_ou_decore():
    r = nettoyer(["Ingrédients pour 10 portions : 3 SP – 2 Points par portion", "300 g de Skyr 0%",
                  "1 oeuf", "Préparation :", "Préchauffer le four à 180°C."], ingredients=["skyr"])
    assert r.etapes == ["Préchauffer le four à 180°C."] and r.infos["portions"] == 10 and not r.doutes
    # Titre Notion contenant « Ingrédients » : la liste dessous reste ignorée.
    r = nettoyer([Ligne("Ingrédients Frais et Délicieux", titre=True), Ligne("180 g de sucre"),
                  Ligne("Processus de Préparation Étape par Étape", titre=True), Ligne("Mélangez.")])
    assert r.etapes == ["Mélangez."] and 1 not in r.resultat


def test_etape_n_titre_court_fusionne():
    r = nettoyer(["Étape 1 : Mélange des Ingrédients", "Dans le bol, mettez le lait.",
                  "Étape 3 : Repos et Turbinage", "Versez le mélange dans un récipient. Ensuite, deux options :",
                  "Avec une sorbetière : turbinez 30 min."])
    assert r.etapes == ["Mélange des Ingrédients : Dans le bol, mettez le lait.",
                        "Repos et Turbinage : Versez le mélange dans un récipient. Ensuite, deux options :",
                        "Avec une sorbetière : turbinez 30 min."]


def test_sous_titre_sous_ingredients_annoncant_la_preparation():
    r = nettoyer(["Ingrédients :", "Au cookéo :", "Peler les carottes et les déposer dans le cookéo.",
                  "Cuisson sans Cookéo :", "Faire cuire 35 mn en marmite."])
    assert r.etapes == ["Au cookéo : Peler les carottes et les déposer dans le cookéo.",
                        "Cuisson sans Cookéo : Faire cuire 35 mn en marmite."]


WOK_ORIGINAL = [
    "Coupez l’escalope de poulet en lamelles, puis déposez-les dans un bol en arrosant avec la sauce soja salée, "
    "Laissez marinez 20 min.",
    "Nettoyez et coupez les légumes en julienne.",
    "Dans un wok chaud, versez 3 cuillère à café de tournesol d’olive puis faites revenir l’oignon et l’ail émincés.",
    "Ensuite ajoutez les légumes, mélangez, salez et poivrez et laissez cuire quelques minutes sur feu doux.",
    "Ajoutez ensuite les morceaux de poulet avec la marinade et laissez cuire quelques minutes.",
    "Faite cuire les nouilles environ 8 minutes dans l’eau bouillante puis égouttez et incorporez-les dans le wok .",
    "Ajoutez le miel et mélangez bien puis servez.",
]
WOK_REECRIT = [
    "Coupez les escalopes de poulet en lamelles, déposez-les dans un bol avec la sauce soja et laissez mariner "
    "20 minutes.",
    "Nettoyez et coupez les légumes en julienne.",
    "Dans un wok bien chaud, versez l'huile de tournesol et faites revenir les oignons et l'ail émincés.",
    "Ajoutez les légumes, mélangez, salez, poivrez et laissez cuire quelques minutes à feu doux en gardant du "
    "croquant.",
    "Ajoutez le poulet avec sa marinade et laissez cuire quelques minutes.",
    "Faites cuire les nouilles 8 minutes à l'eau bouillante, égouttez et incorporez-les dans le wok.",
    "Ajoutez le miel, mélangez bien et servez aussitôt.",
]


def test_wok_second_jeu_reecrit_garde():
    lignes = ["Pour 4 personnes•Temps de préparation : 25 minutes•Temps de cuisson : 15 minutes.",
              "Ingrédients pour 4 personnes :", "Préparation :"] + WOK_ORIGINAL + WOK_REECRIT
    r = nettoyer(lignes, ingredients=["400 g poulet"])
    assert r.etapes == WOK_REECRIT and not r.doutes
    assert r.infos == {"portions": 4, "preparation": 25, "cuisson": 15, "minutes": 40}


def test_second_jeu_resume_original_plus_complet_garde():
    original = [
        "Commencez par cuire les carottes dans l’eau bouillante pendant 20 min, ensuite égouttez les. Dans une "
        "poêle chauffez l’huile d’olive puis faites revenir l’échalote, les carottes et les cubes de saumon.",
        "Dans une casserole versez le bouillon puis ajoutez la maïzena et laissez épaissir.",
        "Ensuite incorporez la crème liquide et la moutarde puis salez, poivrez et parsemez de persil.",
        "Ajoutez la préparation au saumon, arrosez de jus de citron, puis servez aussitôt avec du riz.",
    ]
    resume = ["Cuisez les carottes 20 minutes à l'eau bouillante.",
              "Faites revenir l'échalote, les carottes et le saumon quelques minutes.",
              "Versez le bouillon avec la maïzena dans une casserole, laissez épaissir.",
              "Incorporez la crème et la moutarde, salez, poivrez, ajoutez le persil.",
              "Ajoutez le saumon et les carottes, arrosez de citron.", "Servez avec du riz."]
    assert nettoyer(original + resume).etapes == original


def test_copie_exacte_retiree_et_jeux_differents_gardes():
    etapes = ["Lavez les poireaux.", "Faites revenir l'échalote 2 minutes.", "Enlevez la peau du saumon.",
              "Enfournez 25 minutes à 200°C."]
    assert nettoyer(etapes + ["Weight Watchers: 2SP"] + etapes).etapes == etapes
    autre = ["Battez les œufs avec le sucre.", "Ajoutez la farine tamisée.", "Versez dans le moule beurré."]
    assert nettoyer(etapes + autre).etapes == etapes + autre


def test_ligne_coupee_d_un_pdf_recollee_avant_decoupage():
    r = nettoyer(["Faire cuire les pâtes selon les instructions du\npaquet.\nÉgoutter et réserver\nenviron 5 minutes."])
    assert r.etapes == ["Faire cuire les pâtes selon les instructions du paquet.",
                        "Égoutter et réserver environ 5 minutes."]
    assert r.supprimees == []


def test_consigne_a_la_premiere_personne_gardee():
    t = ("Quand le vin blanc est bien réduit, je verse la crème et je laisse mijoter "
         "doucement pendant une dizaine de minutes en remuant.")
    r = nettoyer(["Faites revenir les champignons.", t])
    assert r.etapes == ["Faites revenir les champignons.", t]
