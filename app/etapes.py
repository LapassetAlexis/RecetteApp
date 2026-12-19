"""Nettoyage des étapes d'une recette (logique pure, sans réseau).

Les étapes vivent dans le corps de la page Notion (paragraphes et items de
liste numérotée). Des lignes qui ne sont pas des étapes s'y glissent, surtout
depuis les blogs : titres de section (« Préparation », « Ingrédients : »),
repères « Étape 1 », numéros recopiés, lignes d'ingrédients, informations
(« Pour 4 personnes • Temps de cuisson : 15 min », « 1 Personne Préparation
5mn 384 cal »), intros et anecdotes, légendes de photos, mentions « Partagez »
ou « © », et un second jeu complet d'étapes ajouté à la suite du premier.

`nettoyer` décrit ce qu'il faut retirer, réécrire ou découper ligne par
ligne, sans jamais supprimer une vraie instruction :

- retirés : titres génériques, repères vides, lignes d'info (portions et
  durées relevées dans `infos`), lignes d'ingrédients sous « Ingrédients »,
  texte de blog, légendes et mots-clés, mentions hors recette, doublon exact
  qui suit, étape longue recopiée, jeu d'étapes repris par un second jeu ;
- réécrits : numéro, puce ou Markdown de tête retirés ; titre de sous-partie
  (« Pour la sauce : », « Étape 2 : Cuisson ») fusionné en préfixe de l'étape
  qui suit, le modèle ne connaissant pas de groupes d'étapes ;
- découpés : plusieurs étapes collées dans une ligne (« • », retours à la
  ligne) deviennent des étapes distinctes ;
- gardés : tout cas ambigu, signalé dans `doutes`. Une courte étape répétée
  entre deux étapes différentes (« Fermer le couvercle » d'une recette
  Thermomix) est une vraie répétition : gardée sans doute.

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
    """Résultat du nettoyage.

    `etapes` : étapes à afficher. `resultat` : pour chaque ligne non-titre
    lue (index d'entrée), les textes qu'elle doit porter après nettoyage
    (liste vide = ligne à retirer, plusieurs = ligne à découper). Les lignes
    absentes de `resultat` (vides, liste d'ingrédients sous un titre Notion)
    ne sont pas touchées. `supprimees` (index, texte, raison) et `modifiees`
    (index, avant, après) détaillent les changements pour le rapport.
    `infos` : portions et durée (minutes) lues dans les lignes d'info."""
    etapes: list[str] = field(default_factory=list)
    supprimees: list[tuple[int, str, str]] = field(default_factory=list)
    modifiees: list[tuple[int, str, str]] = field(default_factory=list)
    doutes: list[str] = field(default_factory=list)
    sources: list[int] = field(default_factory=list)
    resultat: dict[int, list[str]] = field(default_factory=dict)
    originaux: dict[int, str] = field(default_factory=dict)
    infos: dict[str, int] = field(default_factory=dict)

    @property
    def change(self) -> bool:
        return any(v != [self.originaux[i]] for i, v in self.resultat.items())

    @property
    def decoupees(self) -> dict[int, list[str]]:
        return {i: v for i, v in self.resultat.items() if len(v) > 1}


# ── Normalisation ────────────────────────────────────────────────────────


def _sans_accents(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("œ", "oe").replace("Œ", "OE"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _cle(s: str) -> str:
    """Forme de comparaison : minuscule, sans accents ni ponctuation."""
    s = _sans_accents(s).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _mots(s: str) -> int:
    return len(re.findall(r"[\wÀ-ÿ'’]+", s))


def _propre(s: str) -> str:
    """Retire les caractères parasites (objet remplacé, espaces insécables)."""
    s = s.replace("\ufffc", "").replace("\xa0", " ").replace("\u200b", "")
    return re.sub(r"[ \t]+", " ", s).strip()


# Puce ou tiret en tête (« - », « • », « * », « – »).
_PUCE = re.compile(r"^\s*[-•*–·▪◦]\s*")
# Numéro d'étape en tête : « Étape 2 : », « ETAPE 2 - », « Step 2. », « 2. »,
# « 2) », « 2 - ». Le point/parenthèse doit être suivi d'un espace (« 1.5 kg »
# et « 1/2 oignon » ne sont pas des numéros).
_NUMERO = re.compile(
    r"^\s*(?:(?:[ée]tape|step)\s*n?°?\s*\d{1,2}\b\s*[:.)\-–]?\s*"
    r"|\d{1,2}\s*[.)](?=\s|$)\s*"
    r"|\d{1,2}\s+[-–]\s+)",
    re.IGNORECASE,
)
_ETAPE_N = re.compile(r"^\s*(?:[ée]tape|step)\s*n?°?\s*\d", re.IGNORECASE)
_MD_TITRE = re.compile(r"^\s*#{1,6}\s+(.*)$")
_GRAS = re.compile(r"^\s*(?:\*\*|__)(.+?)(?:\*\*|__)\s*(:?)\s*$")

# Titres de section génériques (forme `_cle`).
_TITRE_INGREDIENTS = re.compile(r"^(?:les |liste des |vos )?ingredients?\b")
_TITRE_PREPARATION = re.compile(
    r"^(?:la |les )?(?:preparation|preparations|instructions?|etapes?|recette|realisation|methode"
    r"|deroule|deroulement|procedure|mode operatoire|directions|steps|method|marche a suivre"
    r"|processus de preparation)"
    r"(?: de (?:la |cette )?(?:recette|preparation))?(?: de cuisson)?(?: etape par etape)?$"
)
# Titres et lignes hors recette (forme `_cle`).
_TITRE_HORS_RECETTE = re.compile(
    r"^(?:vous aimerez aussi|a decouvrir aussi|a lire aussi|sur le meme theme|recettes? similaires?"
    r"|articles? similaires?|partager cet article|partagez|commentaires?|newsletter)\b"
)
_HORS_RECETTE = [
    re.compile(r"^partag(?:ez|er)\b"),
    re.compile(r"^(?:vous aimerez aussi|a decouvrir aussi|a lire aussi)\b"),
    re.compile(r"\b\d+ ?k ?save\b|^save$|^imprimer\b|^pin it\b"),
    re.compile(r"\bnon libres? de droits?\b"),
    re.compile(r"\bweight ?watchers\b|\bpoints? ww\b|\bww\b.*\b(?:sp|pts?|points?)\b"),
    re.compile(r"\ben commentaire\b|\bmon blog\b|\babonnez\b|\bnewsletter\b"),
]

# Ligne qui ressemble à un ingrédient : quantité en tête, sans ponctuation
# de phrase.
_QTE = re.compile(r"^\s*(?:\d+(?:[.,/]\d+)?|[½¼¾⅓⅔]|une?|quelques)\s?(?=\D)", re.IGNORECASE)

# Terminaisons d'infinitif / d'impératif. Large exprès pour « -er » (un mot
# pris pour un verbe fait GARDER la ligne : erreur sans danger) ; « -re »
# limité aux infinitifs (prendre, mettre, cuire…) pour ne pas prendre
# « nègre » ou « sucre » pour des verbes.
_VERBE = re.compile(r"(?:ez|er|ir|dre|tre|ire|uire|ivre|oire)$", re.IGNORECASE)
# Mots qui finissent comme un infinitif sans en être un.
_PAS_VERBES = {
    "premiere", "derniere", "entre", "notre", "votre", "autre", "leur", "pour", "sur", "hier",
    "beurre", "sucre", "poivre", "cidre", "lievre", "fibre", "litre", "centre", "maitre", "chaque",
    "lumiere", "poudre", "ciboulette", "creme", "noisette", "assiette", "frere", "mere", "pere",
    "cuillere", "cuilleres", "tiere", "maniere", "plusieurs", "hiver", "dessert", "super",
    "ensuite", "chaudiere", "soupiere", "theiere", "cafetiere", "passoire", "ordre", "titre",
    "coriandre", "lettre", "memoire", "bouilloire", "histoire", "noire", "foire",
}
_IMPERATIFS = {"faites", "mettez", "prenez", "versez", "mixez", "servez", "sers", "mets", "fais",
               "prends", "verse", "coupe", "ajoute", "laisse", "mélange", "melange", "dites"}


def _sans_deco(texte: str) -> tuple[str, bool, bool]:
    """Retire puce, numéro et Markdown de tête.
    Renvoie (texte, titre_markdown, avait_etape_n)."""
    t = _propre(texte)
    md = False
    m = _MD_TITRE.match(t)
    if m:
        t, md = m.group(1).strip(), True
    m = _GRAS.match(t)
    if m:
        t, md = (m.group(1).strip() + (" :" if m.group(2) else "")), True
    t = _PUCE.sub("", t)
    etape_n = bool(_ETAPE_N.match(t))
    t = _NUMERO.sub("", t, count=1).strip()
    return t, md, etape_n


def _est_verbe(mot: str) -> bool:
    m = _cle(mot)
    if not m or m in _PAS_VERBES:
        return False
    return m in _IMPERATIFS or bool(_VERBE.search(m)) and len(m) > 3


def est_consigne(texte: str) -> bool:
    """Le texte contient-il une consigne de cuisine ? Une proposition commence
    par un infinitif ou un impératif (« Mélanger… », « Dans un bol, versez… »,
    « Puis ajoutez… »), ou « il faut / il suffit / il ne reste plus qu'à ».
    Volontairement large : une consigne détectée fait GARDER la ligne."""
    low = _sans_accents(texte).lower()
    if re.search(r"\bil (?:faut|suffit|ne reste plus)\b", low):
        return True
    for prop in re.split(r"[.!?;:,()\n]+", texte):
        mots = re.findall(r"[\wÀ-ÿ]+", prop)
        for k, mot in enumerate(mots[:4]):
            if k and _cle(mots[k - 1]) in ("vous", "nous", "on", "je", "tu", "ils", "elles", "il", "elle"):
                continue
            if _est_verbe(mot) and _cle(mot) not in ("vous", "nous"):
                return True
    return False


def est_titre_generique(texte: str) -> str:
    """« ing » pour un titre « Ingrédients… », « prep » pour « Préparation »,
    « Étapes », « Instructions »…, « hors » pour « Vous aimerez aussi »… ;
    « » sinon. Les emojis de tête ne comptent pas."""
    t = _sans_deco(texte)[0]
    t = t[:-1] if t.endswith(":") else t
    c = _cle(t)
    if not c or _mots(t) > 15:
        return ""
    if _TITRE_INGREDIENTS.match(c) and not t.rstrip().endswith("."):
        return "ing"
    if _mots(t) <= 8 and _TITRE_PREPARATION.match(c):
        return "prep"
    if _mots(t) <= 6 and _TITRE_HORS_RECETTE.match(c):
        return "hors"
    return ""


# ── Lignes d'info : portions, temps, calories ────────────────────────────

_INFO_PORTIONS = re.compile(r"\b(?:pour )?(\d+) ?(?:personnes?|pers|parts?|portions?|couverts?)\b")
_INFO_LABEL = r"(?:temps (?:de |d )?)?(?:preparation|cuisson|repos|infusion|marinade|attente|total)"
_INFO_DUREE = re.compile(r"\b(\d+) ?(min|mins|minutes?|mn|m|h|heures?)\b(?: ?(\d+) ?(?:min|mins|minutes?|mn)?\b)?")
_INFO_RESTE = [
    _INFO_PORTIONS,
    re.compile(_INFO_LABEL),
    _INFO_DUREE,
    re.compile(r"\b\d+ ?(?:kcal|cal|calories|sp|pts?|points?|ml|cl)\b"),
    re.compile(r"\b(?:temps|par|personnes?|environ|env|et|de|d|a|ww|points?|sp|kcal|cal|calories"
               r"|difficulte|niveau|tres|facile|moyen|moyenne|difficile|cout|bon|marche|total)\b"),
]


def _est_info(texte: str) -> bool:
    """Ligne d'information (portions, temps, calories), sans consigne."""
    c = _cle(texte)
    if not c or not re.search(r"\d|facile|difficile|moyen", c):
        return False
    reste = c
    for r in _INFO_RESTE:
        reste = r.sub(" ", reste)
    return not reste.strip()


def _minutes(n: str, unite: str, n2: str | None) -> int:
    v = int(n)
    if unite.startswith("h"):
        return v * 60 + int(n2 or 0)
    return v


def lire_infos(texte: str, infos: dict[str, int]) -> None:
    """Relève portions et durées d'une ligne d'info dans `infos`
    (clés portions, preparation, cuisson, total, puis minutes = total ou
    préparation + cuisson)."""
    c = _cle(texte)
    m = _INFO_PORTIONS.search(c)
    if m and "portions" not in infos:
        infos["portions"] = int(m.group(1))
    # Durées étiquetées : « préparation 10mn », « 10 minutes (préparation) ».
    morceaux = re.split(r"(?=\b(?:temps (?:de |d )?)?(?:preparation|cuisson|repos|infusion|total)\b)", c)
    for mc in morceaux:
        lab = re.search(r"\b(preparation|cuisson|repos|infusion|total)\b", mc)
        d = _INFO_DUREE.search(mc)
        if d and not lab:
            # « 10 minutes (préparation) » : l'étiquette suit la durée.
            lab = re.search(r"\b(preparation|cuisson|repos|infusion|total)\b", c[c.find(mc) + len(mc):][:30])
        if lab and d:
            cle = lab.group(1)
            if cle not in infos:
                infos[cle] = _minutes(d.group(1), d.group(2), d.group(3))
    # Durée totale seulement si elle est sûre : « total », ou préparation ET
    # cuisson (une préparation seule ne dit rien de la cuisson).
    if infos.get("total"):
        infos["minutes"] = infos["total"]
    elif infos.get("preparation") and infos.get("cuisson"):
        infos["minutes"] = infos["preparation"] + infos["cuisson"]


# ── Texte de blog, légendes, mentions ────────────────────────────────────

_PREMIERE_PERSONNE = re.compile(r"(?:^|\W)(?:(?:je|moi|mon|ma|mes|nous|notre|nos)(?:\W|$)|[jm]['’])",
                                re.IGNORECASE)
_RECIT_DEBUT = re.compile(
    r"^(?:voici (?:la|une|ma|notre|cette) recette|j['’]ai (?:utilise|choisi|servi|prevu|vu|teste|realise"
    r"|trouve|decouvert|adore|eu|opte)|je (?:ne|vous|suis|n['’])|alors,|pour cette recette,? j['’]"
    r"|nous (?:vous|avons))",
)
_RECIT_MARQUEURS = re.compile(r"\bdans cet article\b|\bquand j['’]etais\b|\bmon enfance\b")


def est_recit(texte: str) -> bool:
    """Texte de blog (intro, anecdote, publicité) plutôt qu'une étape."""
    low = _sans_accents(texte).lower().strip()
    if _RECIT_DEBUT.match(low) or _RECIT_MARQUEURS.search(low):
        return True
    # « je verse la crème, je mélange » : une consigne écrite à la 1re personne.
    if re.search(r"\b(?:je (?!ne\b|vous\b|suis\b|me\b|n['’])[\wÀ-ÿ]+(?<!ai)(?:e|s)\b|j['’](?:ajoute|emince|epluche"
                 r"|incorpore|enfourne|egoutte|arrose|etale)\b)", _sans_accents(texte).lower()):
        return False
    return bool(_PREMIERE_PERSONNE.search(texte)) and _mots(texte) >= 12 and not est_consigne(texte)


def est_legende(texte: str) -> bool:
    """Légende de photo ou mots-clés (« boule meringue chocolat », « tête de
    nègre », « Àpfeleìerkiechle ») : courte, sans ponctuation ni chiffre ni
    verbe, en minuscule (ou un seul mot)."""
    t = texte.strip()
    if not t or re.search(r"[.,;:!?()\d/+&%]", t) or _mots(t) > 6:
        return False
    mots = re.findall(r"[\wÀ-ÿ'’]+", t)
    if any(_est_verbe(m) for m in mots):
        return False
    return len(mots) == 1 or t[0].islower()


def _hors_recette(texte: str) -> bool:
    c = _cle(texte)
    return "©" in texte or any(r.search(c) for r in _HORS_RECETTE)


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


def ressemble_ingredient(texte: str) -> bool:
    t = texte.strip()
    return bool(_QTE.match(t)) and _mots(t) <= 8 and not re.search(r"[.!?]$", t)


def _ligne_de_liste(texte: str) -> bool:
    """Ligne de liste d'ingrédients : quantité en tête sans phrase, ou au plus
    8 mots sans ponctuation de phrase et sans verbe en tête."""
    t = texte.strip()
    if _QTE.match(t) and _mots(t) <= 20 and not re.search(r"[.!?]$", t) and not est_consigne(t):
        return True
    if re.search(r"[.!?]$", t) or _mots(t) > 8 or len(t) > 80:
        return False
    return not est_consigne(t)


def _segments(texte: str) -> list[str]:
    """Une ligne peut coller plusieurs étapes : retours à la ligne, puces
    « • ». Une phrase coupée par un retour à la ligne (texte copié d'un PDF :
    « avec un peu d'eau / environ 5 minutes. ») est d'abord recollée : une
    ligne sans ponctuation finale suivie d'une ligne en minuscule.
    Les morceaux vides sont écartés."""
    lignes: list[str] = []
    for ligne in (_propre(x) for x in texte.split("\n")):
        if not ligne:
            continue
        if lignes and not re.search(r"[.!?:…;]$", lignes[-1]) and ligne[0].islower():
            lignes[-1] = f"{lignes[-1]} {ligne}"
        else:
            lignes.append(ligne)
    return [m for ligne in lignes for m in (_propre(x) for x in re.split(r"\s*•\s*", ligne)) if m]


# ── Doublons et second jeu d'étapes ──────────────────────────────────────

_VIDES = {
    "dans", "avec", "pour", "puis", "ensuite", "enfin", "les", "des", "une", "sur", "par", "pendant",
    "environ", "bien", "tout", "toute", "tous", "votre", "vos", "leur", "leurs", "elle", "ils", "cette",
    "ces", "qui", "que", "est", "sont", "aux", "jusqu", "afin", "plus", "moins", "tres", "sans",
}


def _jetons(texte: str) -> set[str]:
    return {m[:5] for m in _cle(texte).split() if len(m) >= 3 and m not in _VIDES}


def _contient(a: set[str], b: set[str]) -> float:
    """Part des mots de `a` présents dans `b`."""
    return len(a & b) / len(a) if a else 0.0


def _second_jeu(textes: list[str]) -> tuple[range, str] | None:
    """Repère un second jeu d'étapes qui reprend, dans le même ordre, un bloc
    d'étapes plus haut (réécriture ajoutée à la suite de l'original).

    Le second jeu est textes[k:] (au moins 3 étapes) ; 70 % de ses étapes
    doivent se retrouver dans l'ordre dans un bloc plus haut (≥ 50 % de
    leurs mots dans une étape du bloc). On retire ensuite celui des deux qui
    n'apporte rien de plus que l'autre : l'original si chacune de ses étapes
    est couverte à 50 % par le second jeu (on garde alors la réécriture), sinon
    le second jeu s'il est entièrement retrouvé dans l'original. Copie exacte :
    le second jeu. Renvoie (indices à retirer, raison) ou None."""
    jt = [_jetons(t) for t in textes]
    cles = [_cle(t) for t in textes]
    n = len(textes)
    # Début du second jeu : celui qui retrouve le plus d'étapes (puis la
    # meilleure proportion), et dont la 1re étape est bien retrouvée.
    meilleur_k: tuple[int, float, int, list[tuple[int, int]]] | None = None
    for k in range(3, n - 2):
        b = range(k, n)
        appariees: list[tuple[int, int]] = []
        bas = 0
        for j in b:
            score, i_max = max(((_contient(jt[j], jt[i]), i) for i in range(bas, k)), default=(0.0, -1))
            if score >= 0.5:
                appariees.append((j, i_max))
                bas = i_max
        if not appariees or appariees[0][0] != k or len(appariees) < max(3, 0.7 * len(b)):
            continue
        # Une courte étape recopiée telle quelle ne prouve rien (« Fermer le
        # couvercle » revient dans toute recette Thermomix) : il faut au moins
        # 3 appariements probants (étape longue, ou reformulée), sauf copie
        # exacte d'au moins 3 étapes de suite.
        probants = sum(1 for j, i in appariees if cles[j] != cles[i] or _mots(textes[j]) > 8)
        bloc = cles[appariees[0][1]:appariees[-1][1] + 1]
        copie = bloc == cles[k:k + len(bloc)] and len(bloc) >= 3
        if probants < max(3, 0.5 * len(b)) and not copie:
            continue
        cand = (len(appariees), len(appariees) / len(b), k, appariees)
        if meilleur_k is None or cand[:2] > meilleur_k[:2]:
            meilleur_k = cand
    if meilleur_k is None:
        return None
    _nb, _ratio, k, appariees = meilleur_k
    b = range(k, n)
    debut, fin = appariees[0][1], appariees[-1][1] + 1
    if fin - debut < 2:
        return None
    if cles[debut:fin] == cles[k:k + fin - debut]:
        return range(k, k + fin - debut), "doublon"
    union_b = set().union(*(jt[j] for j in b))
    if all(_contient(jt[i], union_b) >= 0.5 for i in range(debut, fin)):
        return range(debut, fin), "jeu d'étapes repris plus bas (réécriture gardée)"
    if len(appariees) >= 0.9 * len(b):
        return b, "jeu d'étapes qui reprend l'original plus haut (original, plus complet, gardé)"
    return None


# ── Nettoyage ────────────────────────────────────────────────────────────


def nettoyer(lignes: list[Ligne | str], ingredients: list[str] | None = None) -> Nettoyage:
    """Nettoie une liste de lignes d'étapes (cf. docstring du module).

    `ingredients` : lignes d'ingrédients connues de la recette ; une étape
    identique à l'une d'elles est retirée. None = inconnues (aucune
    vérification). Liste vide = la recette n'a aucun ingrédient enregistré :
    retirer une ligne d'ingrédient devient alors un doute (seule copie)."""
    entree = [lg if isinstance(lg, Ligne) else Ligne(str(lg)) for lg in lignes]
    res = Nettoyage()
    connus = {_cle(_sans_deco(i)[0]) for i in (ingredients or []) if _cle(i)}
    retire_ing: list[int] = []

    # Étapes provisoires : [index ligne, texte final, texte lu, préfixe affiché]
    etapes: list[list] = []
    section = ""          # "", "ing", "ing_titre", "prep", "hors", "hors_titre"
    titre_texte: tuple[int, str] | None = None   # sous-partie à fusionner (ligne texte)
    titre_bloc = ""       # sous-partie portée par un heading Notion (affichage seul)
    titre_ing: tuple[int, str, str] | None = None  # sous-titre rencontré dans « Ingrédients »

    def retirer(i: int, brut: str, raison: str) -> None:
        res.supprimees.append((i, brut, raison))

    def poser_titre_en_suspens() -> None:
        """Sous-partie sans étape derrière : on la garde telle quelle."""
        nonlocal titre_texte
        if titre_texte is not None:
            i, t, brut = titre_texte
            res.supprimees[:] = [s for s in res.supprimees if not (s[0] == i and s[1] == brut)]
            etapes.append([i, brut, brut, ""])
            res.doutes.append(f"titre « {t} » sans étape derrière, gardé")
            titre_texte = None

    def oublier_titre_ing() -> None:
        nonlocal titre_ing
        if titre_ing is not None:
            retirer(titre_ing[0], titre_ing[1], "titre de sous-partie des ingrédients")
            titre_ing = None

    for i, lg in enumerate(entree):
        if lg.titre:
            poser_titre_en_suspens()
            oublier_titre_ing()
            brut = _propre(lg.texte or "")
            genre = est_titre_generique(brut)
            low = brut.lower()
            if "ingrédient" in low or "ingredient" in low:
                genre = "ing"   # comme l'ancienne lecture : la liste dessous est ignorée
            section = {"ing": "ing_titre", "prep": "prep", "hors": "hors_titre"}.get(genre, "")
            t = _sans_deco(brut)[0].rstrip(" :").strip()
            court = _mots(t) <= 4 and "?" not in t and not _est_info(t)
            titre_bloc = t if (not genre and court) else ""
            continue
        brut_ligne = (lg.texte or "").strip()
        if not brut_ligne or section == "ing_titre":
            continue  # paragraphe vide, ou liste sous un titre Ingrédients : non lus
        res.originaux[i] = brut_ligne
        res.resultat[i] = []

        for brut in _segments(brut_ligne):
            texte, markdown, etape_n = _sans_deco(brut)
            if not texte:
                retirer(i, brut, "repère d'étape sans texte")
                continue
            genre = est_titre_generique(texte)
            if genre:
                if genre == "ing":
                    lire_infos(texte, res.infos)
                poser_titre_en_suspens()
                oublier_titre_ing()
                retirer(i, brut, "titre de section" if genre != "hors" else "contenu hors recette")
                section = genre if genre != "hors" else "hors"
                titre_bloc = ""
                continue
            if _est_info(texte):
                lire_infos(texte, res.infos)
                retirer(i, brut, "information de recette (portions, temps)")
                continue
            if _hors_recette(texte):
                retirer(i, brut, "contenu hors recette")
                continue
            if section in ("hors", "hors_titre"):
                if _mots(texte) <= 12 and not est_consigne(texte):
                    retirer(i, brut, "contenu hors recette")
                    continue
                section = ""
            if section == "ing":
                if _est_sous_partie(texte, markdown):
                    oublier_titre_ing()
                    titre_ing = (i, brut, texte.rstrip(" :").strip())
                    continue
                if _ligne_de_liste(texte) or (connus and _cle(texte) in connus):
                    oublier_titre_ing()
                    retirer(i, brut, "ligne d'ingrédient")
                    retire_ing.append(i)
                    continue
                if est_recit(texte):
                    retirer(i, brut, "texte de blog")
                    continue
                if not est_consigne(texte):
                    res.doutes.append(f"« {texte[:60]} » suit la liste d'ingrédients sans titre, gardée")
                section = "prep"
                if titre_ing is not None:
                    # Le sous-titre annonçait la préparation (« Au cookéo : »).
                    titre_texte = (titre_ing[0], titre_ing[2], titre_ing[1])
                    retirer(titre_ing[0], titre_ing[1], "titre de sous-partie fusionné à l'étape suivante")
                    titre_ing = None
            if connus and _cle(texte) in connus:
                retirer(i, brut, "ligne d'ingrédient")
                retire_ing.append(i)
                continue
            court = texte.rstrip(" :").strip()
            if _est_sous_partie(texte, markdown) or (
                    etape_n and _mots(court) <= 5 and not re.search(r"[.!?;,]", court)):
                poser_titre_en_suspens()
                titre_texte = (i, court, brut)
                retirer(i, brut, "titre de sous-partie fusionné à l'étape suivante")
                titre_bloc = ""
                continue
            if est_recit(texte):
                retirer(i, brut, "texte de blog")
                continue
            if est_legende(texte):
                retirer(i, brut, "légende ou mots-clés")
                continue

            final = texte
            if titre_texte is not None:
                if texte.endswith(":") and _mots(texte) <= 6:
                    poser_titre_en_suspens()   # deux annonces de suite : rien à fusionner
                else:
                    final = f"{titre_texte[1]} : {texte}"
                    titre_texte = None
            prefixe = ""
            if titre_bloc:
                prefixe, titre_bloc = titre_bloc, ""
            if ressemble_ingredient(texte):
                res.doutes.append(f"« {texte[:60]} » ressemble à un ingrédient, gardée")
            etapes.append([i, final, brut, prefixe])

    poser_titre_en_suspens()
    oublier_titre_ing()
    if retire_ing and ingredients is not None and not connus:
        res.doutes.append("lignes d'ingrédients retirées alors que la recette n'a aucun ingrédient enregistré")

    # Annonce « … : » sans étape derrière (contenu sans doute dans une liste à puces).
    for k, e in enumerate(etapes):
        if e[1].endswith(":") and (k + 1 == len(etapes) or etapes[k + 1][1].endswith(":")):
            res.doutes.append(f"« {e[1][:60]} » annonce une suite qui manque, gardée")

    # Second jeu d'étapes repris d'un premier : un seul des deux est gardé.
    garder = [True] * len(etapes)
    jeu = _second_jeu([e[1] for e in etapes])
    if jeu:
        indices, raison = jeu
        for n in indices:
            garder[n] = False
            retirer(etapes[n][0], etapes[n][2], raison)

    # Doublons exacts restants : celui qui suit immédiatement, ou une étape
    # longue (> 8 mots) recopiée plus loin. Une courte étape répétée entre
    # deux étapes différentes est une vraie répétition (Thermomix) : gardée.
    cles = [_cle(e[1]) for e in etapes]
    vues: set[str] = set()
    precedente = ""
    for n, e in enumerate(etapes):
        if not garder[n]:
            continue
        c = cles[n]
        if c and (c == precedente or (c in vues and _mots(e[1]) > 8)):
            garder[n] = False
            retirer(e[0], e[2], "doublon")
            continue
        vues.add(c)
        precedente = c

    for g, (idx, final, brut, prefixe) in zip(garder, etapes, strict=True):
        if not g:
            continue
        res.resultat.setdefault(idx, []).append(final)
        if final != brut:
            res.modifiees.append((idx, brut, final))
        res.etapes.append(f"{prefixe} : {final}" if prefixe else final)
        res.sources.append(idx)
    res.supprimees.sort(key=lambda s: s[0])
    res.modifiees.sort(key=lambda s: s[0])
    return res


def nettoyer_textes(lignes: list[str]) -> list[str]:
    """Étapes nettoyées d'une saisie ou d'un import (lignes de texte)."""
    return nettoyer([Ligne(t) for t in lignes]).etapes
