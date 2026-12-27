"""Courses U : tâches de fond et rapprochement liste → produits.

L'historique vit dans `coursesu_historique`, le panier dans `coursesu_panier`.

Trois opérations longues (le serveur MCP attend 3 à 8 s entre deux requêtes
au site) tournent en tâche de fond, suivies par la page :

- `importer_historique` : achats récents + lignes des commandes non encore
  importées → table `cu_produits` (fréquence, dernier achat) ;
- `rapprocher` : chaque article de la liste → un produit. Correspondance déjà
  apprise : reprise. Sinon : candidats de l'historique puis de la recherche,
  et l'IA (DeepSeek) choisit seulement si elle est sûre ; en cas de doute,
  l'article reste « À choisir ». Une promo équivalente nettement moins chère
  au kg / L est signalée ;
- `remplir_panier` : n'ajoute que les lignes validées, puis relit le panier
  réel. Jamais de commande ni de créneau.

Les choix validés alimentent la table `cu_correspondances`."""

import asyncio
import json
import logging
import uuid
from datetime import datetime
from typing import Any

import httpx

from app import config
from app.services import coursesu_mcp as mcp
from app.services.coursesu_historique import (  # noqa: F401 (ré-export)
    MAX_COMMANDES,
    correspondance,
    enregistrer_correspondances,
    importer_historique,
    produits_connus,
    statistiques,
)
from app.services.coursesu_liste import analyser_liste, convertir_quantite, prix_comparable, trier_par_prix
from app.services.coursesu_panier import compte_rendu_recu, remplir_panier  # noqa: F401 (ré-export)
from app.services.coursesu_texte import (
    classer_historique,
    decode_offre,
    prix_unitaire_effectif,
    promo_plus_interessante,
)

logger = logging.getLogger(__name__)

MAX_ARTICLES = 40          # articles cherchés automatiquement
MAX_LIGNES_PANIER = 200    # lignes par remplissage (envoyées par lots)


# ── Tâches de fond ───────────────────────────────────────────────────

_taches: dict[str, dict] = {}
_en_cours: set[asyncio.Task] = set()


def tache(tid: str) -> dict | None:
    return _taches.get(tid)


def occupe() -> bool:
    return any(t["etat"] == "en_cours" for t in _taches.values())


def lancer(nom: str, travail) -> str:
    """Démarre `travail(suivi)` en tâche de fond et renvoie son identifiant."""
    tid = uuid.uuid4().hex[:12]
    suivi = {"id": tid, "nom": nom, "etat": "en_cours", "avancement": "", "resultat": None,
             "erreur": None, "lien": None, "debut": datetime.now().isoformat(timespec="seconds")}
    _taches[tid] = suivi
    for vieux in [k for k, v in _taches.items() if v["etat"] != "en_cours"][:-20]:
        _taches.pop(vieux, None)

    async def _run():
        try:
            suivi["resultat"] = await travail(suivi)
            suivi["etat"] = "fini"
        except mcp.CoursesuIndisponible as e:
            suivi.update(etat="erreur", erreur=e.message, lien=e.lien)
        except mcp.CoursesuErreur as e:
            logger.warning("Courses U (%s) : %s", nom, e)
            suivi.update(etat="erreur", erreur=f"Courses U a répondu par une erreur : {e}")
        except Exception:
            logger.exception("Courses U (%s) : erreur interne", nom)
            suivi.update(etat="erreur", erreur="Erreur interne, réessaie plus tard.")

    t = asyncio.create_task(_run())
    _en_cours.add(t)
    t.add_done_callback(_en_cours.discard)
    return tid


# ── IA ───────────────────────────────────────────────────────────────

_PROMPT_IA = """Tu rapproches un article d'une liste de courses d'un produit du drive Super U.
On te donne l'article et des candidats (pid, libellé, marque, format, prix, déjà acheté ou non).
Choisis le produit qui correspond à l'article. Préfère un produit déjà acheté souvent s'il convient.
Réponds en JSON : {"pid": "<pid choisi ou vide>", "certain": true|false, "raison": "<courte>"}.
"certain" vaut true seulement si le produit correspond sans ambiguïté (même produit, format
compatible avec l'article). S'il y a plusieurs produits plausibles, ou aucun : certain = false."""


