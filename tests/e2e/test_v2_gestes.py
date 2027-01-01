"""Les gestes sur les repas, au téléphone et sur ordinateur : glisser, étirer,
retirer, cocher plusieurs plats. Livre inventé (`tests.livre_v2`)."""

import re

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.test_v2_parcours import ECRANS, ecran, plats, pret, proposer, sans_debordement  # noqa: F401

pytestmark = pytest.mark.e2e
MER, JEU_MIDI, VEN = "2027-01-06:soir", "2027-01-07:midi", "2027-01-08:soir"


def carte(page: Page, cle: str):
    return page.locator(f"[data-repas='{cle}']:visible")


def milieu(loc) -> tuple[float, float]:
    b = loc.bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def tirer(page: Page, depuis, vers) -> None:
    """À la souris. La page est agrandie pour que les deux repas soient à l'écran."""
    page.mouse.move(*milieu(depuis))
    page.mouse.down()
    x, y = milieu(vers)
    page.mouse.move(x - 20, y - 5, steps=6)
    page.mouse.move(x, y, steps=3)
    expect(vers).to_have_class(re.compile("accueil"))
    page.mouse.up()


@pytest.fixture
def calendrier(page: Page, server_v2: str, ecran: str):  # noqa: F811
    proposer(page, server_v2)
    page.set_viewport_size({**ECRANS[ecran], "height": 2600})
    page.goto(server_v2 + "/repas?du=2027-01-05")
    return page


def test_glisser_echange_puis_annuler(calendrier: Page):
    page = calendrier
    avant = plats(page)
    tirer(page, carte(page, MER).locator(".nom"), carte(page, VEN))
    expect(carte(page, VEN).locator(".nom")).to_have_text(avant[MER])
    pret(page)
    expect(page.locator("#feuille")).not_to_be_visible()        # le lâcher n'ouvre pas la fiche
    expect(page.locator(".fantome")).to_have_count(0)
    apres = plats(page)
    assert (apres[MER], apres[VEN]) == (avant[VEN], avant[MER])
    page.locator(".toast").get_by_role("button", name="Annuler").first.click()
    expect(carte(page, MER).locator(".nom")).to_have_text(avant[MER])
    # Un simple clic ouvre toujours la fiche.
    pret(page)
    carte(page, MER).locator(".nom").click()
    expect(page.locator("#feuille h2")).to_have_text(avant[MER])


def test_croix_puis_glisser_vers_la_place_libre(calendrier: Page):
    page = calendrier
    avant = plats(page)
    carte(page, VEN).get_by_role("button", name="Retirer").click()
    expect(carte(page, VEN)).to_contain_text("Rien de prévu")
    pret(page)
    tirer(page, carte(page, MER).locator(".nom"), carte(page, VEN))
    expect(carte(page, VEN).locator(".nom")).to_have_text(avant[MER])
    expect(carte(page, MER)).to_contain_text("Rien de prévu")
    sans_debordement(page)


def test_choisir_soi_meme_a_la_place_d_un_plat(calendrier: Page):
    page = calendrier
    carte(page, MER).get_by_role("button", name="Choisir un plat").click()
    page.locator("#feuille #libre").fill("Raclette entre amis")
    page.locator("#feuille #libre").press("Enter")
    expect(carte(page, MER).locator(".nom")).to_have_text("Raclette entre amis")
    pret(page)
    sans_debordement(page)


def test_echap_ne_deplace_rien(calendrier: Page):
    page = calendrier
    avant = plats(page)
    page.mouse.move(*milieu(carte(page, MER).locator(".nom")))
    page.mouse.down()
    page.mouse.move(*milieu(carte(page, VEN)), steps=5)
    page.keyboard.press("Escape")
    page.mouse.up()
    expect(page.locator(".fantome")).to_have_count(0)
    pret(page)
    assert plats(page) == avant


