"""Accueil : « que mange-t-on ce soir ? » dès l'ouverture, sur téléphone."""

import re
from datetime import date, datetime

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import contexte, pas_de_defilement_horizontal, semaine, semaine_validee

pytestmark = pytest.mark.e2e


@pytest.fixture
def mobile(browser: Browser):
    ctx, page, erreurs = contexte(browser, 360)
    yield page
    ctx.close()
    assert not erreurs, erreurs


def _semaine(page: Page, server: str, repas: dict) -> int:
    return semaine_validee(page, server, semaine(7, repas), date.today().isoformat())


def _heure(page: Page, h: int) -> None:
    t = date.today()
    page.clock.set_fixed_time(datetime(t.year, t.month, t.day, h, 0))


def test_ce_soir_puis_cuisiner_en_un_geste(mobile: Page, server_isole):
    _semaine(mobile, server_isole, {"1:midi": "q1", "1:soir": "c1", "2:soir": "b1"})
    _heure(mobile, 18)
    mobile.goto(server_isole + "/")
    premier = mobile.locator("#ac-jour .ac-repas").first
    expect(premier.locator("h2")).to_have_text("Ce soir")
    bouton = premier.get_by_role("link", name="Cuisiner")
    b = bouton.bounding_box()
    assert b["y"] + b["height"] < 740 - 57 and b["height"] >= 56, b      # visible sans défiler
    pas_de_defilement_horizontal(mobile)
    bouton.click()
    expect(mobile).to_have_url(re.compile(r"/recette/c1/cuisine\?portions=2$"))


def test_a_midi_le_repas_de_midi_d_abord(mobile: Page, server_isole):
    _semaine(mobile, server_isole, {"1:midi": "q1", "1:soir": "c1"})
    _heure(mobile, 11)
    mobile.goto(server_isole + "/")
    expect(mobile.locator("#ac-jour .ac-repas h2")).to_have_text(["Ce midi", "Ce soir"])
    expect(mobile.locator(".ac-cuisiner.btn-primary")).to_have_count(1)


def test_rien_de_prevu_ouvre_le_choix(mobile: Page, server_isole):
    pid = _semaine(mobile, server_isole, {"1:midi": "q1"})
    _heure(mobile, 18)
    mobile.goto(server_isole + "/")
    mobile.get_by_role("link", name="Choisir un repas").click()
    expect(mobile.locator("#modal")).to_be_visible()
    expect(mobile.locator("#modal-ctx")).to_contain_text("soir")
    expect(mobile).to_have_url(re.compile(rf"/planning/{pid}$"))   # recharger ne rouvre pas la fenêtre
    mobile.get_by_role("button", name="Choisir Curry de lentilles").click()
    expect(mobile.locator(".week-list")).to_contain_text("Curry de lentilles")


def test_bouton_lien_utilisable_apres_un_retour(mobile: Page, server_isole):
    """Après un retour arrière, le bouton qu'on a touché n'est pas resté en attente."""
    _semaine(mobile, server_isole, {"1:soir": "c1"})
    mobile.goto(server_isole + "/")
    mobile.evaluate("document.querySelector('a.btn').classList.add('loading')")
    mobile.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
    expect(mobile.locator("a.btn.loading")).to_have_count(0)


def test_menu_du_haut_tient_en_paysage(page: Page, server):
    """780 px (téléphone couché) : la barre du haut ne pousse pas la page."""
    page.set_viewport_size({"width": 780, "height": 360})
    page.goto(server + "/")
    pas_de_defilement_horizontal(page)
