"""Sous-recettes (rapport UX, lot 10) : « Pâte à pizza » dans « Pizza 4
fromages » (catalogue factice : pâte de base 4, pizza de base 4).

Fiche (ligne dépliable, quantités à l'échelle, « À préparer avant »), mode
cuisine (« J'ai déjà … » saute les étapes de la pâte) et formulaire
Modifier (ajout, quantité, retrait)."""

import re

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import pas_de_defilement_horizontal

pytestmark = pytest.mark.e2e


@pytest.fixture
def mobile(browser: Browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                              locale="fr-FR", service_workers="block")
    page = ctx.new_page()
    erreurs: list[str] = []
    page.on("pageerror", lambda e: erreurs.append(str(e)))
    page.on("console", lambda m: m.type == "error" and erreurs.append(m.text))
    yield page
    ctx.close()
    assert not erreurs, erreurs


def test_fiche_pizza_pour_deux_divise_la_pate(mobile: Page, server):
    mobile.goto(f"{server}/recette/pz?portions=2")
    expect(mobile.locator(".detail-faits")).to_contain_text("25 min + 1 h 30 (pâte à pizza)")
    ligne = mobile.locator(".sr-det")
    expect(ligne.locator("summary")).to_contain_text("½ recette (2 portions)")
    expect(ligne.locator("summary")).to_contain_text("Pâte à pizza")
    farine = ligne.locator(".ing", has_text="farine")
    expect(farine).to_be_hidden()
    ligne.locator("summary").click()
    expect(farine.locator(".ing-q")).to_have_text("250 g")
    expect(ligne.locator(".sr-lien")).to_have_attribute("href", "/recette/pp")
    # Retour à 4 personnes : pâte entière.
    mobile.locator("#srv-plus").click()
    mobile.locator("#srv-plus").click()
    expect(farine.locator(".ing-q")).to_have_text("500 g")
    expect(ligne.locator("summary .sr-q")).to_have_text("1 recette (4 portions)")
    avant = mobile.locator("#sr-avant")
    expect(avant).not_to_have_attribute("open", "")
    expect(avant.get_by_text("Laisser lever.")).to_be_hidden()
    avant.locator("summary").click()
    expect(avant.get_by_text("Laisser lever.")).to_be_visible()
    pas_de_defilement_horizontal(mobile)
    # La pâte connaît ses parentes.
    mobile.goto(f"{server}/recette/pp")
    expect(mobile.locator("#utilisee-dans")).to_have_text(
        "Utilisée dans : Calzone fromagère, Calzone jambon cru, Pizza 4 fromages, Pizza reine")


def test_mode_cuisine_j_ai_deja_la_pate(mobile: Page, server):
    mobile.goto(f"{server}/recette/pz/cuisine?portions=2")
    mobile.locator("#tab-steps").click()
    expect(mobile.locator("#ck-pos")).to_have_text("Pâte à pizza · étape 1 / 4 · Étape 1 / 7")
    bouton = mobile.locator(".ck-skip:visible")
    expect(bouton).to_have_text(re.compile("J'ai déjà : pâte à pizza"))
    bouton.click()
    expect(mobile.locator("#ck-pos")).to_have_text("Pizza 4 fromages · étape 1 / 3 · Étape 5 / 7")
    expect(mobile.locator(".ck-skip:visible")).to_have_count(0)
    mobile.locator("#tab-ings").click()
    expect(mobile.locator(".ck-groupe")).to_have_text(["Pâte à pizza", "Pizza 4 fromages"])
    expect(mobile.locator(".ck-ing", has_text="farine")).to_contain_text("250 g")
    # Les ingrédients de la pâte sont cochés, il reste ceux de la pizza.
    expect(mobile.locator("#ings-count")).to_have_text("2")


def test_modifier_ajoute_change_et_retire_une_sous_recette(mobile: Page, server_isole):
    mobile.goto(f"{server_isole}/recette/h1/enrichir")
    mobile.locator("#sr-ajouter").click()
    mobile.locator("#sr-cherche").fill("pate")
    expect(mobile.locator(".sr-opt:visible")).to_have_text(["Pâte à pizza"])
    mobile.locator(".sr-opt:visible").click()
    ligne = mobile.locator(".sr-ligne")
    expect(ligne.locator(".sr-nom")).to_have_text("Pâte à pizza")
    ligne.locator("select").select_option(label="½ recette (2 portions)")
    pas_de_defilement_horizontal(mobile)
    mobile.locator("#enrich-submit").click()
    mobile.wait_for_url(re.compile(r"/recette/h1$"))
    expect(mobile.locator(".sr-det summary")).to_contain_text("½ recette (2 portions)")
    # Retrait : la ligne disparaît de la fiche.
    mobile.goto(f"{server_isole}/recette/h1/enrichir")
    expect(mobile.locator(".sr-ligne select")).to_have_value("2")
    mobile.locator(".sr-retirer").click()
    expect(mobile.locator(".sr-ligne")).to_have_count(0)
    mobile.locator("#enrich-submit").click()
    mobile.wait_for_url(re.compile(r"/recette/h1$"))
    expect(mobile.locator(".sr-det")).to_have_count(0)


def test_modifier_refuse_une_boucle(mobile: Page, server_isole):
    mobile.goto(f"{server_isole}/recette/pp/enrichir")
    mobile.locator("#sr-ajouter").click()
    mobile.locator("#sr-cherche").fill("pizza 4")
    mobile.locator(".sr-opt:visible").click()
    mobile.locator("#enrich-submit").click()
    expect(mobile.locator(".alert, .error, [role=alert]").first).to_contain_text(
        "Boucle : « Pizza 4 fromages » utilise déjà « Pâte à pizza ».")
    # La saisie refusée reste affichée pour la retirer.
    expect(mobile.locator(".sr-ligne .sr-nom")).to_have_text("Pizza 4 fromages")
