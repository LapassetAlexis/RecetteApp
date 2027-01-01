"""Inventaire figé des routes : le découpage de main.py en routeurs ne doit
ajouter, perdre ni déplacer aucune route (méthode, chemin)."""

from starlette.routing import Mount, Route

import app.main as main

ROUTES_ATTENDUES = {
    ("GET", "/"),
    ("GET", "/admin"),
    ("GET", "/admin/export"),
    ("GET", "/ajouter"),
    ("GET", "/api/alternatives/{planning_id}"),
    ("GET", "/api/catalogue"),
    ("GET", "/api/pont/recettes"),
    ("GET", "/api/pont/recettes/recherche"),
    ("POST", "/api/pont/recettes/import"),
    ("POST", "/api/pont/recettes/ingredients"),
    ("GET", "/api/pont/recettes/{page_id}"),
    ("POST", "/api/enrich-all/stream"),
    ("GET", "/api/planning/{planning_id}/apercu"),
    ("POST", "/api/planning/{planning_id}/meals"),
    ("GET", "/courses/{token}"),
    ("GET", "/coursesu"),
    ("POST", "/api/retours"),
    ("POST", "/compte/deconnecter-partout"),
    ("GET", "/compte/entrer"),
    ("GET", "/compte/retour"),
    ("POST", "/compte/fin"),
    ("GET", "/courses/{token}/etat"),
    ("POST", "/courses/{token}/check"),
    ("POST", "/api/courses/{planning_id}/extra"),
    ("DELETE", "/api/courses/{planning_id}/extra/{key}"),
    ("POST", "/api/courses/{planning_id}/masquer"),
    ("POST", "/api/courses/{planning_id}/placard"),
    ("POST", "/api/courses/{planning_id}/extra/{key}/rayon"),
    ("GET", "/api/courses/{planning_id}/etat"),
    ("GET", "/api/placard"),
    ("DELETE", "/api/placard/{nom}"),
    ("GET", "/docs"),
    ("GET", "/docs/oauth2-redirect"),
    ("GET", "/health"),
    ("GET", "/habitudes"),
    ("GET", "/historique"),
    ("GET", "/repas/historique"),
    ("POST", "/api/preparer/brouillon"),
    ("GET", "/login"),
    ("POST", "/logout"),
    ("GET", "/openapi.json"),
    ("GET", "/planning/{planning_id}"),
    ("GET", "/recette/{page_id}"),
    ("GET", "/recette/{page_id}/apercu"),
    ("GET", "/recette/{page_id}/enrichir"),
    ("GET", "/recette/{page_id}/cuisine"),
    ("GET", "/recettes"),
    ("GET", "/redoc"),
    ("GET", "/planifier"),
    ("GET", "/semaine"),
    ("GET", "/sw.js"),
    ("HEAD", "/docs"),
    ("HEAD", "/docs/oauth2-redirect"),
    ("HEAD", "/openapi.json"),
    ("HEAD", "/redoc"),
    ("MOUNT", "/static"),
    ("POST", "/admin/import"),
    ("POST", "/admin/rehydrater"),
    ("POST", "/ajouter-recette"),
    ("POST", "/api/analyze-text"),
    ("POST", "/api/analyze-url"),
    ("POST", "/api/brique/{planning_id}"),
    ("POST", "/api/enrich-week/{planning_id}"),
    ("POST", "/api/free-meal/{planning_id}"),
    ("POST", "/api/habitudes"),
    ("POST", "/api/planning/{planning_id}/annuler"),
    ("POST", "/api/planning/{planning_id}/deplacer"),
    ("POST", "/api/planning/{planning_id}/repas"),
    ("POST", "/api/propositions"),
    ("POST", "/api/rate/{page_id}"),
    ("POST", "/api/recette/{page_id}/planifier"),
    ("POST", "/api/shopping-check/{planning_id}"),
    ("POST", "/construire"),
    ("POST", "/generate-shopping/{planning_id}"),
    ("POST", "/login"),
    ("POST", "/planning/{planning_id}/dupliquer"),
    ("POST", "/planning/{planning_id}/partager"),
    ("POST", "/planning/{planning_id}/supprimer"),
    ("POST", "/planning/{planning_id}/valider"),
    ("POST", "/recette/{page_id}/enrichir"),
    ("POST", "/recette/{page_id}/supprimer"),
    ("POST", "/recette/{page_id}/restaurer"),
    ("POST", "/api/recette/{page_id}/partage"),
    ("GET", "/partage/recette/{jeton}"),
    # 2.0 : repas, préparation, passages, réserve, foyer.
    ("POST", "/api/annuler"),
    ("POST", "/api/avis"),
    ("POST", "/api/ecarter"),
    ("POST", "/api/foyer"),
    ("POST", "/api/foyer/moi"),
    ("POST", "/api/passages"),
    ("POST", "/api/passages/{cle}/article"),
    ("POST", "/api/passages/{cle}/check"),
    ("GET", "/api/passages/{cle}/etat"),
    ("POST", "/api/passages/{cle}/extra"),
    ("POST", "/api/passages/{cle}/fait"),
    ("POST", "/api/passages/{cle}/partager"),
    ("POST", "/api/passages/{cle}/reporter"),
    ("POST", "/api/placard/reprendre"),
    ("POST", "/api/preparer"),
    ("POST", "/api/preparer/courses"),
    ("POST", "/api/preparer/habitude"),
    ("POST", "/api/preparer/periode"),
    ("POST", "/api/prevoir"),
    ("POST", "/api/repas/changer"),
    ("POST", "/api/repas/{cle}/autre"),
    ("POST", "/api/repas/{cle}/choisir"),
    ("POST", "/api/repas/{cle}/echanger"),
    ("POST", "/api/repas/{cle}/etirer"),
    ("POST", "/api/repas/{cle}/presence"),
    ("POST", "/api/repas/{cle}/retirer"),
    ("POST", "/api/reserve"),
    ("GET", "/courses"),
    ("GET", "/corriger"),
    ("POST", "/api/corriger"),
    ("GET", "/preparer"),
    ("GET", "/preparer/avis"),
    ("GET", "/preparer/repas"),
    ("GET", "/preparer/semaine"),
    ("GET", "/reglages"),
    ("GET", "/repas"),
    ("GET", "/repas/{cle}/choisir"),
    ("GET", "/repas/{cle}/fiche"),
    ("GET", "/repas/{cle}/presence"),
    ("GET", "/reserve"),
}

# Routes sans appelant dans l'interface, supprimées au découpage.
ROUTES_SUPPRIMEES = {
    ("POST", "/api/enrich/{page_id}"),
    ("POST", "/api/enrich-all"),
    ("GET", "/api/enrich-all/stream"),   # M11 : POST + fetch en flux
    ("POST", "/api/update-side/{planning_id}"),
}


def _inventaire() -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    for r in main.app.routes:
        if isinstance(r, Route):
            out.update((m, r.path) for m in r.methods or ())
        elif isinstance(r, Mount):
            out.add(("MOUNT", r.path))
    return out


def test_inventaire_des_routes_fige():
    assert _inventaire() == ROUTES_ATTENDUES


def test_routes_mortes_supprimees():
    assert not (_inventaire() & ROUTES_SUPPRIMEES)


def test_aucune_route_en_double():
    couples = [(m, r.path) for r in main.app.routes if isinstance(r, Route) for m in r.methods or ()]
    assert len(couples) == len(set(couples))
