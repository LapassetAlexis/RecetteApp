"""Coches de la page planning quand le réseau hésite : le DERNIER geste gagne."""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.outils import semaine, semaine_validee

pytestmark = pytest.mark.e2e

# Le premier envoi de coche est retardé (« lent »), échoue (« coupe ») ou reste
# sans réponse (« bloque » ; les délais de 10 s y sont ramenés à 0,3 s).
_RESEAU = """(mode) => {
    const vrai = window.fetch; let n = 0; window.envois = 0;
    const minuteur = window.setTimeout;
    if (mode === 'bloque') window.setTimeout = (f, d, ...a) => minuteur(f, d === 10000 ? 300 : d, ...a);
    window.fetch = async (url, init) => {
        if (!String(url).includes('/api/shopping-check/')) return vrai(url, init);
        const rang = ++n;
        if (rang === 1 && mode === 'coupe') { window.envois++; throw new TypeError('réseau coupé'); }
        if (rang === 1 && mode === 'bloque') return new Promise((_, non) => {
            init.signal?.addEventListener('abort', () => non(init.signal.reason));
        });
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


def test_envoi_sans_reponse_ne_retient_pas_les_coches_suivantes(page: Page, server):
    pid = semaine_validee(page, server, semaine(1, {"1:soir": "q1"}), "2027-03-15")
    assert page.request.post(f"{server}/generate-shopping/{pid}").json().get("success")
    page.goto(f"{server}/planning/{pid}?vue=courses")
    page.evaluate(_RESEAU, "bloque")
    cases = page.locator("#shop-g .shop-c")
    cases.nth(0).check()
    expect(page.locator("#shop-offline")).to_be_visible()   # on le dit, comme sans réseau
    cases.nth(1).check()
    page.wait_for_function("window.envois >= 2")
    assert len(page.request.get(f"{server}/api/courses/{pid}/etat").json()["checked"]) == 2
