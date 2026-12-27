"""Planning en trois vues (rapport UX, lot 3) : contrôle segmenté Repas ·
Courses · Nutrition piloté par ?vue=, repas rangés par jour en mobile (jour
courant en premier, jours passés repliés), un seul « ⋯ » par case, bouton
« Cuisiner » du jour, liste de courses en une colonne avec « Déjà pris »,
deux actions visibles et le pont « Courses U »."""

import re
from datetime import date, timedelta

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import action_repas, pas_de_defilement_horizontal, semaine, semaine_validee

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


def _semaine_avec_liste(page: Page, server: str, debut: date, repas=None) -> int:
    pid = semaine_validee(page, server, semaine(7, repas or PLEINE), debut.isoformat())
    assert page.request.post(f"{server}/generate-shopping/{pid}").json().get("success")
    return pid


def test_vues_pilotees_par_l_url(page: Page, server):
    pid = _semaine_avec_liste(page, server, date(2026, 10, 5))
    page.goto(f"{server}/planning/{pid}?vue=courses")
    expect(page.locator("#vue-courses")).to_be_visible()
    expect(page.locator("#vue-repas")).to_be_hidden()
    expect(page.locator(".pl-tab-courses")).to_have_attribute("aria-selected", "true")
    expect(page.locator(".pl-tab-courses")).to_contain_text(re.compile(r"Courses\s+\d+"))
    page.locator(".pl-tab-repas").click()
    expect(page).to_have_url(re.compile(rf"/planning/{pid}\?vue=repas$"))
    expect(page.locator("#vue-repas")).to_be_visible()
    # Ordinateur (≥ 1024 px) : Nutrition reste affichée avec les repas.
    expect(page.locator("#vue-nutrition")).to_be_visible()
    expect(page.locator(".pl-tab-nutrition")).to_be_hidden()
    page.locator(".pl-tab-courses").click()
    page.reload()
    expect(page.locator("#vue-courses")).to_be_visible()   # la vue survit au rechargement


def test_vue_repas_mobile_par_jour_et_compacte(mobile: Page, server):
    debut = date.today() + timedelta(days=14 - date.today().weekday())   # semaine à venir : 7 jours ouverts
    pid = _semaine_avec_liste(mobile, server, debut)
    mobile.goto(f"{server}/planning/{pid}")
    jours = mobile.locator(".week-list .pl-day")
    expect(jours).to_have_count(7)
    expect(jours.first.locator(".pl-day-h")).to_contain_text("Lundi")
    expect(jours.first.locator(".meal")).to_have_count(2)
    hauteur = mobile.evaluate("document.documentElement.scrollHeight")
    assert hauteur < 2000, hauteur
    # Au plus un bouton visible par case (« ⋯ ») ; plus de case à cocher par défaut.
    for case in mobile.locator(".week-list .meal:not(.off)").all():
        assert case.locator("button:visible").count() <= 1
    expect(mobile.locator(".week-list .meal-cb").first).to_be_hidden()
    pas_de_defilement_horizontal(mobile)


def test_jour_courant_en_premier_jours_passes_replies(mobile: Page, server):
    debut = date.today() - timedelta(days=3)
    pid = _semaine_avec_liste(mobile, server, debut)
    mobile.goto(f"{server}/planning/{pid}")
    premier = mobile.locator(".week-list > .pl-day").first
    expect(premier).to_have_class(re.compile(r"\bpl-today\b"))
    expect(premier).to_contain_text("Aujourd'hui")
    passes = mobile.locator(".week-list .pl-passes")
    expect(passes.locator("summary")).to_have_text(re.compile(r"Jours passés \(3\)"))
    expect(passes.locator(".pl-day").first).to_be_hidden()
    # « Cuisiner » sur le repas du jour : mode cuisine avec les parts du repas.
    cuisiner = premier.locator(".meal-cook").first
    expect(cuisiner).to_have_attribute("href", re.compile(r"/recette/\w+/cuisine\?portions=2$"))
    cuisiner.click()
    expect(mobile).to_have_url(re.compile(r"/cuisine\?portions=2$"))
    expect(mobile.locator(".ck-sub")).to_contain_text("2 personnes")


