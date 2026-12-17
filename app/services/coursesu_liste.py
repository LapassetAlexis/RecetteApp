"""Courses U : lecture de la liste collée (titres, repas, quantités « nom
(quantité unité) »), conversion du besoin en nombre de produits selon le
conditionnement, et tri des produits par prix unitaire. Fonctions pures."""

import math
import re
import unicodedata

from app.services.coursesu_texte import QUANTITE_MAX, _singulier, normaliser, quantite_format

_PUCE = re.compile(r"^\s*(?:[-*•·]|\[\s?[xX ]?\s?\]|\d+[.)])\s+")
_UNITES_MESURE = r"(?:kg|g|gr|grammes?|l|litres?|cl|ml|dl)"
_QTE_DEBUT = re.compile(rf"^(\d{{1,2}})\s*(?:x|×|\*)?\s+(?!{_UNITES_MESURE}\b)(.+)$", re.I)
_QTE_FIN = re.compile(r"^(.+?)\s*[x×*]\s*(\d{1,2})\s*$", re.I)
# « Brocolis (150 g) », « Carotte (6) », « Concentré de tomates (2 boîte) »
_QTE_PARENTHESE = re.compile(r"^(.+?)\s*\(\s*(\d+(?:[.,]\d+)?)\s*([^\d()]*?)\s*\)\s*$")
# Titre de rayon encadré de tirets : « — Fruits & légumes — », « -- Épicerie -- »
_TITRE_TIRETS = re.compile(r"^\s*[-—–=_*#]{1,}\s*(.*?)\s*[-—–=_*#]{1,}\s*$")
# Repas : « Soupe (dimanche soir) », « Restes (lundi midi) »
_MOTS_REPAS = {"lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche",
               "midi", "soir", "matin", "dejeuner", "diner", "souper", "gouter", "brunch"}

# Unités lues entre parenthèses → (base, facteur). Base « kg » / « l » : mesure ;
# « piece » : nombre de pièces ; « cond » : nombre de conditionnements (boîtes…).
_UNITES = {
    "": ("piece", 1), "p": ("piece", 1), "pc": ("piece", 1), "pce": ("piece", 1), "piece": ("piece", 1),
    "u": ("piece", 1), "unite": ("piece", 1),
    "g": ("kg", 0.001), "gr": ("kg", 0.001), "gramme": ("kg", 0.001), "kg": ("kg", 1), "kilo": ("kg", 1),
    "mg": ("kg", 0.000001),
    "ml": ("l", 0.001), "cl": ("l", 0.01), "dl": ("l", 0.1), "l": ("l", 1), "litre": ("l", 1),
}
_CONDITIONNEMENTS = {"boite", "sachet", "paquet", "pot", "bouteille", "brique", "conserve", "barquette",
                     "filet", "botte", "bocal", "canette", "lot", "rouleau", "pack", "tube", "flacon",
                     "boc", "sac", "bte", "pqt", "bt"}


def _cle_unite(unite: str) -> str:
    u = normaliser(unite).replace(" ", "")
    return _singulier(u) if len(u) > 3 else u


def lire_besoin(nombre: float, unite: str) -> dict:
    """(6, "") → 6 pièces ; (150, "g") → 0,15 kg ; (2, "boîte") → 2 conditionnements ;
    autre unité (« tranches », « c. à soupe ») → gardée telle quelle, non convertie."""
    u = _cle_unite(unite)
    libelle = f"{_nombre_fr(nombre)} {unite}".strip()
    if u in _UNITES:
        base, facteur = _UNITES[u]
        return {"valeur": round(nombre * facteur, 6), "unite": base, "libelle": libelle}
    if u in _CONDITIONNEMENTS:
        return {"valeur": nombre, "unite": "cond", "libelle": libelle}
    return {"valeur": nombre, "unite": "autre", "libelle": libelle}


def _est_titre(brute: str, ligne: str, puce: bool) -> str | None:
    """Titre de section → son texte (sans décor) ; None pour une ligne d'article."""
    m = _TITRE_TIRETS.match(brute)
    if m and m.group(1) and re.search(r"[^\W\d_]", m.group(1)):
        return m.group(1)
    if ligne.endswith(":"):
        return ligne.rstrip(": ").strip()
    if re.match(r"^\s*#+\s", brute):
        return ligne.lstrip("# ").strip()
    premier = ligne[:1]
    if not puce and premier and unicodedata.category(premier) in ("So", "Sk", "Cs"):  # emoji de titre
        return ligne.lstrip(premier).strip(" :\ufe0f")
    return None


