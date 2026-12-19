"""Nettoyage des étapes d'une recette (logique pure, sans réseau).

Les étapes vivent dans le corps de la page Notion (paragraphes et items de
liste numérotée). Des lignes qui ne sont pas des étapes s'y glissent : titres
de section (« Préparation », « Ingrédients : »), repères « Étape 1 »,
numéros recopiés (« 1. Couper… »), lignes d'ingrédients, informations
(« Pour 4 personnes », « Cuisson : 10 min ») et doublons laissés par une
ré-écriture.

`nettoyer` décrit ce qu'il faut retirer ou réécrire ligne par ligne, sans
jamais supprimer une vraie instruction :

- titre de section générique, repère d'étape vide, info de recette, ligne
  d'ingrédient sous un titre « Ingrédients », doublon d'une suite d'étapes :
  retirés ;
- numéro, puce ou mise en forme Markdown en tête : retirés du texte ;
- titre de sous-partie (« Pour la sauce : », « Marinade : ») : fusionné en
  préfixe de l'étape qui suit (« Marinade : Mélanger… »), le modèle ne
  connaissant pas de groupes d'étapes ;
- tout cas ambigu est gardé tel quel et signalé dans `doutes`.

Les titres Notion (blocs heading_*) ne sont jamais modifiés : ils donnent le
contexte (section Ingrédients, sous-partie affichée en préfixe).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass
class Ligne:
    """Une ligne lue dans le corps de la recette. `titre` : bloc heading
    Notion (contexte seulement, jamais modifié ni supprimé)."""
    texte: str
    titre: bool = False
    id: str = ""


@dataclass
class Nettoyage:
    """Résultat : `etapes` à afficher ; `supprimees` (index, texte, raison) et
    `modifiees` (index, avant, après) portent sur les lignes non-titres de
    l'entrée ; `doutes` liste ce qui mérite un œil humain."""
    etapes: list[str] = field(default_factory=list)
    supprimees: list[tuple[int, str, str]] = field(default_factory=list)
    modifiees: list[tuple[int, str, str]] = field(default_factory=list)
    doutes: list[str] = field(default_factory=list)
    # Index (dans l'entrée) de la ligne source de chaque étape affichée.
    sources: list[int] = field(default_factory=list)

    @property
    def change(self) -> bool:
        return bool(self.supprimees or self.modifiees)


# ── Normalisation ────────────────────────────────────────────────────────


