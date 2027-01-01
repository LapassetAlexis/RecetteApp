"""Client Notion API — lecture / écriture de la base de recettes."""

import asyncio
import logging
import time
from typing import Any

import httpx

from app.config import settings
from app.essai import verrou_notion
from app.etapes import Ligne, nettoyer, nettoyer_textes

logger = logging.getLogger(__name__)
NOTION_VERSION = "2022-06-28"
BASE_URL = "https://api.notion.com/v1"
CACHE_TTL = 60  # secondes : durée de vie du cache de la liste des recettes
RICH_TEXT_MAX = 2000  # caractères max d'un segment rich_text Notion
BLOCS_MAX = 100  # blocs max par requête d'ajout Notion


def _rich_text_chunks(text: str, size: int = RICH_TEXT_MAX) -> list[dict[str, Any]]:
    """Découpe un texte en segments `rich_text` de `size` caractères au plus
    (Notion refuse un segment plus long ; plusieurs segments se suivent)."""
    return [{"text": {"content": text[i:i + size]}} for i in range(0, len(text), size)] or [
        {"text": {"content": ""}}
    ]


def _bloc(type_bloc: str, texte: str) -> dict[str, Any]:
    """Bloc Notion à écrire ; le texte n'est jamais coupé."""
    return {"object": "block", "type": type_bloc, type_bloc: {"rich_text": _rich_text_chunks(texte)}}


def _texte_bloc(block: dict[str, Any]) -> str:
    t = block.get("type", "")
    rt = block.get(t, {}).get("rich_text", []) if isinstance(block.get(t), dict) else []
    return "".join(x.get("plain_text", "") for x in rt).strip()


def lignes_etapes(blocks: list[dict[str, Any]]) -> list[Ligne]:
    """Lignes candidates aux étapes d'une page : titres (contexte) et
    paragraphes / items numérotés, dans l'ordre de la page."""
    out: list[Ligne] = []
    for b in blocks:
        t = b.get("type", "")
        if t.startswith("heading_"):
            out.append(Ligne(_texte_bloc(b), titre=True, id=b.get("id", "")))
        elif t in ("numbered_list_item", "paragraph"):
            out.append(Ligne(_texte_bloc(b), id=b.get("id", "")))
    return out


_MOTS_SECTIONS = ("ingrédient", "ingredient", "préparation", "preparation", "instruction")


def blocs_a_reecrire(blocks: list[dict[str, Any]]) -> list[str]:
    """Blocs à supprimer avant de ré-écrire les étapes : paragraphes et items
    numérotés (lus comme étapes), titres Ingrédients / Préparation /
    Instructions avec les puces rangées dessous (ancien format), et tout autre
    titre qui ne chapeaute que du texte (affiché en préfixe d'étape, donc
    ré-écrit). Le reste (images, puces libres et leur titre…) est gardé."""
    ids: list[str] = []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        t = b.get("type", "")
        if not t.startswith("heading_"):
            if t in ("numbered_list_item", "paragraph"):
                ids.append(b["id"])
            i += 1
            continue
        j = i + 1
        while j < len(blocks) and not blocks[j].get("type", "").startswith("heading_"):
            j += 1
        section = blocks[i + 1:j]
        mot_cle = any(k in _texte_bloc(b).lower() for k in _MOTS_SECTIONS)
        texte_seul = all(x.get("type") in ("numbered_list_item", "paragraph") for x in section)
        if mot_cle or texte_seul:
            ids.append(b["id"])
        for x in section:
            xt = x.get("type", "")
            if xt in ("numbered_list_item", "paragraph") or (mot_cle and xt == "bulleted_list_item"):
                ids.append(x["id"])
        i = j
    return ids


