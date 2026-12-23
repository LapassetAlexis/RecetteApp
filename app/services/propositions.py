"""Propositions de repas pour les cases vides d'une semaine. FONCTION PURE :
aucune lecture de base, d'horloge ni de hasard ; même entrée, même résultat.

Interdits (`_convient`, `admis`) : deux fois le même plat dans la période, un
plat hors saison, trop long un soir, et, sauf si rien d'autre ne convient, la
même base (viande, poisson, œuf, végé) qu'au repas voisin ou deux plats du même
genre dans la semaine (deux bruschettas, deux plats de pâtes…).

Parmi le reste, le plat qui a le plus de points (`_Semaine.points`, barème
ci-dessous) est proposé, « Autre » passe au suivant.

Repas complet : légume et féculent ajoutés s'ils manquent, en changeant de
garniture d'un repas à l'autre ; soupe en entrée des petits plats du soir, en
automne et en hiver."""

from datetime import date
from zlib import crc32

from app.services.habitudes import de_routine, est_habitude
from app.services.profils import SOUPE, VIANDES, Catalogue, de_saison, meme_plat, moitie, saison

# Barème, en points.
HABITUDE_MIN, HABITUDE_MAX = 2, 5   # un point par fois déjà mangé, entre ces bornes
A_ESSAYER = 8               # recette choisie jamais faite, si la semaine en attend une ; en moins sinon
RESTES = 22                 # soir qui finit un midi
PAS_PLAISIR = 8             # en moins : plat ordinaire un soir plaisir, ou l'inverse
EN_QUANTITE = 12            # midi de plusieurs jours : plat qui se cuisine d'avance et se réchauffe
OUVRE = 3                   # plat qui ouvre souvent la semaine
TOUR = 5                    # chaque plat a son tour une semaine sur trois : 10, 5 ou 0 points
RECENT_MOINS = 20           # mangé la veille ; diminue jusqu'à 0 au bout de `RECENT` jours
PEU_PROTEINE = 5            # en moins : sous `PROTEINES_MIN`
JAMAIS = 6                  # en moins : jamais fait, et pas choisi comme recette à essayer
REPETITION = 4              # en moins : viande déjà citée dans la semaine, ou même base que la veille au même moment
AUTRE_MOITIE, CHAUD_EN_ETE = 8, 3   # en moins
PIECE = 1                   # midi d'un jour : viande ou poisson simple et ses garnitures

RECENT = 28                 # jours
RYTHME_MIN = 14
MIDIS_A_ESSAYER = 2         # jours par semaine
RESTES_MAX = 2              # midis resservis par semaine
PROTEINES_MIN, PROTEINES_MAX = 25, 45   # g par part : repère ; au-delà du second, plus de points
SOUPE_RICHE = 15            # g par part : soupe qui compte dans les protéines
LEGUMES = ("Haricots verts", "Brocolis", "Carottes", "Épinards", "Courgettes")
FECULENTS = ("Riz", "Pommes de terre", "Semoule", "Pâtes")
SALADE = "Salade verte"


def decrire(plats: list[dict], cotes: list[dict], entree: dict | None = None, reste_de: str = "",
            finit: str = "") -> dict:
    """Repas posé dans une case, vu par les règles (profils des plats). `finit` :
    midi dont il cuisine un reste (« 1:midi »), `reste_de` s'il le ressert."""
    bases = frozenset().union(*(p["bases"] for p in [*plats, *cotes])) if plats else frozenset()
    return {"plats": plats, "accompagnements": cotes, "entree": entree, "reste_de": reste_de,
            "finit": finit or reste_de, "bases": bases}


