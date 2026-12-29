"""Écritures des écrans de la 2.0 : repas, préparation, avis, foyer. Chaque
réponse porte un `message` à montrer et, si le geste s'annule, un jeton `annuler`."""

from fastapi import APIRouter, Request

from app.http import ERREUR_NOTION, erreur, lire_json
from app.services import avis, brouillon, calendrier, changer, fiches_plats, foyer, horloge, passages, periodes, semaine

router = APIRouter()
INTROUVABLE = "Repas introuvable"


def _rendre(res, jeton: str = "", message: str = ""):
    if isinstance(res, dict) and res.get("error"):
        return erreur(res["error"], 404 if "introuvable" in res["error"].lower() else 409)
    texte = message or (res.get("message", "") if isinstance(res, dict) else "")
    return {"ok": True, "message": texte, "annuler": jeton}


async def _livre_lisible() -> bool:
    try:
        await fiches_plats.charger()
        return True
    except Exception:
        return False


@router.post("/api/repas/{cle}/presence")
async def presence(cle: str, request: Request):
    """Combien à table : {"plus": 1 ou -1}, ou qui : {"personne": id, "la": bool}. Un
    geste à la fois : deux appuis rapides, ou deux téléphones, ne s'effacent pas."""
    cle, corps = calendrier.lire_cle(cle), await lire_json(request)
    if not cle:
        return erreur(INTROUVABLE, 404)
    if horloge.passe(*calendrier.jour_moment(cle)):
        return erreur("Ce repas est passé.", 409)
    f = await foyer.charger()
    qui, plus = corps.get("personne"), corps.get("plus", 0)
    ids = [p["id"] for p in f["personnes"]]
    if (qui is not None and qui not in ids) or plus not in (-1, 0, 1):
        return erreur("Présences invalides")

    def fn(repas: dict) -> None:
        r = semaine.place(repas, f, cle)
        if qui:
            la = set(r["personnes"]) - {qui} | ({qui} if corps.get("la") is True else set())
            r["personnes"] = [i for i in ids if i in la]
        elif plus:
            foyer.compter(r, ids, plus)

    return _rendre(*await calendrier.modifier(fn, cle[:10]))


@router.post("/api/repas/{cle}/autre")
async def autre(cle: str, request: Request):
    """« Autre » : un nouveau plat, équilibre de la semaine compris."""
    cle, corps = calendrier.lire_cle(cle), await lire_json(request)
    if not cle:
        return erreur(INTROUVABLE, 404)
    if not await _livre_lisible():
        return erreur(ERREUR_NOTION, 502)
    if corps.get("du"):
        return _rendre(*await changer.autre(cle, *semaine.bornes(corps.get("du"), corps.get("nb"))))
    return _rendre(*await changer.autre(cle))


@router.post("/api/repas/changer")
async def changer_plusieurs(request: Request):
    """Les plats cochés, changés ensemble : {"cles": ["2026-01-05:soir", …], "du"?, "nb"?}."""
    corps = await lire_json(request)
    brutes = corps.get("cles")
    cles = [calendrier.lire_cle(c) for c in brutes] if isinstance(brutes, list) and len(brutes) <= 40 else []
    if not cles or not all(cles):
        return erreur("Coche d'abord les plats à changer.")
    if not await _livre_lisible():
        return erreur(ERREUR_NOTION, 502)
    periode = semaine.bornes(corps.get("du"), corps.get("nb")) if corps.get("du") else ()
    return _rendre(*await changer.plusieurs(cles, *periode))


@router.post("/api/repas/{cle}/choisir")
async def choisir(cle: str, request: Request):
    """Un plat choisi : {"id": fiche} ou {"nom": texte, "acheter": bool}."""
    cle, corps = calendrier.lire_cle(cle), await lire_json(request)
    if not cle:
        return erreur(INTROUVABLE, 404)
    if horloge.passe(*calendrier.jour_moment(cle)):
        return erreur("Ce repas est passé.", 409)
    page_id, nom = str(corps.get("id") or ""), str(corps.get("nom") or "")
    if page_id and not await _livre_lisible():
        return erreur(ERREUR_NOTION, 502)
    return _rendre(*await semaine.choisir(cle, nom, page_id, corps.get("acheter") is True))


