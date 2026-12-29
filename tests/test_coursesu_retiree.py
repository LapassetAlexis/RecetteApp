"""Automatisation Courses U retirée (1.24.0) : l'ancienne adresse mène à la
liste, l'app démarre avec ou sans les anciennes variables, rien ne s'efface."""

import asyncio
import os

import pytest

import app.main as main
from app.config import Settings
from tests.test_auth import _client, _reload_app


@pytest.fixture(autouse=True)
def _app_propre():
    yield
    for k in ("DATABASE_PATH", "AUTH_USER", "AUTH_PASSWORD", "NOTION_TOKEN"):
        os.environ.pop(k, None)
    _reload_app()


@pytest.mark.parametrize("variables", [
    {}, {"COURSESU_MCP_URL": "http://192.0.2.1:8030/mcp", "COURSESU_MCP_TOKEN": "ancien"}])
def test_demarre_et_redirige_avec_ou_sans_les_anciennes_variables(tmp_path, monkeypatch, variables):
    for nom in ("COURSESU_MCP_URL", "COURSESU_MCP_TOKEN"):
        monkeypatch.delenv(nom, raising=False)
    for nom, valeur in variables.items():
        monkeypatch.setenv(nom, valeur)
    assert not [c for c in vars(Settings()) if "coursesu" in c]
    with _client(tmp_path) as client:
        assert client.get("/health").status_code == 200
        r = client.get("/coursesu", follow_redirects=False)
        assert (r.status_code, r.headers["location"]) == (303, "/semaine?vue=courses")
        assert client.get("/coursesu").status_code == 200      # aucune semaine : accueil, pas d'erreur
        assert client.get("/api/coursesu/etat").status_code == 404


def test_ancienne_adresse_toujours_derriere_la_connexion(tmp_path):
    with _client(tmp_path, "lea", "secret") as client:
        r = client.get("/coursesu", follow_redirects=False)
        assert (r.status_code, r.headers["location"]) == (303, "/login?next=%2Fcoursesu")


def test_ancien_reglage_garde_quand_le_placard_change(client):
    """Le suivi de remplissage reste en base : rien n'est nettoyé."""
    asyncio.run(main.db.save_app_prefs({"coursesu_remplissage": {"6": 1}, "placard": ["sel"]}))
    assert client.delete("/api/placard/sel").status_code == 200
    prefs = asyncio.run(main.db.get_app_prefs())
    assert prefs["coursesu_remplissage"] == {"6": 1} and not prefs.get("placard")