class _Semaine:
    """Cases de la période, repas déjà posés et propositions en cours."""

    def __init__(self, cases: list[dict], habitudes: list[dict], catalogue: Catalogue, reglages: dict):
        self.cases, self.catalogue, self.reglages = cases, catalogue, reglages
        self.jours = {(j, c["moment"]): c for c in cases for j in c["jours"]}
        self.ordre = sorted({(j, m) for j in range(1, 8) for m in ("midi", "soir")}, key=lambda k: (k[0], k[1]))
        self.poses = {c["cle"]: c["repas"] for c in cases if c["repas"]}
        self.propres: set[str] = set()       # cases remplies par une proposition
        self.habitudes = {(h["cle"], h["moment"]): h for h in habitudes}
        self._derniers: dict[str, str] = {}
        self.soupe = catalogue.trouver(SOUPE)
        self.semaine = min((c["date"] for c in cases), default=date.min).toordinal() // 7
        self.premier = {m: min((j for j, mm in self.jours if mm == m), default=0) for m in ("midi", "soir")}

    def repas(self, creneau: tuple) -> dict | None:
        c = self.jours.get(creneau)
        return self.poses.get(c["cle"]) if c else None

    def voisins(self, case: dict) -> list[dict]:
        """Repas posés juste avant et juste après chaque jour de la case."""
        rangs = [self.ordre.index((j, case["moment"])) + d for j in case["jours"] for d in (-1, 1)]
        return [r for k in rangs if 0 <= k < len(self.ordre) and (r := self.repas(self.ordre[k]))]

    # ── Soirs ──────────────────────────────────────────────────────────

    def plaisir(self, case: dict) -> bool:
        """Soir plaisir : le premier de la période, puis le samedi (à deux
        jours au moins d'un autre plat plaisir)."""
        if case["moment"] != "soir":
            return False
        j = case["jours"][0]
        proches = [r for d in (-1, 1) if (r := self.repas((j + d, "soir")))]
        if any(p["plaisir"] for r in proches for p in r["plats"]):
            return False
        return j == self.premier["soir"] or case["date"].weekday() == 5

    def source_de_restes(self, case: dict) -> list[tuple[str, dict]]:
        """Midis du jour ou de la veille dont le soir peut finir les restes."""
        restes = {r["finit"] for r in self.poses.values()}
        j = case["jours"][0]
        proches = [r for d in (-1, 1) if (r := self.repas((j + d, "soir")))]
        if (case["moment"] != "soir" or not self.reglages["restes"] or self.plaisir(case)
                or any(r["finit"] or any(p["cuisine_reste"] for p in r["plats"]) for r in proches)):
            return []
        out = []
        for jour in (j, j - 1):
            source = self.jours.get((jour, "midi"))
            repas = self.poses.get(source["cle"]) if source else None
            if (repas and not repas["reste_de"] and repas["plats"] and jour == max(source["jours"])
                    and not any(f"{d}:midi" in restes for d in source["jours"])):
                out.append((f"{jour}:midi", source))
        return out

    # ── Candidats d'une case ───────────────────────────────────────────

    def _dernier(self, k: str) -> str:
        """Dernière fois (AAAA-MM-JJ) d'un plat ou d'une variante, "" si jamais."""
        if k not in self._derniers:
            self._derniers[k] = max((h["dernier"] for (c, _m), h in self.habitudes.items()
                                     if h["dernier"] and meme_plat(c, k)), default="")
        return self._derniers[k]

    def _recent(self, k: str, h: dict | None, jour: date) -> tuple[bool, int]:
        """(mangé récemment, jours écoulés) d'un plat ou de ses variantes ce jour-là."""
        dernier = self._dernier(k)
        if not dernier:
            return False, 9999
        depuis = (jour - date.fromisoformat(dernier)).days
        seuil = RECENT
        if h and h["fois"] >= 5:   # plat très régulier : récent au regard de son propre rythme
            duree = (date.fromisoformat(h["dernier"]) - date.fromisoformat(h["premier"])).days
            seuil = min(RECENT, max(RYTHME_MIN, duree // (h["fois"] - 1)))
        return depuis < seuil, depuis

    def _convient(self, p: dict, h: dict | None, case: dict, plaisir: bool) -> bool:
        moment = case["moment"]
        autre = self.habitudes.get((p["cle"], "soir" if moment == "midi" else "midi"))
        if (h and h["masque"]) or not p["cle"] or not p["repas"] or p["garniture"] or p["soupe"] \
                or not de_saison(p, case["date"]) or p["moment"] not in ("", moment):
            return False
        connu = bool(h) and est_habitude(h)
        if not connu:
            if not p["notion_id"] or not p["bases"] or p["piece"]:
                return False   # texte libre d'une seule fois, plat sans base connue, ingrédient seul
            if autre and (est_habitude(autre) or autre["masque"]):
                return False   # plat de l'autre moment de la journée
        if moment == "midi":
            return connu or not p["plaisir"]
        if plaisir:
            return p["plaisir"] or p["simple"]
        return (p["simple"] or connu) and not p["long"] and (p["simple"] or not p["plaisir"])

    def nouveau(self, p: dict) -> bool:
        """Recette choisie (« À essayer », Midi ou Soir), ni faite ni écartée."""
        return p["a_essayer"] and not any(h["fois"] or h["masque"] for m in ("midi", "soir")
                                          if (h := self.habitudes.get((p["cle"], m))))

    def _attend_nouveau(self, case: dict) -> bool:
        """Une recette à essayer un soir sur deux, et deux midis par semaine."""
        def essai(r: dict | None) -> bool:
            return bool(r) and not r["reste_de"] and any(self.nouveau(p) for p in r["plats"])
        if case["moment"] == "soir":
            return not any(essai(self.repas((case["jours"][0] + d, "soir"))) for d in (-1, 1))
        faits = sum(len(c["jours"]) for c in self.cases if c["moment"] == "midi" and essai(self.poses.get(c["cle"])))
        return faits + len(case["jours"]) <= MIDIS_A_ESSAYER

    def points(self, p: dict, case: dict, restes: bool = False) -> float:
        """Points d'un plat dans une case (barème en tête de module)."""
        jour, moment = case["date"], case["moment"]
        h = self.habitudes.get((p["cle"], moment))
        fois = h["fois"] if h else 0
        total = RESTES if restes else 0
        if p["proteines"] is not None:
            total += (min(p["proteines"], PROTEINES_MAX) - PROTEINES_MIN) / 5
            total -= PEU_PROTEINE if p["proteines"] < PROTEINES_MIN else 0
        if restes and not p["cuisine_reste"]:
            return total   # le midi resservi tel quel : déjà choisi, ni récent ni répété
        if self.nouveau(p):
            total += A_ESSAYER if self._attend_nouveau(case) else -A_ESSAYER
        elif h and est_habitude(h):
            total += min(max(fois, HABITUDE_MIN), HABITUDE_MAX)
        else:
            total += fois or -JAMAIS
        total += TOUR * ((self.semaine - crc32(p["cle"].encode())) % 3)
        recent, depuis = self._recent(p["cle"], h, jour)
        total -= RECENT_MOINS * (1 - depuis / RECENT) if recent else 0
        if fois >= 2 and not p["saisons"] and not h["moities"].get(moitie(jour)):
            total -= AUTRE_MOITIE   # sans tag de saison, mais jamais mangé en cette moitié de l'année
        titres = {m for r in self.poses.values() for x in r["plats"] for m in x["cle"].split()}
        total -= REPETITION if titres & VIANDES & set(p["cle"].split()) and not restes else 0
        proches = [r for j in case["jours"] for d in (-1, 1) if (r := self.repas((j + d, moment)))]
        total -= REPETITION if any(p["bases"] & r["bases"] for r in proches) else 0
        if moment == "soir":
            total -= PAS_PLAISIR * (p["plaisir"] != self.plaisir(case))
            return total - CHAUD_EN_ETE * (saison(jour) == "Été" and not p["froid"])
        if len(case["jours"]) > 1:
            return total + EN_QUANTITE * p["lot"]
        total += PIECE * bool(p["piece"] or (h and h["legumes"]))
        ouvre = case["jours"][0] == self.premier["midi"] and h and h["debuts"] >= 3 and 5 * h["debuts"] >= 2 * fois
        return total + OUVRE * bool(ouvre)

    def candidats(self, case: dict) -> list[dict]:
        """Plats possibles pour la case, du meilleur au moins bon."""
        moment, plaisir = case["moment"], self.plaisir(case)
        profils = {p["cle"]: p for p in self.catalogue.tous()}
        for (k, m), h in self.habitudes.items():
            if m == moment and k not in profils and not de_routine(h):
                profils[k] = self.catalogue.trouver(h["nom"])
        sources = self.source_de_restes(case)
        out = []
        for k, p in profils.items():
            h = self.habitudes.get((k, moment))
            if (h and de_routine(h)) or not self._convient(p, h, case, plaisir):
                continue
            cand = {"id": k, "plat": p}
            if p["cuisine_reste"]:   # seulement après un midi de cette viande ou de ce poisson
                source = next((c for c, s in sources if any(
                    not x["lot"] and p["cuisine_reste"] & set(x["cle"].split())
                    for x in self.poses[s["cle"]]["plats"])), None)
                if not source:
                    continue
                cand["finit"] = source
            out.append((-self.points(p, case, bool(p["cuisine_reste"])), p["nom"].lower(), cand))
        resservis = sum(bool(r["reste_de"]) for r in self.poses.values())
        for creneau, source in sources if resservis < RESTES_MAX else []:
            plats = self.poses[source["cle"]]["plats"]
            if all(p["reste"] for p in plats):
                out.append((-min(self.points(p, case, True) for p in plats), creneau,
                            {"id": f"restes:{creneau}", "reste_de": creneau, "source": source}))
        return [c for *_t, c in sorted(out, key=lambda t: t[:2])]

    # ── Assiette ───────────────────────────────────────────────────────

    def _garniture(self, choix, voulus: set[str]) -> dict | None:
        """Garniture la moins servie de la semaine parmi `choix` (celle déjà
        affichée, `voulus`, reste)."""
        servis = [a["cle"] for r in self.poses.values() for a in r["accompagnements"]]
        options = [self.catalogue.trouver(n) for n in choix]
        options = [p for p in options if p["notion_id"]] or options[:1]
        garde = [p for p in options if p["cle"] in voulus]
        return min(garde or options, key=lambda p: servis.count(p["cle"]), default=None)

    def _entree(self, case: dict, plats: list[dict], voulus: set[str] | None) -> dict | None:
        """Soupe avant un petit plat du soir ; une fois par semaine, une soupe
        riche à essayer devant un plat connu."""
        if (case["moment"] != "soir" or moitie(case["date"]) != "froide" or not self.reglages["soupe"]
                or self.plaisir(case) or not all(p["leger"] for p in plats)):
            return None
        riches = [p for p in self.catalogue.tous()
                  if p["soupe"] and not p["cuisine_reste"] and p["moment"] == "soir" and self.nouveau(p)
                  and (p["proteines"] or 0) >= SOUPE_RICHE and de_saison(p, case["date"])]
        servies = {r["entree"]["cle"] for r in self.poses.values() if r["entree"]}
        if voulus is not None:   # déjà affichée : ne change pas
            riches = [p for p in riches if p["cle"] in voulus]
        elif any(self.nouveau(p) for p in plats) or servies - {self.soupe["cle"]}:
            riches = []
        return riches[self.semaine % len(riches)] if riches else self.soupe

    def composer(self, case: dict, cand: dict, voulus: set[str] | None = None) -> dict:
        """Repas complet autour d'un candidat : entrée, plat, légume, féculent.
        `voulus` : garnitures et soupe déjà affichées, à garder."""
        soir = case["moment"] == "soir"
        source = self.jours[(int(c[0]), "midi")]["cle"] if (c := cand.get("reste_de") or cand.get("finit")) else ""
        avec = source if source in self.propres else ""
        plats = self.poses[source]["plats"] if "reste_de" in cand else [cand["plat"]]
        entree = self._entree(case, plats, voulus)
        riche = [entree["cle"]] if entree and entree is not self.soupe else []
        if "reste_de" in cand:
            return {**decrire(plats, [], entree, cand["reste_de"]), "avec": avec,
                    "cotes_source": self.poses[source]["accompagnements"], "id": "|".join([cand["id"], *riche])}
        p = cand["plat"]
        h = self.habitudes.get((p["cle"], case["moment"]))
        cotes = [self.catalogue.trouver(n) for n in (h["accompagnements"] if h else [])]
        choix = h and (h["legumes"] or h["feculents"])
        connu = p["piece"] or choix or (p["notion_id"] and not p["vide"])
        if connu and not (h and h["fixe"]):
            if not entree and not any(x["legume"] for x in [p, *cotes]):
                options = (h["legumes"] if choix else ()) or ((SALADE,) if soir else LEGUMES)
                cotes.append(self._garniture(options, voulus or set()))
            if not soir and not any(x["feculent"] for x in [p, *cotes]):
                cotes.append(self._garniture((h["feculents"] if choix else ()) or FECULENTS, voulus or set()))
        cotes = [c for c in cotes if c]
        return {**decrire([p], cotes, entree, finit=cand.get("finit", "")), "avec": avec,
                "id": "|".join([cand["id"], *(c["cle"] for c in cotes), *riche])}

    def admis(self, case: dict, repas: dict, strict: bool = True) -> bool:
        """Respecte « jamais deux fois le même plat » et, si `strict`, « pas deux
        plats du même genre dans la semaine » et « pas la même base qu'au repas
        voisin » (les restes ne comptent pas : leur midi a déjà compté)."""
        if not repas["reste_de"]:
            plat = repas["plats"][0]
            autres = [p for r in self.poses.values() if not r["reste_de"] for p in r["plats"]]
            if any(meme_plat(plat["cle"], p["cle"]) for p in autres):
                return False
            if strict and plat["genre"] and any(p["genre"] == plat["genre"] for p in autres):
                return False
        return not strict or bool(repas["finit"]) or not any(repas["bases"] & r["bases"] and not r["finit"]
                                                             for r in self.voisins(case))


def proposer(cases: list[dict], habitudes: list[dict], catalogue: Catalogue, reglages: dict,
             affichees: dict[str, str] | None = None, vues: dict[str, list[str]] | None = None) -> dict[str, dict]:
    """{clé de case: repas proposé} pour les cases vides (`repas` à None).

    `cases` : une par repas cuisiné, dans l'ordre : {cle « 1:midi », moment,
    jours [1, 2] (midis liés), date du premier jour, repas (cf. `decrire`) ou
    None ; `proposer` à False pour une case à laisser vide}.
    `affichees` ({clé: id}) : propositions déjà à l'écran, gardées tant qu'elles
    respectent les règles, pour que toucher une case ne change pas les autres.
    `vues` ({clé: [id de plat]}) : plats déjà refusés par « Autre » ; une fois
    tous vus, on recommence au début (`tour` vaut alors True).

    Chaque repas porte `id`, `avec` (case proposée dont il finit les restes) et
    `tour`."""
    affichees, vues = affichees or {}, vues or {}
    s = _Semaine(cases, habitudes, catalogue, reglages)
    vides = sorted((c for c in cases if not c["repas"] and c.get("proposer", True)),
                   key=lambda c: (c["jours"][0], c["moment"]))
    out: dict[str, dict] = {}

    def _poser(case: dict, repas: dict, tour: bool = False) -> None:
        s.poses[case["cle"]] = repas
        s.propres.add(case["cle"])
        out[case["cle"]] = {**repas, "tour": tour}

    for case in vides:
        plat, *cotes = str(affichees.get(case["cle"]) or "").split("|")
        cand = next((c for c in s.candidats(case) if c["id"] == plat), None) if plat else None
        if cand and s.admis(case, repas := s.composer(case, cand, set(cotes))):
            _poser(case, repas)
    for case in vides:
        if case["cle"] in out:
            continue
        deja = vues.get(case["cle"]) or []
        repas = [(c["id"], s.composer(case, c)) for c in s.candidats(case)]
        strict = [r for r in repas if s.admis(case, r[1])]
        essais = [(strict, set(deja), False), (strict, set(deja[-1:]), True)]
        if not strict:
            larges = [r for r in repas if s.admis(case, r[1], strict=False)]
            essais = [(larges, set(deja), False), (larges, set(deja[-1:]), True), (larges, set(), True)]
        for liste, exclus, tour in [*essais, (strict, set(), True)]:
            choisi = next((r for k, r in liste if k not in exclus), None)
            if choisi:
                _poser(case, choisi, tour)
                break
    return out


def cle_plat(ident: str) -> str:
    """Partie « plat » d'un id de proposition (sans ses garnitures)."""
    return str(ident).split("|", 1)[0]