def test_etirer_avec_la_poignee(calendrier: Page):
    page = calendrier
    nom = plats(page)[MER]
    tirer(page, carte(page, MER).locator(".poignee"), carte(page, JEU_MIDI))
    expect(carte(page, JEU_MIDI)).to_contain_text("Le même plat que mercredi 6")
    expect(carte(page, JEU_MIDI).locator(".nom")).to_have_text(nom)
    expect(carte(page, MER)).to_contain_text("Aussi pour jeudi 7 midi")
    expect(page.locator(".possible")).to_have_count(0)
    sans_debordement(page)


def test_etirer_depuis_la_fiche(calendrier: Page, ecran: str):  # noqa: F811
    page = calendrier
    page.set_viewport_size(ECRANS[ecran])
    carte(page, MER).locator(".poignee").click()                # un appui sans tirer ouvre la fiche
    bouton = page.locator("#feuille #aussi-2027-01-07-midi")
    expect(bouton).to_contain_text("remplace")
    bouton.click()
    expect(bouton).to_have_attribute("aria-pressed", "true")
    pret(page)
    sans_debordement(page)
    bouton.click()
    expect(bouton).to_have_attribute("aria-pressed", "false")
    pret(page)
    page.locator("[data-ferme]").click()
    expect(carte(page, JEU_MIDI)).to_contain_text("Rien de prévu")


def test_cocher_et_changer_plusieurs_plats(calendrier: Page, ecran: str):  # noqa: F811
    page = calendrier
    page.set_viewport_size(ECRANS[ecran])
    avant, barre = plats(page), page.locator("#choisis")
    expect(barre).to_be_hidden()
    for cle in (MER, VEN):
        carte(page, cle).locator("[data-choix]").check()
    expect(barre.get_by_role("button", name="Changer les 2 plats")).to_be_visible()
    sans_debordement(page)
    barre.get_by_role("button", name="Décocher").click()
    expect(barre).to_be_hidden()
    for cle in (MER, VEN):
        carte(page, cle).locator("[data-choix]").check()
    barre.get_by_role("button", name="Changer les 2 plats").click()
    expect(page.locator(".toast", has_text="2 plats changés")).to_be_visible()
    pret(page)
    apres = plats(page)
    assert {k for k in avant if avant[k] != apres[k]} == {MER, VEN}
    expect(barre).to_be_hidden()


def test_au_doigt_appui_long(server_v2: str, browser: Browser):
    """Un doigt qui glisse fait défiler ; un appui long prend le plat ; la poignée part tout de suite."""
    ctx = browser.new_context(viewport={"width": 390, "height": 2600}, has_touch=True, is_mobile=True,
                              locale="fr-FR", service_workers="block")
    page = ctx.new_page()
    proposer(page, server_v2)
    page.goto(server_v2 + "/repas?du=2027-01-05")
    cdp = ctx.new_cdp_session(page)

    def doigt(genre: str, x: float = 0, y: float = 0) -> None:
        points = [] if genre == "touchEnd" else [{"x": x, "y": y}]
        cdp.send("Input.dispatchTouchEvent", {"type": genre, "touchPoints": points})

    def geste(depuis, vers, attente: int) -> None:
        (x, y), (a, b) = milieu(depuis), milieu(vers)
        doigt("touchStart", x, y)
        page.wait_for_timeout(attente)
        for i in range(1, 9):
            doigt("touchMove", x + (a - x) * i / 8, y + (b - y) * i / 8)
        doigt("touchEnd")

    avant = plats(page)
    geste(carte(page, MER).locator(".nom"), carte(page, VEN), 0)
    pret(page)
    assert plats(page) == avant
    # La page a défilé ; on attend qu'elle s'arrête avant de viser de nouveau.
    page.wait_for_function(
        "() => new Promise(r => { const y = scrollY; setTimeout(() => r(y > 0 && scrollY === y), 150); })")
    page.evaluate("scrollTo(0, 0)")
    geste(carte(page, MER).locator(".nom"), carte(page, VEN), 500)
    expect(carte(page, VEN).locator(".nom")).to_have_text(avant[MER])
    pret(page)
    geste(carte(page, MER).locator(".poignee"), carte(page, JEU_MIDI), 0)
    expect(carte(page, JEU_MIDI)).to_contain_text("Le même plat que mercredi 6")
    ctx.close()
