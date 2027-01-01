"""La 2.0 de bout en bout, au téléphone (390 px) et sur ordinateur : noter,
dire qui est là, choisir les jours de courses, recevoir la semaine, changer un
plat, faire les courses. Livre inventé (`tests.livre_v2`)."""

import os
import re

import pytest
from playwright.sync_api import Browser, Page, expect

pytestmark = pytest.mark.e2e
ECRANS = {"telephone": {"width": 390, "height": 844}, "ordinateur": {"width": 1280, "height": 900}}
SEMAINE = "/preparer/semaine?du=2027-01-05&nb=7"
REPAS = "/preparer/repas?du=2027-01-05&nb=7"


@pytest.fixture(params=ECRANS)
def ecran(request, page: Page):
    page.set_viewport_size(ECRANS[request.param])
    return request.param


def pret(page: Page) -> None:
    """Les envois sont finis et la page est à jour."""
    expect(page.locator("#ecran")).to_have_attribute("data-etat", "pret")


def sans_debordement(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, page.url


def proposer(page: Page, server: str) -> None:
    r = page.request.post(server + "/api/preparer", data={"du": "2027-01-05", "nb": 7})
    assert r.ok and r.json()["message"] == ""


def plats(page: Page) -> dict[str, str]:
    """{clé du repas: plat affiché}, dans la vue de l'écran."""
    return page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('[data-repas]')]
        .filter(x => x.offsetParent).map(x => [x.dataset.repas, x.querySelector('.nom')?.textContent || '']))""")


def bouton_autre(page: Page, ecran: str, cle: str):
    return page.locator(f"#{'g' if ecran == 'ordinateur' else ''}autre-{cle.replace(':', '-')}")


def test_parcours_complet(page: Page, server_v2: str, ecran: str):
    # Accueil : la version d'essai se dit, et la suite est à préparer.
    page.goto(server_v2 + "/")
    expect(page.locator(".essai")).to_contain_text("séparées de l'appli actuelle")
    expect(page.locator("#prochain-repas")).to_contain_text("Soupe de lentilles corail")
    sans_debordement(page)
    page.get_by_role("link", name="C'est parti").click()

    # 1. Un geste par avis.
    expect(page.locator("h1")).to_have_text("C'était comment ?")
    carte = page.locator("section[data-plat=v11]")
    carte.get_by_role("button", name="J'adore").click()
    expect(carte.get_by_role("button", name="J'adore")).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".titre")).to_contain_text("7 plats à noter")
    page.get_by_role("link", name="Personne 2").click()
    expect(carte.get_by_role("button", name="J'adore")).to_have_attribute("aria-pressed", "false")
    sans_debordement(page)
    page.get_by_role("link", name=re.compile("Continuer")).click()

    # 2. Une longue période : deux jours de courses qu'on déplace, et combien à table.
    expect(page.locator("#explique h2")).to_have_text("Les courses")
    page.goto(server_v2 + SEMAINE)
    expect(page.locator("#explique h2")).to_have_text("2 fois les courses")
    nb = page.locator("#nb-2027-01-09-midi")
    depart = int(nb.inner_text())
    for _ in range(3):                                          # trois appuis de suite : tous comptent
        page.locator("#plus-2027-01-09-midi").click()
    expect(nb).to_have_text(str(depart + 3))
    page.locator("#moins-2027-01-09-midi").click()
    pret(page)
    page.reload()
    expect(nb).to_have_text(str(depart + 2))
    page.locator("#pan-2027-01-09").click()
    expect(page.locator("#explique h2")).to_have_text("3 fois les courses")
    page.locator("#pan-2027-01-08").click()
    expect(page.locator("#explique")).to_contain_text("samedi 9")
    expect(page.locator("#explique h2")).to_have_text("2 fois les courses")
    pret(page)
    sans_debordement(page)
    page.locator("#proposer").click()

    # 3. La semaine est remplie ; « Autre » ne touche que son repas.
    expect(page.locator("h1")).to_have_text("On mange quoi ?")
    avant = plats(page)
    assert avant["2027-01-05:soir"] and avant["2027-01-10:midi"] and avant["2027-01-09:midi"]
    sans_debordement(page)
    bouton_autre(page, ecran, "2027-01-06:soir").click()
    expect(page.locator(".toast").first).to_be_visible()
    pret(page)
    apres = plats(page)
    change = {k for k in avant if avant[k] != apres[k]}
    assert change == {"2027-01-06:soir"} and apres["2027-01-06:soir"]
    page.locator(".toast").get_by_role("button", name="Annuler").first.click()
    expect(page.locator(".toast", has_text="remis comme avant")).to_be_visible()
    pret(page)
    assert plats(page) == avant
    # Un brouillon n'est pas dans les courses ; « Ça nous va » l'y met.
    expect(page.locator(".titre")).to_contain_text("Brouillon")
    page.get_by_role("button", name="Garder en brouillon").click()
    expect(page.locator(".toast", has_text="Gardé en brouillon")).to_be_visible()
    expect(page.locator("#brouillon")).to_contain_text("Pas encore dans les courses")
    sans_debordement(page)
    page.goto(server_v2 + "/courses")
    expect(page.locator("#brouillon")).to_be_visible()
    expect(page.locator(".ar")).to_have_count(0)
    page.locator("#brouillon").get_by_role("link", name="Reprendre").click()
    expect(page.locator("h1")).to_have_text("On mange quoi ?")
    assert plats(page) == avant
    page.get_by_role("button", name="Ça nous va, voir les courses").click()

    # 4. La liste du premier passage : réserve, coche, article à la main.
    expect(page.locator("h1")).to_have_text("Les courses")
    expect(page.locator(".seg a")).to_have_count(2)
    page.locator("#ra-skyr, [data-reserve] .ra").first.click()
    pret(page)
    expect(page.locator("[data-reserve] .ra").first).to_have_attribute("aria-pressed", "true")
    page.locator("#extra").fill("2 l lait")
    page.locator("#extra").press("Enter")
    lait = page.locator(".ar", has_text="Lait")
    expect(lait).to_contain_text("2 l")
    pret(page)
    reste = int(page.locator("#pub-n").inner_text())
    lait.locator("input").check()
    expect(page.locator("#pub-n")).to_have_text(str(reste - 1))
    sans_debordement(page)
    page.reload()
    expect(page.locator("#pub-n")).to_have_text(str(reste - 1))

    # 5. Courses faites : elles se figent, la suite ne rachète pas le lait.
    page.locator("#fait").click()
    page.locator("#feuille").get_by_role("button", name=re.compile("Tout est bon")).click()
    expect(page.locator(".toast", has_text="C'est rangé")).to_be_visible()
    pret(page)
    page.goto(server_v2 + "/courses")
    expect(page.locator(".titre")).to_contain_text("Samedi 9")
    expect(page.locator(".ar", has_text="Lait")).to_have_count(0)

    # 6. Le calendrier et l'accueil suivent.
    page.goto(server_v2 + "/repas?du=2027-01-05")
    assert plats(page)["2027-01-06:soir"] == avant["2027-01-06:soir"]
    sans_debordement(page)


def test_historique(page: Page, server_v2: str, ecran: str):
    page.goto(server_v2 + "/repas")
    page.get_by_role("link", name="Historique").click()
    expect(page.locator("h1")).to_have_text("Historique")
    semaine = page.locator("[data-semaine]").first
    expect(semaine.locator(".h-plat").first).to_be_visible()
    expect(semaine.locator(".h-tete .p")).to_contain_text("plats")
    sans_debordement(page)
    plier = semaine.get_by_role("button", name=re.compile("Détail"))
    if ecran == "telephone":
        plier.click()
        expect(plier).to_have_attribute("aria-expanded", "false")
        expect(semaine.locator(".h-plat").first).to_be_hidden()
        page.evaluate("window.Table.rafraichir()")              # la page relue garde ce qui est plié
        expect(plier).to_have_attribute("aria-expanded", "false")
        plier.click()
    else:
        expect(plier).to_be_hidden()
        hauts = semaine.locator(".h-jour h3").evaluate_all("l => l.map(e => Math.round(e.getBoundingClientRect().top))")
        assert len(hauts) == 7 and len(set(hauts)) == 1         # sept jours côte à côte
    semaine.get_by_role("link", name="Voir la semaine").click()
    expect(page.locator("h1")).to_have_text("Nos repas")
    assert any(plats(page).values())


@pytest.mark.parametrize("largeur", [2560, 5120])
def test_tres_grand_ecran(page: Page, server_v2: str, largeur: int):
    """Le contenu prend la place, sans s'étirer sans fin ; le menu reste à côté."""
    proposer(page, server_v2)
    page.set_viewport_size({"width": largeur, "height": 1440})
    for url, bloc in (("/repas/historique", "main"), ("/repas?du=2027-01-05", "main"), (REPAS, "main"),
                      ("/recettes", ".container")):
        page.goto(server_v2 + url)
        b, menu = page.locator(bloc).first.bounding_box(), page.locator(".entrees").bounding_box()
        assert 2000 <= b["width"] <= 2200, url
        assert abs(b["x"] - menu["x"] - menu["width"]) <= 2, url
        sans_debordement(page)


