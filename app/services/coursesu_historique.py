"""Courses U : historique d'achats et table de correspondance (SQLite).

`importer_historique` lit les achats récents et les lignes des commandes pas
encore importées (quantité tirée du badge « Qté : n », prix au poids absent
accepté) et tient à jour, par produit : EAN, libellé, marque, format, rayon,
fréquence d'achat et dernier achat."""

import aiosqlite

from app import config
from app.services import coursesu_mcp as mcp
from app.services.coursesu_texte import normaliser, qte_badge

MAX_COMMANDES = 30
PAGES_ACHATS = 3


# ── Base ─────────────────────────────────────────────────────────────

def _db():
    return aiosqlite.connect(config.settings.database_path)


async def produits_connus() -> list[dict]:
    async with _db() as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall("SELECT * FROM cu_produits")
    return [dict(r) for r in rows]


async def statistiques() -> dict:
    async with _db() as db:
        p = (await db.execute_fetchall("SELECT COUNT(*) FROM cu_produits"))[0][0]
        c = (await db.execute_fetchall("SELECT COUNT(*) FROM cu_commandes"))[0][0]
        k = (await db.execute_fetchall("SELECT COUNT(*) FROM cu_correspondances"))[0][0]
    return {"produits": p, "commandes": c, "correspondances": k}


async def correspondance(article: str) -> dict | None:
    async with _db() as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(
            "SELECT * FROM cu_correspondances WHERE article = ?", (normaliser(article),)
        )
    return dict(rows[0]) if rows else None


async def enregistrer_correspondances(choix: list[dict]) -> int:
    """[{article, pid, libelle}] → table de correspondance (dernier choix gagnant)."""
    n = 0
    async with _db() as db:
        for c in choix:
            cle = normaliser(c.get("article") or "")
            pid = str(c.get("pid") or "")
            if not cle or not pid.isdigit():
                continue
            await db.execute(
                """INSERT INTO cu_correspondances (article, article_saisi, pid, libelle, maj_le)
                   VALUES (?, ?, ?, ?, datetime('now'))
                   ON CONFLICT(article) DO UPDATE SET article_saisi = excluded.article_saisi,
                     pid = excluded.pid, libelle = excluded.libelle, maj_le = excluded.maj_le""",
                (cle, str(c.get("article"))[:200], pid, (c.get("libelle") or "")[:300]),
            )
            n += 1
        await db.commit()
    return n


async def _enregistrer_produit(db, p: dict, achat: dict | None = None) -> None:
    """Met à jour la fiche d'un produit ; `achat` = {"quantite", "date"} d'une
    ligne de commande (compte une fois de plus dans la fréquence)."""
    pid = str(p.get("pid") or "")
    if not pid:
        return
    up = p.get("unitPrice") or {}
    await db.execute(
        """INSERT INTO cu_produits (pid, ean, libelle, marque, format, rayon, prix,
                                    unite_valeur, unite_per, maj_le)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
           ON CONFLICT(pid) DO UPDATE SET ean = COALESCE(excluded.ean, ean),
             libelle = excluded.libelle, marque = COALESCE(excluded.marque, marque),
             format = COALESCE(excluded.format, format), rayon = COALESCE(excluded.rayon, rayon),
             prix = COALESCE(excluded.prix, prix),
             unite_valeur = COALESCE(excluded.unite_valeur, unite_valeur),
             unite_per = COALESCE(excluded.unite_per, unite_per), maj_le = excluded.maj_le""",
        (pid, p.get("ean"), p.get("name") or pid, p.get("brand"), p.get("package"),
         p.get("aisle"), p.get("price"), up.get("value"), up.get("per")),
    )
    if achat:
        await db.execute(
            """UPDATE cu_produits SET frequence = frequence + 1,
                 quantite_totale = quantite_totale + ?,
                 dernier_achat = CASE WHEN dernier_achat IS NULL OR dernier_achat < ?
                                      THEN ? ELSE dernier_achat END
               WHERE pid = ?""",
            (achat["quantite"], achat["date"], achat["date"], pid),
        )


# ── Historique ───────────────────────────────────────────────────────

async def importer_historique(suivi: dict, max_commandes: int = 10) -> dict:
    """Achats récents (quelques pages) + commandes pas encore importées."""
    produits = 0
    async with _db() as db:
        for page in range(1, PAGES_ACHATS + 1):
            suivi["avancement"] = f"Achats récents, page {page}"
            res = await mcp.appeler("get_recent_purchases", {"page": page})
            for p in res.get("products") or []:
                await _enregistrer_produit(db, p)
                produits += 1
            await db.commit()
            if not res.get("hasMore"):
                break

        suivi["avancement"] = "Liste des commandes"
        commandes = await mcp.appeler("get_orders")
        deja = {r[0] for r in await db.execute_fetchall("SELECT order_id FROM cu_commandes")}
        a_lire = [c for c in commandes if str(c.get("id")) not in deja][:max_commandes]
        lignes = 0
        for i, c in enumerate(a_lire, 1):
            suivi["avancement"] = f"Commande {i}/{len(a_lire)} du {c.get('date')}"
            detail = await mcp.appeler("get_order", {"orderId": str(c["id"])})
            date_cmd = c.get("date") or detail.get("date")
            for ligne in detail.get("lines") or []:
                q = qte_badge(ligne.get("badge")) or 1
                await _enregistrer_produit(db, ligne, {"quantite": q, "date": date_cmd})
                lignes += 1
            await db.execute("INSERT OR IGNORE INTO cu_commandes (order_id, date) VALUES (?, ?)",
                             (str(c["id"]), date_cmd))
            await db.commit()
    return {"achats_recents": produits, "commandes_importees": len(a_lire), "lignes": lignes,
            "commandes_restantes": max(0, len(commandes) - len(deja) - len(a_lire)),
            **await statistiques()}
