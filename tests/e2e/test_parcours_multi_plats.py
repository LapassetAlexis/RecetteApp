"""Plusieurs plats sur un même repas : deux pizzas un soir, depuis le
constructeur (menu « ⋯ » → « Ajouter un plat », parts par plat) puis depuis la
page planning (ajout, parts, retrait, « Cuisiner » qui propose le plat). La
liste de courses additionne la pâte des deux pizzas."""

import re
from datetime import date

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import (
    _choisir_dans_picker,
    action_repas,
    case,
    cellule,
    choisir_plat,
    construire,
    menu_case,
    pas_de_defilement_horizontal,
    periode,
)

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


def _qte(page: Page, nom: str):
    ligne = page.locator("#shop-g .shop-i").filter(has=page.locator(".shop-nom", has_text=re.compile(f"^{nom}$")))
    return ligne.locator("small")


def test_deux_pizzas_un_soir_depuis_le_constructeur(page: Page, server):
    page.goto(server + "/planifier")
    periode(page, "2026-12-10", "2026-12-10")
    cle = "1:soir"
    choisir_plat(page, cle, "Pizza 4 fromages", recherche="pizza")
    # 4 convives sur ce soir.
    cellule(page, cle).locator(".b-pers-btn").click()
    for _ in range(2):
        cellule(page, cle).locator('.b-step[data-step="1"]').click()
    expect(cellule(page, cle).locator(".b-pers-btn")).to_have_text("👤 4")

    menu_case(page, cle, "Ajouter un plat")
    expect(page.locator("#pk-title")).to_have_text("Ajouter un plat")
    _choisir_dans_picker(page, "reine", "Pizza reine")
    plats = cellule(page, cle).locator(".b-main")
    expect(plats).to_have_count(2)
    expect(plats.nth(0)).to_contain_text("Pizza 4 fromages")
    expect(plats.nth(1)).to_contain_text("Pizza reine")
    # 4 convives ÷ 2 plats = 2 parts chacun ; compteurs ouverts avec la pastille « 👤 ».
    expect(cellule(page, cle).locator(".b-parts .stepper-n")).to_have_text(["2 parts", "2 parts"])
    cellule(page, cle).locator(".b-pers-btn").click()
    expect(cellule(page, cle).locator(".b-parts")).to_have_count(0)
    expect(cellule(page, cle).locator(".b-parts-ro")).to_have_text(["· 2 parts", "· 2 parts"])
    cellule(page, cle).locator(".b-pers-btn").click()
    expect(page.locator('.b-day[data-jour="1"] .b-day-s')).to_contain_text("Pizza 4 fromages & Pizza reine")

    # Une part de plus pour la reine, puis une de moins : retour à 2.
    reine = plats.nth(1)
    reine.locator('[data-act="parts"][data-step="1"]').click()
    expect(cellule(page, cle).locator(".b-parts .stepper-n")).to_have_text(["2 parts", "3 parts"])
    cellule(page, cle).locator(".b-main").nth(1).locator('[data-act="parts"][data-step="-1"]').click()
    expect(cellule(page, cle).locator(".b-parts .stepper-n")).to_have_text(["2 parts", "2 parts"])

    page.click("#btn-b")
    page.wait_for_url(re.compile(r"/planning/\d+$"))
    repas = page.locator(".week-grid .meal.soir")
    expect(repas.locator(".meal-plat .meal-name")).to_have_text(["Pizza 4 fromages", "Pizza reine"])
    expect(repas.locator(".meal-pers")).to_have_text("👤 4 · 2 plats")
    expect(repas.locator(".meal-parts")).to_have_text(["· 2 parts", "· 2 parts"])

    # Courses : la pâte des deux pizzas s'additionne (2 × 250 g de farine).
    page.locator("#tab-courses").click()
    expect(_qte(page, "Farine")).to_have_text("500 g")
    expect(_qte(page, "Mozzarella")).to_have_text("125 g")
    expect(_qte(page, "Jambon")).to_have_text(re.compile(r"^2 tranche"))

    # Rouvert dans le constructeur : les deux plats sont là.
    page.goto(page.url.split("?")[0].replace("/planning/", "/planifier?planning="))
    expect(cellule(page, cle).locator(".b-main")).to_have_count(2)


