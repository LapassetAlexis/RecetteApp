"""Formulaires recette (rapport UX, lot 8) : sections Essentiel / Classement /
Source repliables avec résumé, barre « Annuler · Enregistrer » toujours
visible, onglets Lien · Texte · À la main sur « Ajouter »."""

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
    yield page
    ctx.close()
    assert not erreurs, erreurs


def test_modifier_sections_resume_et_barre_collante(mobile: Page, server):
    mobile.goto(f"{server}/recette/p1/enrichir")
    sections = mobile.locator("details.fsec")
    expect(sections).to_have_count(3)
    expect(sections.nth(0)).to_have_attribute("open", "")
    classement = sections.nth(1)
    expect(classement).not_to_have_attribute("open", re.compile(".*"))
    resume = classement.locator(".fsec-resume")
    expect(resume).to_contain_text("Plat")
    expect(resume).to_contain_text(re.compile(r"\d+ tags?$"))
    # Barre visible en haut comme en bas de page, au-dessus des onglets.
    barre = mobile.locator(".rf-actions")
    for y in (0, 10_000):
        mobile.evaluate(f"window.scrollTo(0, {y})")
        expect(barre.get_by_role("button", name=re.compile("Enregistrer"))).to_be_in_viewport()
        expect(barre.get_by_role("link", name="Annuler")).to_be_in_viewport()
    b, onglets = barre.bounding_box(), mobile.locator(".tabbar").bounding_box()
    assert b["y"] + b["height"] <= onglets["y"] + 1
    # Le résumé suit les cases cochées.
    classement.locator(".fsec-h").click()
    mobile.locator('.tgl:has(input[name="base"][value="Poisson"])').click()
    classement.locator(".fsec-h").click()
    expect(resume).to_contain_text("Poisson")
    pas_de_defilement_horizontal(mobile)


def test_ajouter_onglets_un_seul_bouton_principal(mobile: Page, server):
    mobile.goto(f"{server}/ajouter")
    expect(mobile.get_by_role("tab")).to_have_text(["Lien", "Texte", "À la main"])
    expect(mobile.locator("#step1 .btn-primary:visible")).to_have_count(1)
    expect(mobile.locator("#btn-analyze")).to_be_visible()
    mobile.get_by_role("tab", name="Texte").click()
    expect(mobile.locator("#btn-structure")).to_be_visible()
    expect(mobile.locator("#btn-analyze")).to_be_hidden()
    expect(mobile.locator("#step1 .btn-primary:visible")).to_have_count(1)
    mobile.keyboard.press("ArrowRight")
    expect(mobile.get_by_role("tab", name="À la main")).to_be_focused()
    expect(mobile.get_by_role("tab", name="À la main")).to_have_attribute("aria-selected", "true")
    mobile.click("#btn-manual")
    expect(mobile.locator("#step2")).to_be_visible()
    expect(mobile.locator("#nom")).to_be_focused()
    expect(mobile.locator(".rf-actions #btn-add")).to_be_in_viewport()
    pas_de_defilement_horizontal(mobile)
