"""Notion simulé en mémoire et lanceur de l'application pour les tests e2e.

Lancé en sous-processus par `conftest.py` :

    python -m tests.e2e.fake_notion <chemin_base> <port>

Le module remplace les méthodes du client Notion partagé (`app.deps.notion`)
par un catalogue de 13 recettes en mémoire (dont une au nom piégé
`Salade "César" <b>x</b>`), enregistre leurs ingrédients dans le cache local
(base SQLite temporaire) puis démarre uvicorn. Aucun appel réseau.
"""

import asyncio
import json
import os
import sys
import uuid
from datetime import date

NOM_PIEGE = 'Salade "César" <b>x</b>'

# « Aujourd'hui » vu par la duplication (« Refaire ») du serveur e2e : un
# mercredi fixe, pour que le test B3 (copie datée du jour, pas du lundi) ne
# dépende pas du jour réel où il tourne.
AUJOURDHUI_SERVEUR = date(2026, 12, 2)


def _recette(rid, nom, repas=("Plat",), base=(), nature="Recette", tags=(), note="", etat=""):
    return {
        "id": rid, "nom": nom, "url": "", "notion_url": "", "repas": list(repas),
        "tags": list(tags), "base": list(base), "nature": nature, "note": note,
        "etat": etat, "moment": "", "image": "",
    }


# Catalogue : 13 recettes. Les ingrédients sont choisis pour les parcours :
# « tomates » en grammes (bœuf) ET à la pièce (quiche) tiennent sur une
# ligne « 3 + 200 g » de la liste de courses.
RECETTES = [
    _recette("p1", "Poulet rôti", base=["Viande"], tags=["Rapide"]),
    _recette("c1", "Curry de lentilles", base=["Végé"]),
    _recette("s1", "Soupe de potiron", base=["Légume"]),
    _recette("g1", "Gratin dauphinois", base=["Féculent"]),
    _recette("q1", "Quiche lorraine", base=["Œuf"]),
    _recette("b1", "Bœuf bourguignon", base=["Viande"]),
    _recette("x1", NOM_PIEGE, base=["Viande"]),
    _recette("h1", "Haricots verts sautés", base=["Légume"]),
    _recette("r1", "Riz", repas=(), base=["Féculent"], nature="Ingrédient"),
    _recette("t1", "Tarte aux pommes", repas=["Dessert"]),
    # Sous-recettes : la pizza utilise la pâte (recette entière, base 4).
    _recette("pp", "Pâte à pizza", repas=(), nature="Ingrédient"),
    _recette("pz", "Pizza 4 fromages"),
    # Deuxième pizza (plusieurs plats sur un repas) : même pâte.
    _recette("pr", "Pizza reine"),
    # Recettes à l'unité (1 recette = 1 calzone de 2 parts) : un paquet ou un
    # sachet de fromage râpé chacune, la moitié de la pâte.
    _recette("cf", "Calzone fromagère"),
    _recette("cj", "Calzone jambon cru"),
]

INGREDIENTS = {
    "p1": [{"nom": "poulet", "quantite": "1", "unite": "kg"},
           {"nom": "thym", "quantite": "2", "unite": "branches"}],
    "c1": [{"nom": "lentilles corail", "quantite": "250", "unite": "g"},
           {"nom": "lait de coco", "quantite": "40", "unite": "cl"}],
    "s1": [{"nom": "potiron", "quantite": "800", "unite": "g"},
           {"nom": "crème", "quantite": "20", "unite": "cl"}],
    "g1": [{"nom": "pommes de terre", "quantite": "1", "unite": "kg"},
           {"nom": "lait", "quantite": "50", "unite": "cl"}],
    "q1": [{"nom": "oeufs", "quantite": "3", "unite": ""},
           {"nom": "lardons", "quantite": "200", "unite": "g"},
           {"nom": "tomates", "quantite": "3", "unite": ""}],
    "b1": [{"nom": "boeuf", "quantite": "800", "unite": "g"},
           {"nom": "tomates", "quantite": "200", "unite": "g"}],
    "x1": [{"nom": "salade romaine", "quantite": "1", "unite": ""},
           {"nom": "parmesan", "quantite": "50", "unite": "g"}],
    "h1": [{"nom": "haricots verts", "quantite": "400", "unite": "g"}],
    "r1": [{"nom": "riz", "quantite": "300", "unite": "g"}],
    "t1": [{"nom": "pommes", "quantite": "6", "unite": ""}],
    "pp": [{"nom": "farine", "quantite": "500", "unite": "g"},
           {"nom": "eau", "quantite": "30", "unite": "cl"}],
    "pz": [{"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": 4}},
           {"nom": "mozzarella", "quantite": "250", "unite": "g"},
           {"nom": "gorgonzola", "quantite": "100", "unite": "g"}],
    "pr": [{"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": 4}},
           {"nom": "jambon", "quantite": "4", "unite": "tranches"}],
    "cf": [{"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": 2}},
           {"nom": "fromage râpé", "quantite": "1", "unite": "paquet"}],
    "cj": [{"nom": "Pâte à pizza", "quantite": "", "unite": "", "sous_recette": {"id": "pp", "portions": 2}},
           {"nom": "fromage râpé", "quantite": "1", "unite": "sachet"},
           {"nom": "jambon cru", "quantite": "6", "unite": "tranches"}],
}
# Rendement à l'unité (nom de l'unité, parts d'une unité).
UNITES = {"cf": ("calzone", 2), "cj": ("calzone", 2)}

