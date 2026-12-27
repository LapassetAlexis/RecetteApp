"""Sessions ouvertes et « Déconnecter partout ».

Une session est un cookie signé : le serveur n'en garde pas la liste. Elle porte
`authed`, `t` (heure d'entrée) et `sub` (la personne, vide avec le mot de passe
commun). Une coupure ferme les sessions plus anciennes qu'elle : toutes (`*`) ou
celles d'un `sub`. Session d'avant la 1.21.0, sans `t` : ouverte jusqu'à la
première coupure."""

import time

from app.deps import db

TOUS = "*"
# En mémoire, relues au démarrage : `ouverte` passe à chaque requête et il n'y a
# qu'un processus.
_coupures: dict[str, float] = {}


async def relire() -> None:
    lues = await db.lire_coupures()
    _coupures.clear()
    _coupures.update(lues)


def _derniere(sub: str) -> float:
    return max(_coupures.get(TOUS, 0.0), _coupures.get(sub, 0.0) if sub else 0.0)


def ouvrir(session: dict, sub: str = "") -> None:
    """Après une coupure même si l'horloge du serveur a reculé entre-temps."""
    session.update(authed=True, t=max(time.time(), _derniere(sub) + 0.001), sub=sub)


def ouverte(session: dict) -> bool:
    if not session.get("authed"):
        return False
    coupure = _derniere(str(session.get("sub") or ""))
    return not coupure or float(session.get("t") or 0) > coupure


async def couper(qui: str = TOUS) -> None:
    """Ferme toutes les sessions ouvertes jusqu'ici, ou celles d'une personne."""
    quand = max(time.time(), _coupures.get(qui, 0.0))
    await db.noter_coupure(qui, quand)
    _coupures[qui] = quand
