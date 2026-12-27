"""Courses U en trois étapes (rapport UX, lot 4), contre le site simulé de
`tests/e2e/fake_coursesu.py` : aucune requête vers le vrai site, aucun vrai
panier, aucune commande ni aucun créneau.

Liste → Vérifier (pastilles par statut, cartes radio, Repris replié, Promo
côte à côte, barre collante) → confirmation par la modale de l'app → Panier
(échecs d'abord, jauge du minimum) → « Choisir un autre produit »."""

import re

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.outils import pas_de_defilement_horizontal

pytestmark = pytest.mark.e2e

LISTE = "lait demi-écrémé\n2 yaourts nature\npommes de terre\nharissa"


@pytest.fixture
def mobile(browser: Browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                              locale="fr-FR", service_workers="block")
    page = ctx.new_page()
    erreurs: list[str] = []
    page.on("pageerror", lambda e: erreurs.append(str(e)))
    page.on("console", lambda m: m.type == "error" and "503" not in m.text and erreurs.append(m.text))
    # Garde-fou : jamais de window.confirm sur cette page.
    page.on("dialog", lambda d: (erreurs.append(f"dialog natif : {d.message}"), d.dismiss()))
    yield page
    ctx.close()
    assert not erreurs, erreurs


def _choix_habituels(page: Page, server: str):
    """Choix retenus (table locale) : lait → produit 1, yaourts → produit 4."""
    r = page.request.post(f"{server}/api/coursesu/correspondances", data={"lignes": [
        {"article": "lait demi-écrémé", "pid": "1", "libelle": "Lait UHT demi-écrémé U 6x1L"},
        {"article": "yaourts nature", "pid": "4", "libelle": "Yaourts nature U 16x125g"}]})
    assert r.ok, r.text()


