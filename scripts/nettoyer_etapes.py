"""Nettoyage des étapes des recettes EXISTANTES (corps des pages Notion).

Retire des étapes ce qui n'en est pas (titres « Préparation » / « Ingrédients »,
repères « Étape 1 », numéros recopiés, lignes d'ingrédients, lignes d'info
« Pour 4 personnes • Temps de cuisson : 15 min », texte de blog, légendes,
mentions « Partagez » / « © », doublons, second jeu d'étapes repris d'un
premier), découpe les étapes collées (« • ») et fusionne les titres de
sous-partie en préfixe de l'étape qui suit. Les règles sont celles de
`app.etapes.nettoyer`, appliquées aussi à la lecture et à l'import.

Les portions et la durée lues dans une ligne d'info sont reportées quand le
champ est vide : propriété Notion « Portions » (si ni Notion ni le cache local
n'en ont), durée du cache local (si absente).

SÛRETÉ :
  - `--dry-run` (défaut) : n'écrit rien ; liste pour chaque recette touchée
    les lignes retirées / réécrites / découpées, la renumérotation avant →
    après et les champs qui seraient renseignés.
  - Une vraie instruction n'est jamais supprimée. Au moindre doute, la
    recette n'est PAS modifiée : elle est listée « à vérifier ».
  - `--apply` : écrit d'abord une sauvegarde horodatée dans `--sauvegarde`
    (/data/backups par défaut : blocs lus, portions, durée et opérations
    prévues), puis ne modifie que les blocs concernés. Les blocs ajoutés par
    un découpage sont notés dans la sauvegarde au fil de l'eau.
  - `--restaurer FICHIER` : remet les blocs retirés, les textes d'origine,
    supprime les blocs ajoutés et rétablit portions et durée.
  - `--export FICHIER` : écrit les données lues (sans rien modifier) pour un
    test hors ligne ; `--depuis FICHIER` : dry-run sur un tel fichier.

Usage (dans le conteneur) :
    python -m scripts.nettoyer_etapes --dry-run
    python -m scripts.nettoyer_etapes --dry-run --recette "wok de poulet"
    python -m scripts.nettoyer_etapes --apply
    python -m scripts.nettoyer_etapes --restaurer /data/backups/etapes-AAAA-MM-JJ-HHMMSS.json
    python -m scripts.nettoyer_etapes --export /data/backups/pages-etapes.json
    python -m scripts.nettoyer_etapes --depuis pages-etapes.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from app.etapes import Nettoyage, nettoyer
from app.notion_client import BASE_URL, NotionClient, _rich_text_chunks, _texte_bloc, lignes_etapes

logger = logging.getLogger("nettoyer_etapes")

PREFIX = "etapes-"


# ── Logique pure (testable sans réseau) ──────────────────────────────


@dataclass
class Plan:
    """Ce que le script ferait sur une recette."""
    id: str
    nom: str
    avant: list[str]
    nettoyage: Nettoyage
    supprimer: list[str] = field(default_factory=list)                  # ids de blocs
    modifier: dict[str, tuple[str, str]] = field(default_factory=dict)  # id -> (avant, après)
    inserer: dict[str, list[str]] = field(default_factory=dict)         # id -> textes à ajouter après
    portions: int | None = None       # à écrire dans Notion (Portions vide)
    minutes: int | None = None        # à écrire dans le cache local (durée vide)
    notes: list[str] = field(default_factory=list)

    @property
    def a_verifier(self) -> bool:
        return bool(self.nettoyage.doutes)

    @property
    def touche(self) -> bool:
        return bool(self.supprimer or self.modifier or self.inserer or self.portions or self.minutes)

    @property
    def a_appliquer(self) -> bool:
        return self.touche and not self.a_verifier


def etapes_affichees_avant(blocks: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """(id, texte) des étapes telles que l'ancienne lecture les affichait :
    paragraphes et items numérotés non vides, hors section « Ingrédients »."""
    out: list[tuple[str, str]] = []
    in_ing = False
    for b in blocks:
        t = b.get("type", "")
        txt = _texte_bloc(b)
        if t.startswith("heading_"):
            low = txt.lower()
            in_ing = "ingrédient" in low or "ingredient" in low
            continue
        if not in_ing and t in ("numbered_list_item", "paragraph") and txt:
            out.append((b.get("id", ""), txt))
    return out


def planifier(recette: dict[str, Any], blocks: list[dict[str, Any]], ingredients: list[str],
              portions_notion: int | None = None, cache: dict[str, Any] | None = None) -> Plan:
    """Plan de nettoyage d'une recette à partir de ses blocs Notion bruts.

    `portions_notion` : propriété « Portions » brute (None = vide) ;
    `cache` : ligne du cache local (base_servings, cuisson_minutes)."""
    lignes = lignes_etapes(blocks)
    r = nettoyer(lignes, ingredients=ingredients)
    avant = [t for _, t in etapes_affichees_avant(blocks)]
    plan = Plan(id=recette["id"], nom=recette.get("nom", ""), avant=avant, nettoyage=r)
    for idx, textes in r.resultat.items():
        if lignes[idx].titre:  # garde-fou : on ne touche jamais un titre Notion
            r.doutes.append("opération sur un titre Notion (interdit)")
            continue
        bid, orig = lignes[idx].id, r.originaux[idx]
        if not textes:
            plan.supprimer.append(bid)
            continue
        if textes[0] != orig:
            plan.modifier[bid] = (orig, textes[0])
        if len(textes) > 1:
            plan.inserer[bid] = textes[1:]

    cache = cache or {}
    n = r.infos.get("portions")
    if n and 0 < n <= 50:
        if portions_notion is None and not cache.get("base_servings"):
            plan.portions = n
        else:
            deja = cache.get("base_servings") or portions_notion
            if deja != n:
                plan.notes.append(f"portions lues : {n}, non écrites (déjà {deja})")
    m = r.infos.get("minutes")
    if m and 0 < m <= 24 * 60:
        if not cache.get("cuisson_minutes"):
            plan.minutes = m
        elif cache.get("cuisson_minutes") != m:
            plan.notes.append(f"durée lue : {m} min, non écrite (déjà {cache['cuisson_minutes']} min)")
    return plan


def rapport(plan: Plan, blocks: list[dict[str, Any]]) -> str:
    """Texte lisible : lignes retirées / réécrites / découpées, champs
    renseignés, puis numérotation avant → après."""
    r = plan.nettoyage
    lignes = lignes_etapes(blocks)
    entete = "À VÉRIFIER (non modifiée)" if plan.a_verifier else "à nettoyer"
    out = [f"▸ {plan.nom}  [{plan.id}]  — {entete}"]
    out += [f"    ? {d}" for d in r.doutes]
    out += [f"    − retirée   « {txt} »  ({raison})" for _i, txt, raison in r.supprimees]
    out += [f"    ~ réécrite  « {a} »  →  « {b} »" for _i, a, b in r.modifiees]
    for idx, textes in r.decoupees.items():
        out.append(f"    ÷ découpée  « {r.originaux[idx][:70]}… »  →  {len(textes)} étapes")
    if plan.portions:
        out.append(f"    + portions : {plan.portions} (champ vide)")
    if plan.minutes:
        out.append(f"    + durée : {plan.minutes} min (champ vide)")
    out += [f"    i {n}" for n in plan.notes]
    if not r.etapes:
        out.append("    i plus aucune étape lue : les étapes sont peut-être en liste à puces (non lue), à compléter")
    ids_avant = [i for i, _ in etapes_affichees_avant(blocks)]
    renum, vus = [], set()
    for n_apres, src in enumerate(r.sources, 1):
        bid = lignes[src].id
        if bid in ids_avant and bid not in vus:
            vus.add(bid)
            n_avant = ids_avant.index(bid) + 1
            if n_avant != n_apres:
                renum.append(f"{n_avant}→{n_apres}")
    if renum:
        out.append("    # renumérotées : " + ", ".join(renum))
    out.append("    avant :")
    out += [f"      {n}. {t}" for n, t in enumerate(plan.avant, 1)] or ["      (aucune)"]
    out.append("    après :")
    out += [f"      {n}. {t}" for n, t in enumerate(r.etapes, 1)] or ["      (aucune)"]
    return "\n".join(out)


def ingredients_connus(recette: dict[str, Any], cache: dict[str, Any] | None) -> list[str]:
    """Lignes d'ingrédients enregistrées (propriété Notion, sinon cache local)."""
    lignes = [ln.strip() for ln in (recette.get("ingredients_text") or "").split("\n") if ln.strip()]
    if not lignes and cache and cache.get("ingredients"):
        try:
            for i in json.loads(cache["ingredients"]):
                if isinstance(i, dict) and i.get("nom"):
                    lignes.append(" ".join(str(x) for x in (i.get("quantite"), i.get("unite"), i["nom"]) if x))
        except (TypeError, ValueError):
            pass
    return lignes


