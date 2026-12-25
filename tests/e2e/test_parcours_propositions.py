"""Cases vides : repas proposés dans le constructeur et sur la page planning
(« Garder », « Autre », « Tout garder », annulation), soupe et restes du soir,
page « Mes habitudes ». Un serveur neuf par test : ses habitudes sont à lui."""

import re
from datetime import timedelta

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import (
    cellule,
    choisir_plat,
    construire,
    contexte,
    menu_case,
    pas_de_defilement_horizontal,
    periode,
    prochain,
    semaine,
)

pytestmark = pytest.mark.e2e

LUNDI = prochain(0)


@pytest.fixture
def mobile(browser: Browser):
    ctx, page, erreurs = contexte(browser, 390)
    yield page
    ctx.close()
    assert not erreurs, erreurs


def _constructeur(page: Page, server: str, jours: int = 3) -> None:
    page.goto(server + "/planifier")
    periode(page, LUNDI.isoformat(), (LUNDI + timedelta(days=jours - 1)).isoformat())
    expect(page.locator(".b-rowlabel")).to_have_count(jours)
    expect(page.locator(".b-cell .prop").first).to_be_attached()


def _texte(page: Page, cle: str) -> str:
    return cellule(page, cle).locator(".prop-nom").text_content()


def test_constructeur_autre_garder_annuler(page: Page, server_isole):
    _constructeur(page, server_isole)
    # Trois soirs et deux midis à éditer (mardi suit lundi).
    expect(page.locator("#props-barre")).to_contain_text("5 idées")
    autres = {k: _texte(page, k) for k in ("1:soir", "2:soir", "3:soir")}
    avant = _texte(page, "3:midi")
    cellule(page, "3:midi").locator(".prop-autre").click()
    expect(cellule(page, "3:midi").locator(".prop-nom")).not_to_have_text(avant)
    assert _texte(page, "1:soir") == autres["1:soir"]
    # Rien n'est choisi tant qu'on n'a pas gardé.
    vide = page.evaluate("() => window.Builder.hasMainMeal(window.BuilderPage.state, window.BuilderPage.activeDays)")
    assert vide is False

    nom = _texte(page, "3:midi").split(" · ")[0]
    cellule(page, "3:midi").locator(".prop-garder").click()
    expect(cellule(page, "3:midi").locator(".b-main")).to_contain_text(nom)
    expect(page.locator("#props-barre")).to_contain_text("1 repas gardé")
    page.locator("#toast-zone").get_by_role("button", name="Annuler").click()
    expect(cellule(page, "3:midi").locator(".b-main")).to_have_count(0)
    expect(cellule(page, "3:midi").locator(".prop-nom")).to_have_text(re.compile(re.escape(nom)))


def test_constructeur_toucher_le_texte_ouvre_le_selecteur(page: Page, server_isole):
    _constructeur(page, server_isole)
    choisir_plat(page, "1:midi", "Bœuf bourguignon", recherche="bourguignon")
    expect(cellule(page, "1:midi").locator(".prop-acts")).to_have_count(0)


def test_constructeur_tout_garder_puis_enregistrer(page: Page, server_isole):
    _constructeur(page, server_isole)
    choisir_plat(page, "1:midi", "Bœuf bourguignon", recherche="bourguignon")
    expect(page.locator("#props-barre")).to_contain_text("4 idées")
    page.get_by_role("button", name="Tout garder").click()
    expect(page.locator(".b-cell .b-main:not(.ro)")).to_have_count(5)
    expect(page.locator(".b-cell .prop")).to_have_count(0)
    # Annuler rend les cases proposées, pas le repas choisi à la main.
    page.locator("#props-barre").get_by_role("button", name="Annuler").click()
    expect(page.locator(".b-cell .b-main:not(.ro)")).to_have_count(1)
    expect(page.locator("#props-barre")).to_contain_text("4 idées")
    page.get_by_role("button", name="Tout garder").click()
    page.click("#btn-b")
    page.wait_for_url(re.compile(r"/planning/\d+$"))
    expect(page.locator(".week-grid .meal-empty")).to_have_count(0)


def test_constructeur_sans_reseau_garde_le_bouton_d_origine(browser: Browser, server_isole):
    ctx, page, erreurs = contexte(browser, 1280)
    page.route("**/api/propositions", lambda r: r.abort())
    page.goto(server_isole + "/planifier")
    expect(cellule(page, "1:soir").locator('[data-act="pick-main"]')).to_have_text("+ choisir un repas")
    expect(page.locator("#props-barre")).to_be_hidden()
    ctx.close()
    assert not erreurs, erreurs


def test_restes_ce_soir_et_soupe(page: Page, server_isole):
    """Le midi fini le soir même, après une soupe ; changer le midi change les restes."""
    _constructeur(page, server_isole)
    choisir_plat(page, "3:midi", "Bœuf bourguignon", recherche="bourguignon")
    menu_case(page, "3:midi", "Restes → ce soir")
    soir = cellule(page, "3:soir")
    expect(soir.locator(".b-main")).to_contain_text("🍱 Restes de Bœuf bourguignon")
    soir.locator('[data-act="add-soupe"]').click()
    expect(soir.locator(".b-entree")).to_contain_text("🥣 Soupe")
    expect(soir.locator('[data-act="add-soupe"]')).to_have_count(0)
    menu_case(page, "3:soir", "Choisir la soupe")
    page.fill("#pk-search", "potiron")
    page.locator(".pk-card").first.click()
    expect(soir.locator(".b-entree")).to_have_count(1)
    expect(soir.locator(".b-entree")).to_contain_text("Soupe de potiron")

    cellule(page, "3:midi").locator('[data-act="clear-main"]').click()
    choisir_plat(page, "3:midi", "Curry de lentilles", recherche="curry")
    expect(soir.locator(".b-main")).to_contain_text("🍱 Restes de Curry de lentilles")
    page.click("#btn-b")
    page.wait_for_url(re.compile(r"/planning/\d+$"))
    case = page.locator('.week-grid .meal.soir[data-jours="3"]')
    expect(case.locator(".meal-entree")).to_contain_text("🥣 Soupe de potiron")
    expect(case.locator(".meal-name")).to_have_text("Restes de Curry de lentilles")
    midi = page.locator('.week-grid .meal.midi[data-jours="3"]')
    expect(midi.locator(".meal-restes")).to_have_text("🍱 + 2 parts pour les restes")