@router.post("/api/prevoir")
async def prevoir(request: Request):
    """Depuis une fiche : {"id", "jour", "moment"}."""
    corps = await lire_json(request)
    cle = calendrier.lire_cle(f"{corps.get('jour')}:{corps.get('moment')}")
    if not cle or horloge.passe(*calendrier.jour_moment(cle)):
        return erreur("Choisis un repas à venir.")
    if not await _livre_lisible():
        return erreur(ERREUR_NOTION, 502)
    res, jeton = await semaine.choisir(cle, "", str(corps.get("id") or "-"))
    jour, moment = calendrier.jour_moment(cle)
    suite = " Les courses suivent." if "courses suivent" in res.get("message", "") else " C'est dans ton brouillon."
    return _rendre(res, jeton, f"Prévu {calendrier.jour_long(jour)}, {moment}.{suite}")


@router.post("/api/repas/{cle}/retirer")
async def retirer(cle: str):
    cle = calendrier.lire_cle(cle)

    def fn(repas: dict):
        if not cle or not calendrier.prevu(repas.get(cle)):
            return calendrier.refus(INTROUVABLE)
        calendrier.liberer(repas[cle])
        return {"message": "Retiré. Les courses suivent."}

    return _rendre(*await calendrier.modifier(fn, (cle or "")[:10]))


@router.post("/api/repas/{cle}/echanger")
async def echanger(cle: str, request: Request):
    """Déplace un plat vers un repas libre, ou échange deux plats : {"avec": "2026-01-05:soir"}."""
    cle, avec = calendrier.lire_cle(cle), calendrier.lire_cle((await lire_json(request)).get("avec"))
    if not cle or not avec or cle == avec:
        return erreur("Choisis un autre repas.")
    f = await foyer.charger()

    def fn(repas: dict):
        if any(horloge.passe(*calendrier.jour_moment(k)) for k in (cle, avec)):
            return calendrier.refus("Un repas passé ne change plus.")
        if not (repas.get(cle) or {}).get("plats"):
            return calendrier.refus("Il n'y a pas de plat à déplacer.")
        if semaine.place(repas, f, avec)["reste_de"]:
            return calendrier.refus("Ce repas finit un autre plat : retire-le d'abord.")
        libre = not repas[avec]["plats"]
        perdus = calendrier.echanger(repas, cle, avec)
        return {"message": ("Déplacé." if libre else "Échangé.") + (
            " Un reste n'a plus sa place : ce repas est à revoir." if perdus else "")}

    return _rendre(*await calendrier.modifier(fn, min(cle, avec)[:10]))


@router.post("/api/repas/{cle}/etirer")
async def etirer(cle: str, request: Request):
    """Le même plat pour un repas de plus, cuisiné une seule fois : {"vers": "2026-01-05:midi"}."""
    cle, vers = calendrier.lire_cle(cle), calendrier.lire_cle((await lire_json(request)).get("vers"))
    if not cle or not vers or cle == vers:
        return erreur("Choisis un autre repas.")
    f = await foyer.charger()
    fiches = await fiches_plats.charger() if await _livre_lisible() else {}

    def fn(repas: dict):
        if not (repas.get(cle) or {}).get("plats"):
            return calendrier.refus("Il n'y a pas de plat à étirer.")
        if vers not in calendrier.etirables(repas, cle):
            return calendrier.refus("Un plat se garde deux jours au plus, et un repas passé ne change plus.")
        semaine.place(repas, f, vers)
        plats = list(repas[cle]["plats"])
        avant = calendrier.etirer(repas, cle, vers)
        texte = f"{' + '.join(p['nom'] for p in plats)} : aussi {calendrier.jour_long(vers[:10])} {vers[11:]}"
        texte += f", à la place de {avant}." if avant else "."
        if any(p["id"] in fiches and not fiches[p["id"]]["reste"] for p in plats):
            texte += " Attention, ce plat se garde mal."
        return {"message": texte + " Les courses suivent."}

    return _rendre(*await calendrier.modifier(fn, min(cle, vers)[:10]))


@router.post("/api/annuler")
async def annuler(request: Request):
    if not await calendrier.annuler(str((await lire_json(request)).get("jeton") or "")):
        return erreur("C'est trop tard pour annuler.", 409)
    return _rendre(None, message="C'est remis comme avant.")


# ── Préparer la suite ───────────────────────────────────────────────────


