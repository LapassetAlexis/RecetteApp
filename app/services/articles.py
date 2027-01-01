"""D'une ligne de recette à un article qu'on achète. Fonctions pures.

Trois gestes, dans l'ordre :
- nettoyer l'écriture (« Unité oignon », « Quelques brins de ciboulette ») ;
- donner un seul nom à ce qui s'achète pareil : les oignons jaunes et rouges
  tiennent sur une ligne, « dont 2 rouges », les bouillons aussi ;
- marquer les basiques (huile, farine, épices…) : on les vérifie chez soi, ils
  ne sont pas dans le compte des articles à prendre.

Une ligne qu'aucune règle ne connaît garde son nom, seulement nettoyé."""

import html
import re

from app.text_utils import _fmt_qty, _normalize_form, _parse_qty, merge_ingredients

VERSION = 2                 # forme des listes enregistrées (cf. `convertir`)

# ── Nettoyer l'écriture ─────────────────────────────────────────────────

_FIN = re.compile(
    r"\s*(\"[^\"]*\"|«[^»]*»|\b(selon|suivant|en fonction de)\b.*|\bau go[uû]t\b.*|\benviron\b|\bfinement\b"
    r"|\bc['’]est meilleur\b|\bpour la b[ée]chamel\b|\btoute? (faite?|pr[êe]te?)\b|\b\d+ par personne\b"
    r"|, précuites.*|\bpelée? et\b\s*:?|\+\s*\d+ baies"
    r"|[–—≈].*|\bou \d.*|\b(à |a )?\d+([.,]\d+)? ?% ?(de )?(mg|cacao|mati[èe]re grasse)?(?=\s|$))", re.IGNORECASE)
_TAILLES = re.compile(r"\b(gros(ses?)?|petite?s?|belles?|beaux|moyen(ne)?s?|(bien )?m[ûu]re?s?|grande?s?)\b\s*",
                      re.IGNORECASE)
_TAILLE_UTILE = re.compile(r"petits? (pois|suisses?|beurres?|pains?|[ée]peautre)|gros sel|petit[- ]lait", re.IGNORECASE)
# En tête du nom : un nombre d'unités, ou une mesure restée collée.
_TETE = re.compile(r"^\s*(/\s*ou\s+|unit[ée]s?\s+(de\s+|d['’])?|(quelques|un peu de|peu de|un peu)\s+"
                   r"|(de|des|du)\s+(?=\S)|d['’]\s*(?=\S))",
                   re.IGNORECASE)
_MESURE = re.compile(r"^\s*(?:(\d+(?:[.,]\d+)?)\s*)?(kg|g|dl|cl|ml|l|cc|cs|brins?|feuilles?|bouquets?|bottes?"
                     r"|bo[iî]tes?|gousses?|tranches?|sachets?|tasses?|pots?)\s+(?:de\s+|d['’]\s*)?(?=\S)",
                     re.IGNORECASE)
# Mesures si petites qu'elles ne disent rien au magasin.
_TRACE = re.compile(r"^\s*(filets? (de |d['’])?(?=huile|vinaigre|jus|citron)|(noix|noisettes?) (de )?(?=beurre)"
                    r"|gouttes? (de |d['’])"
                    r"|tours? de moulin (de )?|pinc[ée]*e?s?\.? (de )?|cuill[èe]re à\S* |cm de |fines? de "
                    r"|zestes? (de |d['’]))",
                    re.IGNORECASE)
_VIDES = re.compile(r"^(eau( .*)?|pour la .*|preparation|garni|glacon|rien)$")
_EAUX = re.compile(r"gazeuse|petillante|fleur|rose|coco|vie")
_UNITES = {"unite", "piece", "entier", "entiere", "oeuf", "oignon"}