def _est_repas(ligne: str) -> bool:
    m = re.search(r"\(([^()]*)\)\s*$", ligne)
    return bool(m and set(normaliser(m.group(1)).split()) & _MOTS_REPAS)


def analyser_liste(texte: str) -> dict:
    """Liste collée → {"articles", "repas", "ignorees"}.

    - titres ignorés (« — Fruits & légumes — », « 📝 Repas libres … : ») : un
      titre de rayon devient le `rayon` des articles qui suivent ;
    - sous un titre « Repas … », jusqu'à une ligne vide ou au titre suivant, et
      pour toute ligne « Soupe (dimanche soir) » : repas sans liste
      d'ingrédients, jamais rapprochés d'un produit ;
    - article : {"article", "quantite", "besoin", "texte", "rayon"}. `besoin`
      vient de « nom (quantité unité) » ; `quantite` est le nombre par défaut
      (pièces ou conditionnements ; 1 pour un poids), recalculé plus tard
      selon le produit choisi. Quantité aussi en début (« 2 lait », « 2x
      lait ») ou en fin (« lait x2 »). Un nombre suivi d'une unité en début
      (« 500 g de farine ») fait partie de l'article. Les doublons (même
      article normalisé) sont fusionnés."""
    articles: list[dict] = []
    repas: list[str] = []
    ignorees: list[str] = []
    index: dict[str, dict] = {}
    rayon: str | None = None
    section_repas = False
    for brute in (texte or "").splitlines():
        if not brute.strip():
            section_repas = False
            continue
        ligne = _PUCE.sub("", brute).strip()
        titre = _est_titre(brute.strip(), ligne, bool(_PUCE.match(brute)))
        if titre is not None:
            ignorees.append(brute.strip())
            section_repas = "repas" in normaliser(titre).split()
            if not section_repas:
                rayon = titre or rayon
            continue
        if section_repas or _est_repas(ligne):
            repas.append(ligne)
            continue
        quantite, besoin, origine = 1, None, ligne
        m = _QTE_PARENTHESE.match(ligne)
        if m:
            nombre = float(m.group(2).replace(",", "."))
            if nombre > 0:
                besoin = lire_besoin(nombre, m.group(3))
                ligne = m.group(1).strip()
        else:
            m = _QTE_DEBUT.match(ligne)
            if m and int(m.group(1)) <= QUANTITE_MAX:
                besoin = lire_besoin(int(m.group(1)), "")
                ligne = m.group(2).strip()
            else:
                m = _QTE_FIN.match(ligne)
                if m and int(m.group(2)) <= QUANTITE_MAX:
                    besoin = lire_besoin(int(m.group(2)), "")
                    ligne = m.group(1).strip()
        if besoin and besoin["unite"] in ("piece", "cond"):
            quantite = max(1, min(math.ceil(besoin["valeur"] - 1e-9), QUANTITE_MAX))
        cle = normaliser(ligne)
        if not cle:
            continue
        if cle in index:
            a = index[cle]
            a["quantite"] = min(a["quantite"] + quantite, QUANTITE_MAX)
            if a["besoin"] and besoin and a["besoin"]["unite"] == besoin["unite"]:
                v = round(a["besoin"]["valeur"] + besoin["valeur"], 6)
                a["besoin"] = {**a["besoin"], "valeur": v,
                               "libelle": f"{a['besoin']['libelle']} + {besoin['libelle']}"}
            elif besoin and not a["besoin"]:
                a["besoin"] = besoin
            continue
        index[cle] = {"article": ligne, "quantite": quantite, "besoin": besoin,
                      "texte": origine,
                      "rayon": rayon}
        articles.append(index[cle])
    return {"articles": articles, "repas": repas, "ignorees": ignorees}


def parse_liste(texte: str) -> list[dict]:
    """Articles de la liste collée (voir `analyser_liste`)."""
    return analyser_liste(texte)["articles"]


def lire_ligne(texte: str) -> dict | None:
    """Une seule ligne d'article (texte d'origine) → article, ou None."""
    a = analyser_liste(texte or "")["articles"]
    return a[0] if a else None