def _cache_utile(cache: dict[str, Any] | None) -> dict[str, Any]:
    c = cache or {}
    return {k: c.get(k) for k in ("ingredients", "base_servings", "cuisson_minutes")}


# ── Accès Notion et cache local ──────────────────────────────────────


async def _req(nc: NotionClient, method: str, url: str, **kw) -> httpx.Response:
    """Requête Notion avec reprise sur 429 / 5xx (3 essais)."""
    for essai in range(4):
        resp = await nc._http().request(method, url, headers=nc._headers, timeout=30, **kw)
        if resp.status_code not in (429, 500, 502, 503, 504) or essai == 3:
            return resp
        await asyncio.sleep(float(resp.headers.get("Retry-After") or 1 + essai))
    return resp


async def _pages(nc: NotionClient) -> list[dict[str, Any]]:
    """Recettes de la base avec la propriété « Portions » brute (None = vide)."""
    out: list[dict[str, Any]] = []
    curseur = None
    while True:
        body: dict[str, Any] = {"page_size": 100, **({"start_cursor": curseur} if curseur else {})}
        resp = await _req(nc, "POST", f"{BASE_URL}/databases/{nc.database_id}/query", json=body)
        resp.raise_for_status()
        data = resp.json()
        for page in data.get("results", []):
            rec = nc._parse_page(page)
            if rec["nom"]:
                rec["portions_notion"] = (page.get("properties", {}).get("Portions") or {}).get("number")
                out.append(rec)
        curseur = data.get("next_cursor")
        if not data.get("has_more") or not curseur:
            return out