def _nettoyer(nom: str, quantite: str, unite: str) -> tuple[str, str, str]:
    nom = " ".join(html.unescape(nom).replace("\xa0", " ").split())
    entier = nom
    for _ in range(4):
        avant = nom
        nom = _TETE.sub("", nom)
        if _TRACE.match(nom):
            nom, quantite, unite = _TRACE.sub("", nom), "", ""
        elif (m := _MESURE.match(nom)) and not unite and (m.group(1) is None or not quantite):
            nom = nom[m.end():]
            quantite, unite = m.group(1) or quantite, m.group(2)
            unite = {"cc": "c. à c.", "cs": "c. à s."}.get(unite.lower(), unite.lower())
        if nom == avant:
            break
    nom = _FIN.sub(" ", nom)
    if not _TAILLE_UTILE.search(nom):
        nom = _TAILLES.sub("", nom)
        if (m := _MESURE.match(nom)) and not unite and m.group(1) is None:     # « grosse boîte de thon »
            nom, unite = nom[m.end():], m.group(2).lower()
    nom = " ".join(nom.split()).strip(" ,.;:-+/\"")
    if _normalize_form(unite) in _UNITES:
        unite = ""
    return (nom if any(c.isalpha() for c in nom) else entier), quantite, unite


# ── Un seul nom par article ─────────────────────────────────────────────
#
# Motifs lus sur la forme normalisée (sans accent, ni pluriel, ni ponctuation) :
# « Blancs d'œufs » → « blanc d oeuf ». Premier trouvé. Chaque règle donne le nom
# de l'article ; les basiques sont à vérifier chez soi.

