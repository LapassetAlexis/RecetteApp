"""Propositions de repas pour les cases vides d'une semaine. FONCTION PURE :
aucune lecture de base, d'horloge ni de hasard ; même entrée, même résultat.

Règles, dans l'ordre :
1. jamais deux fois le même plat (ou sa variante) dans la période ;
2. pas la même base (viande, poisson, œuf, végé) qu'au repas d'avant ou
   d'après ; levée seulement si plus rien d'autre ne convient ;
3. plats de saison (tags, sinon l'historique du plat) ; le soir, des plats simples et rapides ;
4. les plats mangés récemment passent derrière (moins de 4 semaines, ou moins
   que leur rythme habituel pour un plat fait au moins 5 fois) ;
5. soir : les restes du midi s'il en laisse (deux fois par semaine au plus),
   sinon un petit plat, après une soupe en automne et en hiver ; le premier
   soir et le samedi, un plat plaisir ;
6. repas complet : légume et féculent ajoutés s'ils manquent, en changeant de
   garniture d'un repas à l'autre."""

from datetime import date

from app.services.habitudes import de_routine, est_habitude
from app.services.profils import SOUPE, Catalogue, de_saison, meme_plat, moitie, saison

RECENT = 28                 # jours : en deçà, un plat passe derrière les autres
RYTHME_MIN = 14
RESTES_MAX = 2              # soirs de restes par semaine
LEGUMES = ("Haricots verts", "Brocolis", "Carottes", "Épinards", "Courgettes")
FECULENTS = ("Riz", "Pommes de terre", "Semoule", "Pâtes")
SALADE = "Salade verte"
_PROTEINES = frozenset("agneau boeuf canard dinde porc poulet saucisse saumon steak thon veau oeuf jambon".split())


