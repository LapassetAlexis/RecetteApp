"""Page de connexion avec « Entrer avec mon compte », en téléphone, service arrêté."""

import pytest
from playwright.sync_api import Browser, expect

from tests.e2e.conftest import demarrer
from tests.e2e.outils import connexion, contexte, pas_de_defilement_horizontal

pytestmark = pytest.mark.e2e


@pytest.fixture
def server_compte(tmp_path_factory):
    yield from demarrer(tmp_path_factory, "e2e-compte", {
        "AUTH_USER": "chef", "AUTH_PASSWORD": "secret", "RECETTEAPP_PUBLIC_URL": "http://recettes.test",
        "OIDC_EMETTEUR": "http://127.0.0.1:1", "OIDC_CLIENT_ID": "recettes", "OIDC_CLIENT_SECRET": "factice"})


def test_bouton_puis_mot_de_passe_si_le_service_est_arrete(browser: Browser, server_compte):
    ctx, page, erreurs = contexte(browser, 390)
    try:
        page.goto(server_compte + "/login?next=/historique")
        bouton = page.get_by_role("link", name="Entrer avec mon compte")
        expect(bouton).to_be_in_viewport()
        expect(bouton).to_have_attribute("href", "http://recettes.test/compte/entrer?next=%2Fhistorique")
        assert bouton.bounding_box()["height"] >= 44
        assert page.evaluate("document.activeElement === document.body")     # clavier fermé
        pas_de_defilement_horizontal(page)
        page.goto(server_compte + "/compte/entrer?next=/historique")
        expect(page.get_by_role("alert")).to_have_text("Le compte commun ne répond pas. Utilise le mot de passe.")
        pas_de_defilement_horizontal(page)
        erreurs.clear()                                                      # le 503 voulu, écrit en console
        connexion(page, server_compte)
        expect(page).to_have_url(server_compte + "/historique")
        assert not erreurs, erreurs
    finally:
        ctx.close()
