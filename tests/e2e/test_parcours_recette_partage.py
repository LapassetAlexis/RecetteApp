"""Fiche recette, menu « ⋯ » : partager (texte, lien public), imprimer,
supprimer puis annuler."""

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import contexte, pas_de_defilement_horizontal

pytestmark = pytest.mark.e2e

CAPTURE = """window.__partage = null;
Object.defineProperty(navigator, 'share', {configurable: true, value: async d => { window.__partage = d; }});"""
SANS_MENU_NATIF = "Object.defineProperty(navigator, 'share', {configurable: true, value: undefined});"


def _menu(page: Page, bouton: str) -> None:
    page.click("#fiche-more")
    page.click(bouton)


def test_texte_partage_aux_portions_affichees(page: Page, server):
    page.add_init_script(CAPTURE)
    page.goto(f"{server}/recette/c1")
    page.click("#srv-plus")   # 4 → 5 personnes
    _menu(page, "#btn-share")
    page.wait_for_function("window.__partage !== null")
    d = page.evaluate("window.__partage")
    assert d["title"] == "Curry de lentilles"
    assert d["text"].startswith("Curry de lentilles\nPour 5 personnes")
    assert "Ingrédients :\n- 312,5 g lentilles corail\n- 50 cl lait de coco" in d["text"]
    assert "Préparation :\n1. Faire revenir les oignons 1 min.\n2. Ajouter" in d["text"]
    # Sous-recette : une ligne, sans ses ingrédients.
    page.goto(f"{server}/recette/pz")
    _menu(page, "#btn-share")
    page.wait_for_function("window.__partage !== null")
    texte = page.evaluate("window.__partage.text")
    assert "- Pâte à pizza : 1 recette (4 portions)" in texte and "farine" not in texte


def test_lien_public_puis_revocation(browser: Browser, page: Page, server):
    page.add_init_script(SANS_MENU_NATIF)
    page.goto(f"{server}/recette/pz")
    page.evaluate("""Object.defineProperty(navigator, 'clipboard',
        {value: {writeText: async t => { window.__lien = t; }}})""")
    page.click("#srv-minus")
    _menu(page, "#btn-lien")
    expect(page.locator(".toast").last).to_contain_text("Lien copié")
    lien = page.evaluate("window.__lien")
    assert lien.startswith(f"{server}/partage/recette/") and lien.endswith("?portions=3")
    ctx, tel, erreurs = contexte(browser, 390)
    try:
        tel.goto(lien)
        expect(tel.locator("h1")).to_have_text("Pizza 4 fromages")
        expect(tel.locator(".rpub")).to_contain_text("Pour 3 personnes")
        expect(tel.locator(".ing")).to_have_count(3)
        assert tel.locator("a").count() == 0
        pas_de_defilement_horizontal(tel)
        _menu(page, "#btn-revoquer")
        expect(page.locator(".toast").last).to_contain_text("Lien révoqué")
        tel.reload()
        expect(tel.locator("h1")).to_have_text("Ce lien n'est plus valide.")
    finally:
        ctx.close()
    assert not erreurs, erreurs


@pytest.mark.parametrize("largeur", [1280, 390])
def test_version_imprimable(page: Page, server, largeur):
    page.set_viewport_size({"width": largeur, "height": 900})
    page.goto(f"{server}/recette/pz")
    page.evaluate("window.__print = 0; window.print = () => { window.__print += 1; }; 0")
    _menu(page, "#btn-print")
    assert page.evaluate("window.__print") == 1
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    page.emulate_media(media="print")
    for cache in (".nav", ".detail-back", ".detail-actions", ".recipe-stars", "#srv-plus", ".cook-raw-box"):
        expect(page.locator(cache).first).to_be_hidden()
    expect(page.locator("h1")).to_have_text("Pizza 4 fromages")
    expect(page.locator("#srv-n")).to_be_visible()
    # La pâte est dépliée sur le papier, repliée ensuite à l'écran.
    expect(page.locator(".sr-ings .ing").first).to_be_visible()
    expect(page.locator("#sr-avant li").first).to_be_visible()
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    assert page.locator(".sr-det[open], #sr-avant[open]").count() == 0


def test_supprimer_puis_annuler(page: Page, server_isole):
    page.goto(f"{server_isole}/recette/pz")
    _menu(page, "#btn-delete")
    page.click("#del-confirm")
    expect(page).to_have_url(f"{server_isole}/recettes")
    toast = page.locator(".toast", has_text="Pizza 4 fromages")
    expect(toast).to_contain_text("supprimée")
    expect(page.locator(".recipe-card", has_text="Pizza 4 fromages")).to_have_count(0)
    toast.get_by_role("button", name="Annuler").click()
    expect(page).to_have_url(f"{server_isole}/recette/pz")
    expect(page.locator(".ing-n").filter(has_text="mozzarella")).to_be_visible()   # ingrédients revenus
    # Message manqué : la fiche, encore ouverte depuis un planning, propose « Restaurer ».
    assert page.request.post(f"{server_isole}/recette/pz/supprimer").ok
    page.reload()
    page.click("#btn-restaurer")
    expect(page.locator(".supprimee")).to_have_count(0)
    page.goto(f"{server_isole}/recettes")
    expect(page.locator(".recipe-card", has_text="Pizza 4 fromages")).to_have_count(1)