def test_trois_etapes_de_la_liste_au_panier(mobile: Page, server_isole):
    _choix_habituels(mobile, server_isole)
    mobile.goto(f"{server_isole}/coursesu")
    expect(mobile.locator("#cu-session")).to_have_text("Connecté · magasin 00000")
    expect(mobile.locator("#cu-expiree")).to_be_hidden()
    # Étape 1 seule visible ; réglages repliés.
    expect(mobile.locator("#cu-etape-1")).to_be_visible()
    expect(mobile.locator("#cu-etape-2")).to_be_hidden()
    expect(mobile.locator("#cu-reglages")).not_to_have_attribute("open", "")
    expect(mobile.locator('.cu-fil-b[data-etape="1"]')).to_have_attribute("aria-current", "step")
    mobile.locator("#cu-liste").fill(LISTE)
    mobile.locator("#cu-rapprocher").click()
    expect(mobile.locator("#cu-progression")).to_be_visible()
    expect(mobile.locator("#cu-prog-t")).to_contain_text(re.compile(r"\d / 4"))

    # Étape 2 : pastilles par statut, ordre À choisir, Promo, Repris.
    expect(mobile.locator("#cu-etape-2")).to_be_visible(timeout=30_000)
    expect(mobile.locator("#cu-progression")).to_be_hidden(timeout=30_000)
    expect(mobile.locator(".cu-filtre")).to_have_text(["À choisir (2)", "Promo (1)", "Repris (1)"])
    articles = mobile.locator(".cu-ligne").evaluate_all(
        "ls => ls.map(l => (l.querySelector('.cu-article, .cu-repl-t strong') || {}).textContent.trim())")
    assert [a.split(" ")[0] for a in articles] == ["pommes", "harissa", "lait", "yaourts"], articles
    assert mobile.locator("select").count() == 0          # plus de liste déroulante
    assert "IA non configurée" not in mobile.locator("#cu-etape-2").inner_text()

    # Repris : une ligne repliée de 56 px, dépliable.
    repris = mobile.locator(".cu-repliee")
    expect(repris).to_have_count(1)
    expect(repris).to_contain_text("yaourts nature — Yaourts nature U 16x125g · 2,45 €")
    assert 52 <= repris.bounding_box()["height"] <= 64
    # Promo : choix habituel et promo côte à côte, gain affiché.
    lait = mobile.locator(".cu-ligne", has=mobile.locator(".cu-article", has_text="lait"))
    expect(lait.locator(".cu-duo .cu-carte")).to_have_count(2)
    expect(lait.locator(".cu-gain")).to_contain_text(re.compile(r"≈ \d+ % moins cher au L"))
    expect(lait.locator(".cu-carte").first).to_contain_text("1,08 €/L")
    # Introuvable : recherche ouverte, ligne décochée.
    harissa = mobile.locator(".cu-ligne", has=mobile.locator(".cu-article", has_text="harissa"))
    expect(harissa).to_contain_text("Aucun produit trouvé pour « harissa »")
    expect(harissa.locator(".cu-cherche input")).to_be_visible()
    expect(harissa).to_have_class(re.compile("cu-retiree"))

    # Pommes de terre : cartes radio, rien de choisi ; barre collante.
    pdt = mobile.locator(".cu-ligne", has=mobile.locator(".cu-article", has_text="pommes de terre"))
    expect(pdt.locator("input[type=radio]")).to_have_count(2)
    expect(mobile.locator("#cu-remplir")).to_have_text("🛒 Remplir le panier (2)")
    pdt.locator(".cu-carte", has_text="four 2,5kg").click()
    expect(mobile.locator("#cu-remplir")).to_have_text("🛒 Remplir le panier (3)")
    expect(mobile.locator("#cu-resume")).to_have_text("3 produits")
    expect(mobile.locator("#cu-minimum")).to_have_text("≈ 14,58 €")
    barre = mobile.locator("#cu-barre-action").bounding_box()
    onglets = mobile.locator(".tabbar").bounding_box()
    assert abs(barre["y"] + barre["height"] - onglets["y"]) <= 2, (barre, onglets)
    pas_de_defilement_horizontal(mobile)

    # Filtre « Repris » puis retour à tous.
    mobile.locator('.cu-filtre[data-filtre="repris"]').click()
    expect(mobile.locator(".cu-ligne")).to_have_count(1)
    mobile.locator('.cu-filtre[data-filtre="repris"]').click()
    expect(mobile.locator(".cu-ligne")).to_have_count(4)

    # Retour à l'étape 1 sans perdre le texte.
    mobile.locator('.cu-fil-b[data-etape="1"]').click()
    expect(mobile.locator("#cu-liste")).to_have_value(LISTE)
    mobile.locator('.cu-fil-b[data-etape="2"]').click()

    # Confirmation par la modale de l'app ; Annuler ne remplit rien.
    mobile.locator("#cu-remplir").click()
    modale = mobile.locator("#cu-confirm")
    expect(modale).to_be_visible()
    expect(modale).to_contain_text("Ajouter 3 produits à ton panier Courses U ? 1 ligne sans produit sera ignorée.")
    expect(modale).to_contain_text("Aucune commande n'est passée.")
    modale.locator("[data-cancel]").last.click()
    expect(modale).to_be_hidden()
    expect(mobile.locator("#cu-etape-2")).to_be_visible()

    # La confirmation du compte rendu ne passe pas : la page la garde.
    mobile.route("**/api/coursesu/recu", lambda r: r.fulfill(status=503, json={"error": "panne"}))
    mobile.locator("#cu-remplir").click()
    mobile.locator("#cu-confirm-ok").click()
    # Étape 3 : échecs d'abord, jauge du minimum, ouvrir le panier.
    expect(mobile.locator("#cu-etape-3")).to_be_visible(timeout=30_000)
    cr = mobile.locator("#cu-cr")
    expect(cr.locator(".card").first).to_have_class(re.compile("cu-echecs"))
    expect(cr.locator(".cu-echecs")).to_contain_text("indisponible ou en rupture")
    expect(cr).to_contain_text("✅ 2 produits ajoutés")
    expect(cr).to_contain_text("Il manque 31,60 € pour atteindre 50,00 €")
    expect(mobile.locator("#cu-ouvrir-panier")).to_have_text("Ouvrir mon panier Courses U")
    expect(mobile.locator("#cu-etape-3")).to_contain_text("Le créneau et la validation se font sur le site.")

    mobile.wait_for_function("JSON.parse(localStorage.getItem('cu-a-confirmer') || '[]').length === 1")
    mobile.unroute("**/api/coursesu/recu")      # repart avant le prochain remplissage

    # « Choisir un autre produit » : étape 2 sur la ligne en échec.
    mobile.locator("#cu-autre-produit").click()
    expect(mobile.locator("#cu-etape-2")).to_be_visible()
    expect(mobile.locator(".cu-ligne")).to_have_count(1)
    expect(mobile.locator(".cu-ligne")).to_contain_text("pommes de terre")
    mobile.locator(".cu-carte", has_text="vapeur 1kg").click()
    # Seule la ligne corrigée repart : les produits déjà ajoutés ne sont pas renvoyés.
    expect(mobile.locator("#cu-remplir")).to_have_text("🛒 Remplir le panier (1)")
    mobile.locator("#cu-remplir").click()
    expect(mobile.locator("#cu-confirm-msg")).to_have_text(
        "Ajouter 1 produit à ton panier Courses U ? 1 ligne sans produit sera ignorée.")
    mobile.locator("#cu-confirm-ok").click()
    expect(mobile.locator("#cu-etape-3")).to_be_visible(timeout=30_000)
    expect(mobile.locator("#cu-cr")).to_contain_text("✅ 1 produit ajouté")
    expect(mobile.locator(".cu-echecs")).to_have_count(0)
    mobile.wait_for_function("JSON.parse(localStorage.getItem('cu-a-confirmer')).length === 0")
    # Tout est confirmé, sauf le produit en échec : c'est lui seul qu'une relance reprendrait.
    prefs = mobile.request.get(f"{server_isole}/admin/export").json()["prefs"]
    assert set(prefs["coursesu_remplissage"]) == {"6"}


def test_session_expiree_un_seul_bandeau_puis_reessayer(mobile: Page, server_isole):
    mobile.goto(f"{server_isole}/coursesu")
    expect(mobile.locator("#cu-session")).to_have_text("Connecté · magasin 00000")
    mobile.locator("#cu-liste").fill("expire")
    mobile.locator("#cu-rapprocher").click()
    bandeau = mobile.locator("#cu-expiree")
    expect(bandeau).to_be_visible(timeout=30_000)
    expect(bandeau).to_contain_text("Session Courses U expirée")
    expect(mobile.locator("#cu-novnc")).to_have_attribute("href", "http://192.0.2.1:6080/vnc.html")
    expect(mobile.locator(".alert:visible")).to_have_count(1)     # un seul message
    expect(mobile.locator("#cu-rapprocher")).to_be_disabled()
    mobile.locator("#cu-reessayer").click()
    expect(bandeau).to_be_hidden()
    expect(mobile.locator("#cu-rapprocher")).to_be_enabled()
