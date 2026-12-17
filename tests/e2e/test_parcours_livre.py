"""Livre de recettes (rapport UX, lot 6) : en 390 px la première recette
arrive haut, cartes compactes, filtres dans une feuille avec compteur et
« Tout effacer », état gardé au retour arrière, enrichissement de masse
déplacé dans Données."""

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


def test_premiere_recette_haute_et_cartes_compactes(mobile: Page, server):
    mobile.goto(f"{server}/recettes")
    premiere = mobile.locator(".recipe-card:not(.hidden)").first
    assert premiere.bounding_box()["y"] < 260
    for carte in mobile.locator(".recipe-card:not(.hidden)").all():
        assert carte.bounding_box()["height"] <= 96
    # Ligne de faits (durée · type · base · note) ; plus d'étoiles cliquables ni de bordure de type.
    expect(mobile.locator(".recipe-card .star")).to_have_count(0)
    assert mobile.evaluate("getComputedStyle(document.querySelector('.recipe-card')).borderLeftWidth") in ("0px", "1px")
    # La recherche reste en haut en défilant.
    mobile.mouse.wheel(0, 800)
    expect(mobile.locator("#recipe-search")).to_be_in_viewport()
    assert mobile.locator(".rl-bar").bounding_box()["y"] <= 1
    # Raccourcis : au moins 44 px.
    for b in mobile.locator(".rl-raccourcis .stat-chip").all():
        assert b.bounding_box()["height"] >= 44
    pas_de_defilement_horizontal(mobile)
    # La carte entière ouvre la fiche.
    nom = premiere.locator(".recipe-card-link").inner_text()
    premiere.click(position={"x": 300, "y": 40})
    mobile.wait_for_url(re.compile(r"/recette/"))
    expect(mobile.locator(".detail-head h1")).to_have_text(nom)


def test_feuille_filtres_compteur_effacer_et_retour_arriere(mobile: Page, server):
    mobile.goto(f"{server}/recettes")
    total = mobile.locator(".recipe-card:not(.hidden)").count()
    mobile.click("#btn-filtres")
    feuille = mobile.locator("#filtres")
    expect(feuille).to_be_visible()
    expect(mobile.locator("#filtres-voir")).to_have_text(f"Voir {total} recettes")
    mobile.locator('.stat-chip[data-filter="type"][data-value="Dessert"]').click()
    n = mobile.locator(".recipe-card:not(.hidden)").count()
    assert 0 < n < total
    expect(mobile.locator("#filtres-voir")).to_have_text(f"Voir {n} recettes" if n > 1 else f"Voir {n} recettes")
    mobile.click("#filtres-voir")
    expect(feuille).to_be_hidden()
    expect(mobile.locator("#btn-filtres")).to_have_text("Filtres (1)")
    mobile.click("#chip-rapide")
    expect(mobile).to_have_url(re.compile(r"/recettes\?(?=.*type=Dessert)(?=.*rapide=1)"))
    apres = mobile.locator(".recipe-card:not(.hidden)").count()

    # Retour arrière depuis une fiche : mêmes filtres, même résultat.
    if apres:
        mobile.locator(".recipe-card:not(.hidden) .recipe-card-link").first.click()
    else:
        mobile.goto(f"{server}/recette/t1")
    mobile.wait_for_url(re.compile(r"/recette/"))
    mobile.go_back()
    expect(mobile.locator("#btn-filtres")).to_have_text("Filtres (1)")
    expect(mobile.locator("#chip-rapide")).to_have_attribute("aria-pressed", "true")
    expect(mobile.locator(".recipe-card:not(.hidden)")).to_have_count(apres)

    # « Tout effacer » : retour à l'état par défaut.
    mobile.click("#btn-filtres")
    mobile.click("#filtres-effacer")
    expect(mobile.locator("#filtres-voir")).to_have_text(f"Voir {total} recettes")
    mobile.keyboard.press("Escape")
    expect(feuille).to_be_hidden()
    expect(mobile.locator("#btn-filtres")).to_have_text("Filtres")
    expect(mobile.locator("#btn-filtres")).to_be_focused()
    expect(mobile).to_have_url(f"{server}/recettes")


def test_raccourci_mieux_notees_trie(page: Page, server):
    page.goto(f"{server}/recettes")
    page.locator('[data-tri="notees"]').click()
    expect(page.locator('[data-tri="notees"]')).to_have_attribute("aria-pressed", "true")
    notes = page.evaluate("""() => [...document.querySelectorAll('.recipe-card:not(.hidden)')]
        .map(c => +c.dataset.note)""")
    assert notes == sorted(notes, reverse=True)
    expect(page).to_have_url(re.compile(r"tri=notees"))


def test_enrichir_tout_dans_donnees(page: Page, server):
    page.goto(f"{server}/recettes")
    expect(page.locator("#btn-enrich")).to_have_count(0)
    page.goto(f"{server}/admin")
    expect(page.locator("#btn-enrich")).to_be_visible()
