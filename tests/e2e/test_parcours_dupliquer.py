"""« Dupliquer » depuis le menu ⋯ de la fiche : « À la main » prérempli avec
toute la recette (sous-recette comprise), rien d'écrit avant « Enregistrer »,
puis une nouvelle recette ; l'originale ne change pas."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.outils import pas_de_defilement_horizontal

pytestmark = pytest.mark.e2e


def test_dupliquer_la_pizza(page: Page, server_isole):
    server = server_isole
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{server}/recette/pz")
    page.click("#fiche-more")
    page.get_by_role("menuitem", name=re.compile("Dupliquer")).click()
    page.wait_for_url(re.compile(r"/ajouter\?dupliquer=pz$"))

    # Formulaire « À la main » ouvert et prérempli.
    expect(page.locator("#copie-info")).to_contain_text("Pizza 4 fromages")
    expect(page.locator("#step2")).to_be_visible()
    expect(page.locator("#tab-main")).to_have_attribute("aria-selected", "true")
    expect(page.locator("#nom")).to_have_value("Pizza 4 fromages (copie)")
    expect(page.locator("#base_servings")).to_have_value("4")
    expect(page.locator("#ingredients_manual")).to_have_value("250 g mozzarella\n100 g gorgonzola")
    expect(page.locator("#sr-liste")).to_contain_text("Pâte à pizza")
    expect(page.locator("#steps textarea")).to_have_count(3)
    expect(page.locator("#steps textarea").first).to_have_value("Garnir la pâte.")
    expect(page.locator('input[name="duree_minutes"]')).to_have_value("25")
    expect(page.locator('input[name="repas"][value="Plat"]')).to_be_checked()
    pas_de_defilement_horizontal(page)

    # Rien n'est créé tant qu'on n'a pas enregistré.
    page.goto(f"{server}/recettes")
    expect(page.get_by_text("Pizza 4 fromages (copie)")).to_have_count(0)

    page.goto(f"{server}/ajouter?dupliquer=pz")
    page.fill("#nom", "Pizza 4 fromages (copie)")
    page.locator(".rf-actions #btn-add").click()
    expect(page.locator(".alert-success")).to_contain_text("Pizza 4 fromages (copie)")
    page.get_by_role("link", name="Voir la recette").click()
    page.wait_for_url(re.compile(r"/recette/new-"))
    expect(page.locator("h1")).to_contain_text("Pizza 4 fromages (copie)")
    expect(page.locator(".sr-det summary")).to_contain_text("Pâte à pizza")
    expect(page.locator(".ing .ing-n", has_text="mozzarella").first).to_be_visible()
    expect(page.locator(".detail-faits")).to_contain_text("25 min + 1 h 30 (pâte à pizza)")

    # L'originale est intacte.
    page.goto(f"{server}/recette/pz")
    expect(page.locator("h1")).to_have_text(re.compile(r"^\s*Pizza 4 fromages\s*$"))