def decrire(plats: list[dict], cotes: list[dict], entree: dict | None = None, reste_de: str = "") -> dict:
    """Repas posé dans une case, vu par les règles (profils des plats)."""
    bases = frozenset().union(*(p["bases"] for p in [*plats, *cotes])) if plats else frozenset()
    return {"plats": plats, "accompagnements": cotes, "entree": entree, "reste_de": reste_de, "bases": bases}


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
        self.premier = {m: min((j for j, mm in self.jours if mm == m), default=0) for m in ("midi", "soir")}

    def repas(self, creneau: tuple) -> dict | None:
        c = self.jours.get(creneau)
        return self.poses.get(c["cle"]) if c else None

    def voisins(self, case: dict) -> list[tuple[dict, dict]]:
        """(case, repas) posés juste avant et juste après chaque jour de la case."""
        out = []
        for j in case["jours"]:
            i = self.ordre.index((j, case["moment"]))
            for k in (i - 1, i + 1):
                if 0 <= k < len(self.ordre) and (r := self.repas(self.ordre[k])):
                    out.append((self.jours[self.ordre[k]], r))
        return out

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
        restes = [r["reste_de"] for r in self.poses.values() if r["reste_de"]]
        j = case["jours"][0]
        if case["moment"] != "soir" or not self.reglages["restes"] or len(restes) >= RESTES_MAX \
                or any((r := self.repas((j + d, "soir"))) and r["reste_de"] for d in (-1, 1)):
            return []
        out = []
        for jour in (j, j - 1):
            source = self.jours.get((jour, "midi"))
            repas = self.poses.get(source["cle"]) if source else None
            if (repas and not repas["reste_de"] and repas["plats"] and all(p["reste"] for p in repas["plats"])
                    and jour == max(source["jours"])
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
        """(mangé récemment, jours écoulés) d'un plat ou de ses variantes, à la
        date du repas."""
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
            if not p["notion_id"] or not p["bases"]:
                return False   # texte libre d'une seule fois, ou plat sans protéine connue
            if autre and (est_habitude(autre) or autre["masque"]):
                return False   # plat de l'autre moment de la journée
        if moment == "midi":
            return connu or not p["plaisir"]
        if plaisir:
            return p["plaisir"] or p["simple"]
        return (p["simple"] or connu) and not p["long"] and (p["simple"] or not p["plaisir"])

    def candidats(self, case: dict) -> list[dict]:
        """Plats possibles pour la case, du meilleur au moins bon."""
        jour, moment, plaisir = case["date"], case["moment"], self.plaisir(case)
        lie = len(case["jours"]) > 1
        titres = {m for r in self.poses.values() for p in r["plats"] for m in p["cle"].split()} & _PROTEINES
        profils = {p["cle"]: p for p in self.catalogue.tous()}
        for (k, m), h in self.habitudes.items():
            if m == moment and k not in profils and not de_routine(h):
                profils[k] = self.catalogue.trouver(h["nom"])
        tri = []
        for k, p in profils.items():
            h = self.habitudes.get((k, moment))
            if (h and de_routine(h)) or not self._convient(p, h, case, plaisir):
                continue
            recent, depuis = self._recent(k, h, jour)
            fois = h["fois"] if h else 0
            groupe = (2 if recent else 0) if h and est_habitude(h) else (3 if recent else 1) if fois else 5
            if fois >= 2 and not p["saisons"] and not h["moities"].get(moitie(jour)):
                groupe = 4   # sans tag de saison, mais jamais mangé en cette moitié de l'année
            if (moment == "midi" and case["jours"][0] == self.premier["midi"] and not lie and h and not recent
                    and h["debuts"] >= 3 and 5 * h["debuts"] >= 2 * h["fois"]):
                groupe = -1   # plat qui ouvre souvent la période
            piece = p["piece"] or bool(h and h["legumes"])
            adapte = (not piece) if lie else piece if moment == "midi" else p["plaisir"] if plaisir else True
            froid = moment == "soir" and saison(jour) == "Été" and not p["froid"]
            tri.append(((lie and not adapte, plaisir and not adapte, groupe, bool(titres & set(k.split())),
                         froid, not adapte, -depuis if recent else 0, -fois, p["nom"].lower()), {"id": k, "plat": p}))
        for cle_source, source in ([] if plaisir else self.source_de_restes(case)):
            groupe = 2 if len(source["jours"]) >= 3 else -1   # trois midis déjà : les restes en dernier recours
            tri.append(((False, False, groupe, False, False, False, 0, 0, cle_source),
                        {"id": f"restes:{cle_source}", "reste_de": cle_source, "source": source}))
        return [c for _t, c in sorted(tri, key=lambda t: t[0])]

    # ── Assiette ───────────────────────────────────────────────────────

    def _garniture(self, choix, voulus: set[str]) -> dict | None:
        """Garniture la moins servie de la semaine parmi `choix` (celle déjà
        affichée, `voulus`, reste)."""
        servis = [a["cle"] for r in self.poses.values() for a in r["accompagnements"]]
        options = [self.catalogue.trouver(n) for n in choix]
        options = [p for p in options if p["notion_id"]] or options[:1]
        garde = [p for p in options if p["cle"] in voulus]
        return min(garde or options, key=lambda p: servis.count(p["cle"]), default=None)

    def composer(self, case: dict, cand: dict, voulus: set[str] = frozenset()) -> dict:
        """Repas complet autour d'un candidat : entrée, plat, légume, féculent."""
        soir = case["moment"] == "soir"
        froid = moitie(case["date"]) == "froide"
        soupe = self.catalogue.trouver(SOUPE)
        if "reste_de" in cand:
            source = self.poses[cand["source"]["cle"]]
            return {**decrire(source["plats"], [], soupe if froid and self.reglages["soupe"] else None,
                              cand["reste_de"]), "cotes_source": source["accompagnements"], "id": cand["id"],
                    "avec": cand["source"]["cle"] if cand["source"]["cle"] in self.propres else ""}
        p = cand["plat"]
        h = self.habitudes.get((p["cle"], case["moment"]))
        cotes = [self.catalogue.trouver(n) for n in (h["accompagnements"] if h else [])]
        entree = soupe if (soir and froid and self.reglages["soupe"] and (p["simple"] or not p["plaisir"])
                           and not self.plaisir(case)) else None
        choix = h and (h["legumes"] or h["feculents"])
        connu = p["piece"] or choix or (p["notion_id"] and not p["vide"])
        if connu and not (h and h["fixe"]):
            if not entree and not any(x["legume"] for x in [p, *cotes]):
                options = (h["legumes"] if choix else ()) or ((SALADE,) if soir else LEGUMES)
                cotes.append(self._garniture(options, voulus))
            if not soir and not any(x["feculent"] for x in [p, *cotes]):
                cotes.append(self._garniture((h["feculents"] if choix else ()) or FECULENTS, voulus))
        cotes = [c for c in cotes if c]
        return {**decrire([p], cotes, entree), "avec": "",
                "id": "|".join([cand["id"], *(c["cle"] for c in cotes)])}

    def admis(self, case: dict, repas: dict, strict: bool = True) -> bool:
        """Respecte « jamais deux fois le même plat » et, si `strict`, « pas la
        même base qu'au repas voisin » (un repas et ses propres restes exceptés)."""
        if not repas["reste_de"]:
            k = repas["plats"][0]["cle"]
            if any(meme_plat(k, p["cle"]) for r in self.poses.values() if not r["reste_de"] for p in r["plats"]):
                return False
        if not strict:
            return True
        siens = {f"{j}:{case['moment']}" for j in case["jours"]}
        return not any(repas["bases"] & r["bases"] and r["reste_de"] not in siens
                       and repas["reste_de"] not in {f"{j}:{c['moment']}" for j in c["jours"]}
                       for c, r in self.voisins(case))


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

