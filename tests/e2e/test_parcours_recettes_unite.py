"""Recettes à l'unité : une soirée à 4 convives avec deux calzones différentes
(1 recette = 1 calzone, quel que soit le nombre de personnes). Le
constructeur et le planning comptent des calzones, pas des parts ; la liste
de courses compte un paquet de fromage par calzone (« 1 paquet » + « 1
sachet » = 2) et une recette de pâte entière (2 × la moitié)."""

import os
import re

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import (
    _choisir_dans_picker,
    action_repas,
    cellule,
    choisir_plat,
    menu_case,
    pas_de_defilement_horizontal,
    periode,
)

pytestmark = pytest.mark.e2e

CAPTURES = os.environ.get("E2E_CAPTURES")   # dossier où garder les captures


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


def _capture(page: Page, nom: str) -> None:
    if CAPTURES:
        page.screenshot(path=f"{CAPTURES}/{nom}.png", full_page=True)


def test_quatre_convives_deux_calzones_deux_paquets(mobile: Page, server):
    page = mobile
    page.goto(server + "/planifier")
    periode(page, "2026-12-19", "2026-12-19")
    cle = "1:soir"
    choisir_plat(page, cle, "Calzone fromagère", recherche="calzone")
    cellule(page, cle).locator(".b-pers-btn").click()
    for _ in range(2):
        cellule(page, cle).locator('.b-step[data-step="1"]').click()
    expect(cellule(page, cle).locator(".b-pers-btn")).to_have_text("👤 4")
    # Recette à l'unité : « 1 calzone » (compteur), pas « 4 parts ».
    expect(cellule(page, cle).locator(".b-unites .stepper-n")).to_have_text("1 calzone")
    cellule(page, cle).locator(".b-pers-btn").click()

    menu_case(page, cle, "Ajouter un plat")
    _choisir_dans_picker(page, "jambon cru", "Calzone jambon cru")
    expect(cellule(page, cle).locator(".b-unites")).to_have_text(["· 1 calzone", "· 1 calzone"])
    expect(cellule(page, cle).locator(".b-parts-ro:not(.b-unites)")).to_have_count(0)
    pas_de_defilement_horizontal(page)
    _capture(page, "1-constructeur")

    page.click("#btn-b")
    page.wait_for_url(re.compile(r"/planning/\d+$"))
    sel = '.week-list .meal.soir[data-jour="1"]'
    soir = page.locator(sel)
    expect(soir.locator(".meal-plat .meal-name")).to_have_text(["Calzone fromagère", "Calzone jambon cru"])
    expect(soir.locator(".meal-parts")).to_have_text(["· 1 calzone", "· 1 calzone"])
    expect(soir.locator(".meal-pers")).to_have_text("👤 4 · 2 plats")
    _capture(page, "2-planning")

    # Courses : un paquet de fromage par calzone, une recette de pâte.
    pid = re.search(r"/planning/(\d+)", page.url).group(1)
    page.goto(f"{server}/planning/{pid}?vue=courses")
    expect(_qte(page, "Fromage")).to_have_text(re.compile(r"^2 paquet"))
    expect(_qte(page, "Farine")).to_have_text("500 g")
    _capture(page, "3-courses")

    # « Parts par plat… » : 2 calzones jambon cru → 3 paquets, 750 g de farine.
    page.goto(f"{server}/planning/{pid}")
    action_repas(page, sel, "plat-parts-open")
    feuille = page.locator("#parts-sheet")
    expect(feuille.locator(".parts-l > span:first-child")).to_have_text(["Calzone fromagère", "Calzone jambon cru"])
    feuille.locator(".parts-l").nth(1).get_by_role("button", name="Une calzone de plus").click()
    expect(feuille.locator(".stepper-n")).to_have_text(["1", "2"])
    expect(feuille.locator(".parts-l").nth(1)).to_contain_text("calzones")
    expect(feuille.locator("#parts-t")).to_have_text("🍕 Nombre de calzones")
    expect(feuille.locator("#parts-egal")).to_be_hidden()   # que des calzones : pas de parts
    pas_de_defilement_horizontal(page)
    _capture(page, "4-feuille-calzones")
    with page.expect_navigation():
        feuille.locator("#parts-ok").click()
    expect(page.locator(sel).locator(".meal-parts")).to_have_text(["· 1 calzone", "· 2 calzones"])
    page.goto(f"{server}/planning/{pid}?vue=courses")
    expect(_qte(page, "Fromage")).to_have_text(re.compile(r"^3 paquet"))
    expect(_qte(page, "Farine")).to_have_text("750 g")


def test_modifier_une_recette_a_l_unite(page: Page, server_isole):
    server = server_isole   # la recette modifiée ne doit pas changer les autres parcours
    page.goto(server + "/recette/t1/enrichir")
    unite = page.locator("#unite_nom")
    expect(unite).to_be_hidden()
    expect(page.locator(".rd-l-portions")).to_be_visible()
    page.get_by_label("À l'unité").check()
    expect(unite).to_be_visible()
    expect(page.locator(".rd-l-unite")).to_be_visible()
    unite.fill("tarte")
    page.fill("#base_servings", "8")
    with page.expect_navigation():
        page.click("#enrich-submit")
    expect(page.locator(".rd-note")).to_have_text("Recette pour 1 tarte entière = 8 parts (nutrition par part).")