def test_les_quatre_entrees(page: Page, server_v2: str, ecran: str):
    page.goto(server_v2 + "/")
    nav = page.locator("nav.nav, nav.menu, nav[aria-label]").first
    for nom, adresse in (("Repas", "/repas"), ("Courses", "/courses"), ("Recettes", "/recettes"), ("Aujourd'hui", "/")):
        nav.get_by_role("link", name=nom).click()
        expect(page).to_have_url(server_v2 + adresse)
        expect(page.locator(".essai")).to_be_visible()
        sans_debordement(page)
    page.get_by_role("link", name="Réglages").click()
    expect(page.locator("h1")).to_have_text("Réglages")
    sans_debordement(page)


def test_changer_un_repas_depuis_la_feuille(page: Page, server_v2: str, ecran: str):
    proposer(page, server_v2)
    page.goto(server_v2 + "/repas?du=2027-01-05")
    pre = "g" if ecran == "ordinateur" else ""
    nom = page.locator(f"#{pre}nom-2027-01-06-soir")
    feuille = page.locator("#feuille")

    # Un plat précis, par la recherche du livre.
    nom.click()
    feuille.get_by_role("button", name="Choisir un plat").click()
    feuille.locator("#cherche").fill("sardine")
    expect(feuille.locator("#plats li:visible")).to_have_count(1)
    feuille.get_by_role("button", name=re.compile("Sardines et crudités")).click()
    expect(nom).to_have_text("Sardines et crudités")
    expect(feuille).not_to_be_visible()

    # Échangé avec un autre soir.
    vendredi = page.locator(f"#{pre}nom-2027-01-08-soir")
    autre = vendredi.inner_text()
    nom.click()
    feuille.locator("#avec").select_option("2027-01-08:soir")
    feuille.get_by_role("button", name="Déplacer").click()
    expect(nom).to_have_text(autre)
    expect(vendredi).to_have_text("Sardines et crudités")

    # On ne cuisine pas ; puis un plat écrit à la main.
    vendredi.click()
    feuille.get_by_role("button", name="On ne cuisine pas").click()
    expect(vendredi).to_have_count(0)
    page.locator("[data-repas='2027-01-08:soir']:visible").get_by_role("button", name=re.compile("Choisir")).click()
    feuille.locator("#libre").fill("Raclette entre amis")
    feuille.locator("#libre").press("Enter")
    expect(vendredi).to_have_text("Raclette entre amis")
    expect(page.locator("[data-repas='2027-01-08:soir']:visible")).to_contain_text("protéines à vérifier")