_ACHATS = tuple((re.compile(rx), nom) for rx, nom in (
    (r"tomate.*(sechee|confite)", "tomates séchées"),
    (r"tomate.* cerise|tomate cerise", "tomates cerises"),
    (r"^concentre (de )?tomate", "concentré de tomate"),
    (r"^(coulis|puree) (de )?tomate|^passata", "coulis de tomate"),
    (r"^sauce tomate", "sauce tomate"),
    (r"^(pulpe de )?tomate.*(concassee|pelee|boite|conserve|en de$)|^pulpe de tomate", "tomates pelées ou concassées"),
    (r"^tomate( (fraiche|ronde|grappe|a farcir))*$", "tomates"),
    (r"^(oignon|onion)( (jaune|rouge|blanc|nouveau|nouvelle|doux|tige|frai|cebette))*$", "oignons"),
    (r"^poivron( (rouge|vert|jaune|orange))*$", "poivrons"),
    (r"^champignon( (de pari|blanc|brun|frai))*$", "champignons de Paris"),
    (r"^(mini )?carotte( (en rondelle|fraiche|nouvelle))*$", "carottes"),
    (r"^courgette( (fraiche|verte))*$", "courgettes"),
    (r"^(blanc de )?poireau(x| frai)*$", "poireaux"),
    (r"^(brocoli|brocoli frai)$", "brocolis"),
    (r"^(pousse d )?epinard( (frai|en branche|fraiche))*$", "épinards"),
    (r"^haricot vert( (fin|extra fin|frai))*$", "haricots verts"),
    (r"^pomme de terre( (bintje|charlotte|nouvelle|a chair ferme|grenaille|vapeur))*$", "pommes de terre"),
    (r"^(salade|laitue|salade verte|batavia|feuille de chene)$", "salade verte"),
    (r"^(jus (de |d |d un |d une )?(\d+ )*)?citron vert$", "citrons verts"),
    (r"^(jus (de |d |d un |d une )?(\d+ )*)?citron( jaune| non traite| bio)?$", "citrons"),
    (r"^ail( (frai|rose|nouveau|blanc))?$", "ail"),
    (r"^gingembre( frai)?$", "gingembre frais"),
    (r"^persil( (frai|plat|frise))*$", "persil"), (r"^coriandre( (frai|fraiche|ou .*))*$", "coriandre"),
    (r"^menthe( fraiche)*$", "menthe"), (r"^basilic( (frai|effeuillee?))*$", "basilic"),
    (r"^ciboulette( fraiche)*$", "ciboulette"), (r"^aneth( (frai|ou .*))*$", "aneth"),
    (r"^(estragon|cerfeuil)( frai)*$", ""),
    (r"^(blanc|filet|escalope|aiguillette)( de)? poulet.*$", "blancs de poulet"),
    (r"^(blanc|filet|escalope|aiguillette)( de)? dinde.*$", "escalopes de dinde"),
    (r"^jambon( (blanc|banc|degraisse|en de|cuit|superieur))*$", "jambon blanc"),
    (r"^jambon (cru|de parme|de bayonne|serrano|sec)$", "jambon cru"),
    (r"^lardon( (fume|nature|allege))*$", "lardons"),
    (r"^steak$", "steaks"), (r"^(viande de )?boeuf( frai)?$", "bœuf"),
    (r"^(pave|filet|dos)( de)? saumon( (frai|en cube))*$|^saumon( frai)?$", "pavés de saumon"),
    (r"^thon (au naturel|en boite|en conserve).*$", "thon au naturel"),
    (r"^creme( (fraiche|liquide|epaisse|semi|legere|allegee?|entiere|a fouetter|fleurette|ou))*$", "crème fraîche"),
    (r"^(fromage blanc)( (nature|allege|maigre))*$", "fromage blanc"),
    (r"^fromage (frai|a tartiner)( (nature|allege|leger|a tartiner))*$", "fromage frais"),
    (r"^yaourt( (nature|grec|a la grecque|brasse))*$", "yaourt nature"), (r"^skyr( nature)?$", "skyr"),
    (r"^gruyere( (allege|en cube|rape))*$", "gruyère"), (r"^emmental( (allege|rape))*$", "emmental"),
    (r"^(bille de |boule de )?mozzarella( (allegee?|en cossette|di bufala))*$", "mozzarella"),
    (r"^feta( allegee?)?$", "feta"), (r"^mascarpone( allegee?)?$", "mascarpone"),
    (r"^beurre( (dou|allege|leger|pommade|demi sel|mou|sale))*$", "beurre"),
    (r"^lait( (entier|ecreme|demi|1 2))*$", "lait"),
    (r"^pate$|^pete$|^pate seche$", "pâtes"), (r"^spaghetti$", "spaghettis"),
    (r"^riz( (cru|blanc|long|thai|basmati|ou))*$", "riz"),
    (r"^pain complet$", "pain complet"),
    (r"^chocolat( noir)?( a)?$", "chocolat noir"),
))
_BASIQUES = tuple((re.compile(rx), nom) for rx, nom in (
    (r"bouillon|^cube de |^fond de (volaille|veau|legume|boeuf)|^fumet", "bouillon"),
    (r"^(gro sel|fleur de sel|sel( (fin|marin|de mer|de mer fin))?)$", "sel"),
    (r"^sel (et )?poivre", "sel"),
    (r"^(poivre|5 baie)", "poivre"),
    (r"^huile d olive", "huile d'olive"), (r"^huile de (sesame|coco|noi|noisette)", ""), (r"^huile", "huile"),
    (r"^vinaigre balsamique", "vinaigre balsamique"), (r"^vinaigre( |$)", "vinaigre"),
    (r"^vinaigrette", ""),
    (r"^moutarde", "moutarde"), (r"^sauce soja|^soja sucre", "sauce soja"),
    (r"^sauce (worcester|nem|huitre|nuoc)|^nuoc|^tabasco|^harissa|^ketchup|^mayonnaise|^capre|^cornichon", ""),
    (r"^farine", "farine"), (r"maizena|^fecule", "maïzena"),
    (r"^(sucre vanille|sucre glace)", ""), (r"^(sucre|cassonade)( |$)", "sucre"),
    (r"^(edulcorant|stevia|sucrant)", "édulcorant"), (r"^sirop d agave|^miel( |$)", ""),
    (r"^levure (boulangere fraiche|fraiche)", None),
    (r"^levure (boulangere|de boulanger|pour brioche)", "levure boulangère"),
    (r"^levure", "levure chimique"), (r"^bicarbonate", "bicarbonate"),
    (r"^(extrait de )?vanille|^vanille en poudre", "vanille"), (r"^chapelure", "chapelure"),
    (r"^ail (en poudre|semoule)", "ail en poudre"), (r"^gingembre en poudre|^gingembre moulu", "gingembre en poudre"),
    (r"^(persil|coriandre|basilic|menthe|aneth|ciboulette) (seche|moulu|en poudre)", ""),
    (r"^paprika fume", "paprika fumé"), (r"^paprika", "paprika"), (r"^curry|^cari$", "curry"),
    (r"muscade", "noix de muscade"),
    (r"^origan", "origan"), (r"^thym", "thym"), (r"^laurier|^feuille de laurier", "laurier"),
    (r"^herbe( de provence)?$", "herbes de Provence"), (r"^piment( (de cayenne|en poudre|moulu))?$", "piment"),
    (r"^(epice|melange d epice)", ""), (r"^piment d espelette", "piment d'Espelette"),
    (r"^(cumin|curcuma|cannelle|clou de girofle|ra el hanout|romarin|marjolaine|4 epice|quatre epice|graine de sesame"
     r"|sesame|fleur d oranger|safran|cardamome|garam masala|colombo)", ""),
))
# Ce qui distingue deux achats du même nom : affiché « dont 2 rouges ».
_VARIANTES = {nom: tuple((re.compile(rx), label) for rx, label in v) for nom, v in {
    "oignons": ((r"rouge", "rouge"), (r"nouve|tige|cebette", "nouveau"), (r"blanc", "blanc")),
    "poivrons": ((r"rouge", "rouge"), (r"vert", "vert"), (r"jaune", "jaune")),
    "crème fraîche": ((r"liquide|fouetter|fleurette", "liquide"), (r"epaisse", "épaisse")),
    "pommes de terre": ((r"grenaille", "grenaille"), (r"ferme|charlotte", "à chair ferme")),
    "yaourt nature": ((r"grec", "grec"),),
    "lardons": ((r"fume", "fumé"),),
    "riz": ((r"basmati|thai", "basmati"),),
    "bouillon": ((r"volaille|poule", "volaille"), (r"boeuf|veau", "bœuf"), (r"legume", "légumes")),
    "farine": ((r"complet", "complète"),),
    "sauce soja": ((r"sucre", "sucrée"),),
    "sucre": ((r"roux|cassonade|canne", "roux"),),
}.items()}
_PLURIELS = {"rouge": "rouges", "vert": "verts", "jaune": "jaunes", "blanc": "blancs", "nouveau": "nouveaux",
             "fumé": "fumés"}
