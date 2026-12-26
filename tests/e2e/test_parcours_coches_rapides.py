"""Coches de la page planning quand le réseau hésite : le DERNIER geste gagne."""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.outils import semaine, semaine_validee

pytestmark = pytest.mark.e2e

# Le premier envoi de coche est retardé (« lent ») ou échoue (« coupe »).
_RESEAU = """(mode) => {
    const vrai = window.fetch; let n = 0; window.envois = 0;
    window.fetch = async (url, init) => {
        if (!String(url).includes('/api/shopping-check/')) return vrai(url, init);
        const rang = ++n;
        if (rang === 1 && mode === 'coupe') { window.envois++; throw new TypeError('réseau coupé'); }
        if (rang === 1) await new Promise(r => setTimeout(r, 500));
        const rep = await vrai(url, init);
        window.envois++;
        return rep;
    };
}"""


@pytest.mark.parametrize("mode, debut", [("lent", "2027-03-01"), ("coupe", "2027-03-08")])
def test_cocher_puis_decocher_aussitot(page: Page, server, mode, debut):
    pid = semaine_validee(page, server, semaine(1, {"1:soir": "q1"}), debut)
    assert page.request.post(f"{server}/generate-shopping/{pid}").json().get("success")
    page.goto(f"{server}/planning/{pid}?vue=courses")
    case = page.locator('#shop-g .shop-i[data-item="tomate|"] .shop-c')
    page.evaluate(_RESEAU, mode)
    case.check()
    case.uncheck()
    page.wait_for_function("window.envois >= 2")
    page.reload()   # la file restante est rejouée au chargement
    page.wait_for_load_state("networkidle")
    assert page.request.get(f"{server}/api/courses/{pid}/etat").json()["checked"] == []
    expect(case).not_to_be_checked()