def test_changer_et_accompagnement_par_le_menu_du_repas(mobile: Page, server):
    debut = date.today() + timedelta(days=21 - date.today().weekday())
    pid = _semaine_avec_liste(mobile, server, debut)
    mobile.goto(f"{server}/planning/{pid}")
    case = '.week-list .meal.midi[data-jour="1"]'
    action_repas(mobile, case, "side-add")
    expect(mobile.locator("#modal h3")).to_have_text("🥦 Ajouter un accompagnement")
    mobile.click("#free-toggle")
    mobile.fill("#free-nom", "Salade verte")
    mobile.click("#free-go")
    mobile.wait_for_load_state("load")
    expect(mobile.locator(f"{case} .meal-side")).to_contain_text("Salade verte")
    action_repas(mobile, case, "side-rm", "Salade verte")
    mobile.wait_for_load_state("load")
    expect(mobile.locator(f"{case} .meal-side")).to_have_count(0)
    # Escape referme le menu et rend le focus au « ⋯ ».
    mobile.locator(f"{case} .meal-more").click()
    expect(mobile.locator(f"{case} .meal-menu")).to_be_visible()
    mobile.keyboard.press("Escape")
    expect(mobile.locator(f"{case} .meal-menu")).to_be_hidden()

    # Sélection groupée : revient par « Sélectionner » dans le menu de la semaine.
    mobile.locator("#pl-more").click()
    mobile.locator("#btn-select").click()
    cases = mobile.locator(".week-list .meal-cb")
    expect(cases.first).to_be_visible()
    cases.nth(0).click()
    cases.nth(1).click()
    expect(mobile.locator("#bulk-nb")).to_have_text("2 sélectionnés")
    mobile.locator("#bulk-go").click()
    expect(mobile.locator("#modal")).to_be_visible()


def test_vue_courses_une_colonne_deja_pris_et_compteur(mobile: Page, server):
    pid = _semaine_avec_liste(mobile, server, date(2026, 10, 12))
    mobile.goto(f"{server}/planning/{pid}?vue=courses")
    lignes = mobile.locator("#shop-g .shop-rayon .shop-i")
    n = lignes.count()
    assert n >= 5
    boites = [lignes.nth(i).bounding_box() for i in range(n)]
    assert min(b["height"] for b in boites) >= 52
    assert len({round(b["x"]) for b in boites}) == 1          # une seule colonne
    expect(mobile.locator("#shop-rest")).to_have_text(str(n))
    # Deux actions visibles, le reste dans « ⋯ ».
    expect(mobile.locator("#btn-share")).to_be_visible()
    expect(mobile.locator("#btn-coursesu")).to_be_visible()
    for b in ("#btn-copy", "#btn-print", "#btn-regen", "#btn-placard"):
        expect(mobile.locator(b)).to_be_hidden()
    mobile.locator("#shop-menu-btn").click()
    for b in ("#btn-copy", "#btn-print", "#btn-regen", "#btn-placard"):
        expect(mobile.locator(b)).to_be_visible()
    mobile.keyboard.press("Escape")

    premiere = lignes.first
    cle = premiere.get_attribute("data-item")
    hauteurs = [b["y"] for b in boites]
    with mobile.expect_response(lambda r: "/api/shopping-check/" in r.url):
        premiere.locator(".shop-c").check()
    # Rien ne bouge sous le doigt : l'article reste à sa place, barré.
    expect(mobile.locator("#shop-ranger")).to_be_visible()
    assert [lignes.nth(i).bounding_box()["y"] for i in range(n)] == hauteurs
    pris = mobile.locator(f'#shop-pris-g .shop-i[data-item="{cle}"]')
    expect(pris).to_have_count(0)
    mobile.locator("#shop-ranger").click()
    expect(pris).to_have_count(1)
    expect(mobile.locator("#shop-pris")).to_contain_text("Déjà pris (1)")
    expect(pris).to_be_hidden()                                  # replié
    expect(mobile.locator("#shop-rest")).to_have_text(str(n - 1))
    expect(mobile.locator("#shop-n-tab")).to_have_text(str(n - 1))
    # Rechargement : l'article reste dans « Déjà pris ».
    mobile.reload()
    expect(mobile.locator(f'#shop-pris-g .shop-i[data-item="{cle}"]')).to_have_count(1)
    pas_de_defilement_horizontal(mobile)


