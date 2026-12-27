"""Bouton « Faire un retour » (faux service local), politique de contenu sur
toutes les pages, « Déconnecter partout » dans le navigateur."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.conftest import demarrer
from tests.e2e.outils import connexion, contexte, semaine, semaine_validee

pytestmark = pytest.mark.e2e
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c489000000"
                    "0d49444154789c6360f8ffff3f0005fe02fea735a4e50000000049454e44ae426082")


@pytest.fixture
def retours(tmp_path_factory):
    recus = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            recus.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(201)
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *_a):
            pass
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    for url in demarrer(tmp_path_factory, "e2e-retours", {
            "RETOURS_URL": f"http://127.0.0.1:{s.server_port}", "RETOURS_CLE": "cle-factice"}):
        yield url, recus
    s.shutdown()
    s.server_close()


@pytest.mark.parametrize("largeur", [390, 1280])
def test_faire_un_retour(browser: Browser, retours, largeur):
    server, recus = retours
    ctx, page, erreurs = contexte(browser, largeur)
    try:
        page.goto(f"{server}/recette/c1")
        bouton = page.locator(".fb-inbar" if largeur > 768 else "#fb-bubble")
        expect(bouton).to_be_visible()
        if largeur < 768:       # au-dessus de la barre d'actions, elle-même au-dessus des onglets
            b, barre = bouton.bounding_box(), page.locator(".detail-actions").bounding_box()
            assert b["y"] + b["height"] <= barre["y"]
        # Une image qui ne répond pas ne doit pas priver de la capture.
        page.route("**/muette.jpg", lambda _route: None)
        page.evaluate("""() => document.querySelector('h1')
            .append(Object.assign(new Image(), {src: '/static/muette.jpg'}))""")
        bouton.click()
        fenetre = page.locator(".fb-modal")
        expect(fenetre.locator(".fb-preview")).to_be_visible()      # capture faite malgré la politique de contenu
        envoyer = fenetre.get_by_role("button", name="Envoyer")
        # Rien ne couvre le bouton (barre du haut, onglets).
        fenetre.locator("textarea").fill("Un essai")
        envoyer.click()
        expect(page.locator(".fb-toast")).to_have_text("Merci ! Retour envoyé.")
        expect(fenetre).to_have_count(0)
        assert page.url == f"{server}/recette/c1"
    finally:
        ctx.close()
    assert not erreurs, erreurs
    [r] = recus
    assert (r["appli"], r["texte"], r["ecran"], len(r["photos"])) == ("recetteapp", "Un essai", "Curry de lentilles", 1)


def test_toutes_les_pages_sans_refus_de_la_politique(browser: Browser, page: Page, server):
    """Aucune violation, images d'un autre site (Notion) comprises."""
    pid = semaine_validee(page, server, semaine(2, {"1:soir": "q1", "2:midi": "c1"}), "2037-06-01")
    page.request.post(f"{server}/generate-shopping/{pid}")
    liste = page.request.post(f"{server}/planning/{pid}/partager", data={}).json()["url"]
    lien = page.request.post(f"{server}/api/recette/c1/partage", data={}).json()["url"]
    ctx, p, erreurs = contexte(browser, 390)
    try:
        p.add_init_script("window.__refus = []; document.addEventListener('securitypolicyviolation',"
                          "e => window.__refus.push(e.violatedDirective + ' ' + e.blockedURI));")
        p.route("https://images.example.org/**", lambda r: r.fulfill(body=PNG, content_type="image/png"))
        for chemin in ("/", f"/planning/{pid}", f"/planning/{pid}?vue=courses", f"/planning/{pid}?vue=nutrition",
                       "/planifier", "/habitudes", "/recettes", "/recette/c1", "/recette/c1/cuisine",
                       "/recette/c1/enrichir", "/ajouter", "/coursesu", "/historique", "/admin",
                       liste, lien, "/static/offline.html"):
            assert p.goto(server + chemin).ok, chemin
            p.evaluate("""() => new Promise((ok, non) => { const i = new Image(); i.onload = ok;
                i.onerror = () => non(new Error('image refusée')); i.src = 'https://images.example.org/a.png'; })""")
            assert p.evaluate("window.__refus") == [], chemin
        # La politique agit bien : un script glissé dans la page ne s'exécute pas.
        p.goto(server + "/")
        p.evaluate("""() => { const s = document.createElement('script'); s.textContent = 'window.__pirate = 1';
            document.body.append(s); }""")
        assert p.evaluate("window.__pirate") is None and p.evaluate("window.__refus.length") == 1
    finally:
        ctx.close()
    assert not [e for e in erreurs if "Content Security Policy" not in e], erreurs


def test_deconnecter_partout(browser: Browser, server_auth):
    (ctx, tel, _), (ctx2, pc, _) = contexte(browser, 390), contexte(browser, 1280)
    try:
        for p in (tel, pc):
            connexion(p, server_auth)
        tel.locator(".tabbar [data-nav-plus]").click()
        tel.locator(".nav-partout summary").click()
        expect(tel.locator(".nav-partout p")).to_contain_text("Tous les téléphones et ordinateurs")
        tel.locator(".nav-partout button").click()
        expect(tel).to_have_url(server_auth + "/login")
        pc.goto(server_auth + "/recettes")
        expect(pc.locator('input[name="password"]')).to_be_visible()
        connexion(pc, server_auth)
        expect(pc).to_have_url(server_auth + "/historique")
    finally:
        ctx.close()
        ctx2.close()