def test_ne_plus_proposer_puis_reprendre(page: Page, server_v2: str, ecran: str):
    proposer(page, server_v2)
    page.goto(server_v2 + "/repas?du=2027-01-05")
    pre = "g" if ecran == "ordinateur" else ""
    nom = page.locator(f"#{pre}nom-2027-01-06-soir")
    plat = nom.inner_text()
    nom.click()
    page.locator("#feuille").get_by_role("button", name="Ne plus proposer").click()
    expect(page.locator(".toast", has_text="plus proposé")).to_be_visible()
    page.goto(server_v2 + "/reglages")
    ligne = page.locator(".res", has_text=plat)
    ligne.get_by_role("button").click()
    expect(ligne).to_have_count(0)


def test_recette_avis_et_prevoir(page: Page, server_v2: str, ecran: str):
    page.goto(server_v2 + "/recette/v07")
    adore = page.get_by_role("button", name="J'adore").first
    adore.click()
    expect(adore).to_have_attribute("aria-pressed", "true")
    page.reload()
    expect(page.get_by_role("button", name="J'adore").first).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Prévoir").first.click()
    dialogue = page.locator("dialog[open]")
    dialogue.locator("input[type=date]").fill("2027-01-06")
    dialogue.get_by_role("button", name=re.compile("Prévoir|Ajouter")).click()
    expect(page.locator(".toast", has_text="Prévu mercredi 6")).to_be_visible()
    page.goto(server_v2 + "/repas?du=2027-01-05")
    assert "Saumon au four et brocolis" in plats(page).values()
    # Rien ne propose d'écrire dans Notion.
    page.goto(server_v2 + "/recettes")
    expect(page.locator("a[href^='/ajouter']")).to_have_count(0)


