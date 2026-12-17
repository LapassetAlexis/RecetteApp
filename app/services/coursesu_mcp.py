"""Client du serveur MCP magasins-u (Courses U), en HTTP « streamable ».

Le serveur est sans état : chaque appel est un `tools/call` JSON-RPC isolé,
authentifié par `Authorization: Bearer <COURSESU_MCP_TOKEN>`. Il ne tourne que
sur le réseau local ; c'est lui qui rythme les requêtes vers le site (3 à 8 s)
et garde la session. RecetteApp ne connaît ni identifiant ni mot de passe : si
la session a expiré, le serveur renvoie un lien noVNC local où la personne se
reconnecte elle-même."""

import json
import logging
import re
from typing import Any

import httpx

from app import config

logger = logging.getLogger(__name__)

# Un appel peut attendre plusieurs pauses du serveur (remplir un panier de
# 30 lignes ≈ 30 × 8 s) : délai large, la page suit l'avancement par tâche.
DELAI_APPEL = 600.0

_LIEN_VNC = re.compile(r"https?://[^\s\"']+/vnc\.html[^\s\"']*")


class CoursesuIndisponible(Exception):
    """Le site ne peut pas servir maintenant (session expirée, contrôle
    Cloudflare, refus, quota du jour, serveur injoignable). `message` est
    destiné à la personne ; `lien` = accès noVNC local s'il y en a un."""

    def __init__(self, message: str, lien: str | None = None):
        super().__init__(message)
        self.message = message
        self.lien = lien


class CoursesuErreur(Exception):
    """Un outil a échoué (réponse inattendue du site, paramètre refusé)."""


def configure() -> bool:
    return bool(config.settings.coursesu_mcp_url and config.settings.coursesu_mcp_token)


def message_indisponible(texte: str) -> str | None:
    """Message en français pour une indisponibilité connue du serveur, None
    si `texte` n'en est pas une."""
    t = texte or ""
    if "login required" in t:
        return ("Session Courses U expirée : ouvre le lien ci-dessous depuis le réseau local, "
                "clique sur « Se connecter » et connecte-toi, puis réessaie.")
    if "Cloudflare" in t:
        return ("Courses U demande une vérification manuelle : ouvre le lien ci-dessous depuis "
                "le réseau local et coche la case, puis réessaie.")
    if "refused access" in t:
        return "Le site Courses U a refusé l'accès : le serveur est en pause, ne réessaie pas avant demain."
    if "Daily cap" in t:
        return "Quota de requêtes du jour atteint sur Courses U : réessaie demain."
    return None


def lire_reponse(texte: str) -> dict:
    """Corps d'une réponse MCP (JSON ou flux SSE) → objet JSON-RPC."""
    texte = texte.strip()
    if texte.startswith("{"):
        return json.loads(texte)
    dernier: dict | None = None
    for ligne in texte.splitlines():
        if ligne.startswith("data:"):
            try:
                obj = json.loads(ligne[5:].strip())
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and ("result" in obj or "error" in obj):
                dernier = obj
    if dernier is None:
        raise CoursesuErreur("Réponse illisible du serveur Courses U")
    return dernier


def resultat_outil(rpc: dict) -> Any:
    """Objet JSON-RPC → données de l'outil, ou exception explicite."""
    if "error" in rpc:
        raise CoursesuErreur(str((rpc.get("error") or {}).get("message") or "erreur MCP"))
    res = rpc.get("result") or {}
    texte = "".join(c.get("text", "") for c in res.get("content") or [] if c.get("type") == "text")
    if res.get("isError"):
        msg = message_indisponible(texte)
        if msg:
            m = _LIEN_VNC.search(texte)
            raise CoursesuIndisponible(msg, m.group(0) if m else None)
        raise CoursesuErreur(texte or "échec de l'outil")
    try:
        return json.loads(texte)
    except json.JSONDecodeError as e:
        raise CoursesuErreur("Réponse inattendue du serveur Courses U") from e


async def appeler(outil: str, arguments: dict | None = None) -> Any:
    """Appelle un outil du serveur MCP et renvoie ses données (JSON décodé)."""
    if not configure():
        raise CoursesuIndisponible(
            "Courses U n'est pas configuré (COURSESU_MCP_URL et COURSESU_MCP_TOKEN)."
        )
    corps = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": outil, "arguments": arguments or {}}}
    entetes = {"Authorization": f"Bearer {config.settings.coursesu_mcp_token}",
               "Accept": "application/json, text/event-stream"}
    try:
        async with httpx.AsyncClient(timeout=DELAI_APPEL) as client:
            r = await client.post(config.settings.coursesu_mcp_url, json=corps, headers=entetes)
    except httpx.HTTPError as e:
        logger.warning("Courses U injoignable (%s) : %s", outil, type(e).__name__)
        raise CoursesuIndisponible("Le serveur Courses U ne répond pas (Mini-PC, conteneur coursesu).") from e
    if r.status_code == 401:
        raise CoursesuIndisponible("Jeton Courses U refusé (COURSESU_MCP_TOKEN).")
    if r.status_code >= 400:
        raise CoursesuErreur(f"Serveur Courses U : HTTP {r.status_code}")
    return resultat_outil(lire_reponse(r.text))


async def etat() -> dict:
    """État de la session : {"ok", "message", "lien", "magasin"}."""
    try:
        s = await appeler("session_status")
    except CoursesuIndisponible as e:
        return {"ok": False, "message": e.message, "lien": e.lien, "magasin": None}
    if not isinstance(s, dict):
        return {"ok": False, "message": "Réponse inattendue du serveur Courses U", "lien": None, "magasin": None}
    lien = s.get("humanActionUrl")
    if s.get("authenticated"):
        if not s.get("storeId"):
            return {"ok": False, "lien": None, "magasin": None,
                    "message": "Aucun magasin choisi sur Courses U : choisis ton magasin sur le site."}
        return {"ok": True, "message": None, "lien": None, "magasin": s.get("storeId"),
                "requetes": s.get("requestsToday"), "quota": s.get("dailyCap")}
    msg = message_indisponible(s.get("message") or "") or (
        "Session Courses U non connectée : ouvre le lien ci-dessous depuis le réseau local et connecte-toi.")
    if not lien:
        m = _LIEN_VNC.search(s.get("message") or "")
        lien = m.group(0) if m else None
    return {"ok": False, "message": msg, "lien": lien, "magasin": None}
