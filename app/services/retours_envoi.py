"""Envoi des retours au service commun (contrat v1), côté serveur de l'appli. Python 3.10 ou plus, aucune dépendance.

Le retour est d'abord écrit sur le disque de l'appli : si le service est arrêté, il part plus tard, tout seul.
La clé ne va ni dans les journaux, ni dans les erreurs, ni vers le téléphone.
`deposer` attend le réseau : depuis FastAPI, l'appeler par `await asyncio.to_thread(retours.deposer, ...)`.
"""
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

TEXTE_MAX = 2000
PHOTOS_MAX = 4
PHOTO_MAX = 1024 * 1024
CORPS_MAX = 6 * 1024 * 1024
FILE_MAX = 50  # retours en attente au plus (chacun pèse 6 Mo au pire)
ATTENTES = (60, 120, 300, 900, 1800, 3600)
DEFINITIFS = (400, 409, 413, 415)  # renvoyer la même chose ne servirait à rien
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_PHOTO = re.compile(r"data:image/(png|jpeg);base64,(?=[A-Za-z0-9+/])")
_journal = logging.getLogger("retours")


class RetourRefuse(Exception):
    """Rien n'est gardé : `statut` HTTP à répondre et message à montrer."""

    def __init__(self, statut: int, message: str):
        super().__init__(message)
        self.statut = statut


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # la clé ne suit jamais une redirection


def _longueur(texte: str) -> int:
    """Longueur comptée comme dans le navigateur (un emoji compte pour deux)."""
    return len(texte.encode("utf-16-le", "surrogatepass")) // 2


