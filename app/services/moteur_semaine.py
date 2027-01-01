"""Le choix des repas d'une semaine. Fonctions pures : les mêmes données donnent
toujours la même semaine, et aucune IA n'intervient.

Le choix se fait sur la SEMAINE, pas repas par repas : chaque plat a une note
propre (avis, dernière fois, temps, protéines, fraîcheur), et la semaine entière
perd des points quand un repère manque. On part des meilleurs plats, puis on
change un repas à la fois tant que l'ensemble s'améliore.

Repères (pour 7 jours, réduits si la période est plus courte) : des légumes à
chaque repas, 2 poissons dont 1 gras, 2 repas de légumes secs, viande rouge
500 g et charcuterie 150 g au plus, 25 g de protéines par part.

Un repas (`case`) : {cle, date, moment, convives, presents: [personnes], role,
delai: jours depuis les courses ou None}. Rôles : `gros` (son reste sert plus tard),
`duo` (deux midis), `soir`, `midi`."""

import zlib
from datetime import date

from app.services.aliments import LEGUMES_MIN, LONGUE
from app.services.avis import ADORE, CA_VA, NON
from app.services.profils import saison

# ── Barème ──────────────────────────────────────────────────────────────
PROTEINES_MIN = 25
SOIR_MINUTES, SOIR_INGREDIENTS = 30, 8
SEUL_INGREDIENTS = 8
ACCOMPAGNEMENT = 10            # g de protéines : en dessous, et sans viande ni œuf, ce n'est pas un repas
MIDI_MINUTES, SEUL_MINUTES, WEEKEND_MINUTES = 40, 20, 75
POISSONS, LEGUMES_SECS = 2, 2
ROUGE_MAX, CHARCUTERIE_MAX = 500, 150
NOUVEAUTES_MAX = 2
RETOUR_JOURS = 21               # un plat adoré ne revient pas avant trois semaines
ETOILES = {5: 9, 4: 6, 3: 0, 2: -8, 1: -20}     # point de départ, tant que personne n'a noté
CANDIDATS = 24
TOURS = 4
ESSAIS = 4

GROUPES = ("poisson", "gras", "legsec")


def cle_plat(f: dict) -> str:
    return f["id"] or f["cle"]


def objectifs(nb_jours: int) -> dict[str, int]:
    """Repères d'une période de `nb_jours` jours."""
    if nb_jours >= 6:
        return {"poisson": POISSONS, "gras": 1, "legsec": LEGUMES_SECS}
    return {"poisson": 1, "gras": 0, "legsec": 1} if nb_jours >= 3 else {"poisson": 0, "gras": 0, "legsec": 0}


def _jours(avant: str, apres: str) -> int:
    return (date.fromisoformat(apres) - date.fromisoformat(avant)).days


def frais(f: dict, case: dict) -> bool:
    """Les ingrédients tiennent-ils jusqu'au repas, achetés au bon passage ?"""
    if case["delai"] is None:
        return f["garde"] >= LONGUE
    return f["garde"] >= case["delai"]


def de_saison(f: dict, case: dict) -> bool:
    return int(case["date"][5:7]) in f["mois"]


def origine(f: dict, case: dict) -> str:
    """Repas déjà prévu dont cette recette « de reste » se sert ; "" si aucun."""
    return next((a["cle"] for a in reversed(case.get("avant") or []) if f["du_reste"] <= a["mots"]), "")


def _seul(f: dict, case: dict, souple: int) -> bool:
    """Déjeuner d'une seule personne : très simple, vite fait, jamais au four."""
    limite, nb = (30, 10) if souple else (SEUL_MINUTES, SEUL_INGREDIENTS)
    if case["role"] == "duo":
        limite += 10                # cuisiné une fois pour deux midis
    return not f["four"] and f["nb_ingredients"] <= nb and (f["duree"] <= limite if f["duree"] else f["simple"])


