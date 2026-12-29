"""Nom d'un plat → sa recette, ouverte par-dessus le planning en cours :
idées, repas choisis, plusieurs plats, retour au même endroit."""

import re
from datetime import timedelta

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import (
    ajouter_accompagnement,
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
IDEES = {
    "1:midi": [("Quiche lorraine", "q1"), ("Haricots verts sautés", "h1")],
    "1:soir": [("Soupe", "s1"), ("Poulet rôti", "p1"), ("Salade du jardin", "")],
}


def _idee(cle: str, plats) -> dict:
    items = [{"notion_id": i, "nom": n, "nature": "Recette" if i else "Libre", "libre": not i} for n, i in plats]
    return {"id": f"idee-{cle}-{items[0]['nom']}", "plat": items[0]["nom"], "jours": [int(cle[0])],
            "avec": "", "tour": False, "main": items[0], "accompagnements": items[1:], "proteines": "~ 30 g prot.",
            "noms": [{"nom": n, "notion_id": i} for n, i in plats], "texte": " · ".join(n for n, _ in plats)}


def _simuler(page: Page) -> None:
    """Idées fixes ; « Autre » sur lundi midi propose un gratin."""
    def repondre(route):
        corps = route.request.post_data_json
        remplies = {f"{c['jour']}:{c['moment']}" for c in corps.get("meals", []) if c.get("main")}
        idees = {k: _idee(k, v) for k, v in IDEES.items() if k not in remplies}
        if (corps.get("vues") or {}).get("1:midi") and "1:midi" in idees:
            idees["1:midi"] = _idee("1:midi", [("Gratin dauphinois", "g1")])
        route.fulfill(json={"propositions": idees, "soupe": None})
    page.route("**/api/propositions", repondre)


def _ouvrir_constructeur(page: Page, server: str) -> None:
    _simuler(page)
    page.goto(server + "/planifier")
    periode(page, LUNDI.isoformat(), (LUNDI + timedelta(days=1)).isoformat())
    if not cellule(page, "1:midi").is_visible():
        page.locator('.b-day[data-jour="1"] .b-day-h').click()
    expect(cellule(page, "1:midi").locator(".prop")).to_be_visible()


def _etat(page: Page) -> str:
    return page.evaluate("() => JSON.stringify(window.BuilderPage.state)")


@pytest.mark.parametrize("largeur", [1280, 390])
def test_chaque_nom_d_une_idee_ouvre_sa_recette(browser: Browser, server, largeur):
    ctx, page, erreurs = contexte(browser, largeur)
    _ouvrir_constructeur(page, server)
    zone = cellule(page, "1:soir").locator(".prop")
    # Un plat noté librement n'a pas de fiche : pas de lien.
    expect(zone).to_contain_text("Salade du jardin")
    expect(zone.locator("a")).to_have_text(["Soupe", "Poulet rôti"])
    if largeur < 500:
        for lien in zone.locator("a").all():
            assert lien.bounding_box()["height"] >= 43
    # Au milieu de l'écran : le clic n'a pas à faire défiler la page.
    zone.evaluate("e => e.scrollIntoView({block: 'center'})")
    avant, defilement, adresse = _etat(page), page.evaluate("scrollY"), page.url

    feuille = page.locator("#recette-apercu")
    for nom, titre, ingredient in (("Soupe", "Soupe de potiron", "potiron"), ("Poulet rôti", "Poulet rôti", "poulet")):
        lien = zone.get_by_role("link", name=nom)
        lien.click()
        expect(feuille.locator("#ap-t")).to_have_text(titre)
        expect(feuille.locator(".ing-list")).to_contain_text(ingredient)
        expect(feuille.locator(".instr-list li")).to_have_count(3)
        expect(page.locator("#pk")).not_to_have_class(re.compile(r"\bopen\b"))
        pas_de_defilement_horizontal(page)
        page.go_back()                                   # bouton Retour du téléphone
        expect(feuille).to_be_hidden()
        expect(lien).to_be_focused()
    assert defilement > 0 or largeur > 500
    assert (_etat(page), page.evaluate("scrollY"), page.url) == (avant, defilement, adresse)
    expect(zone.locator("a")).to_have_count(2)
    ctx.close()
    assert not erreurs, erreurs


def test_fermer_ne_laisse_pas_d_entree_dans_l_historique(page: Page, server):
    page.goto(server + "/recettes")
    _ouvrir_constructeur(page, server)
    feuille = page.locator("#recette-apercu")
    lien = cellule(page, "1:midi").get_by_role("link", name="Quiche lorraine")
    for fermer in (lambda: feuille.get_by_role("button", name="Fermer").click(),
                   lambda: page.keyboard.press("Escape"),
                   lambda: feuille.locator(".sheet-bg").click(position={"x": 5, "y": 5})):
        lien.focus()
        page.keyboard.press("Enter")                     # au clavier aussi
        expect(feuille.locator(".detail")).to_be_visible()
        fermer()
        expect(feuille).to_be_hidden()
        expect(lien).to_be_focused()
        page.wait_for_timeout(100)                       # l'entrée d'historique est retirée juste après
        assert page.evaluate("() => !(history.state && history.state.apercu)")
    page.go_back()
    expect(page).to_have_url(server + "/recettes")


def test_garder_et_autre_depuis_le_detail(page: Page, server):
    _ouvrir_constructeur(page, server)
    case, feuille = cellule(page, "1:midi"), page.locator("#recette-apercu")
    case.get_by_role("link", name="Quiche lorraine").click()
    feuille.get_by_role("button", name="Autre idée").click()
    expect(feuille).to_be_hidden()
    expect(case.locator(".prop-nom")).to_have_text("Gratin dauphinois")
    case.get_by_role("link", name="Gratin dauphinois").click()
    expect(feuille.locator("#ap-t")).to_have_text("Gratin dauphinois")
    feuille.get_by_role("button", name="Garder ce repas").click()
    expect(feuille).to_be_hidden()
    expect(case.locator(".b-main")).to_contain_text("Gratin dauphinois")

    # Repas gardé : son nom ouvre la recette, sans « Garder » ni « Autre ».
    case.get_by_role("link", name="Gratin dauphinois").click()
    expect(feuille.locator(".detail")).to_be_visible()
    expect(feuille.locator(".ap-acts")).to_be_hidden()


def test_repas_choisis_accompagnements_et_changement_par_le_menu(page: Page, server):
    _ouvrir_constructeur(page, server)
    choisir_plat(page, "1:midi", "Bœuf bourguignon", recherche="bourguignon")
    ajouter_accompagnement(page, "1:midi", "Haricots verts sautés")
    case, feuille = cellule(page, "1:midi"), page.locator("#recette-apercu")
    avant = _etat(page)
    for hote in (case, cellule(page, "2:midi")):         # mardi suit le repas de lundi
        for nom in ("Bœuf bourguignon", "Haricots verts sautés"):
            hote.get_by_role("link", name=nom).click()
            expect(feuille.locator("#ap-t")).to_have_text(nom)
            # Aux parts du repas (2) : recette de base pour 4, 800 g de bœuf.
            expect(feuille.locator("#srv-n")).to_have_text("2")
            if nom.startswith("Bœuf"):
                expect(feuille.locator(".ing-q").first).to_have_text("400 g")
                feuille.locator("#srv-plus").click()
                expect(feuille.locator(".ing-q").first).to_have_text("600 g")
            page.keyboard.press("Escape")
            expect(feuille).to_be_hidden()
    assert _etat(page) == avant

    menu_case(page, "1:midi", "Changer le plat")
    page.fill("#pk-search", "curry")
    page.locator(".pk-card", has_text="Curry de lentilles").click()
    expect(case.locator(".b-main")).to_contain_text("Curry de lentilles")
    expect(case.locator(".b-side")).to_contain_text("Haricots verts sautés")


def test_menu_d_une_case_vide_ouvre_le_selecteur(page: Page, server):
    _ouvrir_constructeur(page, server)
    menu_case(page, "1:soir", "Choisir un repas")
    expect(page.locator("#pk")).to_have_class(re.compile(r"\bopen\b"))


def test_recette_illisible_puis_reessayer(browser: Browser, server):
    ctx, page, erreurs = contexte(browser, 390)
    _ouvrir_constructeur(page, server)
    page.route("**/recette/q1/apercu*", lambda r: r.abort())
    cellule(page, "1:midi").get_by_role("link", name="Quiche lorraine").click()
    feuille = page.locator("#recette-apercu")
    expect(feuille.get_by_role("alert")).to_contain_text("Pas de réseau")
    page.unroute("**/recette/q1/apercu*")
    feuille.get_by_role("button", name="Réessayer").click()
    expect(feuille.locator(".ing-list")).to_contain_text("lardons")
    ctx.close()
    assert not erreurs, erreurs


@pytest.mark.parametrize("largeur,vue", [(1280, ".week-grid"), (390, ".week-list")])
def test_page_de_la_semaine(browser: Browser, server_isole, largeur, vue):
    """« Relire et valider » : les idées s'ouvrent comme dans le constructeur,
    « Garder » depuis le détail enregistre le repas."""
    ctx, page, erreurs = contexte(browser, largeur)
    pid = construire(page, server_isole, semaine(1, {"1:midi": "b1"}), LUNDI.isoformat())
    page.route("**/api/propositions", lambda r: r.fulfill(json={
        "propositions": {"1:soir": _idee("1:soir", IDEES["1:soir"])}, "soupe": None}))
    page.goto(f"{server_isole}/planning/{pid}")
    case, feuille = page.locator(f"{vue} .meal-empty"), page.locator("#recette-apercu")
    expect(case.locator(".prop a")).to_have_text(["Soupe", "Poulet rôti"])
    pas_de_defilement_horizontal(page)
    case.get_by_role("link", name="Poulet rôti").click()
    expect(feuille.locator(".ing-list")).to_contain_text("poulet")
    page.go_back()
    expect(feuille).to_be_hidden()
    expect(page).to_have_url(f"{server_isole}/planning/{pid}")
    # Le repas déjà posé mène à sa fiche, et ça se voit.
    pose = page.locator(f"{vue} .meal.midi a.meal-name")
    expect(pose).to_have_attribute("href", "/recette/b1?portions=2")
    expect(pose).to_have_css("text-decoration-line", "underline")

    case.locator(".meal-add").click()                    # « Choisir… »
    expect(page.locator("#modal")).to_be_visible()
    page.keyboard.press("Escape")
    page.unroute("**/api/propositions")
    case.get_by_role("link", name="Poulet rôti").click()
    feuille.get_by_role("button", name="Garder ce repas").click()
    expect(page.locator(f"{vue} .meal.soir .meal-name")).to_have_text("Soupe")
    ctx.close()
    assert not erreurs, erreurs