def test_lien_partage_et_coches_hors_ligne(page: Page, server_v2: str, browser: Browser):
    page.set_viewport_size(ECRANS["telephone"])
    proposer(page, server_v2)
    page.goto(server_v2 + "/courses")
    cle = page.locator("#partager").get_attribute("data-partager")
    lien = page.request.post(server_v2 + cle, data={}).json()["url"]

    ctx = browser.new_context(viewport=ECRANS["telephone"], locale="fr-FR", service_workers="block")
    autre = ctx.new_page()
    autre.goto(server_v2 + lien)
    expect(autre.locator(".essai")).to_be_visible()
    article = autre.locator(".pub-i").first
    key = article.get_attribute("data-item")

    ctx.set_offline(True)
    article.locator("input").check()
    expect(autre.locator("#pub-offline")).to_be_visible()
    assert key not in page.request.get(server_v2 + cle.replace("partager", "etat")).json()["checked"]
    ctx.set_offline(False)
    autre.evaluate("window.dispatchEvent(new Event('online'))")
    expect(autre.locator("#pub-offline")).to_be_hidden()
    assert key in page.request.get(server_v2 + cle.replace("partager", "etat")).json()["checked"]

    # Lien coupé : la page ne s'ouvre plus.
    page.request.post(server_v2 + cle, data={"action": "revoquer"})
    assert ctx.request.get(server_v2 + lien).status == 404
    ctx.close()


def test_reglages_du_foyer(page: Page, server_v2: str, ecran: str):
    page.goto(server_v2 + "/reglages")
    page.get_by_label(re.compile("Une personne de plus|Ajouter")).or_(
        page.locator("input[name=nom][data-id='']")).first.fill("Invité test")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.locator("input[name=nom][value='Invité test']")).to_have_count(1)
    page.get_by_role("button", name="Mercredi").click()
    expect(page.get_by_role("button", name="Mercredi")).to_have_attribute("aria-pressed", "true")
    page.locator("#ing").fill("betteraves")
    page.locator("#ing").press("Enter")
    expect(page.locator(".res", has_text=re.compile("betterave", re.I))).to_have_count(1)


