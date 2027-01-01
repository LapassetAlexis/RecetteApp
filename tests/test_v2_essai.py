"""2.0 : version d'essai (rien n'est écrit au dehors), anciennes adresses,
sauvegarde du calendrier et couleurs de la nouvelle palette."""

import asyncio
import re
import sys
from pathlib import Path

import httpx
import pytest

from app import essai
from app.config import Settings
from tests.test_jetons_contraste import SEUIL, contraste
from tests.test_v2_semaine import DU, poste, repas

TABLE = Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "table.css"


@pytest.fixture
def en_essai(client_v2, monkeypatch):
    monkeypatch.setattr(sys.modules["app.main"].settings, "mode_essai", True)
    return client_v2


# ── Réglages ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("env, coupe", [
    ({}, False), ({"MODE_ESSAI": "1"}, True), ({"ECRITURES_EXTERIEURES": "0"}, True),
    ({"MODE_ESSAI": "0", "ECRITURES_EXTERIEURES": "1"}, False),
    ({"MODE_ESSAI": "1", "ECRITURES_EXTERIEURES": "1"}, True)])
def test_reglages_qui_coupent(monkeypatch, env, coupe):
    for k in ("MODE_ESSAI", "ECRITURES_EXTERIEURES"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert Settings().ecritures_coupees is coupe


# ── Verrou, au plus bas ─────────────────────────────────────────────────

@pytest.mark.parametrize("methode, chemin, passe", [
    ("GET", "/v1/pages/x", True), ("POST", "/v1/databases/x/query", True), ("PATCH", "/v1/pages/x", False),
    ("POST", "/v1/pages", False), ("PATCH", "/v1/databases/x", False), ("DELETE", "/v1/blocks/x", False)])
def test_verrou_notion(en_essai, methode, chemin, passe):
    partis = []

    async def essayer():
        transport = httpx.MockTransport(lambda r: partis.append(r) or httpx.Response(200, json={}))
        async with httpx.AsyncClient(transport=transport, event_hooks={"request": [essai.verrou_notion]}) as c:
            await c.request(methode, "https://api.notion.com" + chemin)
    if passe:
        asyncio.run(essayer())
    else:
        with pytest.raises(essai.EcritureCoupee):
            asyncio.run(essayer())
    assert bool(partis) is passe


def test_le_client_notion_porte_le_verrou():
    source = (TABLE.parents[2] / "notion_client.py").read_text(encoding="utf-8")
    assert source.count("httpx.AsyncClient(") == source.count("AsyncClient(event_hooks={\"request\": [verrou_notion]})")


def test_ecritures_de_fiches_refusees_avec_un_mot(en_essai):
    for url in ("/ajouter-recette", "/recette/v06/supprimer", "/recette/v06/enrichir", "/api/rate/v06"):
        r = en_essai.post(url, json={})
        assert (r.status_code, r.json()["code"]) == (403, "essai"), url
    assert en_essai.get("/ajouter", headers={"accept": "text/html"}).status_code == 403


def test_bandeau_partout_en_essai_seulement(en_essai, monkeypatch):
    pages = ("/", "/repas", "/preparer/semaine", "/courses", "/recettes", "/reglages")
    for url in pages:
        assert "Ses données sont séparées de l'appli actuelle" in en_essai.get(url).text.replace("&#39;", "'"), url
    monkeypatch.setattr(sys.modules["app.main"].settings, "mode_essai", False)
    for url in pages:
        assert "Version d'essai" not in en_essai.get(url).text.replace("&#39;", "'"), url


# ── Anciennes adresses ──────────────────────────────────────────────────

@pytest.mark.parametrize("avant, apres", [
    ("/semaine", "/repas"), ("/semaine?vue=courses", "/courses"), ("/planning/12", "/repas"),
    ("/planning/12?vue=courses", "/courses"), ("/planifier", "/preparer"), ("/historique", "/repas/historique"),
    ("/habitudes", "/repas"), ("/coursesu", "/courses")])
def test_anciennes_pages(client_v2, avant, apres):
    r = client_v2.get(avant, follow_redirects=False)
    assert (r.status_code, r.headers["location"]) == (303, apres)


def test_anciennes_ecritures_disent_de_recharger(client_v2):
    for url in ("/construire", "/planning/1/valider", "/api/planning/1/meals", "/api/courses/1/extra"):
        r = client_v2.post(url, json={})
        assert (r.status_code, r.json()["code"]) == (410, "change"), url


# ── Sauvegarde ──────────────────────────────────────────────────────────

def test_sauvegarde_et_remise_du_calendrier(client_v2):
    poste(client_v2, "/api/preparer", DU)
    poste(client_v2, "/api/avis", {"plat": "v06", "personne": "p1", "avis": "adore"})
    avant, export = repas(), client_v2.get("/admin/export").json()
    assert len(export["calendrier"]["repas"]) == len(avant)
    poste(client_v2, "/api/repas/2027-01-06:soir/retirer")
    from app.services import backup
    asyncio.run(backup.import_all(sys.modules["app.main"].db, export, "replace"))
    assert repas() == avant
    # Une sauvegarde de la 1.24.0 n'a pas cette section : le calendrier reste là.
    export.pop("calendrier")
    asyncio.run(backup.import_all(sys.modules["app.main"].db, export, "replace"))
    assert repas() == avant


# ── Couleurs ────────────────────────────────────────────────────────────

def _jetons() -> dict[str, str]:
    bloc = re.search(r":root\s*\{(.*?)\}", TABLE.read_text(encoding="utf-8"), re.DOTALL).group(1)
    return dict(re.findall(r"(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{3,6})\b", bloc))


@pytest.mark.parametrize("texte, fond", [
    ("--text", "--bg"), ("--text", "--surface"), ("--text", "--surface-2"), ("--text", "--accent"),
    ("--text", "--accent-soft"), ("--text", "--soir-soft"), ("--text", "--ok-soft"), ("--text", "--warn-soft"),
    ("--text-2", "--bg"), ("--text-2", "--surface"), ("--text-2", "--soir-soft"), ("--text-2", "--ok-soft"),
    ("--text-2", "--accent-soft"), ("--accent-text", "--accent-soft"), ("--ok", "--ok-soft"), ("--ok", "--surface"),
    ("--ok", "--bg"), ("--warn", "--warn-soft"), ("--orange", "--surface"), ("--soir", "--surface"),
    ("#fff", "--soir"), ("#eadcec", "--soir"), ("#fff", "--vert"), ("#fff", "--text"), ("--vert", "--soir-soft")])
def test_contraste_de_la_palette(texte, fond):
    j = _jetons()
    assert contraste(j.get(texte, texte), j.get(fond, fond)) >= SEUIL
