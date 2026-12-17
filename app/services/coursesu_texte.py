"""Courses U : normalisation du texte, lecture des badges et des offres du site,
rapprochement texte article ↔ produit. Fonctions pures, sans réseau ni base.
La liste collée se lit dans `coursesu_liste`.

Formes lues sur coursesu.com (serveur MCP magasins-u) :
- badge d'une ligne de commande : « FRANCE Qté : 2 » ;
- offre : « -34% », « 20% EN € » (cagnotté sur la Carte U), « 7 +1 offert »,
  « 2+1 OFFERT », « -80% SUR LE 2ÈME », « -50% SUR LE 3ÈME » ;
- prix au kg / L : `unitPrice = {"value": 1.08, "per": "l"}`, déjà le prix
  promo quand un prix barré (`oldPrice`) est affiché ;
- format : « 6 x 1 L », « 500 g », « x4 · 140 g », « 1.5 L »."""

import re
import unicodedata

# Quantité maximale par produit acceptée par l'outil (set_cart_items).
QUANTITE_MAX = 24

# ── Normalisation et ressemblance ─────────────────────────────────────

_MOTS_VIDES = {
    "de", "du", "des", "la", "le", "les", "l", "d", "au", "aux", "en", "et", "a",
    "pour", "avec", "un", "une", "x", "sur",
}


def normaliser(texte: str) -> str:
    """Minuscules, sans accents ni ponctuation ; « 1/2 » devient « demi »."""
    t = (texte or "").replace("œ", "oe").replace("Œ", "Oe").replace("æ", "ae").replace("Æ", "Ae")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"\b1\s*/\s*2\b", " demi ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def _singulier(mot: str) -> str:
    if len(mot) > 3 and mot[-1] in "sx" and not mot.endswith("ss"):
        return mot[:-1]
    return mot


def mots(texte: str) -> set[str]:
    """Mots significatifs d'un texte (normalisés, au singulier, sans mots vides)."""
    return {_singulier(m) for m in normaliser(texte).split() if m not in _MOTS_VIDES and len(m) > 1}


# Adjectifs ou mots qui précèdent souvent le nom principal : « gros sel »,
# « double concentré », « petits pois » reste « pois ».
_AVANT_NOM = {"gros", "gro", "petit", "grand", "demi", "double", "vieux", "jeune", "bio", "frais",
              "fraiche", "extra", "mini", "beau", "bon", "bonne", "nouveau", "nouvelle", "fin", "fine"}


def nom_principal(article: str) -> set[str]:
    """Mots-clés principaux de l'article : son premier mot significatif hors
    adjectif de tête, plus son complément introduit par « de »
    (« Poivron rouge » → {poivron} ; « Pommes de terre » → {pomme, terre} ;
    « Petits pois » → {poi}). Normalisés et au singulier, comme `mots`."""
    brut = normaliser(article).split()
    for i, m in enumerate(brut):
        if m in _MOTS_VIDES or len(m) <= 1 or m.isdigit():
            continue
        tete = _singulier(m)
        if tete in _AVANT_NOM:
            continue
        cles = {tete}
        if i + 2 < len(brut) and brut[i + 1] in ("de", "d", "du", "des") and len(brut[i + 2]) > 1:
            cles.add(_singulier(brut[i + 2]))
        return cles
    return set()


def ressemblance(article: str, libelle: str) -> float:
    """Part des mots de l'article présents dans le libellé (0 à 1). Nulle si
    un mot-clé principal de l'article manque au libellé : « poivron rouge »
    ne ressemble pas à « Oignon rouge », un adjectif commun ne suffit pas."""
    a = mots(article)
    if not a:
        return 0.0
    m = mots(libelle)
    cles = nom_principal(article)
    if not cles <= m:
        return 0.0
    tete = nom_principal(article.split(" de ")[0]) or cles
    if not tete & tetes_libelle(libelle):
        return 0.0
    return len(a & m) / len(a)


_PREFIXES = {"chou"}
_LIENS = {"de", "d", "du", "des", "a", "au", "aux", "en", "sur", "avec", "pour", "base"}


