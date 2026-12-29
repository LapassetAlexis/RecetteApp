"""Ce qui a changé d'adresse avec la 2.0, et ce que la version d'essai refuse.

- Une ancienne page mène à celle qui la remplace.
- Une ancienne écriture (onglet resté ouvert, application installée) reçoit un
  message clair : elle modifierait un planning que plus personne ne regarde.
- En version d'essai, ce qui modifie une fiche dans Notion est refusé avant d'essayer."""

import re

from starlette.datastructures import Headers, QueryParams
from starlette.requests import Request
from starlette.responses import RedirectResponse

from app import essai
from app.config import settings
from app.http import erreur, erreur_html

CHANGE = "Cette page a changé. Recharge l'application."

_PAGES = re.compile(r"/(semaine|planifier|historique|habitudes|planning/[^/]+)")
_ECRITURES = re.compile(
    r"/(construire|planning/.+|generate-shopping/.+"
    r"|api/(planning|free-meal|brique|enrich-week|alternatives|shopping-check|courses)/.+"
    r"|api/(propositions|habitudes)|api/recette/[^/]+/planifier)")


def nouvelle_adresse(chemin: str, requete: str = "") -> str | None:
    """Page qui remplace une ancienne adresse ; None si elle n'a pas changé."""
    if chemin == "/coursesu":
        return "/courses"
    if not _PAGES.fullmatch(chemin):
        return None
    if chemin == "/semaine" or chemin.startswith("/planning/"):
        return "/courses" if QueryParams(requete).get("vue") == "courses" else "/repas"
    return {"/planifier": "/preparer", "/historique": "/repas/historique"}.get(chemin, "/repas")


class Ecrans:
    def __init__(self, app):
        self.app = app

    def _reponse(self, scope):
        methode, chemin = scope["method"], scope["path"]
        if essai.refuse(methode, chemin):
            if "text/html" in Headers(scope=scope).get("accept", ""):
                return erreur_html(Request(scope), 403, "Pas dans la version d'essai", essai.MESSAGE)
            return erreur(essai.MESSAGE, 403, "essai")
        if settings.anciens_ecrans:
            return None
        if methode in ("GET", "HEAD") and (cible := nouvelle_adresse(chemin, scope["query_string"].decode("latin-1"))):
            return RedirectResponse(cible, status_code=303)
        if _ECRITURES.fullmatch(chemin):
            return erreur(CHANGE, 410, "change")
        return None

    async def __call__(self, scope, receive, send):
        reponse = self._reponse(scope) if scope["type"] == "http" else None
        await (reponse or self.app)(scope, receive, send)