# Durées (cache local) : « 25 min + 1 h 30 (pâte à pizza) » sur la fiche de la pizza.
DUREES = {"pp": 90, "pz": 25}

# Étapes avec durées (minuteurs du mode cuisine) ; les autres recettes ont
# trois étapes sans durée.
INSTRUCTIONS = {
    "c1": ["Faire revenir les oignons 1 min.", "Ajouter les lentilles et laisser mijoter 20 min.", "Servir chaud."],
    "pp": ["Mélanger la farine et l'eau.", "Pétrir.", "Laisser lever.", "Étaler la pâte."],
    "pz": ["Garnir la pâte.", "Cuire 12 min.", "Servir."],
}


class FakeNotion:
    """Sous-ensemble du `NotionClient` utilisé par l'application."""

    def __init__(self):
        self.recettes = [dict(r) for r in RECETTES]

    def _get(self, page_id):
        return next((r for r in self.recettes if r["id"] == page_id), None)

    async def get_all_recipes(self, force=False):
        return [dict(r) for r in self.recettes if not r.get("archive")]

    async def get_recipe(self, page_id):
        r = self._get(page_id)
        return dict(r) if r else None

    async def get_recipe_instructions(self, page_id):
        if page_id in INSTRUCTIONS:
            return list(INSTRUCTIONS[page_id])
        return ["Préparer les ingrédients.", "Cuire.", "Servir chaud."]

    async def create_recipe(self, nom="", repas=None, nature="Recette", base=None, **kw):
        rid = "new-" + uuid.uuid4().hex[:8]
        if isinstance(repas, str):
            repas = [repas] if repas else []
        if isinstance(base, str):
            base = [base] if base else []
        self.recettes.append(_recette(rid, nom, repas=repas or (), base=base or (), nature=nature or "Recette"))
        return {"id": rid, "url": ""}

    async def archive_recipe(self, page_id):
        self._get(page_id)["archive"] = True
        return {}

    async def restore_recipe(self, page_id):
        self._get(page_id)["archive"] = False
        return {}

    async def _ok(self, *a, **k):
        return {}

    async def ensure_ingredients_field(self):
        return True

    def invalidate_cache(self):
        pass

    async def aclose(self):
        pass


_ECRITURES = ("update_ingredients", "update_image", "append_instructions", "rewrite_recipe_body",
              "update_recipe_url", "update_portions", "update_recipe_title", "update_recipe_meta",
              "update_rating", "update_status")


def install(client) -> FakeNotion:
    """Remplace les méthodes du client Notion partagé par le faux."""
    fake = FakeNotion()
    for name in ("get_all_recipes", "get_recipe", "get_recipe_instructions", "create_recipe",
                 "archive_recipe", "restore_recipe", "ensure_ingredients_field", "invalidate_cache", "aclose"):
        setattr(client, name, getattr(fake, name))
    for name in _ECRITURES:
        setattr(client, name, fake._ok)
    return fake


class _DateFigee(date):
    @classmethod
    def today(cls):
        return AUJOURDHUI_SERVEUR


def _figer_aujourdhui() -> None:
    """Fige `date.today()` du routeur planning (seul usage : la duplication)."""
    import app.routers.planning as routeur

    routeur.date = _DateFigee


def serve(db_path: str, port: int) -> None:
    os.environ["DATABASE_PATH"] = db_path
    for var in ("AUTH_USER", "AUTH_PASSWORD", "NOTION_TOKEN", "DEEPSEEK_API_KEY",
                "COURSESU_MCP_URL", "COURSESU_MCP_TOKEN"):
        os.environ.pop(var, None)

    import uvicorn

    import app.main as main

    main.db.path = db_path
    main.settings.database_path = db_path
    install(main.notion)
    # Courses U simulé : aucun appel au vrai site, aucun vrai panier.
    from tests.e2e.fake_coursesu import installer
    installer()
    _figer_aujourdhui()

    async def seed():
        await main.db.init()
        for r in RECETTES:
            if r["id"] in INGREDIENTS:
                unite, parts = UNITES.get(r["id"], (None, None))
                await main.db.save_enriched(r["id"], r["nom"], ingredients=json.dumps(INGREDIENTS[r["id"]]),
                                            cuisson_minutes=DUREES.get(r["id"], 0),
                                            base_servings=parts, unite=unite)

    asyncio.run(seed())
    uvicorn.run(main.app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    serve(sys.argv[1], int(sys.argv[2]))
