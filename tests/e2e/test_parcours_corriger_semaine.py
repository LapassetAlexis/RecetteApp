"""Corriger la semaine au téléphone : déplacer, échanger, retirer, annuler."""

from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.outils import action_repas, contexte, pas_de_defilement_horizontal, semaine, semaine_validee

pytestmark = pytest.mark.e2e


@pytest.fixture(params=[360, 1280])
def page_l(browser, request):
    ctx, page, erreurs = contexte(browser, request.param)
    page.largeur = request.param
    yield page
    ctx.close()
    assert not erreurs, erreurs


def _case(page: Page, jour: int, moment: str) -> str:
    vue = ".week-list" if page.largeur < 640 else ".week-wrapper"
    return f'{vue} .meal[data-jours="{jour}"][data-moment="{moment}"]'


def _ouvrir(page: Page, server) -> None:
    pid = semaine_validee(page, server, semaine(7, {"1:soir": "p1", "2:midi": "s1", "5:soir": "c1"}),
                          (date.today() + timedelta(days=40)).isoformat())
    page.goto(f"{server}/planning/{pid}?vue=repas")


def test_echanger_deplacer_puis_annuler(page_l: Page, server):
    page = page_l
    _ouvrir(page, server)
    nom = page.locator(_case(page, 1, "soir") + " .meal-name")
    autre = page.locator(_case(page, 2, "midi") + " .meal-name")
    a, b = nom.inner_text(), autre.inner_text()
    action_repas(page, _case(page, 1, "soir"), "meal-move")
    feuille = page.locator("#move-sheet")
    expect(feuille.locator(".move-b")).to_have_count(14)
    expect(feuille.locator(".move-b:disabled")).to_have_count(1)
    pas_de_defilement_horizontal(page)
    feuille.locator(".move-b", has_text=b).click()
    expect(page.locator(".toast")).to_contain_text("Repas échangés")
    expect(nom).to_have_text(b)
    expect(autre).to_have_text(a)
    page.locator(".toast").get_by_role("button", name="Annuler").click()
    expect(page.locator(".toast")).to_contain_text("annulé")
    expect(nom).to_have_text(a)
    # Vers une case libre : la case de départ redevient libre.
    action_repas(page, _case(page, 1, "soir"), "meal-move")
    feuille.locator(".move-j").nth(2).locator(".move-b").nth(1).click()
    expect(page.locator(".toast")).to_contain_text("Déplacé à")
    expect(page.locator(_case(page, 3, "soir") + " .meal-name")).to_have_text(a)
    expect(nom).to_have_count(0)


def test_retirer_un_repas_sans_perdre_sa_place(page_l: Page, server):
    page = page_l
    _ouvrir(page, server)
    case = page.locator(_case(page, 5, "soir"))
    case.scroll_into_view_if_needed()
    page.wait_for_load_state("networkidle")   # idées des cases vides arrivées
    mobile = page.largeur < 640
    jour = page.locator(".week-list .pl-day").nth(4) if mobile else page.locator(".week-wrapper")
    y = jour.bounding_box()["y"]
    case.locator(".meal-rm").evaluate("b => b.click()")   # sans le défilement ajouté par Playwright
    expect(page.locator(".toast")).to_contain_text("Repas retiré")
    expect(case).to_have_count(0)
    page.wait_for_load_state("networkidle")
    assert abs(jour.bounding_box()["y"] - y) < 60
    page.locator(".toast").get_by_role("button", name="Annuler").click()
    expect(case).to_have_count(1)
    page.reload()
    # Compte immédiat : `expect` attendrait que le message s'efface tout seul.
    assert page.locator(".toast").count() == 0   # il ne revient pas


def test_ajouter_a_la_semaine_validee_depuis_une_fiche(page_l: Page, server):
    page = page_l
    debut = date.today() + timedelta(days=47)
    pid = semaine_validee(page, server, semaine(7, {"1:midi": "p1"}), debut.isoformat())
    page.goto(f"{server}/recette/s1")
    page.click("#btn-planifier")
    page.select_option("#plan-draft", str(pid))
    page.select_option("#plan-moment", "midi")
    assert page.locator("#plan-warn").is_visible() == (page.input_value("#plan-day") == "1")
    page.select_option("#plan-day", "2")
    page.click("#plan-ok")
    expect(page.locator("#plan-done")).to_be_visible()
    expect(page.locator("#plan-warn")).to_be_hidden()
    expect(page.locator("#plan-cancel")).to_have_text("Fermer")
    page.locator(".toast").get_by_role("button", name="Annuler").click()
    expect(page.locator("#plan-done")).to_be_hidden()
    plats = page.request.get(f"{server}/api/planning/{pid}/apercu").json()["jours"]
    assert sum(bool(j["midi"]) for j in plats) == 1