def admissible(f: dict, case: dict, souple: int = 0) -> bool:
    """Le plat convient-il à ce moment ? `souple` 1 puis 2 : quand le livre est
    trop court pour remplir la semaine, on desserre plutôt que de laisser un trou."""
    if not f["repas"] or f["garniture"]:
        return False
    if f["du_reste"] and not origine(f, case):
        return False
    if souple >= 2:
        return True
    if not de_saison(f, case) or (not f["bases"] and not f["soupe"] and (f["proteines"] or 99) < ACCOMPAGNEMENT):
        return False
    if case["convives"] == 1 and case["moment"] == "midi" and case["role"] != "gros" and not _seul(f, case, souple):
        return False
    if not souple and not frais(f, case):
        return False                    # il faudrait retourner au magasin pour ce seul plat
    if f["vide"] or (f["moment"] and f["moment"] != case["moment"] and not souple):
        return False
    if case["role"] in ("gros", "duo"):
        return f["reste"] and (case["role"] == "gros" or f["duree"] <= WEEKEND_MINUTES)
    if case["role"] == "soir":
        limite, nb = (45, 12) if souple else (SOIR_MINUTES, SOIR_INGREDIENTS)
        return f["nb_ingredients"] <= nb and (f["duree"] <= limite if f["duree"] else f["simple"])
    limite = WEEKEND_MINUTES if date.fromisoformat(case["date"]).weekday() >= 5 else MIDI_MINUTES
    limite += 20 * souple
    return f["duree"] <= limite if f["duree"] else f["simple"] or bool(souple)


def _gout(f: dict, case: dict, avis: dict) -> float:
    """Avis des personnes à table ; ceux des absents ne comptent pas."""
    donnes = avis.get(cle_plat(f)) or {}
    if not donnes:
        return ETOILES.get(f["etoiles"], 0)
    presents = [donnes[p] for p in case["presents"] if p in donnes] if case["presents"] else list(donnes.values())
    return -60 * presents.count(NON) + 10 * presents.count(ADORE) + 2 * presents.count(CA_VA)


def note(f: dict, case: dict, ctx: dict) -> float:
    """Note propre d'un plat pour un repas, sans regarder le reste de la semaine."""
    total = _gout(f, case, ctx["avis"])
    dernier = ctx["derniers"].get(cle_plat(f))
    if dernier:
        ecart = abs(_jours(dernier, case["date"]))
        total += -70 if ecart < 10 else -35 if ecart < RETOUR_JOURS else min(8, ecart / 14)
    else:
        total -= 3
    if f["saisons"] and saison(date.fromisoformat(case["date"])) not in f["saisons"]:
        total -= 18
    if not de_saison(f, case):
        total -= 60                 # dernier recours seulement
    if case["convives"] == 1 and case["moment"] == "midi" and f["four"]:
        total -= 60
    if not frais(f, case):
        total -= 35
    g = f["proteines"]
    total += -3 if g is None else 7 if g >= PROTEINES_MIN else -4 if g >= 15 else -12
    total += 5 if (f["legumes"] or 0) >= LEGUMES_MIN else -1 if f["legumes"] is None else -3
    if case["role"] == "gros":
        total += 6 * f["lot"] + (0 if case["delai"] is None or f["duree"] else -2)
    elif f["soupe"] and case["role"] != "soir":
        total -= 10
    if f["piece"]:
        total -= 6
    # Départage stable, différent d'une période à l'autre.
    return total + (zlib.crc32(f"{ctx['graine']}{cle_plat(f)}".encode()) % 100) / 40


def bilan(repas: list[dict], nb_jours: int) -> dict:
    """Ce que la semaine apporte. `repas` : fiches mangées, restes compris
    (None : plat sans fiche). Un chiffre incertain n'entre dans aucun total."""
    fiches = [f for f in repas if f]
    surs = [f["proteines"] for f in fiches if f["proteines"] is not None]
    but = objectifs(nb_jours)
    b = {
        "repas": len(repas), "proteines": sum(g >= PROTEINES_MIN for g in surs), "a_verifier": len(repas) - len(surs),
        "legumes": sum((f["legumes"] or 0) >= LEGUMES_MIN for f in fiches),
        "legumes_inconnus": sum(f["legumes"] is None for f in fiches) + len(repas) - len(fiches),
        **{g: sum(f[g] for f in fiches) for g in GROUPES},
        "rouge": sum(f["groupes"].get("rouge", 0) for f in fiches),
        "charcuterie": sum(f["groupes"].get("charcuterie", 0) for f in fiches), "but": but,
    }
    poissons = but["poisson"] - b["poisson"]
    b["manques"] = [m for m in (
        "un poisson" if poissons == 1 else "du poisson" if poissons > 1 else "",
        "un poisson gras" if b["gras"] < but["gras"] <= b["poisson"] else "",
        "un repas de légumes secs" if b["legsec"] < but["legsec"] else "",
    ) if m]
    b["trop"] = [m for m in ("de viande rouge" if b["rouge"] > ROUGE_MAX else "",
                             "de charcuterie" if b["charcuterie"] > CHARCUTERIE_MAX else "") if m]
    return b


