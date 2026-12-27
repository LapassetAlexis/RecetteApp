"""Même semaine ouverte sur deux appareils : l'avertissement laisse le choix et
garde la saisie (page planning et constructeur)."""

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import cellule, choisir_plat, contexte, semaine, semaine_validee

pytestmark = pytest.mark.e2e


def _ailleurs(page: Page, server: str, pid: int, jour: int, moment: str, nom: str) -> None:
    """L'autre appareil change un repas."""
    r = page.request.post(f"{server}/api/planning/{pid}/meals", data={
        "slots": [{"jour": jour, "moment": moment}], "action": "set_main", "nom": nom})
    assert r.json()["success"]


def _plats(page: Page, server: str, pid: int) -> list[str]:
    jours = page.request.get(f"{server}/api/planning/{pid}/apercu").json()["jours"]
    return [str(j) for j in jours]


@pytest.mark.parametrize("largeur", [390, 1280])
def test_planning_prevenu_puis_remplace(browser: Browser, page: Page, server, largeur):
    pid = semaine_validee(page, server, semaine(2, {"1:soir": "q1", "2:soir": "b1"}),
                          "2037-01-05" if largeur == 390 else "2037-01-12")
    ctx, tel, erreurs = contexte(browser, largeur)
    try:
        tel.goto(f"{server}/planning/{pid}")
        _ailleurs(page, server, pid, 1, "soir", "Curry de lentilles")
        tel.locator(".meal-more:visible").first.click()
        tel.locator(".meal-ch:visible").first.click()
        tel.locator("#alt-list .alt").filter(has_text="Soupe de potiron").locator(".selt").click()
        alerte = tel.locator("#modal-conflit")
        expect(alerte).to_contain_text("Curry de lentilles")
        # Échap ne ferme que l'avertissement : le choix en cours reste ouvert.
        tel.keyboard.press("Escape")
        expect(alerte).to_have_count(0)
        expect(tel.locator("#modal")).to_be_visible()
        assert "Curry de lentilles" in _plats(page, server, pid)[0]
        tel.locator("#alt-list .alt").filter(has_text="Soupe de potiron").locator(".selt").click()
        with tel.expect_navigation():
            alerte.locator("[data-ok]").click()
        assert "Soupe de potiron" in _plats(page, server, pid)[0]
    finally:
        ctx.close()
    assert not erreurs, erreurs


def test_constructeur_garde_la_grille(browser: Browser, page: Page, server):
    pid = semaine_validee(page, server, semaine(2, {"1:soir": "q1"}), "2037-01-19")
    ctx, tel, erreurs = contexte(browser, 390)
    try:
        tel.goto(f"{server}/planifier?planning={pid}")
        choisir_plat(tel, "2:soir", "Bœuf bourguignon")
        _ailleurs(page, server, pid, 1, "soir", "Curry de lentilles")
        tel.click("#btn-b")
        expect(tel.locator("#b-conflit li")).to_contain_text(["Curry de lentilles"])
        expect(cellule(tel, "2:soir").locator(".b-main")).to_contain_text("Bœuf bourguignon")
        assert "Curry de lentilles" in _plats(page, server, pid)[0]
        tel.click("#btn-b")
        expect(tel).to_have_url(f"{server}/planning/{pid}")
        plats = _plats(page, server, pid)
        assert "Quiche lorraine" in plats[0] and "Bœuf bourguignon" in plats[1]
    finally:
        ctx.close()
    assert not erreurs, erreurs