def test_connexion_et_lien_public_seul_ouvert(page: Page, server_v2_auth: str):
    r = page.request.get(server_v2_auth + "/repas", max_redirects=0)
    assert r.status in (302, 303) and "/login" in r.headers["location"]
    assert page.request.get(server_v2_auth + "/reserve", max_redirects=0).status in (302, 303)
    assert page.request.post(server_v2_auth + "/api/preparer", data={}, max_redirects=0).status in (302, 303, 401)


def test_autres_gestes_d_un_article(page: Page, server_v2: str, ecran: str):
    """« ⋯ » ouvert : l'article ne bouge pas, les boutons sont dessous, même avec une longue quantité."""
    proposer(page, server_v2)
    page.goto(server_v2 + "/courses")
    ligne = page.locator("#shop-g .ar:has(.plus):has(label > small)").first
    ligne.locator("label > small").evaluate("e => { e.textContent = '265 g, dont 75 g fumés' }")
    nom, points = ligne.locator("label > span"), ligne.locator("summary")
    points.evaluate("e => e.scrollIntoView({block: 'center'})")
    avant = nom.bounding_box(), points.bounding_box()
    assert avant[0]["width"] > 100
    points.click()
    bouton = ligne.get_by_role("button", name="Je l'ai déjà")
    expect(bouton).to_be_visible()
    apres = nom.bounding_box(), points.bounding_box()
    for a, b in zip(avant, apres, strict=True):
        assert all(abs(a[c] - b[c]) <= 2 for c in ("x", "y", "width")), (a, b)
    etiquette = ligne.locator("label").bounding_box()
    assert bouton.bounding_box()["y"] >= etiquette["y"] + etiquette["height"] - 1
    sans_debordement(page)
    if chemin := os.environ.get("CAPTURE_DOSSIER"):
        page.screenshot(path=f"{chemin}/plus-{ecran}.png")
    bouton.click()
    expect(page.locator(".masques summary", has_text="Déjà à la maison")).to_be_visible()


def test_les_coches_restent_quand_on_a_deja_un_article(page: Page, server_v2: str, ecran: str):
    proposer(page, server_v2)
    page.goto(server_v2 + "/courses")
    lignes = page.locator("#shop-g .ar")
    total = lignes.count()
    cles = [lignes.nth(i).get_attribute("data-item") for i in range(5)]
    for cle in cles[:4]:
        page.locator(f'#shop-g .ar[data-item="{cle}"] .shop-c').check()
    dernier = page.locator(f'#shop-g .ar[data-item="{cles[4]}"]')
    dernier.locator("summary").click()
    dernier.get_by_role("button", name="Je l'ai déjà").click()
    expect(page.locator(".toast", has_text="Déjà à la maison")).to_be_visible()
    pret(page)
    expect(lignes).to_have_count(total - 1)
    for cle in cles[:4]:
        expect(page.locator(f'#shop-g .ar[data-item="{cle}"] .shop-c')).to_be_checked()
        expect(page.locator(f'#shop-g .ar[data-item="{cle}"]')).to_be_visible()
    expect(page.locator("#pub-n")).to_have_text(str(total - 5))
    # Rangés seulement quand on le demande.
    page.locator("#pub-ranger").click()
    expect(lignes).to_have_count(total - 5)
    expect(page.locator("#pub-pris-n")).to_have_text("4")


