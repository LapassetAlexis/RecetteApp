"""Planifier la suite sans abîmer la semaine en cours."""

from datetime import date, timedelta

import pytest
from playwright.sync_api import expect

from tests.e2e.outils import contexte, pas_de_defilement_horizontal, semaine, semaine_validee

pytestmark = pytest.mark.e2e


def test_recouvrement_signale_puis_evite(browser, server):
    ctx, page, erreurs = contexte(browser, 390)
    lundi = date.today() + timedelta(days=203 - date.today().weekday())
    semaine_validee(page, server, semaine(7, {"1:midi": "p1"}, persons=3), lundi.isoformat())
    page.goto(f"{server}/planifier")
    alerte = page.locator("#recouvre")
    page.fill("#week_start", (lundi + timedelta(days=4)).isoformat())
    expect(alerte).to_contain_text("Déjà prévu : du vendredi")
    pas_de_defilement_horizontal(page)
    page.click("#recouvre-go")
    expect(alerte).to_be_hidden()
    expect(page.locator("#week_start")).to_have_value((lundi + timedelta(days=7)).isoformat())
    ctx.close()
    assert not erreurs, erreurs


def test_repas_sans_recette_se_coche(browser, server):
    ctx, page, erreurs = contexte(browser, 390)
    pid = semaine_validee(page, server, semaine(7, {"1:midi": "p1"}), (date.today() + timedelta(days=60)).isoformat())
    libre = {"slots": [{"jour": 2, "moment": "soir"}], "action": "set_main", "nom": "Côte de porc"}
    assert page.request.post(f"{server}/api/planning/{pid}/meals", data=libre).ok
    page.goto(f"{server}/planning/{pid}?vue=courses")
    ligne = page.locator(".shop-libre", has_text="Côte de porc")
    expect(ligne).to_contain_text("sans recette")
    reste = int(page.locator("#shop-rest").inner_text())
    # « Copier la liste » : repas sans recette en tête, puis les rayons.
    page.evaluate("navigator.clipboard.writeText = t => { window.__copie = t; return Promise.resolve(); }")
    page.click("#shop-menu-btn")
    page.click("#btn-copy")
    page.wait_for_function("window.__copie")
    copie = page.evaluate("window.__copie")
    assert copie.startswith("📝 Repas sans recette (à acheter) :\n- Côte de porc\n\n\n— "), copie
    assert len([lg for lg in copie.splitlines() if lg.startswith("- ")]) == reste
    ligne.locator("input").check()
    expect(page.locator("#shop-rest")).to_have_text(str(reste - 1))
    ctx.close()
    assert not erreurs, erreurs
