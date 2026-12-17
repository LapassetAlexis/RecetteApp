"""Fiche recette (rapport UX, lot 5) : barre « Cuisiner · Planifier · ⋯ »
collante en bas en mobile au-dessus des onglets, menu ⋯ au clavier, parts
du repas reprises depuis le planning, ingrédients alignés."""

import re

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import pas_de_defilement_horizontal, semaine, semaine_validee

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


def test_barre_d_action_collante_en_mobile(mobile: Page, server):
    mobile.goto(f"{server}/recette/p1")
    barre = mobile.locator(".detail-actions")
    expect(barre.locator(".btn:visible")).to_have_count(3)
    expect(mobile.locator("#btn-cuisine")).to_have_text(re.compile("Cuisiner"))
    expect(mobile.locator("#btn-cuisine")).to_have_class(re.compile(r"\bbtn-primary\b"))
    # Collée juste au-dessus des onglets du bas, même après défilement.
    mobile.mouse.wheel(0, 3000)
    boite = barre.bounding_box()
    onglets = mobile.locator(".tabbar").bounding_box()
    assert abs((boite["y"] + boite["height"]) - onglets["y"]) <= 1, (boite, onglets)
    # Le dernier bloc n'est pas masqué par la barre.
    mobile.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    dernier = mobile.locator(".detail > :last-child").bounding_box()
    assert dernier["y"] + dernier["height"] <= barre.bounding_box()["y"] + 1
    for b in mobile.locator(".detail-actions .btn:visible").all():
        assert b.bounding_box()["height"] >= 48
    # Compteur de portions en 44 px, quantités alignées dans une colonne.
    for b in ("#srv-minus", "#srv-plus"):
        h = mobile.locator(b).bounding_box()
        assert h["height"] >= 44 and h["width"] >= 44
    xs = {round(e.bounding_box()["x"]) for e in mobile.locator(".ing .ing-n").all()}
    assert len(xs) == 1
    pas_de_defilement_horizontal(mobile)
    # Le menu « ⋯ » s'ouvre au-dessus de son bouton, entièrement visible.
    mobile.locator("#fiche-more").click()
    menu = mobile.locator("#fiche-menu")
    expect(menu).to_be_visible()
    m = menu.bounding_box()
    assert m["y"] >= 0 and m["y"] + m["height"] <= mobile.locator("#fiche-more").bounding_box()["y"]
    menu.locator("#btn-delete").click()
    expect(mobile.locator("#del-modal")).to_be_visible()


def test_menu_autres_actions_au_clavier(page: Page, server):
    page.goto(f"{server}/recette/p1")
    expect(page.locator("#fiche-menu")).to_be_hidden()
    page.locator("#fiche-more").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#fiche-menu")).to_be_visible()
    expect(page.locator("#fiche-menu .menu-item").first).to_be_focused()
    expect(page.locator("#fiche-menu")).to_contain_text("Modifier")
    page.keyboard.press("Escape")
    expect(page.locator("#fiche-menu")).to_be_hidden()
    # Format Cooklang : ouvre le bloc en bas de page, aux portions courantes.
    page.click("#srv-plus")
    page.click("#fiche-more")
    page.click("#btn-cooklang")
    expect(page.locator("#cook-raw")).to_be_visible()
    expect(page.locator("#cook-raw")).to_contain_text(">> Serves: 5")


def test_lien_du_planning_porte_les_parts_du_repas(mobile: Page, server):
    pid = semaine_validee(mobile, server, semaine(1, {"1:midi": "p1"}, persons=3), "2026-10-05")
    mobile.goto(f"{server}/planning/{pid}")
    lien = mobile.locator(".week-list .meal.midi a.meal-name")
    expect(lien).to_have_attribute("href", "/recette/p1?portions=3")
    lien.click()
    mobile.wait_for_url(re.compile(r"/recette/p1\?portions=3$"))
    expect(mobile.locator("#srv-n")).to_have_text("3")
    # Base 4 → 3 parts : 1 kg de poulet devient 0,75 kg.
    expect(mobile.locator(".ing").filter(has_text="poulet").locator(".ing-q")).to_have_text("0,75 kg")
    expect(mobile.locator("#btn-cuisine")).to_have_attribute("href", "/recette/p1/cuisine?portions=3")