async def _maj_texte(nc: NotionClient, block: dict[str, Any], texte: str) -> None:
    t = block["type"]
    resp = await _req(nc, "PATCH", f"{BASE_URL}/blocks/{block['id']}",
                      json={t: {"rich_text": _rich_text_chunks(texte)}})
    resp.raise_for_status()


async def _cache_ecrire_minutes(rec: dict[str, Any], minutes: int | None, portions: int | None,
                                cree: bool = False) -> None:
    """Durée du cache local (None = effacer) ; ligne créée si absente."""
    import aiosqlite

    from app.database import Database
    db = Database()
    await db.init()  # tables créées si absentes (sans effet sur une base existante)
    if cree:
        await db.save_enriched(rec["id"], rec.get("nom", ""), cuisson_minutes=minutes,
                               base_servings=portions or rec.get("base_servings") or 4)
        return
    async with aiosqlite.connect(db.path) as con:
        await con.execute("UPDATE enriched_recipes SET cuisson_minutes = ? WHERE notion_id = ?",
                          (minutes, rec["id"]))
        await con.commit()


async def appliquer(nc: NotionClient, plan: Plan, blocks: list[dict[str, Any]], journal: dict) -> None:
    """Écrit le plan. `journal` reçoit au fil de l'eau ce qui a été ajouté
    (ids des blocs insérés, ligne de cache créée) pour la restauration."""
    par_id = {b["id"]: b for b in blocks}
    for bid, (_avant, apres) in plan.modifier.items():
        await _maj_texte(nc, par_id[bid], apres)
    for bid, textes in plan.inserer.items():
        t = par_id[bid]["type"]
        enfants = [{"object": "block", "type": t, t: {"rich_text": _rich_text_chunks(x)}} for x in textes]
        resp = await _req(nc, "PATCH", f"{BASE_URL}/blocks/{plan.id}/children",
                          json={"children": enfants, "after": bid})
        resp.raise_for_status()
        journal.setdefault("ajoutes", []).extend(b["id"] for b in resp.json().get("results", []))
    for bid in plan.supprimer:
        resp = await _req(nc, "DELETE", f"{BASE_URL}/blocks/{bid}")
        resp.raise_for_status()
    if plan.portions:
        resp = await _req(nc, "PATCH", f"{BASE_URL}/pages/{plan.id}",
                          json={"properties": {"Portions": {"number": plan.portions}}})
        resp.raise_for_status()
    if plan.minutes:
        cree = journal.get("cache") is None
        await _cache_ecrire_minutes({"id": plan.id, "nom": plan.nom}, plan.minutes, plan.portions, cree=cree)
        journal["cache_cree"] = cree