async def _periode(corps: dict) -> tuple[str, int, dict, set[str]]:
    d, n = semaine.bornes(corps.get("du"), corps.get("nb"))
    f = await foyer.charger()
    return d, n, f, periodes.jours_courses(f, await passages.lire(calendrier.ajouter_jours(d, -1)), d, n)


@router.post("/api/preparer")
async def preparer(request: Request):
    """Propose les repas de la période {"du", "nb"} ; {"tout": true} change aussi
    ce que l'app avait proposé, jamais un plat choisi par quelqu'un. {"brouillon": true} : hors des courses
    tant que ce n'est pas validé."""
    corps = await lire_json(request)
    if not await _livre_lisible():
        return erreur(ERREUR_NOTION, 502)
    d, n, _f, jours = await _periode(corps)
    async with calendrier.verrou():
        await passages.regler_jours(min({d, *jours}), calendrier.ajouter_jours(d, n - 1), jours)
    res, jeton = await semaine.remplir(d, n, corps.get("tout") is True, corps.get("brouillon") is True)
    vides = res["vides"]
    message = "" if not vides else (f"{vides} repas sans idée : le livre est trop court. "
                                    "Choisis un plat ou laisse-les vides.")
    if corps.get("tout") is True and not vides:
        message = "Nouvelle proposition. Tes choix à toi n'ont pas bougé."
    return _rendre(res, jeton if corps.get("tout") is True else "", message)


@router.post("/api/preparer/brouillon")
async def changer_brouillon(request: Request):
    """{"du", "nb", "geste": "garder"|"valider"|"jeter"}."""
    corps = await lire_json(request)
    geste = str(corps.get("geste") or "")
    if geste not in brouillon.GESTES:
        return erreur("Geste inconnu")
    return _rendre(*await brouillon.changer(geste, *semaine.bornes(corps.get("du"), corps.get("nb"))))


@router.post("/api/preparer/periode")
async def periode(request: Request):
    """{"du": jour des courses, "jusqu": celui des suivantes, "meme": prévoir aussi
    les repas du jour des courses}. Sans `meme`, on commence le lendemain."""
    corps = await lire_json(request)
    debut, fin = calendrier.lire_jour(corps.get("du")), calendrier.lire_jour(corps.get("jusqu"))
    nb = (fin - debut).days + (corps.get("meme") is True) if debut and fin and fin > debut else 0
    if not 1 <= nb <= semaine.JOURS_MAX or debut < horloge.aujourdhui():
        return erreur(f"Les prochaines courses viennent après, dans {semaine.JOURS_MAX} jours au plus.")
    d, au, meme = debut.isoformat(), fin.isoformat(), corps.get("meme") is True
    async with calendrier.verrou():
        ouverts = {p["date"] for p in await passages.lire(d) if not p["appoint"] and d <= p["date"] <= au}
        # Déjà un jour de courses : ceux ajoutés ensuite restent. Sinon, les courses viennent ici.
        # Le jour même est prévu : des courses encore à faire la veille glissent à ce jour.
        depuis = calendrier.ajouter_jours(d, -1) if meme else d
        await passages.regler_jours(depuis, au, ouverts if d in ouverts else {d} | (ouverts & {au}))
        await passages.recalculer()
    return {**_rendre(None), "aller": f"/preparer/semaine?du={calendrier.ajouter_jours(au, 1 - nb)}&nb={nb}"}


@router.post("/api/preparer/courses")
async def jour_de_courses(request: Request):
    """Met ou retire un jour de courses : {"du", "nb", "jour", "oui"}."""
    corps = await lire_json(request)
    d, n, _f, jours = await _periode(corps)
    jour = str(corps.get("jour") or "")
    if jour not in semaine.jours_de(d, n) or jour < horloge.aujourdhui().isoformat():
        return erreur("Choisis un jour à venir.")
    jours = jours | {jour} if corps.get("oui") is True else jours - {jour}
    if not jours:
        return erreur("Garde au moins un jour de courses.", 409)
    async with calendrier.verrou():
        await passages.regler_jours(min({d, *jours}), calendrier.ajouter_jours(d, n - 1), jours)
        await passages.recalculer()
    return _rendre(None)


