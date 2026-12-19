"""Nettoyage des étapes des recettes EXISTANTES (corps des pages Notion).

Retire des étapes ce qui n'en est pas (titres « Préparation » / « Ingrédients »,
repères « Étape 1 », numéros recopiés, lignes d'ingrédients, « Pour 4
personnes », doublons laissés par d'anciennes ré-écritures) et fusionne les
titres de sous-partie (« Pour la sauce : ») en préfixe de l'étape qui suit.
Les règles sont celles de `app.etapes.nettoyer`, appliquées aussi à la
lecture, à l'import et à l'enregistrement.

SÛRETÉ :
  - `--dry-run` (défaut) : n'écrit rien, liste pour chaque recette touchée les
    lignes retirées / fusionnées / réécrites et la numérotation avant → après.
  - Une vraie instruction n'est jamais supprimée. Au moindre doute (ligne qui
    ressemble à un ingrédient, phrase répétée, titre sans étape derrière,
    ingrédients retirés alors que la recette n'en a aucun d'enregistré…), la
    recette n'est PAS modifiée : elle est listée « à vérifier ».
  - `--apply` : écrit d'abord une sauvegarde horodatée (JSON de tous les blocs
    lus, et des opérations prévues) dans `--sauvegarde` (/data/backups par
    défaut), puis modifie uniquement les blocs concernés (texte réécrit sur
    place, blocs retirés archivés par Notion, donc restaurables).
  - `--restaurer FICHIER` : remet les blocs retirés et les textes d'origine
    d'une sauvegarde.
  - Erreurs isolées par recette : une page illisible est listée, le parcours
    continue.

Usage (dans le conteneur) :
    python -m scripts.nettoyer_etapes --dry-run
    python -m scripts.nettoyer_etapes --dry-run --recette "wok de poulet"
    python -m scripts.nettoyer_etapes --apply
    python -m scripts.nettoyer_etapes --restaurer /data/backups/etapes-AAAA-MM-JJ-HHMMSS.json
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
    supprimer: list[str] = field(default_factory=list)          # ids de blocs
    modifier: dict[str, tuple[str, str]] = field(default_factory=dict)  # id -> (avant, après)

    @property
    def a_verifier(self) -> bool:
        return bool(self.nettoyage.doutes)

    @property
    def a_appliquer(self) -> bool:
        return self.nettoyage.change and not self.a_verifier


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


def planifier(recette: dict[str, Any], blocks: list[dict[str, Any]],
              ingredients: list[str]) -> Plan:
    """Plan de nettoyage d'une recette à partir de ses blocs Notion bruts."""
    lignes = lignes_etapes(blocks)
    r = nettoyer(lignes, ingredients=ingredients)
    avant = [t for _, t in etapes_affichees_avant(blocks)]
    plan = Plan(id=recette["id"], nom=recette.get("nom", ""), avant=avant, nettoyage=r)
    plan.supprimer = [lignes[i].id for i, _t, _r in r.supprimees]
    plan.modifier = {lignes[i].id: (a, b) for i, a, b in r.modifiees}
    # Garde-fou : on ne touche jamais un titre Notion.
    if any(lignes[i].titre for i, _t, _r in r.supprimees) or any(lignes[i].titre for i, _a, _b in r.modifiees):
        r.doutes.append("opération sur un titre Notion (interdit)")
    return plan


def rapport(plan: Plan, blocks: list[dict[str, Any]]) -> str:
    """Texte lisible : lignes retirées / réécrites, puis numérotation avant → après."""
    r = plan.nettoyage
    lignes = lignes_etapes(blocks)
    entete = "À VÉRIFIER (non modifiée)" if plan.a_verifier else "à nettoyer"
    out = [f"▸ {plan.nom}  [{plan.id}]  — {entete}"]
    for d in r.doutes:
        out.append(f"    ? {d}")
    for _i, txt, raison in r.supprimees:
        out.append(f"    − retirée   « {txt} »  ({raison})")
    for _i, a, b in r.modifiees:
        out.append(f"    ~ réécrite  « {a} »  →  « {b} »")
    # Numérotation : position affichée avant → après pour chaque étape gardée.
    ids_avant = [i for i, _ in etapes_affichees_avant(blocks)]
    renum = []
    for n_apres, src in enumerate(r.sources, 1):
        bid = lignes[src].id
        if bid in ids_avant:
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


# ── Accès Notion ─────────────────────────────────────────────────────


async def _req(nc: NotionClient, method: str, url: str, **kw) -> httpx.Response:
    """Requête Notion avec reprise sur 429 / 5xx (3 essais)."""
    for essai in range(4):
        resp = await nc._http().request(method, url, headers=nc._headers, timeout=30, **kw)
        if resp.status_code not in (429, 500, 502, 503, 504) or essai == 3:
            return resp
        await asyncio.sleep(float(resp.headers.get("Retry-After") or 1 + essai))
    return resp