def _rich_text_origine(block: dict[str, Any]) -> list[dict[str, Any]]:
    """rich_text d'origine ré-envoyable (texte, lien et mise en forme)."""
    t = block["type"]
    out = []
    for x in block.get(t, {}).get("rich_text", []):
        texte = x.get("plain_text", "")
        lien = (x.get("text") or {}).get("link") if x.get("type") == "text" else None
        seg: dict[str, Any] = {"type": "text", "text": {"content": texte, **({"link": lien} if lien else {})}}
        if x.get("annotations"):
            seg["annotations"] = x["annotations"]
        out.append(seg)
    return out or [{"type": "text", "text": {"content": ""}}]


def _ecrire_json(cible: Path, data: dict[str, Any]) -> None:
    cible.parent.mkdir(parents=True, exist_ok=True)  # /data/backups absent d'un conteneur neuf
    tmp = cible.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, cible)


def ecrire_sauvegarde(dossier: Path, lues: list[dict[str, Any]], now: datetime | None = None) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / f"{PREFIX}{(now or datetime.now()):%Y-%m-%d-%H%M%S}.json"
    _ecrire_json(cible, {"cree": datetime.now().isoformat(timespec="seconds"), "recettes": lues})
    return cible


async def restaurer(nc: NotionClient, fichier: Path) -> int:
    data = json.loads(fichier.read_text(encoding="utf-8"))
    n = 0
    for rec in data.get("recettes", []):
        ops = rec.get("operations") or {}
        if not ops:
            continue
        par_id = {b["id"]: b for b in rec.get("blocs", [])}
        try:
            for bid in ops.get("ajoutes", []):
                resp = await _req(nc, "DELETE", f"{BASE_URL}/blocks/{bid}")
                if resp.status_code != 404:
                    resp.raise_for_status()
            for bid in ops.get("supprimer", []):
                resp = await _req(nc, "PATCH", f"{BASE_URL}/blocks/{bid}", json={"archived": False})
                resp.raise_for_status()
            for bid in list(ops.get("modifier", {})) + list(ops.get("inserer", {})):
                b = par_id[bid]
                resp = await _req(nc, "PATCH", f"{BASE_URL}/blocks/{bid}",
                                  json={b["type"]: {"rich_text": _rich_text_origine(b)}})
                resp.raise_for_status()
            if ops.get("portions"):
                resp = await _req(nc, "PATCH", f"{BASE_URL}/pages/{rec['id']}",
                                  json={"properties": {"Portions": {"number": rec.get("portions_notion")}}})
                resp.raise_for_status()
            if ops.get("minutes"):
                if ops.get("cache_cree"):
                    import aiosqlite

                    from app.database import Database
                    async with aiosqlite.connect(Database().path) as con:
                        await con.execute("DELETE FROM enriched_recipes WHERE notion_id = ?", (rec["id"],))
                        await con.commit()
                else:
                    await _cache_ecrire_minutes(rec, (rec.get("cache") or {}).get("cuisson_minutes"), None)
            n += 1
            print(f"✔ restaurée : {rec.get('nom')}")
        except Exception as e:  # noqa: BLE001 — on continue sur les autres recettes
            print(f"✘ restauration impossible pour {rec.get('nom')} : {e}")
    return n


# ── Parcours ─────────────────────────────────────────────────────────


async def lire_tout(nc: NotionClient, filtre: str = "") -> tuple[list[dict[str, Any]], int]:
    """Recettes lues (id, nom, blocs, ingrédients, portions, cache) et nombre d'erreurs."""
    cache: dict[str, Any] = {}
    try:
        from app.database import Database
        cache = await Database().get_all_enriched()
    except Exception as e:  # noqa: BLE001 — base locale absente : on fait sans
        logger.warning("Cache local illisible (%s) : ingrédients lus dans Notion seulement", e)
    recettes = await _pages(nc)
    if filtre:
        recettes = [r for r in recettes if filtre.lower() in (r.get("nom") or "").lower()]
    lues, erreurs = [], 0
    for rec in sorted(recettes, key=lambda r: (r.get("nom") or "").lower()):
        blocks = await nc._list_children(rec["id"])
        if blocks is None:
            erreurs += 1
            print(f"✘ {rec.get('nom')} [{rec['id']}] : page illisible, ignorée")
            continue
        lues.append({"id": rec["id"], "nom": rec.get("nom"), "blocs": blocks,
                     "ingredients_text": rec.get("ingredients_text") or "",
                     "portions_notion": rec.get("portions_notion"),
                     "base_servings": rec.get("base_servings"),
                     "cache": _cache_utile(cache.get(rec["id"])) if rec["id"] in cache else None})
    return lues, erreurs