@router.post("/api/preparer/habitude")
async def habitude(request: Request):
    """Retient ces jours comme habitude : présences et jours de courses. Les autres
    jours de la semaine gardent la leur."""
    corps = await lire_json(request)
    d, n, f, jours = await _periode(corps)
    repas = await calendrier.lire(d, calendrier.ajouter_jours(d, n - 1))
    semaine.initialiser(repas, f, d, n)

    def fn(x: dict) -> None:
        for cle, r in repas.items():
            jour, moment = calendrier.jour_moment(cle)
            x["semaine"][f"{calendrier.lire_jour(jour).weekday()}:{moment}"] = list(r["personnes"])
        ici = {calendrier.lire_jour(j).weekday() for j in semaine.jours_de(d, n)}
        fin = calendrier.ajouter_jours(d, n - 1)            # le jour des courses suivantes
        x["courses"] = sorted(set(x["courses"] or []) - ici
                              | {calendrier.lire_jour(j).weekday() for j in {*jours, fin}})

    await foyer.modifier(fn)
    return _rendre(None, message="C'est retenu pour les prochaines semaines.")


# ── Avis, plats écartés ─────────────────────────────────────────────────


@router.post("/api/avis")
async def donner_avis(request: Request):
    """{"plat", "personne", "avis", "cle"?, "nom"?} ; avis vide : retiré. Sans
    `cle` (« 2026-01-05:midi »), l'avis est donné sur la fiche."""
    corps = await lire_json(request)
    plat, qui, valeur = (str(corps.get(k) or "") for k in ("plat", "personne", "avis"))
    cle = calendrier.lire_cle(corps.get("cle")) if corps.get("cle") else ""
    if cle is None or not plat or len(plat) > 200 or valeur not in avis.VALEURS | {""}:
        return erreur("Avis invalide")
    if qui not in {p["id"] for p in (await foyer.charger())["personnes"]}:
        return erreur("Personne introuvable", 404)
    if valeur == avis.PAS_FAIT and not cle:
        return erreur("« Pas fait » se dit d'un repas.")
    jour, moment = calendrier.jour_moment(cle) if cle else ("", "")
    if cle and not horloge.passe(jour, moment):
        return erreur("Ce repas n'a pas encore eu lieu.", 409)
    await avis.donner(jour, moment, plat, qui, valeur, str(corps.get("nom") or "")[:120])
    request.session["qui"] = qui
    return _rendre(None)


@router.post("/api/ecarter")
async def ecarter(request: Request):
    """« Ne plus proposer » : {"genre": "plats"|"ingredients", "valeur", "oui"}."""
    corps = await lire_json(request)
    genre, oui = str(corps.get("genre") or "plats"), corps.get("oui", True) is True
    if not await foyer.ecarter(genre, str(corps.get("valeur") or "")[:200], oui):
        return erreur("Rien à écarter")
    return _rendre(None, message="Ce ne sera plus proposé. À reprendre quand tu veux dans Réglages."
                   if oui else "De nouveau proposé.")


# ── Foyer ───────────────────────────────────────────────────────────────


@router.post("/api/foyer")
async def regler_foyer(request: Request):
    """{"personnes": [{"id"?, "nom", "portion"?}]}, ou {"jour": 0..6, "oui": bool} pour les courses."""
    corps = await lire_json(request)
    if "personnes" in corps:
        lignes = corps["personnes"]
        if not isinstance(lignes, list) or not all(isinstance(x, dict) for x in lignes):
            return erreur("Personnes invalides")
        if refus := await foyer.regler_personnes(lignes):
            return erreur(refus)
        await passages.rafraichir()             # une portion change ce qu'il faut acheter
    if "jour" in corps:
        jour = corps["jour"]
        if type(jour) is not int or not 0 <= jour <= 6:
            return erreur("Jour invalide")

        def fn(f: dict) -> None:
            f["courses"] = sorted(set(f["courses"] or []) - {jour} | ({jour} if corps.get("oui") is True else set()))

        await foyer.modifier(fn)
        return _rendre(None)
    return _rendre(None, message="C'est enregistré.")


@router.post("/api/foyer/moi")
async def cest_moi(request: Request):
    """Relie le compte connecté à une personne : {"personne": id}."""
    qui = str((await lire_json(request)).get("personne") or "")
    if qui not in {p["id"] for p in (await foyer.charger())["personnes"]}:
        return erreur("Personne introuvable", 404)
    request.session["qui"] = qui
    if not await foyer.relier_compte(qui, str(request.session.get("sub") or "")):
        return _rendre(None, message="C'est noté sur cet appareil.")
    return _rendre(None, message="C'est noté pour ton compte.")