def _sans_accents(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("œ", "oe").replace("Œ", "OE"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _cle(s: str) -> str:
    """Forme de comparaison : minuscule, sans accents ni ponctuation finale."""
    s = _sans_accents(s).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _mots(s: str) -> int:
    return len(re.findall(r"[\wÀ-ÿ'’]+", s))


# Puce ou tiret en tête (« - », « • », « * », « – »).
_PUCE = re.compile(r"^\s*[-•*–·▪◦]\s+")
# Numéro d'étape en tête : « Étape 2 : », « ETAPE 2 - », « Step 2. », « 2. »,
# « 2) », « 2 - ». Le point/parenthèse doit être suivi d'un espace (« 1.5 kg »
# et « 1/2 oignon » ne sont pas des numéros).
_NUMERO = re.compile(
    r"^\s*(?:(?:[ée]tape|step)\s*n?°?\s*\d{1,2}\b\s*[:.)\-–]?\s*"
    r"|\d{1,2}\s*[.)](?=\s|$)\s*"
    r"|\d{1,2}\s+[-–]\s+)",
    re.IGNORECASE,
)
_MD_TITRE = re.compile(r"^\s*#{1,6}\s+(.*)$")
_GRAS = re.compile(r"^\s*(?:\*\*|__)(.+?)(?:\*\*|__)\s*(:?)\s*$")

# Titres de section génériques (forme `_cle`, sans « : » final).
_TITRE_INGREDIENTS = re.compile(
    r"^(?:les |liste des )?ingredients?(?: necessaires?)?"
    r"(?: (?:pour|\d).{0,40})?$"
)
_TITRE_PREPARATION = re.compile(
    r"^(?:la |les )?(?:preparation|preparations|instructions?|etapes?|recette|realisation|methode"
    r"|deroule|deroulement|procedure|mode operatoire|directions|steps|method|marche a suivre)"
    r"(?: de (?:la |cette )?(?:recette|preparation))?(?: de cuisson)?$"
)

# Informations de recette qui ne sont pas des étapes (forme `_cle`).
_INFOS = [
    re.compile(r"^pour \d+ (?:personnes?|pers|parts?|portions?|couverts?)(?: environ)?$"),
    re.compile(r"^(?:temps (?:de |total )?)?(?:preparation|cuisson|repos|marinade|total|attente)"
               r" \d+ ?(?:min|mins|minutes?|mn|h|heures?)(?: \d+ ?(?:min|mins|minutes?|mn)?)?$"),
    re.compile(r"^temps total \d+ ?(?:min|mins|minutes?|mn|h|heures?)(?: \d+)?$"),
    re.compile(r"^(?:portions?|parts|nombre de (?:parts|personnes)|personnes) \d+$"),
    re.compile(r"^(?:difficulte|niveau) (?:tres )?(?:facile|moyen(?:ne)?|difficile)$"),
    re.compile(r"^cout (?:bon marche|moyen|eleve|assez cher|cher|abordable)$"),
]

# Ligne qui ressemble à un ingrédient : quantité en tête, courte, sans
# ponctuation de phrase.
_QTE = re.compile(r"^\s*(?:\d+(?:[.,/]\d+)?|[½¼¾⅓⅔]|une?|quelques)\s", re.IGNORECASE)

_VERBE = re.compile(r"(?:ez|er|ir|re)$", re.IGNORECASE)


def _deco(texte: str) -> tuple[str, bool]:
    """Retire puce, numéro et Markdown de tête. Renvoie (texte, titre_markdown)."""
    t = texte.strip()
    md = False
    m = _MD_TITRE.match(t)
    if m:
        t, md = m.group(1).strip(), True
    m = _GRAS.match(t)
    if m:
        t, md = (m.group(1).strip() + (" :" if m.group(2) else "")), True
    t = _PUCE.sub("", t)
    t = _NUMERO.sub("", t, count=1).strip()
    return t, md


def est_titre_generique(texte: str) -> str:
    """« ing » pour un titre « Ingrédients… », « prep » pour « Préparation »,
    « Étapes », « Instructions »… ; « » sinon. Les emojis de tête comptent pas."""
    t = _deco(texte)[0]
    if t.endswith(":"):
        t = t[:-1]
    c = _cle(t)
    if not c or _mots(t) > 8:
        return ""
    if _TITRE_INGREDIENTS.match(c):
        return "ing"
    if _TITRE_PREPARATION.match(c):
        return "prep"
    return ""


def _est_info(texte: str) -> bool:
    c = _cle(texte)
    return any(r.match(c) for r in _INFOS)


def _est_sous_partie(texte: str, markdown: bool) -> bool:
    """Titre de sous-partie (« Pour la sauce : », « Marinade : », « ## Sauce »)."""
    t = texte.strip()
    corps = t[:-1].strip() if t.endswith(":") else t
    if not corps or re.search(r"[.!?;,:]", corps) or _mots(corps) > 6:
        return False
    if markdown:
        return True
    premier = corps.split()[0]
    if t.endswith(":") and _mots(corps) <= 5 and not _VERBE.search(premier):
        return True
    return bool(re.match(r"(?i)^pour (?:la|le|les|l['’]|un|une) ", corps)) and _mots(corps) <= 5


def _ligne_de_liste(texte: str) -> bool:
    """Ligne courte de liste d'ingrédients : quantité en tête, ou au plus
    8 mots sans ponctuation de phrase et sans verbe à l'impératif en tête."""
    t = texte.strip()
    if ressemble_ingredient(t):
        return True
    if re.search(r"[.!?]$", t) or _mots(t) > 8 or len(t) > 80:
        return False
    return not re.match(r"(?i)^[\wÀ-ÿ]+ez\b", t)


def ressemble_ingredient(texte: str) -> bool:
    t = texte.strip()
    return bool(_QTE.match(t)) and _mots(t) <= 8 and not re.search(r"[.!?]$", t)


# ── Nettoyage ────────────────────────────────────────────────────────────


def nettoyer(lignes: list[Ligne | str], ingredients: list[str] | None = None) -> Nettoyage:
    """Nettoie une liste de lignes d'étapes (cf. docstring du module).

    `ingredients` : lignes d'ingrédients connues de la recette ; une étape
    identique à l'une d'elles est retirée. None = inconnues (aucune
    vérification). Liste vide = la recette n'a aucun ingrédient enregistré :
    retirer une ligne d'ingrédient devient alors un doute (seule copie)."""
    entree = [lg if isinstance(lg, Ligne) else Ligne(str(lg)) for lg in lignes]
    res = Nettoyage()
    connus = {_cle(_deco(i)[0]) for i in (ingredients or []) if _cle(i)}
    retire_ing: list[int] = []

    # Étapes provisoires : (index source, texte, texte d'origine, préfixe affiché seul)
    etapes: list[list] = []
    section = ""          # "", "ing" (titre texte), "ing_titre" (heading Notion), "prep"
    titre_texte: tuple[int, str] | None = None   # sous-partie à fusionner (ligne texte)
    titre_bloc = ""       # sous-partie portée par un heading Notion (affichage seul)

    def _poser_titre_en_suspens() -> None:
        """Sous-partie sans étape derrière : on la garde telle quelle."""
        nonlocal titre_texte
        if titre_texte is not None:
            i, t = titre_texte
            res.supprimees[:] = [s for s in res.supprimees if s[0] != i]
            res.modifiees[:] = [m for m in res.modifiees if m[0] != i]
            etapes.append([i, entree[i].texte.strip(), entree[i].texte, ""])
            res.doutes.append(f"titre « {t} » sans étape derrière, gardé")
            titre_texte = None

    for i, lg in enumerate(entree):
        brut = (lg.texte or "").strip()
        if lg.titre:
            _poser_titre_en_suspens()
            genre = est_titre_generique(brut)
            section = "ing_titre" if genre == "ing" else ("prep" if genre else "")
            titre_bloc = "" if genre else _deco(brut)[0].rstrip(" :").strip()
            continue
        if not brut:
            continue  # paragraphe vide : mise en page, jamais lu comme étape
        if section == "ing_titre":
            continue  # liste d'ingrédients sous un titre Notion : ignorée (lecture)

        texte, markdown = _deco(brut)
        if not texte:
            res.supprimees.append((i, brut, "repère d'étape sans texte"))
            continue
        genre = est_titre_generique(brut)
        if genre:
            _poser_titre_en_suspens()
            res.supprimees.append((i, brut, "titre de section"))
            section = "ing" if genre == "ing" else "prep"
            titre_bloc = ""
            continue
        if _est_info(texte):
            res.supprimees.append((i, brut, "information de recette"))
            continue
        if section == "ing":
            if _est_sous_partie(texte, markdown):
                res.supprimees.append((i, brut, "titre de sous-partie des ingrédients"))
                continue
            if _ligne_de_liste(texte) or (connus and _cle(texte) in connus):
                res.supprimees.append((i, brut, "ligne d'ingrédient"))
                retire_ing.append(i)
                continue
            # Une phrase sous « Ingrédients » sans titre « Préparation » entre
            # les deux : c'est sûrement la préparation qui commence. On la garde.
            res.doutes.append(f"« {texte[:60]} » suit la liste d'ingrédients sans titre, gardée comme étape")
            section = "prep"
        if connus and _cle(texte) in connus:
            res.supprimees.append((i, brut, "ligne d'ingrédient"))
            retire_ing.append(i)
            continue
        if _est_sous_partie(texte, markdown):
            _poser_titre_en_suspens()
            titre_texte = (i, texte.rstrip(" :").strip())
            res.supprimees.append((i, brut, "titre de sous-partie fusionné à l'étape suivante"))
            titre_bloc = ""
            continue

        final = texte
        if titre_texte is not None:
            final = f"{titre_texte[1]} : {texte}"
            titre_texte = None
        prefixe = ""
        if titre_bloc:
            prefixe = titre_bloc
            titre_bloc = ""
        if ressemble_ingredient(texte):
            res.doutes.append(f"« {texte[:60]} » ressemble à un ingrédient, gardée")
        etapes.append([i, final, brut, prefixe])

    _poser_titre_en_suspens()
    if retire_ing and ingredients is not None and not connus:
        res.doutes.append("lignes d'ingrédients retirées alors que la recette n'a aucun ingrédient enregistré")

    # Doublons : répétition immédiate, ou suite (≥ 2 étapes) déjà vue plus haut.
    cles = [_cle(e[1]) for e in etapes]
    garder = [True] * len(etapes)
    k = 0
    while k < len(etapes):
        avant = [j for j in range(k) if garder[j] and cles[j] == cles[k]]
        if not avant or not cles[k]:
            k += 1
            continue
        precedente = max(j for j in range(k) if garder[j])
        long_max = 0
        for j in avant:
            n = 0
            while k + n < len(etapes) and j + n < k and cles[j + n] == cles[k + n]:
                n += 1
            long_max = max(long_max, n)
        if long_max >= 2 or avant[-1] == precedente:
            for n in range(max(long_max, 1)):
                garder[k + n] = False
                idx, _final, brut, _p = etapes[k + n]
                res.supprimees.append((idx, brut, "doublon"))
            k += max(long_max, 1)
        else:
            res.doutes.append(f"« {etapes[k][1][:60]} » apparaît deux fois, gardée")
            k += 1

    for g, (idx, final, brut, prefixe) in zip(garder, etapes, strict=True):
        if not g:
            continue
        if final != brut:
            res.modifiees.append((idx, brut, final))
        res.etapes.append(f"{prefixe} : {final}" if prefixe else final)
        res.sources.append(idx)
    if entree and not res.etapes and any(not lg.titre and lg.texte.strip() for lg in entree) \
            and res.supprimees:
        res.doutes.append("plus aucune étape après nettoyage")
    res.supprimees.sort()
    res.modifiees.sort()
    return res


def nettoyer_textes(lignes: list[str]) -> list[str]:
    """Étapes nettoyées d'une saisie ou d'un import (lignes de texte)."""
    return nettoyer([Ligne(t) for t in lignes]).etapes