# ── Conversion du besoin en nombre de produits ───────────────────────

# Poids moyen d'une pièce (kg) des fruits et légumes courants, au singulier
# normalisé. Sert à passer de « 6 carottes » à un poids, et d'un poids à un
# nombre de pièces pour un produit vendu au poids.
POIDS_PIECE = {
    "carotte": 0.15, "courgette": 0.25, "navet": 0.15, "oignon": 0.1, "oignon rouge": 0.1,
    "echalote": 0.03, "poivron": 0.2, "tomate": 0.12, "tomate cerise": 0.015, "brocoli": 0.5,
    "chou brocoli": 0.5, "chou fleur": 1.0, "chou": 1.0, "chou rouge": 1.0, "pomme de terre": 0.15,
    "patate douce": 0.3, "pomme": 0.15, "poire": 0.15, "banane": 0.15, "orange": 0.2, "citron": 0.1,
    "citron vert": 0.07, "pamplemousse": 0.35, "clementine": 0.08, "mandarine": 0.08, "kiwi": 0.08,
    "avocat": 0.2, "aubergine": 0.3, "concombre": 0.35, "poireau": 0.2, "ail": 0.05, "tete ail": 0.05,
    "betterave": 0.2, "celeri rave": 0.8, "celeri": 0.5, "fenouil": 0.25, "salade": 0.3, "laitue": 0.3,
    "batavia": 0.3, "endive": 0.12, "champignon": 0.02, "panais": 0.15, "potiron": 1.5, "courge": 1.2,
    "butternut": 1.0, "potimarron": 1.0, "radis": 0.01, "mangue": 0.35, "ananas": 1.2, "melon": 1.0,
    "pasteque": 3.0, "peche": 0.15, "nectarine": 0.15, "abricot": 0.05, "prune": 0.04,
    "artichaut": 0.3, "patisson": 0.4,
}

_PAR_PIECE = {"piece", "pce", "pc", "u", "unite", "unit", "each", "ea"}


def _nombre_fr(v: float, decimales: int = 2) -> str:
    texte = f"{v:.{decimales}f}"
    if "." in texte:
        texte = texte.rstrip("0").rstrip(".")
    return texte.replace(".", ",")


def _mesure(v: float, base: str) -> str:
    """0.9, "kg" → « 0,9 kg » ; 0.15, "kg" → « 150 g » ; 0.5, "l" → « 50 cl »."""
    if base == "kg":
        return f"{_nombre_fr(v)} kg" if v >= 1 else f"{_nombre_fr(v * 1000, 0)} g"
    return f"{_nombre_fr(v)} L" if v >= 1 else f"{_nombre_fr(v * 100, 1)} cl"


def poids_piece(article: str) -> tuple[str, float] | None:
    """Article dont le nom commence par un fruit ou légume connu → (nom, poids
    en kg d'une pièce). « Concentré de tomates » ne compte pas (nom principal
    « concentré »)."""
    def cle(t):
        return " ".join(_singulier(m) for m in normaliser(t).split() if m not in ("de", "d", "du", "des"))
    norm = cle(article)
    meilleur = None
    for nom, poids in POIDS_PIECE.items():
        k = cle(nom)
        if norm == k or norm.startswith(k + " "):
            if meilleur is None or len(nom) > len(meilleur[0]):
                meilleur = (nom, poids)
    return meilleur


def conditionnement(produit: dict) -> dict:
    """Ce qu'est une unité du produit au panier.

    {"mesure": (valeur, "kg" | "l") ou None, "au_poids": bool, "a_la_piece": bool}
    - mesure : lue dans le format ou le libellé (« Sachet 2kg »), sinon déduite
      du prix et du prix au kg / L (1,75 € à 3,49 €/kg → 0,5 kg) ;
    - au_poids : prix au kg sans prix unitaire (pesé en caisse) ;
    - a_la_piece : prix affiché « à la pièce »."""
    up = produit.get("unitPrice") or produit.get("prix_unite") or {}
    per = str(up.get("per") or "").lower().strip(". ")
    valeur = up.get("value")
    prix = produit.get("price", produit.get("prix"))
    mesure = None
    for champ in ("package", "format", "name", "libelle"):
        mesure = quantite_format(produit.get(champ))
        if mesure:
            break
    if not mesure and per in ("kg", "l") and isinstance(prix, (int, float)) and isinstance(valeur, (int, float)) \
            and prix > 0 and valeur > 0:
        mesure = (round(prix / valeur, 2), per)
    au_poids = per == "kg" and not isinstance(prix, (int, float)) and not mesure
    return {"mesure": mesure, "au_poids": au_poids, "a_la_piece": per in _PAR_PIECE}


