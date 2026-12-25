"""Constructeur en mobile (rapport UX, lot 7) : un jour ouvert à la fois,
semaine pleine compacte, convives globaux et par repas, picker dont le
premier résultat est visible sans défiler."""

import re
from datetime import date, timedelta

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import cellule, construire, menu_case, pas_de_defilement_horizontal, semaine

pytestmark = pytest.mark.e2e

PLEINE = {f"{j}:{m}": rid for j, (a, b) in enumerate(
    [("p1", "s1"), ("b1", "c1"), ("g1", "q1"), ("x1", "s1"), ("p1", "c1"), ("b1", "q1"), ("g1", "s1")], start=1)
    for m, rid in (("midi", a), ("soir", b))}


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


def _brouillon_plein(page: Page, server: str) -> int:
    lundi = date.today() + timedelta(days=14 - date.today().weekday())
    return construire(page, server, semaine(7, PLEINE), lundi.isoformat(), action="brouillon")


def test_semaine_pleine_compacte_un_jour_ouvert(mobile: Page, server):
    did = _brouillon_plein(mobile, server)
    mobile.goto(f"{server}/planifier?draft={did}")
    jours = mobile.locator(".b-day")
    expect(jours).to_have_count(7)
    expect(mobile.locator(".b-day.open")).to_have_count(1)
    expect(mobile.locator(".b-cell:visible")).to_have_count(2)
    hauteur = mobile.evaluate("document.documentElement.scrollHeight")
    assert hauteur < 1800, hauteur
    # Jour replié : deux lignes de résumé.
    mardi = jours.nth(1)
    expect(mardi.locator(".b-day-s")).to_have_text("Midi : Bœuf bourguignon · Soir : Curry de lentilles")
    mardi.locator(".b-day-h").click()
    expect(mardi).to_have_class(re.compile(r"\bopen\b"))
    expect(mobile.locator(".b-day.open")).to_have_count(1)
    expect(mardi.locator(".b-day-h")).to_have_attribute("aria-expanded", "true")
    pas_de_defilement_horizontal(mobile)


def test_convives_globaux_par_repas_et_absent(mobile: Page, server):
    did = _brouillon_plein(mobile, server)
    mobile.goto(f"{server}/planifier?draft={did}")
    expect(mobile.locator("#conv-n")).to_have_text("2")
    mobile.click("#conv-plus")
    expect(mobile.locator("#conv-n")).to_have_text("3")
    expect(cellule(mobile, "1:midi").locator(".b-pers-btn")).to_have_text("👤 3")
    # Par repas : la pastille ouvre le compteur de la case.
    pastille = cellule(mobile, "1:soir").locator(".b-pers-btn")
    pastille.click()
    expect(cellule(mobile, "1:soir").locator(".b-pers-wrap")).to_be_visible()
    cellule(mobile, "1:soir").locator('.b-step[data-step="1"]').click()
    expect(cellule(mobile, "1:soir").locator(".b-pers")).to_have_value("4")
    # Absent par le menu, puis Présent : retour au nombre global.
    menu_case(mobile, "1:midi", "Absent")
    expect(cellule(mobile, "1:midi").locator(".b-pers-btn")).to_have_text("Absent")
    mobile.click("#conv-minus")                           # l'absence reste une absence
    expect(cellule(mobile, "1:midi").locator(".b-pers-btn")).to_have_text("Absent")
    menu_case(mobile, "1:midi", "Présent")
    expect(cellule(mobile, "1:midi").locator(".b-pers-btn")).to_have_text(re.compile(r"👤 \d"))


def test_picker_premier_resultat_visible(mobile: Page, server):
    mobile.goto(f"{server}/planifier")
    jour = mobile.locator(".b-day.open")
    jour.locator('[data-act="pick-main"]').first.click()
    expect(mobile.locator("#pk")).to_have_class(re.compile(r"\bopen\b"))
    premiere = mobile.locator(".pk-card").first
    expect(premiere).to_be_visible()
    boite = premiere.bounding_box()
    assert boite["y"] + boite["height"] <= 844, boite
    assert 56 <= boite["height"] <= 72, boite
    # « Filtres » replié : Nature et Base masqués jusqu'au clic.
    expect(mobile.locator("#pk-nature")).to_be_hidden()
    mobile.click("#pk-toggle")
    expect(mobile.locator("#pk-nature")).to_be_visible()
    expect(mobile.locator("#pk-toggle")).to_have_attribute("aria-expanded", "true")