def verifier(b) -> dict:
    """Vérifié ici aussi : la personne apprend tout de suite un refus, même quand le service est arrêté."""
    if not isinstance(b, dict):
        raise RetourRefuse(400, "Retour invalide")
    ident = str(b.get("id") or "").lower()
    if not _UUID.fullmatch(ident):
        raise RetourRefuse(400, "Retour invalide (identifiant)")
    texte = b.get("texte")
    if not isinstance(texte, str) or not texte.strip():
        raise RetourRefuse(400, "Écris ton retour avant d’envoyer")
    if _longueur(texte) > TEXTE_MAX:
        raise RetourRefuse(400, f"Retour trop long ({TEXTE_MAX} caractères au plus)")
    photos = b.get("photos") or []
    if not isinstance(photos, list) or len(photos) > PHOTOS_MAX:
        raise RetourRefuse(400, f"{PHOTOS_MAX} images au plus")
    for p in photos:
        m = _PHOTO.match(p) if isinstance(p, str) else None
        if not m or not p.startswith("iVBO" if m[1] == "png" else "/9j", m.end()):
            raise RetourRefuse(415, "Photo invalide (JPEG ou PNG attendu)")
        if len(p) - m.end() > -(-PHOTO_MAX // 3) * 4:
            raise RetourRefuse(413, "Photo trop lourde (1 Mo au plus)")

    def court(cle, maxi):
        v = b.get(cle)
        return v.strip()[:maxi] if isinstance(v, str) and v.strip() else None

    return {"id": ident, "texte": texte, "photos": photos, "ecran": court("ecran", 120) or "?",
            "ecrit_le": court("ecrit_le", 40), "version": court("version", 40)}


class Retours:
    """url : http://retours:8000 ; dossier : dans le volume de l'appli."""

    def __init__(self, url: str, cle: str, appli: str, version: str, dossier, delai: float = 3.0):
        self.actif = bool(url and cle)
        self._adresse = url.rstrip("/") + "/v1/retours" if self.actif else ""
        self._cle, self._appli, self._version = cle, appli, version
        self._dossier, self._delai = Path(dossier), delai
        self._panne = float("-inf")
        self._reveil, self._ferme = threading.Event(), False
        self._reseau = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SansRedirection)
        if self.actif:
            threading.Thread(target=self._boucle, name="retours", daemon=True).start()

    def _lister(self, refuses=False):
        try:
            return sorted(f for f in self._dossier.glob("*.json") if refuses or not f.name.endswith(".refuse.json"))
        except OSError:
            return []

    def _envoyer(self, corps: bytes, delai: float):
        """« recu », « attendre », ou le message d'un refus définitif sous la forme (« refuse », message)."""
        req = urllib.request.Request(self._adresse, data=corps, method="POST", headers={
            "Content-Type": "application/json", "Authorization": f"Bearer {self._cle}"})
        try:
            try:
                with self._reseau.open(req, timeout=delai) as r:
                    statut, brut = r.status, r.read(65536)
            except urllib.error.HTTPError as e:
                with e:
                    statut, brut = e.code, e.read(65536)
            try:
                j = json.loads(brut)
            except ValueError:
                j = None
            if statut in (200, 201) and isinstance(j, dict) and j.get("ok") is True:
                self._panne = float("-inf")
                return "recu"
            if statut in DEFINITIFS and isinstance(j, dict):
                return "refuse", str(j.get("message") or "Retour refusé")
            _journal.warning("retours : service indisponible (%s), le retour attend", statut)
        except Exception as e:  # réseau, délai, réponse coupée : jamais une erreur pour l'appli
            _journal.warning("retours : service injoignable (%s), le retour attend", type(e).__name__)
        self._panne = time.monotonic()
        return "attendre"

    def vider(self) -> bool:
        """Envoie ce qui attend. Faux si le service ne répond toujours pas."""
        for f in self._lister():
            try:
                corps = f.read_bytes()
            except OSError:
                continue  # parti entre-temps
            r = self._envoyer(corps, 15)
            if r == "attendre":
                return False
            if r == "recu":
                f.unlink(missing_ok=True)
                _journal.info("retours : un retour en attente est parti")
            else:
                f.rename(f.with_name(f.stem + ".refuse.json"))
                _journal.warning("retours : le service a refusé %s ; il reste dans le dossier, à relire", f.name)
        return True

    def _boucle(self):
        rang, attente = 0, 5.0  # au démarrage : ce qui attendait déjà
        while not self._ferme:
            self._reveil.wait(attente)
            self._reveil.clear()
            if self._ferme:
                return
            try:
                fini = self.vider()
            except Exception as e:
                _journal.warning("retours : file illisible (%s)", type(e).__name__)
                fini = False
            rang = 0 if fini else rang + 1
            attente = None if fini else ATTENTES[min(rang, len(ATTENTES)) - 1]

    def deposer(self, b, profil: str | None = None, appareil: str | None = None) -> str:
        """Rend « recu » ou « garde » ; lève RetourRefuse si rien n'est gardé."""
        if not self.actif:
            raise RetourRefuse(503, "Les retours ne sont pas réglés sur ce serveur")
        v = verifier(b)
        v.update(appli=self._appli, version=v["version"] or self._version, profil=profil, appareil=appareil)
        corps = json.dumps(v).encode()
        f = self._dossier / f"{v['id']}.json"
        try:
            self._dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not f.exists():
                if len(self._lister(refuses=True)) >= FILE_MAX:
                    raise RetourRefuse(503, "Trop de retours attendent déjà")
                tmp = f.with_name(f"{v['id']}.{threading.get_ident()}.tmp")
                with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as s:
                    s.write(corps)
                    s.flush()
                    os.fsync(s.fileno())
                os.replace(tmp, f)
        except OSError as e:
            _journal.warning("retours : écriture impossible (%s)", type(e).__name__)
            raise RetourRefuse(503, "Le serveur n’a pas pu garder ce retour") from None
        # Service en panne il y a moins d'une minute : on ne fait pas attendre la personne
        if time.monotonic() - self._panne < 60:
            return "garde"
        r = self._envoyer(corps, self._delai)
        if r == "attendre":
            self._reveil.set()
            return "garde"
        f.unlink(missing_ok=True)
        if r != "recu":
            raise RetourRefuse(400, r[1])
        if self._lister():
            self._reveil.set()
        return "recu"

    def fermer(self):
        self._ferme = True
        self._reveil.set()
