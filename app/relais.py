"""Visiteur réel derrière le relais (Caddy).

Derrière Caddy, toutes les visites arrivent de la même adresse et en http. Le
relais transmet la vraie adresse (`X-Forwarded-For`) et `https`
(`X-Forwarded-Proto`), mais n'importe qui peut écrire ces en-têtes : ils ne
sont lus que si la visite vient du relais déclaré.

- `RELAIS_CLE` : le relais envoie la même clé dans `X-Relais-Cle` ;
- `RELAIS_ADRESSES` : adresses ou réseaux, séparés par des virgules ;
  « passerelle » = celle du réseau Docker, par où passe un Caddy qui vise le
  port publié. D'autres programmes du serveur passent aussi par elle : la clé
  est plus sûre.

Les deux réglés : les deux sont exigés. Aucun : les en-têtes sont ignorés."""

import ipaddress
import logging
import secrets

logger = logging.getLogger(__name__)
_CLE, _POUR, _PROTO = b"x-relais-cle", b"x-forwarded-for", b"x-forwarded-proto"


def _passerelle(fichier: str = "/proc/net/route") -> str | None:
    """Passerelle par défaut du conteneur (hexadécimal, octets inversés)."""
    try:
        with open(fichier) as f:
            for ligne in f:
                c = ligne.split()
                if len(c) > 2 and c[1] == "00000000" and c[2] != "00000000":
                    return str(ipaddress.IPv4Address(bytes.fromhex(c[2])[::-1]))
    except (OSError, ValueError):
        pass
    return None


def lire_adresses(texte: str) -> list:
    """« passerelle, 10.0.0.0/8 » → réseaux ; une entrée illisible est ignorée et signalée."""
    out = []
    for brut in filter(None, (x.strip() for x in texte.split(","))):
        valeur = _passerelle() if brut.lower() == "passerelle" else brut
        try:
            out.append(ipaddress.ip_network(valeur or "", strict=False))
        except ValueError:
            logger.warning("RELAIS_ADRESSES : « %s » illisible, ignoré", brut)
    return out


def _ip(texte: str):
    try:
        ip = ipaddress.ip_address(texte.strip())
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


class Relais:
    def __init__(self, cle: str = "", adresses: str = ""):
        self._cle = cle.encode()
        self._exige_adresse = bool(adresses.strip())     # réglé mais illisible : personne n'est cru
        self._reseaux = lire_adresses(adresses)

    def _reconnu(self, scope, valeurs: dict[bytes, list[bytes]]) -> bool:
        if not self._cle and not self._exige_adresse:
            return False
        if self._cle and not secrets.compare_digest(b"".join(valeurs[_CLE]), self._cle):
            return False
        if self._exige_adresse:
            ip = _ip((scope.get("client") or ("", 0))[0])
            return ip is not None and any(ip in r for r in self._reseaux)
        return True

    def appliquer(self, scope) -> dict:
        """Copie de `scope` avec l'adresse et le schéma du visiteur ; `scope` tel
        quel si la visite ne vient pas du relais. L'original ne change pas : le
        journal d'accès ne garde pas l'adresse des visiteurs."""
        valeurs: dict[bytes, list[bytes]] = {_CLE: [], _POUR: [], _PROTO: []}
        for nom, v in scope.get("headers") or []:
            if nom.lower() in valeurs:
                valeurs[nom.lower()].append(v)
        if not self._reconnu(scope, valeurs):
            return scope
        # La dernière adresse est celle que le relais a vue ; les autres viennent du visiteur.
        ip = _ip(b",".join(valeurs[_POUR]).decode("latin-1").rpartition(",")[2])
        proto = b",".join(valeurs[_PROTO]).decode("latin-1").rpartition(",")[2].strip().lower()
        return {**scope, **({"client": (str(ip), 0)} if ip else {}),
                **({"scheme": proto} if proto in ("http", "https") else {})}
