"""Taille maximale du corps des requêtes, vérifiée avant toute lecture.

Middleware ASGI le plus externe de l'application : il passe avant la session,
la connexion et la lecture des formulaires. Taille annoncée trop grande : 413
sans rien lire. Taille non annoncée : le corps est compté au fil de l'eau et la
lecture s'arrête dès que la limite est dépassée. Les routes JSON gardent leur
propre limite, plus basse (`app.http.MAX_BODY`)."""

import json

from app.services.retours_envoi import CORPS_MAX as MAX_RETOUR

MAX_CONNEXION = 16 * 1024               # formulaire de connexion : deux champs courts
MAX_CORPS = 2 * 1024 * 1024             # formulaires de recette, grille du constructeur
MAX_SAUVEGARDE = 20 * 1024 * 1024       # fichier de sauvegarde importé (/admin/import)
_MARGE_FICHIER = 64 * 1024              # en-têtes et champs autour du fichier

_PAR_CHEMIN = {
    "/login": MAX_CONNEXION,
    "/logout": MAX_CONNEXION,
    "/compte/deconnecter-partout": MAX_CONNEXION,
    "/compte/fin": MAX_CONNEXION,
    "/api/retours": MAX_RETOUR,           # une capture et trois photos
    "/admin/import": MAX_SAUVEGARDE + _MARGE_FICHIER,
}
MESSAGE = "Envoi trop volumineux."


class _TropGros(Exception):
    pass


def limite(chemin: str) -> int:
    return _PAR_CHEMIN.get(chemin.rstrip("/"), MAX_CORPS)


async def _refuser(scope, send) -> None:
    entetes = dict(scope.get("headers") or [])
    if b"text/html" in entetes.get(b"accept", b""):
        type_, corps = "text/html; charset=utf-8", (
            f'<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><title>{MESSAGE}</title>'
            f"<p>{MESSAGE} Reviens en arrière : ta saisie est toujours là.</p></html>").encode()
    else:
        type_, corps = "application/json", json.dumps({"error": MESSAGE, "code": "taille"}).encode()
    await send({"type": "http.response.start", "status": 413, "headers": [
        (b"content-type", type_.encode()), (b"content-length", str(len(corps)).encode()),
        (b"connection", b"close")]})   # le reste du corps n'est pas attendu
    await send({"type": "http.response.body", "body": corps})


class LimiteCorps:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        maximum = limite(scope["path"])
        for nom, valeur in scope.get("headers") or []:
            if nom.lower() == b"content-length" and valeur.isdigit() and int(valeur) > maximum:
                await _refuser(scope, send)
                return
        lu, depasse, commencee = 0, False, False

        async def recevoir():
            nonlocal lu, depasse
            if depasse:
                raise _TropGros
            message = await receive()
            if message["type"] == "http.request":
                lu += len(message.get("body") or b"")
                if lu > maximum:
                    depasse = True
                    raise _TropGros
            return message

        async def envoyer(message):
            # Dépassement : la réponse de l'application (son 400 « formulaire
            # illisible » par exemple) laisse la place au 413.
            nonlocal commencee
            if depasse and not commencee:
                return
            commencee = True
            await send(message)

        try:
            await self.app(scope, recevoir, envoyer)
        except BaseException:
            if not depasse or commencee:
                raise
        if depasse and not commencee:
            await _refuser(scope, send)