def tetes_libelle(libelle: str) -> set[str]:
    """Mots qui peuvent être le nom principal d'un libellé : son premier mot
    significatif, et le suivant seulement après une marque en capitales
    (« BONDUELLE Petits pois ») ou « Chou » (« Chou brocoli »). « Purée de
    tomates » et « Sauce tomate » → {puree} / {sauce}."""
    tetes: set[str] = set()
    for brut_mot in re.findall(r"[^\W_]+", libelle or "", re.UNICODE):
        mot = normaliser(brut_mot)
        if not mot or mot in _MOTS_VIDES or len(mot) <= 1 or mot.isdigit() or mot in _LIENS:
            if tetes and mot in _LIENS:
                break
            continue
        sing = _singulier(mot)
        if sing in _AVANT_NOM:
            continue
        tetes.add(sing)
        if len(tetes) >= 2 or not (sing in _PREFIXES or (brut_mot.isupper() and len(brut_mot) > 2)):
            break
    return tetes


def classer_historique(article: str, produits: list[dict], seuil: float = 0.5,
                       limite: int = 5) -> list[dict]:
    """Produits déjà achetés qui ressemblent à l'article (nom principal
    présent dans le libellé), du plus proche au moins proche (à égalité : le
    plus souvent acheté). Chaque produit reçoit une clé `score`. Aucun produit
    ne convient : liste vide, la recherche Courses U prend le relais."""
    notes = []
    for p in produits:
        s = ressemblance(article, f"{p.get('libelle') or ''} {p.get('marque') or ''}")
        if s >= seuil:
            notes.append({**p, "score": round(s, 2)})
    notes.sort(key=lambda p: (-p["score"], -(p.get("frequence") or 0)))
    return notes[:limite]


# ── Badges et offres ─────────────────────────────────────────────────

_QTE_BADGE = re.compile(r"Qt[ée]\s*:\s*(\d+)", re.I)


def qte_badge(badge: str | None) -> int | None:
    """« FRANCE Qté : 3 » → 3 ; None si le badge ne porte pas de quantité."""
    m = _QTE_BADGE.search(badge or "")
    return int(m.group(1)) if m else None


def decode_offre(offer: str | None, badge: str | None = None,
                 promotion: dict | None = None) -> dict | None:
    """Offre affichée → {"libelle", "remise", "carte_u", "immediate"}.

    `remise` : baisse moyenne du prix unitaire (0 à 1) si l'on prend le lot
    proposé. `immediate` : la remise est déjà dans le prix affiché quand un
    prix barré existe (« -34% »). `carte_u` : montant cagnotté, pas déduit en
    caisse. None si rien n'est lisible (pas d'offre, badge sans promo)."""
    texte = " ".join(x for x in (offer, (promotion or {}).get("description")) if x)
    t = normaliser(texte)
    libelle = (offer or (promotion or {}).get("description") or "").strip()
    carte = "carte u" in normaliser(badge or "") or "carte u" in t

    m = re.search(r"(\d{1,2})\s*%\s*en\s*(?:€|eur)", texte, re.I)
    if m:
        return {"libelle": libelle, "remise": int(m.group(1)) / 100, "carte_u": True, "immediate": False}
    m = re.search(r"(\d+)\s*\+\s*(\d+)\s*offerts?", texte, re.I)
    if m:
        n, k = int(m.group(1)), int(m.group(2))
        if n > 0 and k > 0:
            return {"libelle": libelle, "remise": round(k / (n + k), 4), "carte_u": carte, "immediate": False}
    m = re.search(r"(\d{1,3})\s*%?\s*sur le\s*(\d)\s*(?:e|eme|ieme)\b", t + " ")
    if m:
        pct, rang = int(m.group(1)), int(m.group(2))
        if 0 < pct <= 100 and rang >= 2:
            return {"libelle": libelle, "remise": round(pct / 100 / rang, 4), "carte_u": carte, "immediate": False}
    m = re.search(r"-\s*(\d{1,2})\s*%", texte)
    if m:
        return {"libelle": libelle, "remise": int(m.group(1)) / 100, "carte_u": carte, "immediate": True}
    if libelle:
        return {"libelle": libelle, "remise": 0.0, "carte_u": carte, "immediate": False}
    return None