def test_basiques_replies_puis_demandes(page: Page, server_v2: str, ecran: str):
    """« À vérifier chez toi » : hors de la liste, puis dedans en un geste."""
    proposer(page, server_v2)
    page.request.post(server_v2 + "/api/repas/2027-01-06:soir/choisir", data={"id": "w01"})
    page.goto(server_v2 + "/courses")
    total = int(page.locator(".tete-liste .p").inner_text().split()[-1])
    page.locator("#basiques summary").click()
    ligne = page.locator("#basiques .res", has_text="Moutarde")
    expect(ligne).to_be_visible()
    sans_debordement(page)
    ligne.get_by_role("button").click()
    expect(page.locator("#shop-g .ar", has_text="Moutarde")).to_be_visible()
    expect(page.locator(".tete-liste .p")).to_contain_text(f"sur {total + 1}")


def test_preciser_une_fiche(page: Page, server_v2: str, ecran: str):
    page.request.post(server_v2 + "/api/repas/2027-01-06:midi/choisir", data={"id": "v21"})
    page.goto(server_v2 + "/repas?du=2027-01-05")
    page.locator(f"#{'g' if ecran == 'ordinateur' else ''}nom-2027-01-06-midi").click()
    page.get_by_role("link", name="Préciser la fiche").click()
    expect(page.locator(".question h2")).to_contain_text("quel poids")
    sans_debordement(page)
    assert page.locator("#rep").bounding_box()["width"] > 150      # le bouton n'écrase pas le champ
    page.locator("#rep").fill("800")
    page.get_by_role("button", name="Valider").click()
    expect(page.locator(".question .p").first).to_contain_text("g de protéines par part")
    expect(page.locator(".precisions")).to_contain_text("agneau : 800 g")
    page.goto(server_v2 + "/recette/v21")
    expect(page.locator("#ecran")).to_contain_text("Précisé dans l'app : agneau : 800 g")
    page.locator("#preciser").click()
    page.get_by_role("button", name="Revenir à la fiche d'origine").click()
    expect(page.locator(".question h2")).to_contain_text("quel poids")


def test_portion_de_chacun(page: Page, server_v2: str, ecran: str):
    page.request.post(server_v2 + "/api/repas/2027-01-06:soir/choisir", data={"id": "v06"})
    page.goto(server_v2 + "/reglages")
    page.get_by_label("Portion de Personne 1").select_option("1.5")
    page.get_by_role("button", name="Enregistrer").click()
    expect(page.get_by_text("C'est enregistré.")).to_be_visible()
    pret(page)
    expect(page.get_by_label("Portion de Personne 1")).to_have_value("1.5")
    sans_debordement(page)
    page.goto(server_v2 + "/repas?du=2027-01-05")
    page.locator(f"#{'g' if ecran == 'ordinateur' else ''}nom-2027-01-06-soir").click()
    expect(page.locator("#chacun")).to_contain_text("Personne 1 : environ")


def test_d_une_course_a_l_autre(page: Page, server_v2: str, ecran: str):
    page.goto(server_v2 + "/preparer/semaine?du=2027-01-05")
    page.get_by_label("Courses le", exact=True).fill("2027-01-05")
    page.get_by_label("Prochaines courses le").fill("2027-01-08")
    page.get_by_role("button", name="Voir ces jours").click()
    expect(page.locator(".jour")).to_have_count(3)              # du lendemain au 8 compris
    expect(page.locator("#pan-2027-01-08")).to_be_visible()
    page.get_by_label("Prévoir aussi les repas du jour des courses").check()
    page.get_by_role("button", name="Voir ces jours").click()
    expect(page.locator(".jour")).to_have_count(4)
    expect(page.locator("#explique")).to_contain_text("tout pour ces jours-là")
    sans_debordement(page)
    page.locator("#proposer").click()
    expect(page.locator("h1")).to_have_text("On mange quoi ?")
    assert {k[:10] for k in plats(page)} == {"2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08"}
    page.locator(f"#{'g' if ecran == 'ordinateur' else ''}nom-2027-01-06-soir").click()
    page.get_by_role("button", name="Qui mange ?").click()
    feuille = page.locator("#feuille")
    feuille.get_by_role("button", name="Une personne de plus").click()
    expect(feuille.locator("output")).to_have_text("3")
