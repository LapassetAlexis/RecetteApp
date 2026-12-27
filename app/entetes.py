"""En-têtes de sécurité de toutes les réponses, et cookie `Secure` en https.

Middleware ASGI le plus externe : il voit aussi les refus des autres."""

import base64
import hashlib
import re
import secrets
from pathlib import Path

from starlette.datastructures import MutableHeaders

from app.relais import Relais

_HORS_LIGNE = Path(__file__).parent / "static" / "offline.html"


def _empreinte_hors_ligne() -> str:
    """Le script de la page hors ligne est dans la page (rien d'autre n'est
    chargé sans réseau) : autorisé par son empreinte."""
    script = re.search(r"<script>(.*?)</script>", _HORS_LIGNE.read_text(encoding="utf-8"), re.DOTALL).group(1)
    return "'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'"


# Styles en ligne : largeurs et couleurs calculées (grille, barres). Images :
# celles des recettes viennent de n'importe quel site (Notion, sources) ;
# data: et blob: pour les icônes, la capture d'écran et les photos d'un retour.
_CSP = "; ".join((
    "default-src 'self'", "script-src 'self' 'nonce-{nonce}' " + _empreinte_hors_ligne(),
    "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob: https: http:",
    "object-src 'none'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'"))
_CSP_DOCS = "frame-ancestors 'none'"       # /docs (Swagger) charge ses fichiers d'un autre site
_DOCS = ("/docs", "/redoc")


def poser(entetes: MutableHeaders, scope) -> None:
    """Ajoute les en-têtes absents : une route peut en choisir de plus stricts."""
    csp = _CSP_DOCS if scope["path"].startswith(_DOCS) else _CSP.replace("{nonce}", scope["state"]["nonce"])
    for nom, valeur in (("Content-Security-Policy", csp), ("X-Frame-Options", "DENY"),
                        ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "same-origin")):
        entetes.setdefault(nom, valeur)


class Entetes:
    def __init__(self, app, relais: Relais):
        self.app, self.relais = app, relais

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # Sur l'original : la page d'erreur 500 est rendue hors des middlewares.
        scope["state"] = {**(scope.get("state") or {}), "nonce": secrets.token_urlsafe(16)}
        scope = self.relais.appliquer(scope)

        async def envoyer(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [
                    (n, v + b"; secure") if scope["scheme"] == "https" and n.lower() == b"set-cookie"
                    and b"; secure" not in v.lower() else (n, v) for n, v in message.get("headers") or []]}
                poser(MutableHeaders(scope=message), scope)
            await send(message)

        await self.app(scope, receive, envoyer)