async def _maj_texte(nc: NotionClient, block: dict[str, Any], texte: str) -> None:
    t = block["type"]
    resp = await _req(nc, "PATCH", f"{BASE_URL}/blocks/{block['id']}",
                      json={t: {"rich_text": _rich_text_chunks(texte)}})
    resp.raise_for_status()


async def appliquer(nc: NotionClient, plan: Plan, blocks: list[dict[str, Any]]) -> None:
    par_id = {b["id"]: b for b in blocks}
    for bid, (_avant, apres) in plan.modifier.items():
        await _maj_texte(nc, par_id[bid], apres)
    for bid in plan.supprimer:
        resp = await _req(nc, "DELETE", f"{BASE_URL}/blocks/{bid}")
        resp.raise_for_status()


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


def ecrire_sauvegarde(dossier: Path, lues: list[dict[str, Any]], now: datetime | None = None) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / f"{PREFIX}{(now or datetime.now()):%Y-%m-%d-%H%M%S}.json"
    tmp = cible.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"cree": datetime.now().isoformat(timespec="seconds"), "recettes": lues},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, cible)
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
            for bid in ops.get("supprimer", []):
                resp = await _req(nc, "PATCH", f"{BASE_URL}/blocks/{bid}", json={"archived": False})
                resp.raise_for_status()
            for bid in ops.get("modifier", {}):
                b = par_id[bid]
                resp = await _req(nc, "PATCH", f"{BASE_URL}/blocks/{bid}",
                                  json={b["type"]: {"rich_text": _rich_text_origine(b)}})
                resp.raise_for_status()
            n += 1
            print(f"✔ restaurée : {rec.get('nom')}")
        except Exception as e:  # noqa: BLE001 — on continue sur les autres recettes
            print(f"✘ restauration impossible pour {rec.get('nom')} : {e}")
    return n


async def run(apply: bool, filtre: str = "", dossier: Path = Path("/data/backups")) -> dict[str, int]:
    nc = NotionClient()
    cache: dict[str, Any] = {}
    try:
        from app.database import Database
        cache = await Database().get_all_enriched()
    except Exception as e:  # noqa: BLE001 — base locale absente : on fait sans
        logger.warning("Cache local illisible (%s) : ingrédients lus dans Notion seulement", e)

    recettes = await nc._fetch_all_recipes()
    if filtre:
        recettes = [r for r in recettes if filtre.lower() in (r.get("nom") or "").lower()]
    stats = {"lues": 0, "propres": 0, "a_nettoyer": 0, "a_verifier": 0, "erreurs": 0, "ecrites": 0}
    lues: list[dict[str, Any]] = []
    plans: list[tuple[Plan, list[dict[str, Any]]]] = []

    for rec in sorted(recettes, key=lambda r: (r.get("nom") or "").lower()):
        blocks = await nc._list_children(rec["id"])
        if blocks is None:
            stats["erreurs"] += 1
            print(f"✘ {rec.get('nom')} [{rec['id']}] : page illisible, ignorée")
            continue
        stats["lues"] += 1
        plan = planifier(rec, blocks, ingredients_connus(rec, cache.get(rec["id"])))
        entree = {"id": rec["id"], "nom": rec.get("nom"), "blocs": blocks}
        if plan.a_appliquer:
            entree["operations"] = {"supprimer": plan.supprimer,
                                    "modifier": {k: {"avant": a, "apres": b} for k, (a, b) in plan.modifier.items()}}
        lues.append(entree)
        if not plan.nettoyage.change and not plan.a_verifier:
            stats["propres"] += 1
            continue
        stats["a_verifier" if plan.a_verifier else "a_nettoyer"] += 1
        print(rapport(plan, blocks) + "\n")
        plans.append((plan, blocks))

    if apply and any(p.a_appliquer for p, _ in plans):
        cible = ecrire_sauvegarde(dossier, lues)
        print(f"💾 Sauvegarde écrite : {cible}")
        for plan, blocks in plans:
            if not plan.a_appliquer:
                continue
            try:
                await appliquer(nc, plan, blocks)
                stats["ecrites"] += 1
                print(f"✔ nettoyée : {plan.nom}")
            except Exception as e:  # noqa: BLE001
                stats["erreurs"] += 1
                print(f"✘ {plan.nom} : écriture interrompue ({e}). Restaurer avec --restaurer {cible}")

    await nc.aclose()
    print(f"\nRecettes lues : {stats['lues']} · propres : {stats['propres']} · à nettoyer : "
          f"{stats['a_nettoyer']} · à vérifier : {stats['a_verifier']} · erreurs : {stats['erreurs']}"
          + (f" · nettoyées : {stats['ecrites']}" if apply else " · (dry-run : rien n'a été écrit)"))
    return stats


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Nettoie les étapes des recettes Notion.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="liste sans rien écrire (défaut)")
    mode.add_argument("--apply", action="store_true", help="sauvegarde puis écrit les corrections")
    mode.add_argument("--restaurer", metavar="FICHIER", help="restaure depuis une sauvegarde")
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
    asyncio.run(run(args.apply, args.recette, Path(args.sauvegarde)))


if __name__ == "__main__":
    main()