def _penalites(choix: dict[str, dict], poids: dict[str, int], fixes: list[dict], ctx: dict) -> float:
    """Ce que la semaine perd. `poids` : nombre de repas que nourrit chaque choix."""
    manges = [f for cle, f in choix.items() for _ in range(poids[cle])] + fixes
    b = bilan(manges, ctx["nb_jours"])
    perte = sum(cout * max(0, b["but"][g] - b[g]) for g, cout in (("poisson", 34), ("gras", 24), ("legsec", 40)))
    perte += max(0, b["poisson"] - 3) * 12
    perte += 25 * (b["rouge"] > ROUGE_MAX) + 20 * (b["charcuterie"] > CHARCUTERIE_MAX)
    uniques = list(choix.values()) + fixes
    cles = [cle_plat(f) for f in uniques]
    perte += 80 * (len(cles) - len(set(cles)))
    genres = [f["genre"] for f in uniques if f["genre"]]
    perte += 18 * (len(genres) - len(set(genres)))
    nouveaux = sum(cle_plat(f) not in ctx["derniers"] for f in choix.values())
    perte += 14 * max(0, nouveaux - NOUVEAUTES_MAX) * (len(ctx["derniers"]) >= 15)
    perte += 14 * max(0, sum(f["plaisir"] for f in uniques) - 1)
    suite = [choix[c] for c in sorted(choix)]           # deux viandes de même base d'affilée
    perte += sum(4 for a, z in zip(suite, suite[1:], strict=False) if a["bases"] and a["bases"] == z["bases"])
    return perte


def candidats(case: dict, fiches: list[dict], ctx: dict, exclus: set[str] = frozenset()) -> list[dict]:
    """Les meilleurs plats d'un repas, avec toujours quelques poissons et légumes
    secs : sans eux, aucun échange ne pourrait rééquilibrer la semaine."""
    for souple in (0, 1, 2):
        ok = [f for f in fiches if cle_plat(f) not in exclus and admissible(f, case, souple)]
        if len(ok) >= 3:
            break
    ok.sort(key=lambda f: (-note(f, case, ctx), cle_plat(f)))
    gardes = ok[:CANDIDATS]
    for g in GROUPES:
        gardes += [f for f in ok if f[g]][:5]
    return list({cle_plat(f): f for f in gardes}.values())


def choisir(cases: list[dict], fiches: list[dict], ctx: dict, fixes: list[dict] | None = None) -> dict[str, dict]:
    """{cle du repas: fiche} pour toutes les cases à remplir. `fixes` : fiches
    des repas déjà prévus dans la période. `ctx` : {avis, derniers, nb_jours, graine}."""
    fixes = fixes or []
    pris = {cle_plat(f) for f in fixes}
    ordre = sorted(cases, key=lambda c: (("gros", "duo", "soir", "midi").index(c["role"]), c["cle"]))
    listes = {c["cle"]: candidats(c, fiches, ctx, pris) for c in ordre}
    notes = {c["cle"]: {cle_plat(f): note(f, c, ctx) for f in listes[c["cle"]]} for c in ordre}
    poids = {c["cle"]: c.get("repas", 1) for c in ordre}

    def total(essai: dict[str, dict]) -> float:
        return sum(notes[k][cle_plat(f)] for k, f in essai.items()) - _penalites(essai, poids, fixes, ctx)

    def ameliorer(choix: dict[str, dict], garde: str = "") -> dict[str, dict]:
        """Change un repas à la fois, sauf `garde`, tant que la semaine y gagne."""
        for _ in range(TOURS):
            change = False
            for k in listes:
                if not listes[k] or k == garde:
                    continue
                meilleur = max(listes[k], key=lambda f: (round(total({**choix, k: f}), 6), cle_plat(f)))
                if k not in choix or total({**choix, k: meilleur}) > total(choix) + 1e-6:
                    choix[k], change = meilleur, True
            if not change:
                break
        return choix

    choix = ameliorer({})
    # Un repère manque encore : on impose un plat qui l'apporte et on refait le
    # reste autour. Gardé seulement si la semaine entière y gagne.
    for g in GROUPES:
        manges = [f for k, f in choix.items() for _ in range(poids[k])] + fixes
        if sum(f[g] for f in manges) >= objectifs(ctx["nb_jours"])[g]:
            continue
        essais = [{**choix, k: f} for k in choix for f in listes[k] if f[g] and not choix[k][g]]
        essais = sorted(essais, key=total, reverse=True)[:ESSAIS]
        impose = [next(k for k in choix if e[k] is not choix[k]) for e in essais]
        choix = max([choix, *(ameliorer(e, k) for e, k in zip(essais, impose, strict=True))], key=total)
    return choix