_HERBES = frozenset(("persil", "coriandre", "menthe", "basilic", "ciboulette", "aneth", "estragon"))
_CITRONS = ("citrons", "citrons verts")
OEUFS = "œufs"
_OEUF = re.compile(r"^(?:(jaune|blanc) (?:d )?)?(?:oeuf|euf|o euf)( (entier|dur|battu|frai|extra frai|moyen))*$")


def nommer(nom: str) -> tuple[str, bool, str]:
    """(nom de l'article, basique, variante) d'un nom déjà nettoyé."""
    n = _normalize_form(nom)
    if m := _OEUF.match(n):
        return OEUFS, False, m.group(1) or ""
    for table, basique in ((_BASIQUES, True), (_ACHATS, False)):
        for rx, canon in table:
            if rx.search(n):
                if canon is None:           # une exception : l'article reste à acheter
                    return nom, False, ""
                canon = canon or nom
                return canon, basique, next((v for r, v in _VARIANTES.get(canon, ()) if r.search(n)), "")
    return nom, False, ""


def article(ing: dict) -> dict | None:
    """L'article d'un ingrédient ; None si on ne l'achète pas (eau, ligne vide de sens)."""
    quantite, unite = str(ing.get("quantite") or "").strip(), str(ing.get("unite") or "").strip()
    nom, quantite, unite = _nettoyer(str(ing.get("nom") or ""), quantite, unite)
    n = _normalize_form(nom)
    if not n or (_VIDES.match(n) and not _EAUX.search(n)):
        return None
    nom = re.sub(r"^restes? (de |du |des |d['’])(la |l['’])?", "", nom, flags=re.IGNORECASE)
    canon, basique, variante = nommer(nom)
    if canon in _HERBES:                    # « 3 brins », « 2 c. à s. » : on achète un bouquet
        quantite, unite = "", ""
    elif canon in _CITRONS and unite:
        quantite, unite = "1", ""           # le jus d'un citron
    elif not quantite:
        unite = ""
    return {**ing, "nom": canon, "quantite": quantite, "unite": unite, "basique": basique, "variante": variante}