def en_promo(produit: dict) -> bool:
    """Le produit affiche une promotion (prix barré, offre ou opération)."""
    return bool(produit.get("oldPrice") or produit.get("offer") or produit.get("promotion"))


def prix_unitaire_effectif(produit: dict) -> tuple[float, str] | None:
    """Prix au kg / L / pièce une fois l'offre décodée appliquée.

    Une remise immédiate (« -34% ») est déjà dans `unitPrice` quand le prix
    barré est affiché : elle n'est pas appliquée une seconde fois."""
    up = produit.get("unitPrice") or {}
    valeur, per = up.get("value"), (up.get("per") or "").lower()
    if not isinstance(valeur, (int, float)) or valeur <= 0 or not per:
        return None
    offre = decode_offre(produit.get("offer"), produit.get("badge"), produit.get("promotion"))
    remise = 0.0
    if offre and not (offre["immediate"] and produit.get("oldPrice")):
        remise = offre["remise"]
    return round(valeur * (1 - remise), 4), per


# ── Formats ──────────────────────────────────────────────────────────

_FACTEURS = {"kg": (1, "kg"), "g": (0.001, "kg"), "gr": (0.001, "kg"), "l": (1, "l"),
             "cl": (0.01, "l"), "ml": (0.001, "l"), "dl": (0.1, "l")}
_FORMAT = re.compile(r"(?:(\d+)\s*x\s*)?(\d+(?:[.,]\d+)?)\s*(kg|g|gr|l|cl|ml|dl)\b", re.I)


def quantite_format(texte: str | None) -> tuple[float, str] | None:
    """« 6 x 1 L » → (6.0, "l") ; « 500 g » → (0.5, "kg") ; None si illisible."""
    m = _FORMAT.search(texte or "")
    if not m:
        return None
    nb = int(m.group(1)) if m.group(1) else 1
    valeur = float(m.group(2).replace(",", "."))
    facteur, base = _FACTEURS[m.group(3).lower()]
    return round(nb * valeur * facteur, 4), base


def format_proche(a: dict, b: dict, ecart: float = 2.0) -> bool:
    """Formats comparables : même unité et quantités à un facteur `ecart` près.
    Un format illisible d'un côté ne bloque pas (on garde le prix au kg / L)."""
    fa = quantite_format(a.get("package") or a.get("format") or a.get("name") or a.get("libelle"))
    fb = quantite_format(b.get("package") or b.get("format") or b.get("name") or b.get("libelle"))
    if not fa or not fb:
        return True
    if fa[1] != fb[1] or fa[0] <= 0 or fb[0] <= 0:
        return False
    return max(fa[0], fb[0]) / min(fa[0], fb[0]) <= ecart


def categorie_fine(rayon: str | None) -> str:
    """Dernier niveau du rayon (« … > Laits > Laits demi-écrémés »)."""
    return normaliser((rayon or "").split(">")[-1])


def promo_plus_interessante(choisi: dict, candidats: list[dict], gain_min: float = 0.15) -> dict | None:
    """Équivalent en promotion au moins `gain_min` moins cher au kg / L que le
    produit choisi : même catégorie fine, même unité de prix, format proche.
    Renvoie le meilleur, avec `gain` (0 à 1) et `offre` décodée ; None sinon."""
    ref = prix_unitaire_effectif(choisi)
    cat = categorie_fine(choisi.get("aisle"))
    if not ref or not cat:
        return None
    meilleur, meilleur_prix = None, ref[0] * (1 - gain_min)
    for c in candidats:
        if c.get("pid") == choisi.get("pid") or not en_promo(c):
            continue
        if categorie_fine(c.get("aisle")) != cat or not format_proche(choisi, c):
            continue
        eff = prix_unitaire_effectif(c)
        if not eff or eff[1] != ref[1] or eff[0] > meilleur_prix:
            continue
        meilleur, meilleur_prix = c, eff[0]
    if meilleur is None:
        return None
    return {
        **meilleur,
        "gain": round(1 - meilleur_prix / ref[0], 3),
        "prix_effectif": meilleur_prix,
        "offre": decode_offre(meilleur.get("offer"), meilleur.get("badge"), meilleur.get("promotion")),
    }
