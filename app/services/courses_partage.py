"""Liste de courses : jeton du lien public, révocable (D8)."""

import secrets

SHARE_TOKEN_BYTES = 16      # nouveaux liens ; les anciens (8 octets) restent valides


def share_action(data: dict, action: str = "") -> str | None:
    """Applique une action de partage à `data` (modifié en place) et renvoie le
    jeton actif, ou None s'il n'y en a plus.

    - "" : jeton existant, sinon nouveau ;
    - "revoquer" : plus de jeton (le lien répond 404) ;
    - "regenerer" : nouveau jeton (l'ancien lien répond 404)."""
    if action == "revoquer":
        data.pop("share_token", None)
        return None
    if action == "regenerer" or not data.get("share_token"):
        data["share_token"] = secrets.token_urlsafe(SHARE_TOKEN_BYTES)
    return data["share_token"]