def nettoyer(ingredients: list[dict]) -> list[dict]:
    return [a for a in map(article, ingredients) if a]


# ── Réunir ──────────────────────────────────────────────────────────────


def _compter_oeufs(lignes: list[dict]) -> list[dict]:
    """Des jaunes et des blancs viennent des mêmes œufs : 2 jaunes et 3 blancs = 3 œufs."""
    total = {"": 0.0, "jaune": 0.0, "blanc": 0.0}
    autres, recettes = [], []
    for i in lignes:
        n = _parse_qty(i["quantite"])
        if n is None or i["unite"]:
            autres.append(i)
            continue
        total[i.get("variante") or ""] += n
        recettes += [r for r in (i.get("recettes") or [i.get("recette")]) if r and r not in recettes]
    nb = total[""] + max(total["jaune"], total["blanc"])
    return autres + ([{"nom": OEUFS, "quantite": _fmt_qty(nb), "unite": "", "recettes": recettes}] if nb else [])


def _precision(lignes: list[dict]) -> str:
    """« dont 2 rouges », « rouges » si tous le sont, « volaille, légumes »."""
    variantes = list(dict.fromkeys(i.get("variante") or "" for i in lignes))
    if lignes[0]["nom"] == OEUFS or not any(variantes):
        return ""

    def accorder(v: str) -> str:
        return _PLURIELS.get(v, v)

    if len(variantes) == 1:
        return accorder(variantes[0])
    if lignes[0].get("basique"):
        return ", ".join(v for v in variantes if v)
    out = []
    for v in filter(None, variantes):
        siennes = [i for i in lignes if i.get("variante") == v]
        somme = merge_ingredients([{**i, "recette": ""} for i in siennes])
        if len(somme) == 1 and somme[0]["quantite"]:
            s = somme[0]
            pluriel = (_parse_qty(s["quantite"]) or 0) > 1 or s["unite"]
            out.append(" ".join(x for x in (s["quantite"], s["unite"], accorder(v) if pluriel else v) if x))
        else:
            out.append(accorder(v))
    return "dont " + ", ".join(out)


def reunir(articles: list[dict]) -> list[dict]:
    """Une ligne par article et par unité, avec `basique` et `precision`."""
    par_nom: dict[str, list[dict]] = {}
    for a in articles:
        par_nom.setdefault(_normalize_form(a["nom"]), []).append(a)
    lignes = [i for n, v in par_nom.items() for i in (_compter_oeufs(v) if v[0]["nom"] == OEUFS else v)]
    out = merge_ingredients(lignes)
    for i in out:
        siens = par_nom[_normalize_form(i["nom"])]
        if siens[0].get("basique"):
            i["basique"] = True
        if p := _precision(siens):
            i["precision"] = p
    return out


def noms_du_placard(placard: list[str]) -> list[str]:
    """Le placard, avec les noms d'articles d'aujourd'hui : « cube de bouillon »,
    rangé avant la 2.1, vaut pour « bouillon ». Un nom plus précis que l'article
    (« oignon rouge ») ne cache pas tous les autres."""
    noms = set(placard)
    for p in placard:
        a = article({"nom": p})
        if a and (a["basique"] or not a["variante"]):
            noms.add(_normalize_form(a["nom"]))
    return sorted(noms)
