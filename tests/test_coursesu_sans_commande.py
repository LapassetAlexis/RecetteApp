"""Courses U : l'app remplit le panier et s'arrête là. Elle ne sait demander au
serveur MCP que des lectures et l'écriture du panier, jamais un créneau ni une
commande (en plus de ALLOW_PLACE_ORDER=false, réglé côté serveur MCP)."""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
PERMIS = {"search_products", "get_cart", "set_cart_items", "get_recent_purchases",
          "get_orders", "get_order", "session_status"}


def _outils_demandes() -> list[tuple[str, str | None]]:
    """(fichier:ligne, outil) de chaque `appeler(...)` ; None si l'outil n'est
    pas écrit en toutes lettres (on ne pourrait plus le vérifier ici)."""
    vus = []
    for f in sorted(APP.rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call):
                continue
            nom = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if nom == "appeler":
                a = n.args[0] if n.args else None
                vus.append((f"{f.name}:{n.lineno}", a.value if isinstance(a, ast.Constant) else None))
    return vus


def test_seuls_le_panier_et_des_lectures_sont_demandes():
    vus = _outils_demandes()
    assert {o for _, o in vus} >= {"search_products", "get_cart", "set_cart_items"}
    assert [v for v in vus if v[1] not in PERMIS] == []


def test_le_protocole_mcp_ne_part_que_du_client():
    """Aucun autre module n'envoie de `tools/call` en contournant `appeler`."""
    assert [f.name for f in sorted(APP.rglob("*.py"))
            if "tools/call" in f.read_text(encoding="utf-8")] == ["coursesu_mcp.py"]