def test_mobile_resume_replie_et_boutons(mobile: Page, server_isole):
    mobile.goto(server_isole + "/planifier")
    periode(mobile, LUNDI.isoformat(), (LUNDI + timedelta(days=2)).isoformat())
    expect(mobile.locator(".b-day.open .prop-garder").first).to_be_visible()
    replie = mobile.locator(".b-day:not(.open) .b-day-s").last
    expect(replie).to_contain_text("💡")
    for b in mobile.locator(".b-day.open .prop-acts button:visible").all():
        assert b.bounding_box()["height"] >= 44
    pas_de_defilement_horizontal(mobile)


@pytest.mark.parametrize("largeur,vue", [(1280, ".week-grid"), (390, ".week-list")])
def test_planning_garder_autre_annuler(browser: Browser, server_isole, largeur, vue):
    ctx, page, erreurs = contexte(browser, largeur)
    pid = construire(page, server_isole, semaine(3, {"1:midi": "b1", "2:midi": "g1"}), LUNDI.isoformat())
    page.goto(f"{server_isole}/planning/{pid}")
    case = page.locator(f'{vue} .meal-empty:has([data-jour="2"][data-moment="soir"])')
    expect(case.locator(".prop-nom")).to_be_visible()
    expect(page.locator("#props-barre")).to_contain_text("4 idées")
    pas_de_defilement_horizontal(page)
    avant = case.locator(".prop-nom").text_content()
    case.locator(".prop-autre").click()
    expect(case.locator(".prop-nom")).not_to_have_text(avant)
    choisi = case.locator(".prop-nom").text_content()

    # Un repas gardé : enregistré, les autres idées ne bougent pas.
    case.locator(".prop-garder").click()
    expect(page.locator("#props-barre")).to_contain_text("gardé")
    pose = page.locator(f'{vue} .meal.soir').filter(has=page.locator(".meal-name"))
    expect(pose).to_have_count(1)
    assert pose.locator(".meal-name").text_content().strip() in choisi
    page.locator("#props-barre").get_by_role("button", name="Annuler").click()
    expect(page.locator(f"{vue} .meal-empty")).to_have_count(4)
    expect(case.locator(".prop-nom")).to_have_text(choisi)

    page.get_by_role("button", name="Tout garder").click()
    expect(page.locator(f"{vue} .meal-empty")).to_have_count(0)
    expect(page.locator("#props-barre")).to_contain_text("4 repas gardés")
    page.reload()                                       # l'annulation ne survit pas à un rechargement
    expect(page.locator("#props-barre")).to_be_hidden()
    ctx.close()
    assert not erreurs, erreurs


def test_planning_ajouter_une_soupe(page: Page, server_isole):
    pid = construire(page, server_isole, semaine(1, {"1:midi": "b1", "1:soir": "q1"}), LUNDI.isoformat())
    page.goto(f"{server_isole}/planning/{pid}")
    page.locator(".week-grid .meal.soir .meal-more").click()
    page.locator(".week-grid .meal.soir .soupe-add").click()
    expect(page.locator(".week-grid .meal.soir .meal-entree")).to_contain_text("Soupe")
    expect(page.locator(".week-grid .meal.soir .meal-name")).to_have_text("Quiche lorraine")


def test_mes_habitudes(mobile: Page, server_isole):
    mobile.goto(server_isole + "/planifier")
    mobile.locator(".prop-hab").click()
    mobile.wait_for_url("**/habitudes")
    pas_de_defilement_horizontal(mobile)
    midi = mobile.locator('[data-hab-moment="midi"]')
    midi.locator('.hab-ajout input[name="nom"]').fill("Quiche lorraine")
    midi.get_by_role("button", name="Ajouter").click()
    ligne = mobile.locator('.hab[data-nom="Quiche lorraine"]')
    expect(ligne).to_have_count(1)
    plats = midi.locator(".hab")
    if not ligne.is_visible():
        midi.locator(".hab-plus > summary").click()
    ligne.locator("summary").click()
    ligne.locator('input[name="accompagnements"]').fill("Haricots verts sautés")
    ligne.get_by_role("button", name="Enregistrer").click()
    expect(ligne.locator(".hab-avec")).to_have_text("avec Haricots verts sautés")
    n = plats.count()
    plats.first.locator("summary").click()
    plats.first.get_by_role("button", name="Ne plus proposer").click()
    expect(mobile.locator(".hab-masques summary")).to_contain_text("(1)")
    expect(plats).to_have_count(n - 1)
    soupe = mobile.locator('[data-bascule="soupe"]')
    with mobile.expect_response("**/api/habitudes") as rep:
        soupe.uncheck()
    assert rep.value.ok
    mobile.reload()
    expect(soupe).not_to_be_checked()
