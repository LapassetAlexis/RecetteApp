"""Version d'essai et verrou des écritures vers l'extérieur.

- `MODE_ESSAI=1` : l'app tourne à côté de l'actuelle, sur une copie de la base.
  Un bandeau le dit sur chaque page, et rien n'est écrit au dehors.
- `ECRITURES_EXTERIEURES=0` : coupe les écritures sans afficher le bandeau.

Le verrou est posé au plus bas, sur le client HTTP de Notion : toute requête qui
n'est pas une lecture est refusée avant de partir, y compris celles d'un code
ajouté plus tard. Les routes qui modifient une fiche répondent avant même
d'essayer, avec un message clair."""

import re

import httpx

from app.config import settings

BANDEAU = "Version d'essai : ses données sont séparées de l'appli actuelle."
MESSAGE = "Version d'essai : les fiches se lisent, mais ne se modifient pas ici."

# Lecture par POST : Notion interroge une base ainsi.
_LECTURE = re.compile(r"/databases/[^/]+/query$")
# Routes de l'app qui modifient le livre de recettes, donc Notion.
_ROUTES = re.compile(
    r"/(ajouter-recette|recette/[^/]+/(enrichir|supprimer|restaurer)|api/rate/[^/]+"
    r"|api/enrich-week/[^/]+|api/enrich-all/stream|api/brique/[^/]+)")

_FORMULAIRES = re.compile(r"/(ajouter|recette/[^/]+/enrichir)")


class EcritureCoupee(httpx.HTTPError):
    """Écriture extérieure refusée. C'est une `HTTPError` : les appelants la
    traitent comme un service en échec, sans cas particulier."""

    def __init__(self, message: str = MESSAGE):
        super().__init__(message)


async def verrou_notion(request: httpx.Request) -> None:
    """Appelé par httpx avant chaque requête vers Notion."""
    if not settings.ecritures_coupees or request.method in ("GET", "HEAD"):
        return
    if request.method == "POST" and _LECTURE.search(request.url.path):
        return
    raise EcritureCoupee


def refuse(methode: str, chemin: str) -> bool:
    """La requête reçue modifierait-elle une fiche alors que c'est coupé ? Les
    formulaires qui ne pourraient rien enregistrer sont refusés aussi."""
    if not settings.ecritures_coupees:
        return False
    return bool((_ROUTES if methode == "POST" else _FORMULAIRES).fullmatch(chemin))
