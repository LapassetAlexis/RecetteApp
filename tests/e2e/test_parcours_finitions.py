"""Finitions (rapport UX, lot 9) : page d'erreur HTML dans la mise en page
de l'application pour une navigation, JSON inchangé pour l'API."""

import pytest
from playwright.sync_api import Browser, expect

from tests.e2e.outils import pas_de_defilement_horizontal

pytestmark = pytest.mark.e2e


def test_404_en_page_avec_retour_a_la_semaine(browser: Browser, server):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                              locale="fr-FR", service_workers="block")
    page = ctx.new_page()
    try:
        r = page.goto(f"{server}/recette/inconnue")
        assert r.status == 404
        expect(page.locator("h1")).to_have_text("Recette introuvable")
        expect(page.locator(".tabbar")).to_be_visible()
        pas_de_defilement_horizontal(page)
        page.goto(f"{server}/nulle-part")
        expect(page.locator("h1")).to_have_text("Page introuvable")
        page.locator("#erreur-retour").click()
        page.wait_for_url(lambda u: "/nulle-part" not in u)
        # L'API garde son JSON.
        api = page.request.get(f"{server}/api/nulle-part")
        assert api.status == 404 and api.json()["error"] == "Not Found"
    finally:
        ctx.close()