def planifier_lue(rec: dict[str, Any]) -> Plan:
    return planifier(rec, rec["blocs"], ingredients_connus(rec, rec.get("cache")),
                     rec.get("portions_notion"), rec.get("cache"))


async def run(apply: bool, filtre: str = "", dossier: Path = Path("/data/backups"),
              depuis: Path | None = None) -> dict[str, int]:
    nc = None if depuis else NotionClient()
    if depuis:
        lues = json.loads(depuis.read_text(encoding="utf-8"))["recettes"]
        lues = [r for r in lues if filtre.lower() in (r.get("nom") or "").lower()]
        erreurs, apply = 0, False
    else:
        lues, erreurs = await lire_tout(nc, filtre)
    stats = {"lues": len(lues), "propres": 0, "a_nettoyer": 0, "a_verifier": 0, "erreurs": erreurs, "ecrites": 0}
    plans: list[tuple[Plan, dict[str, Any]]] = []
    for rec in lues:
        plan = planifier_lue(rec)
        if plan.a_appliquer:
            rec["operations"] = {
                "supprimer": plan.supprimer,
                "modifier": {k: {"avant": a, "apres": b} for k, (a, b) in plan.modifier.items()},
                "inserer": plan.inserer, "portions": plan.portions, "minutes": plan.minutes,
            }
        if not plan.touche and not plan.a_verifier:
            stats["propres"] += 1
            continue
        stats["a_verifier" if plan.a_verifier else "a_nettoyer"] += 1
        print(rapport(plan, rec["blocs"]) + "\n")
        plans.append((plan, rec))

    if apply and any(p.a_appliquer for p, _ in plans):
        cible = ecrire_sauvegarde(dossier, lues)
        print(f"💾 Sauvegarde écrite : {cible}")
        sauvegarde = {"cree": datetime.now().isoformat(timespec="seconds"), "recettes": lues}
        for plan, rec in plans:
            if not plan.a_appliquer:
                continue
            journal = rec["operations"]
            journal["cache"] = rec.get("cache")
            try:
                await appliquer(nc, plan, rec["blocs"], journal)
                stats["ecrites"] += 1
                print(f"✔ nettoyée : {plan.nom}")
            except Exception as e:  # noqa: BLE001
                stats["erreurs"] += 1
                print(f"✘ {plan.nom} : écriture interrompue ({e}). Restaurer avec --restaurer {cible}")
            finally:
                _ecrire_json(cible, sauvegarde)   # blocs ajoutés notés au fil de l'eau
    if nc:
        await nc.aclose()
    print(f"\nRecettes lues : {stats['lues']} · propres : {stats['propres']} · à nettoyer : "
          f"{stats['a_nettoyer']} · à vérifier : {stats['a_verifier']} · erreurs : {stats['erreurs']}"
          + (f" · nettoyées : {stats['ecrites']}" if apply else " · (dry-run : rien n'a été écrit)"))
    return stats


async def exporter(fichier: Path, filtre: str = "") -> None:
    nc = NotionClient()
    lues, erreurs = await lire_tout(nc, filtre)
    await nc.aclose()
    _ecrire_json(fichier, {"cree": datetime.now().isoformat(timespec="seconds"), "recettes": lues})
    print(f"{len(lues)} recettes exportées dans {fichier} ({erreurs} illisibles)")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description="Nettoie les étapes des recettes Notion.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="liste sans rien écrire (défaut)")
    mode.add_argument("--apply", action="store_true", help="sauvegarde puis écrit les corrections")
    mode.add_argument("--restaurer", metavar="FICHIER", help="restaure depuis une sauvegarde")
    mode.add_argument("--export", metavar="FICHIER", help="écrit les pages lues pour un test hors ligne")
    parser.add_argument("--depuis", metavar="FICHIER", help="dry-run sur un export (sans Notion)")
    parser.add_argument("--recette", default="", help="limite aux recettes dont le nom contient ce texte")
    parser.add_argument("--sauvegarde", default="/data/backups", help="dossier des sauvegardes")
    args = parser.parse_args()
    if args.restaurer:
        async def _rest() -> None:
            nc = NotionClient()
            n = await restaurer(nc, Path(args.restaurer))
            await nc.aclose()
            print(f"{n} recette(s) restaurée(s).")
        asyncio.run(_rest())
        return
    if args.export:
        asyncio.run(exporter(Path(args.export), args.recette))
        return
    asyncio.run(run(args.apply, args.recette, Path(args.sauvegarde),
                    Path(args.depuis) if args.depuis else None))


if __name__ == "__main__":
    main()