def test_commander_sur_courses_u_prerempli_sans_les_coches(mobile: Page, server):
    pid = _semaine_avec_liste(mobile, server, date(2026, 10, 19))
    mobile.goto(f"{server}/planning/{pid}?vue=courses")
    ligne = mobile.locator("#shop-g .shop-rayon .shop-i").filter(has_text="Thym")
    with mobile.expect_response(lambda r: "/api/shopping-check/" in r.url):
        ligne.locator(".shop-c").check()
    mobile.locator("#btn-coursesu").click()
    expect(mobile).to_have_url(re.compile(r"/coursesu$"))
    texte = mobile.locator("#cu-liste").input_value()
    assert all(lg.startswith("- ") for lg in texte.splitlines()), texte
    assert "Thym" not in texte                                # coché : déjà pris
    assert "—" not in texte                                   # pas de titres de rayon
    assert "Repas libres" not in texte
    # Lu une seule fois : un rechargement repart d'une liste vide.
    assert mobile.evaluate("sessionStorage.getItem('cu-liste')") is None


def test_vue_nutrition_sans_defilement_horizontal(mobile: Page, server):
    pid = _semaine_avec_liste(mobile, server, date(2026, 10, 26))
    mobile.goto(f"{server}/planning/{pid}?vue=nutrition")
    expect(mobile.locator("#vue-nutrition")).to_be_visible()
    expect(mobile.locator("#vue-repas")).to_be_hidden()
    expect(mobile.locator(".nutri-table")).to_have_count(0)
    pas_de_defilement_horizontal(mobile)
    larges = mobile.evaluate("""() => [...document.querySelectorAll('#vue-nutrition *')]
        .filter(e => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== 'visible').length""")
    assert larges == 0


def test_impression_de_la_liste(page: Page, server):
    pid = _semaine_avec_liste(page, server, date(2026, 11, 2))
    page.goto(f"{server}/planning/{pid}?vue=repas")
    cle = page.locator("#shop-g .shop-i").first.get_attribute("data-item")
    page.request.post(f"{server}/api/shopping-check/{pid}", data={"item": cle, "checked": True})
    page.reload()
    page.emulate_media(media="print")
    expect(page.locator("#vue-courses")).to_be_visible()
    expect(page.locator("#vue-repas")).to_be_hidden()
    expect(page.locator(".shop-tools")).to_be_hidden()
    expect(page.locator(f'.shop-i[data-item="{cle}"]')).to_be_hidden()   # déjà pris : pas imprimé
    expect(page.locator("#shop-g .shop-rayon .shop-i").first).to_be_visible()


@pytest.mark.parametrize("largeur", [360, 390])
def test_courses_mobile_message_au_dessus_des_onglets(mobile: Page, server, largeur):
    """Le message (« Annuler ») ne recouvre pas les onglets ; les outils tiennent sur une ligne."""
    mobile.set_viewport_size({"width": largeur, "height": 760})
    _semaine_avec_liste(mobile, server, date.today() - timedelta(days=1))
    mobile.goto(f"{server}/semaine?vue=courses")
    mobile.evaluate("toast('Article retiré', 'info', {label: 'Annuler', onClick() {}})")
    expect(mobile.locator(".toast.show")).to_be_visible()
    mobile.locator(".toast").evaluate("t => Promise.all(t.getAnimations().map(a => a.finished))")
    toast, onglets = mobile.locator(".toast").bounding_box(), mobile.locator(".tabbar").bounding_box()
    assert toast["y"] + toast["height"] <= onglets["y"]
    hauteurs = [mobile.locator(s).bounding_box() for s in ("#btn-share", "#btn-coursesu", "#shop-menu-btn")]
    assert max(h["y"] for h in hauteurs) < min(h["y"] + h["height"] for h in hauteurs)
    assert max(h["height"] for h in hauteurs) <= 52
