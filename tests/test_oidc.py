"""Jetons faux, expirés ou détournés : tous refusés, sans réseau, face à un faux service qui signe ce qu'on veut."""

import asyncio
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.oidc import EVENEMENT_FIN, CompteCommun, Indisponible, Refus, _s256

E, C = "https://comptes.test", "recettes"
BONNE, AUTRE = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(BONNE.public_key())) | {"kid": "k1", "use": "sig", "alg": "RS256"}


class Service:
    """Faux service de comptes. `jeton(nonce)` fabrique le jeton d'identité renvoyé."""

    def __init__(self, jeton=None, meta=None, panne=None):
        self.jeton, self.meta, self.panne, self.recu, self.lectures = jeton, meta or {}, panne, None, 0

    def __call__(self, r: httpx.Request) -> httpx.Response:
        if self.panne == "arret":
            raise httpx.ConnectError("arrêté", request=r)
        if self.panne:
            return httpx.Response(self.panne)
        if r.url.path.endswith("openid-configuration"):
            return httpx.Response(200, json={"issuer": E, "authorization_endpoint": E + "/authorize",
                                             "token_endpoint": E + "/token", "jwks_uri": E + "/jwks",
                                             "authorization_response_iss_parameter_supported": True} | self.meta)
        if r.url.path == "/jwks":
            self.lectures += 1
            return httpx.Response(200, json={"keys": [JWK]})
        self.recu = {k: v[0] for k, v in parse_qs(r.content.decode()).items()}
        return httpx.Response(200, json={"id_token": self.jeton(self.nonce)})


def claims(nonce, **autres):
    t = int(time.time())
    d = {"iss": E, "aud": C, "sub": "u1", "exp": t + 300, "iat": t, "nonce": nonce, "groups": ["recettes"], "name": "A"}
    return {k: v for k, v in (d | autres).items() if v is not None}


def signe(d, cle=BONNE, alg="RS256", kid="k1"):
    return jwt.encode(d, cle, algorithm=alg, headers={"kid": kid} if kid else {})


async def _parcours(service, params=None, essai_modifie=None):
    c = CompteCommun(E, C, "secret", "https://recettes.test/compte/retour", "recettes", httpx.MockTransport(service))
    url, essai = await c.commencer()
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    service.nonce, service.q = q["nonce"], q
    essai = essai | (essai_modifie or {})
    return await c.terminer({"code": "c", "state": q["state"], "iss": E} | (params or {}), essai)


def parcours(*a, **k):
    return asyncio.run(_parcours(*a, **k))


def test_bon_jeton_et_pkce():
    s = Service(lambda n: signe(claims(n)))
    assert parcours(s).sub == "u1"
    assert s.q["code_challenge_method"] == "S256" and s.q["code_challenge"] == _s256(s.recu["code_verifier"])


VIEUX = int(time.time()) - 3600
MAUVAIS = {
    "autre clé": lambda n: signe(claims(n), AUTRE),
    "clé inconnue": lambda n: signe(claims(n), kid="k2"),
    "sans kid": lambda n: signe(claims(n), kid=None),
    "sans signature": lambda n: signe(claims(n), None, "none"),
    "signé HS256 avec un texte connu": lambda n: signe(claims(n), JWK["n"], "HS256"),
    "algorithme non permis": lambda n: signe(claims(n), alg="PS256"),
    "expiré": lambda n: signe(claims(n, iat=VIEUX, exp=VIEUX + 60)),
    "sans expiration": lambda n: signe(claims(n, exp=None)),
    "du futur": lambda n: signe(claims(n, iat=int(time.time()) + 900)),
    "autre émetteur": lambda n: signe(claims(n, iss="https://pirate.test")),
    "autre appli": lambda n: signe(claims(n, aud="sport")),
    "deux applis sans azp": lambda n: signe(claims(n, aud=[C, "sport"])),
    "autre nonce": lambda n: signe(claims("x")),
    "sans nonce": lambda n: signe(claims(None)),
    "sans sub": lambda n: signe(claims(n, sub=None)),
    "mauvais groupe": lambda n: signe(claims(n, groups=["sport"])),
    "groupe en texte": lambda n: signe(claims(n, groups="anciennes-recettes")),
    "sans groupe": lambda n: signe(claims(n, groups=None)),
    "contenu changé": lambda n: (lambda a, b: ".".join([a[0], b[1], a[2]]))(
        signe(claims(n)).split("."), signe(claims(n, sub="admin")).split(".")),
    "pas un jeton": lambda n: "abc",
    "absent": lambda n: None,
}


@pytest.mark.parametrize("cas", MAUVAIS)
def test_jeton_refuse(cas):
    with pytest.raises(Refus):
        parcours(Service(MAUVAIS[cas]))


@pytest.mark.parametrize("params,essai", [
    ({"state": "x"}, None), ({"state": ""}, None), ({"code": ""}, None), ({"error": "access_denied"}, None),
    ({"iss": "https://pirate.test"}, None), ({"iss": None}, None), (None, {"t": VIEUX}), (None, {"nonce": "x"}),
])
def test_retour_refuse(params, essai):
    with pytest.raises(Refus):
        parcours(Service(lambda n: signe(claims(n))), params, essai)


def test_retour_sans_cookie():
    c = CompteCommun(E, C, "s", "r", transport=httpx.MockTransport(Service()))
    with pytest.raises(Refus):
        asyncio.run(c.terminer({"code": "c", "state": "s"}, None))


@pytest.mark.parametrize("panne", ["arret", 500, 502, 503, 429, 404])
def test_service_en_panne(panne):
    with pytest.raises(Indisponible):
        parcours(Service(panne=panne))


def test_panne_apres_une_premiere_entree():
    s = Service()
    c = CompteCommun(E, C, "s", "r", transport=httpx.MockTransport(s))

    async def deux():
        await c.commencer()
        s.panne = 502
        with pytest.raises(Indisponible):
            await c.commencer()
    asyncio.run(deux())


@pytest.mark.parametrize("meta", [{"issuer": "https://pirate.test"}, {"token_endpoint": "https://pirate.test/token"},
                                  {"jwks_uri": "http://comptes.test/jwks"}])
def test_adresses_detournees(meta):
    with pytest.raises(Refus):
        parcours(Service(meta=meta))


def test_cles_inconnues_ne_font_pas_relire_sans_fin():
    s = Service()
    c = CompteCommun(E, C, "s", "r", transport=httpx.MockTransport(s))

    async def inonder():
        for i in range(20):
            with pytest.raises(Refus):
                await c.fin_de_session(signe(claims("n"), kid=f"faux{i}"))
    asyncio.run(inonder())
    assert s.lectures == 1


def test_fin_de_session():
    c = CompteCommun(E, C, "s", "r", transport=httpx.MockTransport(Service()))
    bon = claims(None, jti="1", events={EVENEMENT_FIN: {}})
    assert asyncio.run(c.fin_de_session(signe(bon))) == "u1"
    for faux in (signe(bon, AUTRE), signe(bon | {"events": {}}), signe(bon | {"nonce": "x"}), signe(claims("n")),
                 signe(bon | {"aud": "sport"}), signe(bon | {"exp": VIEUX}), ""):
        with pytest.raises(Refus):
            asyncio.run(c.fin_de_session(faux))