async def choisir_ia(article: str, candidats: list[dict]) -> dict | None:
    """Choix de l'IA parmi les candidats : {"pid", "certain", "raison"} ou None
    (pas de clé, échec, pid hors liste)."""
    if not config.settings.deepseek_api_key or not candidats:
        return None
    liste = [{"pid": c["pid"], "libelle": c.get("name"), "marque": c.get("brand"),
              "format": c.get("package"), "prix": c.get("price"),
              "deja_achete": bool(c.get("deja_achete")), "achats": c.get("frequence") or 0}
             for c in candidats]
    corps = {
        "model": config.settings.deepseek_model,
        "messages": [{"role": "system", "content": _PROMPT_IA},
                     {"role": "user", "content": json.dumps({"article": article, "candidats": liste},
                                                            ensure_ascii=False)}],
        "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"},
        "temperature": 0,
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(f"{config.settings.deepseek_base_url}/chat/completions", json=corps,
                                  headers={"Authorization": f"Bearer {config.settings.deepseek_api_key}"})
            r.raise_for_status()
            contenu = r.json()["choices"][0]["message"]["content"]
            rep = json.loads(contenu)
    except Exception as e:  # l'IA n'est qu'une aide : son échec laisse l'article à choisir
        logger.warning("IA Courses U indisponible : %s", type(e).__name__)
        return None
    pid = str(rep.get("pid") or "")
    if pid not in {c["pid"] for c in candidats}:
        return None
    return {"pid": pid, "certain": rep.get("certain") is True, "raison": str(rep.get("raison") or "")[:200]}


# ── Rapprochement ────────────────────────────────────────────────────

def _depuis_historique(p: dict) -> dict:
    """Fiche `cu_produits` → même forme qu'un produit du site."""
    up = None
    if p.get("unite_valeur") is not None and p.get("unite_per"):
        up = {"value": p["unite_valeur"], "per": p["unite_per"]}
    return {"pid": p["pid"], "ean": p.get("ean"), "name": p.get("libelle"), "brand": p.get("marque"),
            "price": p.get("prix"), "unitPrice": up, "package": p.get("format"), "aisle": p.get("rayon"),
            "oldPrice": None, "offer": None, "badge": None, "promotion": None,
            "deja_achete": True, "frequence": p.get("frequence") or 0,
            "dernier_achat": p.get("dernier_achat"), "a_jour": False}


def _vue(p: dict | None, article: str = "", besoin: dict | None = None, defaut: int = 1) -> dict | None:
    """Ce que la page affiche d'un produit. Avec un besoin (« 6 », « 150 g »),
    `conversion` donne le nombre d'unités de ce produit à mettre au panier."""
    if not p:
        return None
    eff = prix_unitaire_effectif(p)
    comparable = prix_comparable({**p, "prix_effectif": {"value": eff[0], "per": eff[1]} if eff else None})
    return {
        "prix_comparable": {"value": comparable[0], "per": comparable[1]} if comparable else None,
        "conversion": convertir_quantite(article, besoin, p, defaut),
        "pid": p["pid"], "libelle": p.get("name"), "marque": p.get("brand"), "format": p.get("package"),
        "prix": p.get("price"), "prix_unite": p.get("unitPrice"),
        "prix_effectif": {"value": eff[0], "per": eff[1]} if eff else None,
        "offre": decode_offre(p.get("offer"), p.get("badge"), p.get("promotion")),
        "deja_achete": bool(p.get("deja_achete")), "frequence": p.get("frequence") or 0,
        "dernier_achat": p.get("dernier_achat"), "a_jour": p.get("a_jour", True), "url": p.get("url"),
    }


def fusionner_candidats(historique: list[dict], recherche: list[dict], limite: int = 8) -> list[dict]:
    """Historique d'abord, puis recherche ; un produit vu des deux côtés prend
    les prix à jour de la recherche et garde sa fréquence d'achat."""
    par_pid = {p["pid"]: p for p in recherche}
    sortie, vus = [], set()
    for h in historique:
        frais = par_pid.get(h["pid"])
        sortie.append({**h, **frais, "deja_achete": True, "frequence": h.get("frequence"),
                       "dernier_achat": h.get("dernier_achat"), "a_jour": True} if frais else h)
        vus.add(h["pid"])
    for p in recherche:
        if p["pid"] not in vus:
            sortie.append({**p, "deja_achete": False, "a_jour": True})
            vus.add(p["pid"])
    return sortie[:limite]


def _ligne_vide(article: str, quantite: int, besoin: dict | None = None,
                texte: str | None = None, rayon: str | None = None) -> dict[str, Any]:
    """Ligne de l'écran de validation, encore sans produit."""
    return {"article": article, "quantite": quantite, "statut": "a_choisir",
            "raison": "", "choix": None, "candidats": [], "promo": None,
            "besoin": besoin, "texte": texte or article, "rayon": rayon,
            "conversion": None}


