"""Connexion par le compte commun (OpenID Connect, code + PKCE), pour une appli FastAPI.

Écrit pour être repris tel quel dans RecetteApp (`app/oidc.py`). Dépendances : httpx et PyJWT[crypto].
Une seule méthode est permise partout : code d'autorisation, PKCE S256, jeton signé en RS256.
"""

import asyncio
import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit

import httpx
import jwt

ALGO = "RS256"
DUREE_ESSAI = 600        # secondes pour finir une connexion commencée
CACHE = 3600             # adresses et clés du service
RELECTURE_CLES = 30      # au plus une relecture par clé inconnue toutes les 30 s
TOLERANCE = 30           # écart d'horloge admis
EVENEMENT_FIN = "http://schemas.openid.net/event/backchannel-logout"


class Refus(Exception):
    """Connexion refusée : retour, jeton ou droits invalides. Le texte va au journal, pas à l'écran."""


class Indisponible(Exception):
    """Le service de comptes ne répond pas : proposer l'ancienne connexion."""


@dataclass(frozen=True)
class Personne:
    sub: str             # identifiant stable, le seul à enregistrer
    nom: str


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


class CompteCommun:
    def __init__(self, emetteur: str, client_id: str, secret: str, retour: str, groupe: str = "",
                 transport: httpx.AsyncBaseTransport | None = None):
        self.emetteur, self.client_id, self._secret = emetteur.rstrip("/"), client_id, secret
        self.retour, self.groupe, self._transport = retour, groupe, transport
        self._meta: tuple[float, dict] | None = None
        self._cles: dict[str, jwt.PyJWK] = {}
        self._cles_lues = float("-inf")
        self._verrou = asyncio.Lock()

    # ── Échanges avec le service ──

    async def _http(self, methode: str, url: str, **k) -> httpx.Response:
        try:
            async with httpx.AsyncClient(timeout=5, follow_redirects=False, transport=self._transport) as c:
                r = await c.request(methode, url, **k)
        except httpx.HTTPError as e:
            raise Indisponible(type(e).__name__) from e
        if r.status_code >= 500 or r.status_code == 429:
            raise Indisponible(f"HTTP {r.status_code}")
        return r

    async def _json(self, url: str) -> dict:
        r = await self._http("GET", url)
        try:
            d = r.json() if r.status_code == 200 else None
        except ValueError:
            d = None
        if not isinstance(d, dict):
            raise Indisponible(f"réponse inattendue ({r.status_code})")
        return d

    async def _adresses(self, frais: bool = False) -> dict:
        if not frais and self._meta and time.monotonic() - self._meta[0] < CACHE:
            return self._meta[1]
        d = await self._json(self.emetteur + "/.well-known/openid-configuration")
        if d.get("issuer") != self.emetteur:
            raise Refus("le service annonce un autre émetteur")
        for nom in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if urlsplit(str(d.get(nom)))[:2] != urlsplit(self.emetteur)[:2]:
                raise Refus(f"{nom} est sur une autre adresse")
        self._meta = (time.monotonic(), d)
        return d

    async def _cle(self, kid: str) -> jwt.PyJWK:
        async with self._verrou:
            age = time.monotonic() - self._cles_lues
            if age >= CACHE or (kid not in self._cles and age >= RELECTURE_CLES):
                jeu = await self._json((await self._adresses())["jwks_uri"])
                self._cles = {c["kid"]: jwt.PyJWK(c, algorithm=ALGO) for c in jeu.get("keys", [])
                              if c.get("kty") == "RSA" and c.get("kid") and c.get("use", "sig") == "sig"}
                self._cles_lues = time.monotonic()
        if kid not in self._cles:
            raise Refus("clé de signature inconnue")
        return self._cles[kid]

    # ── Vérification d'un jeton ──

    async def _verifier(self, jeton: str, exiges: list[str]) -> dict:
        try:
            kid = jwt.get_unverified_header(jeton).get("kid")
            if not isinstance(kid, str):
                raise Refus("jeton sans clé")
            d = jwt.decode(jeton, await self._cle(kid), algorithms=[ALGO], audience=self.client_id,
                           issuer=self.emetteur, leeway=TOLERANCE, options={"require": exiges})
        except jwt.PyJWTError as e:
            raise Refus(type(e).__name__) from e
        if isinstance(d["aud"], list) and len(d["aud"]) > 1 and d.get("azp") != self.client_id:
            raise Refus("jeton destiné aussi à une autre appli")
        return d

    # ── Les deux temps de la connexion ──

    async def commencer(self) -> tuple[str, dict]:
        """Adresse où envoyer la personne, et ce qu'il faut garder dans son cookie d'essai signé."""
        # Relu à chaque entrée : un service arrêté se voit ici, avant d'y envoyer la personne.
        a = await self._adresses(frais=True)
        essai = {"state": secrets.token_urlsafe(32), "nonce": secrets.token_urlsafe(32),
                 "verifier": secrets.token_urlsafe(48), "t": int(time.time())}
        q = {"response_type": "code", "client_id": self.client_id, "redirect_uri": self.retour,
             "scope": "openid profile groups", "state": essai["state"], "nonce": essai["nonce"],
             "code_challenge": _s256(essai["verifier"]), "code_challenge_method": "S256"}
        return a["authorization_endpoint"] + "?" + urlencode(q), essai

    async def terminer(self, params, essai: dict | None) -> Personne:
        """`params` : ce que le navigateur rapporte. `essai` : le contenu du cookie d'essai, ou None."""
        if not essai or time.time() - essai.get("t", 0) > DUREE_ESSAI:
            raise Refus("connexion non commencée ici, ou trop ancienne")
        if not secrets.compare_digest(str(params.get("state", "")).encode(), essai["state"].encode()):
            raise Refus("state différent")
        # RFC 9207 : le service met son nom dans son retour ; un nom absent ou différent est refusé.
        a = await self._adresses()
        if params.get("iss") != self.emetteur and ("iss" in params or a.get("authorization_response_iss_parameter_supported")):
            raise Refus("retour d'un autre service")
        if params.get("error"):
            raise Refus("refus du service : " + str(params["error"])[:60])
        if not params.get("code"):
            raise Refus("retour sans code")
        r = await self._http("POST", a["token_endpoint"],
                             auth=(self.client_id, self._secret),
                             data={"grant_type": "authorization_code", "code": params["code"],
                                   "redirect_uri": self.retour, "code_verifier": essai["verifier"]})
        try:
            jeton = r.json().get("id_token") if r.status_code == 200 else None
        except (ValueError, AttributeError):
            jeton = None
        if not isinstance(jeton, str):
            raise Refus(f"échange du code refusé ({r.status_code})")
        d = await self._verifier(jeton, ["iss", "aud", "sub", "exp", "iat", "nonce"])
        if not secrets.compare_digest(str(d["nonce"]).encode(), essai["nonce"].encode()):
            raise Refus("nonce différent")
        # Deuxième verrou : même si le groupe est oublié dans le service, l'appli refuse.
        groupes = d.get("groups")
        if self.groupe and not (isinstance(groupes, list) and self.groupe in groupes):
            raise Refus("compte sans accès à cette appli")
        return Personne(sub=d["sub"], nom=str(d.get("name") or d.get("preferred_username") or ""))

    async def fin_de_session(self, jeton: str) -> str:
        """Message signé du service : « ferme les sessions de cette personne ». Renvoie son `sub`."""
        d = await self._verifier(jeton, ["iss", "aud", "sub", "exp", "iat", "jti", "events"])
        if not isinstance(d["events"], dict) or EVENEMENT_FIN not in d["events"] or "nonce" in d:
            raise Refus("ce n'est pas un message de fin de session")
        return d["sub"]