def test_planning_ajouter_regler_retirer_et_cuisiner(mobile: Page, server):
    jour1 = date.today().isoformat()     # « Cuisiner » : sur le repas du jour
    pid = construire(mobile, server, [case(1, "soir", "pz", persons=4)], jour1)
    mobile.goto(f"{server}/planning/{pid}")
    sel = '.week-list .meal.soir[data-jour="1"]'
    soir = mobile.locator(sel)
    expect(soir.locator(".meal-cook")).to_have_attribute("href", "/recette/pz/cuisine?portions=4")

    # « ⋯ » → « Ajouter un plat » : la même recette est proposée (deux fois la même pizza possible).
    action_repas(mobile, sel, "plat-add")
    expect(mobile.locator("#modal-title")).to_have_text("＋ Ajouter un plat")
    expect(mobile.locator("#alt-list .alt").first).to_be_visible()
    mobile.fill("#flt", "pizza")
    expect(mobile.locator("#alt-list .alt:visible .alt-nom")).to_have_text(
        ["Pizza 4 fromages", "Pizza reine", "Pâte à pizza"])
    with mobile.expect_navigation():
        mobile.locator("#alt-list .alt", has_text="Pizza reine").locator(".selt").click()
    soir = mobile.locator(sel)
    expect(soir.locator(".meal-plat .meal-name")).to_have_text(["Pizza 4 fromages", "Pizza reine"])
    expect(soir.locator(".meal-parts")).to_have_text(["· 2 parts", "· 2 parts"])
    # Case allégée : un seul bouton « ⋯ » (plus « Cuisiner »).
    expect(soir.locator("button:visible")).to_have_count(2)

    # « ⋯ » → « Parts par plat… » : 3 parts pour la reine.
    action_repas(mobile, sel, "plat-parts-open")
    feuille = mobile.locator("#parts-sheet")
    expect(feuille).to_be_visible()
    expect(feuille.locator(".parts-l > span:first-child")).to_have_text(["Pizza 4 fromages", "Pizza reine"])
    # Le message « Annuler » du plat ajouté est encore là : il ne couvre pas la feuille.
    expect(mobile.locator(".toast.show")).to_be_visible()
    message, boite = mobile.locator(".toast.show").bounding_box(), feuille.locator(".sheet-box").bounding_box()
    assert message["y"] + message["height"] <= boite["y"]
    feuille.locator(".parts-l").nth(1).get_by_role("button", name="Une part de plus").click()
    expect(feuille.locator(".stepper-n")).to_have_text(["2", "3"])
    pas_de_defilement_horizontal(mobile)
    with mobile.expect_navigation():
        feuille.locator("#parts-ok").click()
    expect(mobile.locator(sel).locator(".meal-parts")).to_have_text(["· 2 parts", "· 3 parts"])

    # « Cuisiner… » propose de choisir le plat, aux bonnes parts.
    mobile.locator(sel).locator(".meal-cook-more").click()
    choix = mobile.locator(sel).locator(".meal-cook-menu .menu-item")
    expect(choix).to_have_text(["🍳 Pizza 4 fromages · 2 parts", "🍳 Pizza reine · 3 parts"])
    expect(choix.nth(1)).to_have_attribute("href", "/recette/pr/cuisine?portions=3&avec=pz:2")
    mobile.keyboard.press("Escape")

    # Courses : 2 parts + 3 parts de pâte → 5/4 de recette de pâte.
    mobile.goto(f"{server}/planning/{pid}?vue=courses")
    expect(_qte(mobile, "Farine")).to_have_text("625 g")
    mobile.goto(f"{server}/planning/{pid}")

    # Retirer la 4 fromages : la reine reste seule, pour les 4 convives.
    with mobile.expect_navigation():
        action_repas(mobile, sel, "plat-rm", "Pizza 4 fromages")
    soir = mobile.locator(sel)
    expect(soir.locator(".meal-plats")).to_have_count(0)
    expect(soir.locator(".meal-name")).to_have_text("Pizza reine")
    expect(soir.locator(".meal-cook")).to_have_attribute("href", "/recette/pr/cuisine?portions=4")
