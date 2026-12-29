"""Protéines par part sur téléphone : livre de recettes (et son tri),
sélecteur du constructeur (et son filtre), « Changer » du planning."""

import re

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import action_repas, cellule, construire, ouvrir_jour, pas_de_defilement_horizontal, semaine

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


def _entierement_visible(loc) -> None:
    """Le texte n'est pas coupé par l'écran ni par la ligne qui le porte."""
    assert loc.evaluate("""e => { const r = e.getBoundingClientRect(), p = e.parentElement.getBoundingClientRect();
        return r.width > 0 && r.right <= Math.min(innerWidth, p.right + 1); }""")


def test_livre_affiche_et_trie(mobile: Page, server):
    mobile.goto(f"{server}/recettes")
    poulet = mobile.locator('.recipe-card[data-name="poulet rôti"] .prot')
    expect(poulet).to_have_text("58 g prot./part")
    _entierement_visible(poulet)
    mobile.locator('[data-tri="proteines"]').click()
    expect(mobile).to_have_url(re.compile("tri=proteines"))
    valeurs = mobile.evaluate("""() => [...document.querySelectorAll('.recipe-card:not(.hidden)')]
        .map(c => c.dataset.prot).filter(Boolean).map(Number)""")
    assert len(valeurs) > 3 and valeurs == sorted(valeurs, reverse=True)
    pas_de_defilement_horizontal(mobile)


def test_constructeur_affiche_et_filtre(mobile: Page, server_isole):      # sans repas laissés par un autre test
    mobile.goto(f"{server_isole}/planifier")
    ouvrir_jour(mobile, "1:soir")
    cellule(mobile, "1:soir").get_by_role("button", name=re.compile("choisir un repas")).click()
    poulet = mobile.locator(".pk-card", has_text="Poulet rôti")
    expect(poulet.locator(".prot")).to_have_text("58 g prot./part")
    _entierement_visible(poulet.locator(".prot"))
    expect(mobile.locator(".pk-card", has_text="Soupe de potiron")).to_be_visible()
    mobile.locator("#pk-extra").get_by_role("button", name="Protéines").click()
    expect(mobile.locator(".pk-card", has_text="Soupe de potiron")).to_have_count(0)
    expect(poulet).to_be_visible()


def test_changer_un_plat_du_planning(mobile: Page, server):
    pid = construire(mobile, server, semaine(1, {"1:soir": "c1"}), "2026-11-30")
    mobile.goto(f"{server}/planning/{pid}")
    action_repas(mobile, '.week-list .meal.soir[data-jour="1"]', "meal-ch")
    ligne = mobile.locator(".alt", has_text="Poulet rôti")
    expect(ligne.locator(".prot")).to_have_text("58 g prot./part")
    _entierement_visible(ligne.locator(".prot"))
    expect(ligne.get_by_role("button", name="Choisir Poulet rôti")).to_be_visible()
    pas_de_defilement_horizontal(mobile)