class NotionClient:
    """Wrapper autour de l'API Notion pour la base Livre de recettes."""

    def __init__(self) -> None:
        self.token = settings.notion_token
        self.database_id = settings.notion_database_id
        self._headers = {
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }
        self._cache: list[dict[str, Any]] | None = None
        self._cache_ts: float = 0.0
        self._relecture: asyncio.Task | None = None
        self._cache_generation = 0   # +1 à chaque écriture (invalidate_cache)
        # Client HTTP partagé (connexions réutilisées), créé à la demande et
        # fermé par `aclose()` à l'arrêt de l'app (lifespan).
        self._client: httpx.AsyncClient | None = None
        self._client_loop: asyncio.AbstractEventLoop | None = None

    def _http(self) -> httpx.AsyncClient:
        """Client HTTP partagé. Recréé s'il a été fermé ou s'il appartient à une
        autre boucle d'événements (scripts et tests qui enchaînent les
        `asyncio.run`) : un client httpx ne survit pas à sa boucle."""
        loop = asyncio.get_running_loop()
        if self._client is None or self._client.is_closed or self._client_loop is not loop:
            self._client = httpx.AsyncClient(event_hooks={"request": [verrou_notion]})
            self._client_loop = loop
        return self._client

    async def aclose(self) -> None:
        """Ferme le client HTTP partagé (appelé à l'arrêt de l'application)."""
        client, loop = self._client, self._client_loop
        self._client, self._client_loop = None, None
        # Un client né dans une autre boucle (déjà fermée) ne peut plus être
        # fermé proprement : on l'abandonne.
        if client is not None and not client.is_closed and loop is asyncio.get_running_loop():
            await client.aclose()

    def invalidate_cache(self) -> None:
        """Force le prochain get_all_recipes à refetch (après une écriture)."""
        self._cache = None
        self._cache_generation += 1

    # ── Récupération des recettes ──────────────────────────────────

    async def get_all_recipes(self, force: bool = False) -> list[dict[str, Any]]:
        """Liste des recettes, avec cache mémoire court (TTL) pour éviter de
        re-paginer Notion à chaque page vue / génération."""
        if not force and self._cache is not None and (time.monotonic() - self._cache_ts) < CACHE_TTL:
            return self._cache
        generation = self._cache_generation
        recipes = await self._fetch_all_recipes()
        # Une écriture pendant la lecture : résultat peut-être périmé, pas gardé.
        if generation == self._cache_generation:
            self._cache = recipes
            self._cache_ts = time.monotonic()
        return recipes

    async def livre(self) -> list[dict[str, Any]]:
        """Les recettes sans attendre Notion : la dernière liste lue, relue en
        arrière-plan si elle date. Pour les écrans des repas, où un geste ne doit
        pas attendre plusieurs secondes ; une fiche ajoutée dans Notion y apparaît
        à la visite suivante. Une écriture depuis l'app vide la liste : on attend."""
        if self._cache is None:
            return await self.get_all_recipes()
        vieux = time.monotonic() - self._cache_ts >= CACHE_TTL
        if vieux and (self._relecture is None or self._relecture.done()):
            self._relecture = asyncio.create_task(self._relire())
        return self._cache

    async def _relire(self) -> None:
        try:
            await self.get_all_recipes(force=True)
        except Exception as e:
            logger.warning("Notion injoignable, la liste déjà lue sert encore : %s", type(e).__name__)

    async def get_recipe(self, page_id: str) -> dict[str, Any] | None:
        """Récupère UNE recette par son id (1 appel, pas toute la base)."""
        client = self._http()
        resp = await client.get(
            f"{BASE_URL}/pages/{page_id}", headers=self._headers, timeout=30
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        recipe = self._parse_page(resp.json())
        return recipe if recipe["nom"] else None

    async def _list_children(self, page_id: str) -> list[dict[str, Any]] | None:
        """Tous les blocs enfants d'une page, en suivant la pagination (100 par
        appel). None si Notion refuse la lecture, même en cours de route : une
        liste partielle passerait pour la page entière."""
        client = self._http()
        blocks: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            url = f"{BASE_URL}/blocks/{page_id}/children?page_size=100"
            if cursor:
                url += f"&start_cursor={cursor}"
            resp = await client.get(url, headers=self._headers, timeout=30)
            if resp.status_code >= 400:
                return None
            data = resp.json()
            blocks.extend(data.get("results", []))
            cursor = data.get("next_cursor")
            if not data.get("has_more") or not cursor:
                return blocks

    async def get_recipe_instructions(self, page_id: str) -> list[str]:
        """Récupère les étapes de cuisson depuis les blocks de la page.

        Lit toute la page (pagination au-delà de 100 blocs). Une étape est un
        item de liste numérotée ou un paragraphe ; les listes rangées sous un
        titre « Ingrédients » sont ignorées, et les lignes qui ne sont pas des
        étapes (titres de section, « Étape 1 », numéros recopiés, doublons…)
        sont écartées par `app.etapes.nettoyer`."""
        blocks = await self._list_children(page_id)
        return nettoyer(lignes_etapes(blocks or [])).etapes

    async def _fetch_all_recipes(self) -> list[dict[str, Any]]:
        """Parcourt toutes les pages de la base et retourne les recettes."""
        recipes: list[dict[str, Any]] = []
        start_cursor: str | None = None

        client = self._http()
        while True:
            body: dict[str, Any] = {"page_size": 100}
            if start_cursor:
                body["start_cursor"] = start_cursor

            resp = await client.post(
                f"{BASE_URL}/databases/{self.database_id}/query",
                headers=self._headers,
                json=body,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()

            for page in data.get("results", []):
                recipe = self._parse_page(page)
                if recipe["nom"]:  # ignorer les pages sans titre
                    recipes.append(recipe)

            if not data.get("has_more"):
                break
            start_cursor = data.get("next_cursor")

        return recipes

    def _parse_page(self, page: dict[str, Any]) -> dict[str, Any]:
        """Transforme une page Notion en dict structuré.

        Tolérant aux colonnes manquantes/renommées : une propriété absente
        donne une valeur vide au lieu de faire planter toute la récupération.
        """
        p = page.get("properties", {})

        # Nom (title)
        nom = "".join(t.get("plain_text", "") for t in (p.get("Nom", {}).get("title") or []))

        # URL
        url = p.get("URL", {}).get("url") or ""

        # Repas (multi_select) : cours du repas, liste de str.
        repas = [t.get("name", "") for t in (p.get("Repas", {}).get("multi_select") or []) if t.get("name")]

        # Tag (multi_select)
        tags = [t.get("name", "") for t in (p.get("Tag", {}).get("multi_select") or []) if t.get("name")]

        # Nature (select) : « Recette » par défaut si vide.
        nature = "Recette"
        sel = p.get("Nature", {}).get("select")
        if sel and sel.get("name"):
            nature = sel.get("name", "")

        # Base (multi_select) : ingrédient principal.
        base = [b.get("name", "") for b in (p.get("Base", {}).get("multi_select") or []) if b.get("name")]

        # Note (select)
        note = ""
        sel = p.get("Note", {}).get("select")
        if sel:
            note = sel.get("name", "")

        # État (status)
        etat = ""
        st = p.get("État", {}).get("status")
        if st:
            etat = st.get("name", "")

        # Moment (select) - peut ne pas exister
        moment = ""
        sel = p.get("Moment", {}).get("select")
        if sel:
            moment = sel.get("name", "")

        # Portions (number) : base de portions de la recette. Absente ou <= 0 →
        # défaut 4 (reproduit l'ancien comportement global BASE_SERVINGS).
        base_servings = 4
        portions = p.get("Portions", {}).get("number")
        try:
            if portions is not None and int(portions) > 0:
                base_servings = int(portions)
        except (TypeError, ValueError):
            base_servings = 4

        # Ingrédients (rich_text) : copie texte écrite par update_ingredients
        # (une ligne par ingrédient, tronquée à 2000 caractères). Sert à
        # réhydrater le cache local si la base SQLite est perdue.
        ingredients_text = "".join(
            t.get("plain_text", "") for t in (p.get("Ingrédients", {}).get("rich_text") or [])
        ).strip()

        # Image = couverture de la page (external ou fichier uploadé)
        image = ""
        cover = page.get("cover")
        if cover:
            image = cover.get("external", {}).get("url", "") or cover.get("file", {}).get("url", "")

        return {
            "id": page["id"],
            "nom": nom,
            "url": url,
            "notion_url": page.get("url", ""),
            "repas": repas,
            "base": base,
            "nature": nature,
            "tags": tags,
            "note": note,
            "etat": etat,
            "moment": moment,
            "base_servings": base_servings,
            "image": image,
            "ingredients_text": ingredients_text,
            "archive": bool(page.get("archived") or page.get("in_trash")),   # supprimée
        }

    # ── Création d'une fiche ──────────────────────────────────────

    async def create_recipe(
        self,
        nom: str,
        url: str = "",
        repas: list[str] | str = "",
        tags: list[str] | None = None,
        etat: str = "À essayer",
        moment: str = "",
        nature: str = "",
        base: list[str] | str = "",
        base_servings: int | None = None,
    ) -> dict[str, Any]:
        """Crée une nouvelle page dans la base de recettes."""
        properties: dict[str, Any] = {
            "Nom": {"title": [{"text": {"content": nom}}]},
            # URL vide → null (Notion rejette une chaîne vide pour une propriété URL).
            "URL": {"url": url or None},
            "État": {"status": {"name": etat}},
        }
        if base_servings is not None:
            properties["Portions"] = {"number": base_servings}

        if repas is not None:
            repas_names = [repas] if isinstance(repas, str) else list(repas)
            repas_names = [n for n in repas_names if n]
            properties["Repas"] = {"multi_select": [{"name": n} for n in repas_names]}
        base_names = [base] if isinstance(base, str) else list(base)
        base_names = [n for n in base_names if n]
        if base_names:
            properties["Base"] = {"multi_select": [{"name": n} for n in base_names]}
        if tags:
            properties["Tag"] = {
                "multi_select": [{"name": t} for t in tags]
            }
        if moment:
            properties["Moment"] = {"select": {"name": moment}}
        if nature:
            properties["Nature"] = {"select": {"name": nature}}

        body = {
            "parent": {"database_id": self.database_id},
            "properties": properties,
        }

        client = self._http()
        resp = await client.post(
            f"{BASE_URL}/pages",
            headers=self._headers,
            json=body,
            timeout=30,
        )
        resp.raise_for_status()
        self.invalidate_cache()  # la nouvelle recette doit apparaître
        return resp.json()

    # ── Mise à jour avec ingrédients ─────────────────────────────

    async def update_ingredients(
        self,
        page_id: str,
        ingredients_text: str,
    ) -> dict[str, Any]:
        """Écrit les ingrédients dans la propriété Ingrédients (colonne Notion).

        Le texte est découpé en segments de 2 000 caractères (limite Notion
        par segment `rich_text`) au lieu d'être tronqué. L'icône 🥗 n'est posée
        que si la page n'en a pas déjà une."""
        properties = {"Ingrédients": {"rich_text": _rich_text_chunks(ingredients_text)}}
        body: dict[str, Any] = {"properties": properties}
        client = self._http()
        if not await self._has_icon(page_id):
            body["icon"] = {"emoji": "🥗"}
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers,
            json=body,
            timeout=30,
        )
        if resp.status_code == 400:
            # La propriété n'existe pas → écrire en blocks dans le corps
            return await self._append_ingredients_blocks(page_id, ingredients_text)
        resp.raise_for_status()
        return resp.json()

    async def _has_icon(self, page_id: str) -> bool:
        """La page a-t-elle déjà une icône ? En cas de doute (lecture
        impossible), on répond oui pour ne rien écraser."""
        try:
            resp = await self._http().get(
                f"{BASE_URL}/pages/{page_id}", headers=self._headers, timeout=30
            )
        except httpx.HTTPError:
            return True
        if resp.status_code >= 400:
            return True
        return bool(resp.json().get("icon"))

    async def _append_ingredients_blocks(
        self, page_id: str, ingredients_text: str
    ) -> dict[str, Any]:
        """Fallback : écrit les ingrédients en blocks dans le corps de la page."""
        lines = [ln.strip().lstrip("- ").strip() for ln in ingredients_text.split("\n")]
        children = [_bloc("bulleted_list_item", text) for text in lines if text]
        if not children:
            return {}
        return await self._append_blocks(page_id, [_bloc("heading_3", "📝 Ingrédients"), *children])

    async def _append_blocks(self, page_id: str, blocks: list[dict[str, Any]]) -> dict[str, Any]:
        """Ajoute des blocs en bas de la page, `BLOCS_MAX` par requête."""
        res: dict[str, Any] = {}
        for i in range(0, len(blocks), BLOCS_MAX):
            resp = await self._http().patch(
                f"{BASE_URL}/blocks/{page_id}/children",
                headers=self._headers,
                json={"children": blocks[i:i + BLOCS_MAX]},
                timeout=30,
            )
            resp.raise_for_status()
            res = resp.json()
        return res

    async def ensure_ingredients_field(self) -> bool:
        """Vérifie/crée le champ Ingrédients + Moment dans la base Notion."""
        client = self._http()
        resp = await client.get(
            f"{BASE_URL}/databases/{self.database_id}",
            headers=self._headers,
            timeout=30,
        )
        resp.raise_for_status()
        db = resp.json()
        props = db.get("properties", {})
        update_props = {}

        if "Ingrédients" not in props:
            update_props["Ingrédients"] = {"rich_text": {}}

        if "Moment" not in props:
            update_props["Moment"] = {
                "select": {
                    "options": [
                        {"name": "Midi", "color": "orange"},
                        {"name": "Soir", "color": "purple"},
                        {"name": "Les deux", "color": "green"},
                    ]
                }
            }

        if update_props:
            await client.patch(
                f"{BASE_URL}/databases/{self.database_id}",
                headers=self._headers,
                json={"properties": update_props},
                timeout=30,
            )
            logger.info(f"✅ Champs créés dans Notion: {list(update_props.keys())}")
        return True

    # ── Mise à jour de l'image ───────────────────────────────────

    async def update_image(
        self,
        page_id: str,
        image_url: str,
    ) -> dict[str, Any]:
        """Définit l'image de couverture d'une page Notion."""
        client = self._http()
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers,
            json={
                "cover": {
                    "type": "external",
                    "external": {"url": image_url}
                }
            },
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()

    # ── Ajout d'instructions dans le corps ──────────────────────

    async def append_instructions(
        self,
        page_id: str,
        instructions_text: str,
    ) -> dict[str, Any]:
        """Ajoute les instructions comme blocks dans le corps de la page."""
        lines = [ln.strip() for ln in instructions_text.split("\n") if ln.strip()]
        children = [_bloc("numbered_list_item", text) for text in nettoyer_textes(lines) if text]
        if not children:
            return {}
        return await self._append_blocks(page_id, [_bloc("heading_3", "👨‍🍳 Instructions"), *children])

    async def rewrite_recipe_body(self, page_id: str, instructions_text: str) -> dict[str, Any]:
        """Nettoie le corps de la page puis ré-écrit les instructions à jour.

        Supprime tout ce que la lecture des étapes affiche (titres, paragraphes,
        items numérotés hors liste d'ingrédients), plus les anciennes sections
        Ingrédients / Préparation / Instructions et leurs listes. Sans ça, un
        paragraphe hérité restait dans la page ET revenait en étape numérotée :
        doublon à chaque « Modifier ».

        Les nouvelles étapes sont écrites AVANT de supprimer les anciennes : si
        Notion coupe en route, la recette ne se retrouve jamais sans étapes, et
        ré-enregistrer remet la page au propre. Tout échec est levé."""
        blocks = await self._list_children(page_id)
        if blocks is None:
            raise httpx.HTTPError(f"Page {page_id} illisible : étapes non réécrites")
        res = await self.append_instructions(page_id, instructions_text)
        echec: httpx.HTTPStatusError | None = None
        for bid in blocs_a_reecrire(blocks):   # un refus n'arrête pas les suppressions suivantes
            try:
                resp = await self._http().delete(f"{BASE_URL}/blocks/{bid}", headers=self._headers, timeout=30)
                if resp.status_code != 404:   # 404 : déjà supprimé
                    resp.raise_for_status()
            except httpx.HTTPStatusError as e:   # réseau coupé : levé tout de suite
                echec = echec or e
        if echec:
            raise echec
        return res

    async def update_recipe_url(self, page_id: str, url: str) -> dict[str, Any]:
        """Met à jour l'URL source d'une recette existante."""
        if not url:
            return {}
        client = self._http()
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers,
            json={"properties": {"URL": {"url": url}}},
            timeout=30,
        )
        resp.raise_for_status()
        self.invalidate_cache()
        return resp.json()

    async def update_portions(self, page_id: str, n: int) -> dict[str, Any]:
        """Met à jour la base de portions (propriété number « Portions »)."""
        if not n or n <= 0:
            return {}
        client = self._http()
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers,
            json={"properties": {"Portions": {"number": n}}},
            timeout=30,
        )
        resp.raise_for_status()
        self.invalidate_cache()
        return resp.json()

    async def update_recipe_title(self, page_id: str, nom: str) -> dict[str, Any]:
        """Met à jour le titre (Nom) d'une recette existante."""
        if not nom:
            return {}
        client = self._http()
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers,
            json={"properties": {"Nom": {"title": [{"text": {"content": nom}}]}}},
            timeout=30,
        )
        resp.raise_for_status()
        self.invalidate_cache()
        return resp.json()

    async def update_recipe_meta(
        self, page_id: str, repas: list[str] | str | None = None, tags: list[str] | None = None,
        nature: str = "", base: list[str] | str | None = None,
        moment: str | None = None, etat: str | None = None,
    ) -> dict[str, Any]:
        """Met à jour le type (Repas), les tags, la Nature, la Base, le Moment et
        l'État d'une recette existante. Seuls les champs fournis sont écrits :
        `repas=[]` vide le type, `tags=[]` vide les tags, `moment=""` efface
        le Moment ; un État vide est ignoré (une propriété status ne peut pas
        être vidée)."""
        properties: dict[str, Any] = {}
        if repas is not None:
            repas_names = [repas] if isinstance(repas, str) else list(repas)
            repas_names = [n for n in repas_names if n]
            properties["Repas"] = {"multi_select": [{"name": n} for n in repas_names]}
        if tags is not None:
            properties["Tag"] = {"multi_select": [{"name": t} for t in tags if t]}
        if base is not None:
            base_names = [base] if isinstance(base, str) else list(base)
            base_names = [n for n in base_names if n]
            properties["Base"] = {"multi_select": [{"name": n} for n in base_names]}
        if nature:
            properties["Nature"] = {"select": {"name": nature}}
        if moment is not None:
            properties["Moment"] = {"select": {"name": moment} if moment else None}
        if etat:
            properties["État"] = {"status": {"name": etat}}
        if not properties:
            return {}
        client = self._http()
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers, json={"properties": properties}, timeout=30,
        )
        resp.raise_for_status()
        self.invalidate_cache()
        return resp.json()

    async def archive_recipe(self, page_id: str) -> dict[str, Any]:
        """Archive (= supprime) une recette dans Notion. Notion n'a pas de vraie
        suppression via l'API : on passe la page en `archived: true`."""
        return await self._archiver(page_id, True)

    async def restore_recipe(self, page_id: str) -> dict[str, Any]:
        """Annule `archive_recipe` : la page revient, avec ses étapes."""
        return await self._archiver(page_id, False)

    async def _archiver(self, page_id: str, archive: bool) -> dict[str, Any]:
        client = self._http()
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers,
            json={"archived": archive},
            timeout=30,
        )
        resp.raise_for_status()
        self.invalidate_cache()  # la recette disparaît de la liste, ou y revient
        return resp.json()

    # ── Mise à jour de la note ──────────────────────────────────

    async def update_rating(
        self,
        page_id: str,
        note: str,
    ) -> dict[str, Any]:
        """Met à jour la note d'une recette (⭐ à ⭐⭐⭐⭐⭐, ou "" pour effacer)."""
        properties = {
            "Note": {
                "select": {"name": note} if note else None
            }
        }
        client = self._http()
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers,
            json={"properties": properties},
            timeout=30,
        )
        resp.raise_for_status()
        self.invalidate_cache()  # note à jour dans la liste
        return resp.json()

    async def update_status(self, page_id: str, etat: str) -> dict[str, Any]:
        """Met à jour l'état (propriété `status`) d'une recette."""
        client = self._http()
        resp = await client.patch(
            f"{BASE_URL}/pages/{page_id}",
            headers=self._headers,
            json={"properties": {"État": {"status": {"name": etat}}}},
            timeout=30,
        )
        resp.raise_for_status()
        self.invalidate_cache()  # état à jour dans la liste
        return resp.json()
