"""Navigation (rapport UX, lot 2) : en 390 px, onglets fixes en bas
(Accueil, Semaine, Recettes, Courses, Plus) et feuille « Plus » ; à partir de 768 px,
barre du haut « Aujourd'hui · Cette semaine · Planifier · Recettes ·
Historique » + menu « ⋯ ». « Cette semaine » mène au planning en cours ;
bandeau de la page « Données » sans auth."""

import re
from datetime import date

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import pas_de_defilement_horizontal, semaine, semaine_validee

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


def _planning_du_jour(page: Page, server: str) -> int:
    return semaine_validee(page, server, semaine(7, {"1:midi": "x1", "2:soir": "b1"}), date.today().isoformat())


def test_cette_semaine_depuis_le_menu(page: Page, server):
    pid = _planning_du_jour(page, server)
    page.goto(server + "/recettes")
    page.locator(".nav-links").get_by_role("link", name="Cette semaine").click()
    expect(page).to_have_url(re.compile(rf"/planning/{pid}$"))
    expect(page.locator(".week-grid")).to_be_visible()
    # Semaine en cours : « Cette semaine » est l'onglet actif, pas « Historique ».
    expect(page.locator(".nav-links a[aria-current=page]")).to_have_text("Cette semaine")


def test_ordre_du_menu_ordinateur_et_menu_plus(page: Page, server):
    page.goto(server + "/recettes")
    liens = page.locator(".nav-links a")
    expect(liens).to_have_text(["Aujourd'hui", "Cette semaine", "Planifier", "Recettes", "Historique"])
    expect(page.locator(".tabbar")).to_be_hidden()
    plus = page.locator(".nav-links .nav-more")
    plus.click()
    menu = page.locator("#nav-plus")
    expect(menu).to_be_visible()
    expect(menu.get_by_role("link", name="Ajouter une recette")).to_be_visible()
    expect(menu.get_by_role("link", name="Données")).to_be_visible()
    # Planifier et Historique sont déjà dans la barre : pas en double dans « ⋯ ».
    expect(menu.get_by_role("link", name="Historique")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    expect(plus).to_be_focused()


def test_donnees_dans_le_menu_et_bandeau(page: Page, server):
    page.goto(server + "/planifier")
    page.locator(".nav-more").click()
    page.locator("#nav-plus").get_by_role("link", name="Données").click()
    expect(page).to_have_url(re.compile(r"/admin$"))
    expect(page.locator(".nav-more")).to_have_class(re.compile(r"\bactive\b"))
    expect(page.get_by_role("note")).to_contain_text("Accès non protégé")


def _onglets(page: Page) -> dict:
    return page.evaluate("""() => {
        const t = document.querySelector('.tabbar');
        const r = [...t.querySelectorAll('.tab')].map(e => e.getBoundingClientRect());
        const nav = document.querySelector('.nav');
        return {
            libelles: [...t.querySelectorAll('.tab')].map(e => e.innerText.replace(/\\s+/g, ' ').trim()),
            hauteurs: r.map(b => Math.round(b.height)), largeurs: r.map(b => Math.round(b.width)),
            bas: Math.round(t.getBoundingClientRect().bottom), vh: innerHeight,
            position: getComputedStyle(t).position,
            navHaut: getComputedStyle(nav).display,
            margeBas: parseFloat(getComputedStyle(document.body).paddingBottom),
            hauteurBarre: Math.round(t.getBoundingClientRect().height),
        };
    }""")


@pytest.mark.parametrize("chemin", ["/", "/planifier", "/historique", "/admin", "/recettes"])
def test_onglets_du_bas_en_mobile(mobile: Page, server, chemin):
    mobile.goto(server + chemin)
    expect(mobile.locator(".tabbar")).to_be_visible()
    m = _onglets(mobile)
    assert [lib.split(" ")[-1] for lib in m["libelles"]] == ["Accueil", "Semaine", "Recettes", "Courses", "Plus"], m
    assert min(m["hauteurs"]) >= 56 and min(m["largeurs"]) >= 48, m
    assert m["position"] == "fixed" and m["bas"] == m["vh"], m
    assert m["navHaut"] == "none", m          # plus de menu collant en haut
    assert m["margeBas"] >= m["hauteurBarre"], m  # le contenu n'est jamais masqué
    pas_de_defilement_horizontal(mobile)


def test_fin_de_page_visible_au_dessus_des_onglets(mobile: Page, server):
    mobile.goto(server + "/admin")
    mobile.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    dernier = mobile.locator("main.container > *:visible").last
    boite, barre = dernier.bounding_box(), mobile.locator(".tabbar").bounding_box()
    assert boite["y"] + boite["height"] <= barre["y"] + 1, (boite, barre)


def test_feuille_plus_en_mobile(mobile: Page, server):
    mobile.goto(server + "/recettes")
    expect(mobile.locator(".tabbar a[aria-current=page]")).to_contain_text("Recettes")
    mobile.locator(".tabbar").get_by_role("button", name="Plus").click()
    feuille = mobile.locator("#nav-plus")
    expect(feuille).to_be_visible()
    noms = ["Planifier une semaine", "Historique", "Ajouter une recette", "Données"]
    for nom in noms:
        expect(feuille.get_by_role("link", name=nom)).to_be_visible()
    hauteurs = feuille.locator(".menu-item").evaluate_all("els => els.map(e => e.getBoundingClientRect().height)")
    assert min(hauteurs) >= 44, hauteurs
    mobile.keyboard.press("Escape")
    expect(feuille).to_be_hidden()
    # Clic à l'extérieur (sur le fond) : fermeture.
    mobile.locator(".tabbar").get_by_role("button", name="Plus").click()
    expect(feuille).to_be_visible()
    mobile.mouse.click(195, 60)
    expect(feuille).to_be_hidden()
    # Navigation depuis la feuille.
    mobile.locator(".tabbar").get_by_role("button", name="Plus").click()
    feuille.get_by_role("link", name="Historique").click()
    expect(mobile).to_have_url(re.compile(r"/historique$"))
    expect(mobile.locator(".tabbar .tab-on")).to_contain_text("Plus")


def test_cette_semaine_en_mobile(mobile: Page, server):
    pid = _planning_du_jour(mobile, server)
    mobile.goto(server + "/planifier")
    mobile.locator(".tabbar").get_by_role("link", name="Semaine").click()
    expect(mobile).to_have_url(re.compile(rf"/planning/{pid}$"))
    expect(mobile.locator(".week-list")).to_be_visible()
    expect(mobile.locator(".tabbar a[aria-current=page]")).to_contain_text("Semaine")
    # Sélection groupée (menu « ⋯ » de la semaine) : cases de 44 px.
    expect(mobile.locator(".week-list .meal-cb").first).to_be_hidden()
    mobile.locator("#pl-more").click()
    mobile.locator("#btn-select").click()
    expect(mobile.locator(".week-list .meal-cb").first).to_be_visible()
    tailles = mobile.evaluate("""() => [...document.querySelectorAll('.week-list .meal-cb')]
        .map(l => { const b = l.getBoundingClientRect(); return Math.min(b.width, b.height); })""")
    assert tailles and min(tailles) >= 44, tailles
    pas_de_defilement_horizontal(mobile)


def test_ancienne_adresse_courses_u_mene_a_la_liste(mobile: Page, server):
    pid = _planning_du_jour(mobile, server)
    mobile.goto(server + "/coursesu")
    expect(mobile).to_have_url(re.compile(rf"/planning/{pid}\?vue=courses$"))
    expect(mobile.locator("#shop-card")).to_be_visible()
    expect(mobile.locator(".tabbar a[aria-current=page]")).to_contain_text("Courses")
    expect(mobile.get_by_text("Courses U")).to_have_count(0)


def test_onglet_courses_ouvre_la_liste(mobile: Page, server):
    pid = _planning_du_jour(mobile, server)
    mobile.goto(server + "/recettes")
    mobile.locator(".tabbar").get_by_role("link", name="Courses").click()
    expect(mobile).to_have_url(re.compile(rf"/planning/{pid}\?vue=courses$"))