def _borne(n: float) -> int:
    return max(1, min(math.ceil(n - 1e-6), QUANTITE_MAX))


def convertir_quantite(article: str, besoin: dict | None, produit: dict | None,
                       defaut: int = 1) -> dict:
    """Besoin de la liste → nombre d'unités du produit à mettre au panier.

    Renvoie {"quantite": int, "detail": str} ; `detail` explique le calcul
    (« 6 carottes ≈ 900 g → 1 × 2 kg ») pour qu'on puisse corriger. Arrondi au
    supérieur, entre 1 et 24."""
    if not besoin or not produit:
        return {"quantite": max(1, min(defaut, QUANTITE_MAX)), "detail": ""}
    n, unite = besoin["valeur"], besoin["unite"]
    cond = conditionnement(produit)
    mesure, piece = cond["mesure"], poids_piece(article)
    if unite == "cond":
        q = _borne(n)
        return {"quantite": q, "detail": f"{besoin['libelle']} → {q}"}
    if unite == "autre":
        return {"quantite": 1, "detail": f"« {besoin['libelle']} » non converti : 1, à ajuster"}
    if unite == "piece":
        nom = article.strip().lower()
        if piece and mesure and mesure[1] == "kg" and not cond["a_la_piece"]:
            total = n * piece[1]
            q = _borne(total / mesure[0])
            return {"quantite": q, "detail": f"{_nombre_fr(n)} {nom} ≈ {_mesure(total, 'kg')} → "
                                            f"{q} × {_mesure(mesure[0], 'kg')}"}
        q = _borne(n)
        if cond["au_poids"]:
            return {"quantite": q, "detail": f"{_nombre_fr(n)} {nom} : {q} pièce(s), au poids"}
        return {"quantite": q, "detail": f"{_nombre_fr(n)} → {q}" if q != round(n) else ""}
    # Besoin en poids ou en volume
    if mesure and mesure[1] == unite:
        q = _borne(n / mesure[0])
        return {"quantite": q, "detail": f"{_mesure(n, unite)} → {q} × {_mesure(mesure[0], unite)}"}
    if unite == "kg" and piece and (cond["au_poids"] or cond["a_la_piece"] or not mesure):
        q = _borne(n / piece[1])
        return {"quantite": q, "detail": f"{_mesure(n, 'kg')} ≈ {q} {piece[0]} "
                                        f"(≈ {_mesure(piece[1], 'kg')} pièce)"}
    return {"quantite": 1, "detail": f"{besoin['libelle']} : contenance du produit inconnue, 1 à ajuster"}


# ── Tri par prix unitaire ────────────────────────────────────────────

def prix_comparable(p: dict) -> tuple[float, str] | None:
    """Prix au kg / L (ou à la pièce) d'une fiche affichée (`_vue`) ou d'un
    produit du site : prix promo décodé d'abord, sinon prix au kg / L
    affiché, sinon prix ÷ contenance lue dans le format."""
    for cle in ("prix_effectif", "prix_unite", "unitPrice"):
        pu = p.get(cle) or {}
        v, per = pu.get("value"), str(pu.get("per") or "").lower()
        if isinstance(v, (int, float)) and v > 0 and per:
            return float(v), ("piece" if per in _PAR_PIECE else per)
    prix = p.get("prix", p.get("price"))
    mesure = conditionnement(p)["mesure"]
    if isinstance(prix, (int, float)) and prix > 0 and mesure and mesure[0] > 0:
        return round(prix / mesure[0], 4), mesure[1]
    return None


def trier_par_prix(produits: list[dict]) -> list[dict]:
    """Du moins cher au plus cher au kg / L, puis à la pièce, puis sans prix
    unitaire. Tri stable : l'ordre d'origine départage."""
    def cle(p):
        pc = prix_comparable(p)
        if not pc:
            return (2, 0.0)
        return (0 if pc[1] in ("kg", "l") else 1, pc[0])
    return sorted(produits, key=cle)