def autre(case: dict, fiches: list[dict], ctx: dict, fixes: list[dict], vus: set[str]) -> dict | None:
    """Le meilleur plat pas encore montré pour ce repas, semaine comprise."""
    pris = {cle_plat(f) for f in fixes} | vus
    liste = candidats(case, fiches, ctx, pris)
    return max(liste, key=lambda f: note(f, case, ctx) - _penalites(
        {case["cle"]: f}, {case["cle"]: case.get("repas", 1)}, fixes, ctx), default=None)


def accompagnement(f: dict, garnitures: list[dict], case: dict, deja: set[str]) -> dict | None:
    """Des légumes à côté d'un plat qui n'en a pas assez ; None si l'assiette est
    complète, si on ne sait pas, ou si le livre n'a rien qui tienne jusque-là."""
    if (f["legumes"] or 0) >= LEGUMES_MIN or (f["legumes"] is None and f["legume"]):
        return None
    limite = SOIR_MINUTES if case["role"] == "soir" else MIDI_MINUTES
    jour = date.fromisoformat(case["date"])
    ok = [g for g in garnitures if frais(g, case) and g["duree"] <= limite
          and de_saison(g, case) and (not g["saisons"] or saison(jour) in g["saisons"])]
    ok.sort(key=lambda g: (g["id"] in deja, zlib.crc32(f"{case['cle']}{g['id']}".encode())))
    return ok[0] if ok else None


def avec_cote(f: dict | None, cote: dict | None) -> dict | None:
    """La fiche de l'assiette entière : le plat et ses légumes à côté."""
    if not f or not cote:
        return f
    g, c = f["proteines"], cote["proteines"]
    return {**f, "legumes": (f["legumes"] or 0) + (cote["legumes"] or 0),
            "proteines": None if g is None or c is None else g + c,
            "duree": max(f["duree"], cote["duree"]) if f["duree"] else 0}


def _liste_noms(noms: list[str]) -> str:
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


def raison(f: dict, case: dict, ctx: dict) -> str:
    """Pourquoi ce plat : deux faits au plus, tous vrais, dans l'ordre où ils ont pesé."""
    faits = []
    if f["du_reste"]:
        faits.append("avec le reste du repas d'avant")
    if case["role"] == "duo":
        faits.append(f"un seul plat pour {'deux' if case.get('repas', 2) == 2 else 'plusieurs'} repas")
    if f["gras"] or f["poisson"]:
        quand = {0: ", acheté le jour même", 1: ", acheté la veille"}.get(case["delai"], "") if f["garde"] <= 2 else ""
        faits.append(("poisson gras" if f["gras"] else "poisson") + quand)
    if f["legsec"]:
        faits.append("légumes secs")
    donnes = ctx["avis"].get(cle_plat(f)) or {}
    fans = [ctx["noms"][p] for p in case["presents"] if donnes.get(p) == ADORE and p in ctx["noms"]]
    if fans:
        faits.append(f"{_liste_noms(fans)} ador{'e' if len(fans) == 1 else 'ent'}")
    if case["role"] == "gros" and f["reste"]:
        faits.append("se cuisine d'un coup pour tous")
    if 0 < f["duree"] <= 20:
        faits.append(f"prêt en {f['duree']} minutes")
    dernier = ctx["derniers"].get(cle_plat(f))
    if not dernier:
        faits.append("à essayer")
    elif (n := _jours(dernier, case["date"]) // 7) >= 6:
        faits.append(f"pas mangé depuis {n} semaines")
    if not donnes and f["etoiles"] >= 4:
        faits.append("bien noté dans le carnet")
    if (f["legumes"] or 0) >= 2 * LEGUMES_MIN:
        faits.append("beaucoup de légumes")
    if case["convives"] == 1 and f["simple"]:
        faits.append("vite fait pour une personne")
    texte = ", ".join(faits[:2]) or ("de saison" if f["saisons"] else "pour varier")
    return texte[0].upper() + texte[1:]


def message(avant: dict, apres: dict) -> str:
    """Après « Autre » : la semaine reste équilibrée, ou ce qu'il manque."""
    if apres["trop"]:
        return f"Changé. Il y a un peu plus {_liste_noms(apres['trop'])} que d'habitude cette semaine."
    if apres["manques"]:
        return f"Changé. Il manque {_liste_noms(apres['manques'])} pour garder l'équilibre."
    return "Changé. La semaine reste équilibrée, les courses suivent."