async def rapprocher_article(article: str, quantite: int, connus: list[dict],
                            besoin: dict | None = None, texte: str | None = None,
                            rayon: str | None = None) -> dict:
    """Un article → ligne de l'écran de validation. Les candidats sont triés
    du moins cher au plus cher au kg / L ; la quantité suit le conditionnement
    du produit choisi (voir `convertir_quantite`)."""
    ligne = _ligne_vide(article, quantite, besoin, texte, rayon)

    def vue(p):
        return _vue(p, article, besoin, quantite)
    try:
        recherche = (await mcp.appeler("search_products", {"query": article[:100], "limit": 15})).get(
            "products") or []
    except mcp.CoursesuErreur as e:
        logger.warning("Recherche Courses U « %s » : %s", article, e)
        recherche = []
    for p in recherche:
        p["pid"] = str(p.get("pid"))
    par_pid_connus = {p["pid"]: p for p in connus}
    historique = [{**_depuis_historique(p), "score": p["score"]} for p in classer_historique(article, connus)]

    choisi: dict | None = None
    corr = await correspondance(article)
    if corr:
        frais = next((p for p in recherche if p["pid"] == corr["pid"]), None)
        base = _depuis_historique(par_pid_connus[corr["pid"]]) if corr["pid"] in par_pid_connus else {
            "pid": corr["pid"], "name": corr.get("libelle"), "deja_achete": True, "a_jour": False}
        choisi = {**base, **(frais or {}), "deja_achete": True, "a_jour": bool(frais)}
        historique = [choisi] + [h for h in historique if h["pid"] != choisi["pid"]]
        ligne.update(statut="repris", raison="Repris : ton choix habituel pour cet article.")
    candidats = fusionner_candidats(historique, recherche)
    ligne["candidats"] = trier_par_prix([vue(c) for c in candidats])

    if not corr:
        if not candidats:
            ligne["raison"] = "Introuvable : aucun produit déjà acheté ni trouvé sur Courses U."
            return ligne
        ia = await choisir_ia(article, candidats)
        trouve = next((c for c in candidats if ia and c["pid"] == ia["pid"]), None)
        if trouve and ia["certain"] and trouve.get("deja_achete"):
            choisi = trouve
            ligne.update(statut="repris", raison="Déjà acheté, reconnu par l'IA : vérifie.")
        elif trouve and ia["certain"]:
            choisi = trouve
            ligne["raison"] = "Jamais acheté : proposition de l'IA, à confirmer."
        else:
            choisi = trouve or (historique[0] if historique else None)
            ligne["raison"] = ("Plusieurs candidats : choisis le bon." if len(candidats) > 1
                               else "Un seul candidat, à confirmer.")
            if not config.settings.deepseek_api_key:
                ligne["raison"] += " (IA non configurée)"

    ligne["choix"] = vue(choisi)
    if ligne["choix"]:
        ligne["conversion"] = ligne["choix"]["conversion"]
        ligne["quantite"] = ligne["conversion"]["quantite"]
    if choisi and choisi.get("a_jour", True) is False and corr:
        ligne["raison"] += " Prix non relu (produit absent de la recherche : peut-être indisponible)."
    if choisi:
        promo = promo_plus_interessante(choisi, recherche)
        if promo:
            ligne["promo"] = {**vue({**promo, "deja_achete": promo["pid"] in par_pid_connus}),
                              "gain": promo["gain"]}
            if ligne["statut"] == "repris":
                ligne["statut"] = "promo"
    return ligne


async def rapprocher(suivi: dict, texte: str) -> dict:
    """Titres et repas sans ingrédients sont mis de côté, jamais rapprochés."""
    liste = analyser_liste(texte)
    articles = liste["articles"][:MAX_ARTICLES]
    reste = {"repas": liste["repas"], "ignorees": liste["ignorees"]}
    if not articles:
        return {"lignes": [], **reste}
    connus = await produits_connus()
    lignes = []
    for i, a in enumerate(articles, 1):
        suivi["avancement"] = f"{i}/{len(articles)} : {a['article']}"
        lignes.append(await rapprocher_article(a["article"], a["quantite"], connus, a["besoin"],
                                               a["texte"], a["rayon"]))
        suivi["partiel"] = lignes
    # Au-delà : pas de recherche (quota du site), mais l'article reste affiché,
    # sans produit, avec sa recherche à la main.
    lignes += [_ligne_vide(a["article"], a["quantite"], a["besoin"], a["texte"], a["rayon"])
               for a in liste["articles"][MAX_ARTICLES:]]
    return {"lignes": lignes, **reste}
