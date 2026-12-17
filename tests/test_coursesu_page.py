"""Page Courses U en trois étapes (rapport UX, lot 4) : gabarit et JS.
L'API n'a pas changé (tests/test_coursesu.py)."""

import re
from pathlib import Path

import app.main as main

JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "coursesu.js"


def test_fil_en_trois_etapes_une_seule_visible(client):
    html = client.get("/coursesu").text
    assert re.findall(r'data-etape="(\d)"', html) == ["1", "2", "3"]
    assert 'id="cu-etape-1" aria-labelledby' in html
    assert re.search(r'id="cu-etape-2"[^>]*hidden', html) and re.search(r'id="cu-etape-3"[^>]*hidden', html)
    assert "Aucune commande n'est passée." in html
    assert "<select" not in html


def test_details_techniques_replies_si_non_configure(client, monkeypatch):
    monkeypatch.setattr(main.settings, "coursesu_mcp_url", "")
    html = client.get("/coursesu").text
    assert "Courses U n'est pas activé sur ce serveur." in html
    # Les noms de variables d'environnement n'apparaissent que dans le <details>.
    hors_details = re.sub(r"<details.*?</details>", "", html, flags=re.S)
    assert "COURSESU_MCP" not in hors_details


def test_js_sans_confirm_natif_ni_texte_technique():
    js = JS.read_text(encoding="utf-8")
    assert "window.confirm" not in js and "confirmModal" in js
    assert "IA non configurée" in js and "replace(" in js     # retiré des raisons affichées
