"""Fiche recette : « 📤 Partager » (menu natif ou copie) et « 🖨️ Imprimer / PDF »."""

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

CAPTURE_SHARE = """
window.__partage = null;
Object.defineProperty(navigator, 'share', {configurable: true, value: async (d) => { window.__partage = d; }});
"""
SANS_SHARE = "Object.defineProperty(navigator, 'share', {configurable: true, value: undefined});"


def test_partage_natif_avec_portions_affichees(page: Page, server):
    page.add_init_script(CAPTURE_SHARE)
    page.goto(f"{server}/recette/c1")
    page.click("#srv-plus")  # 4 → 5 personnes
    page.click("#btn-share")
    page.wait_for_function("window.__partage !== null")
    d = page.evaluate("window.__partage")
    assert d["title"] == "Curry de lentilles"
    texte = d["text"]
    assert texte.startswith("Curry de lentilles\nPour 5 personnes")
    assert "Ingrédients :\n- 312,5 g lentilles corail\n- 50 cl lait de coco" in texte
    assert "Préparation :\n1. Faire revenir les oignons 1 min.\n2. Ajouter" in texte
    assert "3. Servir chaud." in texte


def test_partage_sans_menu_natif_copie_le_texte(page: Page, server):
    page.add_init_script(SANS_SHARE)
    page.goto(f"{server}/recette/c1")
    page.evaluate("""window.__copie = null;
        window.Common.copyText = async (t) => { window.__copie = t; return true; }; 0""")
    page.click("#btn-share")
    expect(page.locator(".toast").last).to_contain_text("Recette copiée")
    texte = page.evaluate("window.__copie")
    assert texte.startswith("Curry de lentilles\nPour 4 personnes")
    assert "- 250 g lentilles corail" in texte


def test_texte_de_partage_fonction_pure(page: Page, server):
    page.goto(f"{server}/recette/c1")
    texte = page.evaluate("""window.RecetteFiche.buildShareText({
        nom: 'Tarte', portions: 1, duree: 30, ingredients: ['200 g farine'],
        etapes: ['Mélanger.'], source: 'https://exemple.fr'})""")
    assert texte == ("Tarte\nPour 1 personne · ⏱ 30 min\n\nIngrédients :\n- 200 g farine\n\n"
                     "Préparation :\n1. Mélanger.\n\nSource : https://exemple.fr")


@pytest.mark.parametrize("largeur", [1280, 390])
def test_version_imprimable(page: Page, server, largeur):
    page.set_viewport_size({"width": largeur, "height": 900})
    page.goto(f"{server}/recette/c1")
    page.emulate_media(media="print")
    for cache in (".nav", ".footer", ".detail-links", ".recipe-stars", "#srv-plus", ".cook-raw-box", ".act"):
        expect(page.locator(cache).first).to_be_hidden()
    expect(page.locator("h1")).to_have_text("Curry de lentilles")
    expect(page.locator(".ing")).to_have_count(2)
    expect(page.locator(".instr-list li")).to_have_count(3)
    expect(page.locator("#srv-n")).to_be_visible()


def test_bouton_imprimer_ouvre_l_impression(page: Page, server):
    page.goto(f"{server}/recette/c1")
    page.evaluate("window.__print = 0; window.print = () => { window.__print += 1; }; 0")
    page.click("#btn-print")
    assert page.evaluate("window.__print") == 1
