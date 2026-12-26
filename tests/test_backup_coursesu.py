"""Sauvegarde : l'historique et les choix Courses U sont exportés et restaurés."""

import asyncio
import json

import aiosqlite
import pytest

from app.services import backup
from tests.test_backup import _db

TABLES = ("cu_produits", "cu_commandes", "cu_correspondances")


def _executer(db, *requetes):
    async def go():
        async with aiosqlite.connect(db.path) as c:
            for sql in requetes:
                await c.execute(sql)
            await c.commit()
    asyncio.run(go())


def _lire(db):
    async def go():
        async with aiosqlite.connect(db.path) as c:
            return {t: [tuple(r) for r in await c.execute_fetchall(f"SELECT * FROM {t} ORDER BY 1")] for t in TABLES}
    return asyncio.run(go())


def _peuplee(path):
    db = _db(path)
    _executer(db,
              "INSERT INTO cu_produits (pid, libelle, frequence, quantite_totale) VALUES ('11', 'Lait', 7, 9)",
              "INSERT INTO cu_produits (pid, libelle) VALUES ('12', '')",   # produit lu sans libellé
              "INSERT INTO cu_commandes (order_id, date) VALUES ('c1', '2026-01-05')",
              "INSERT INTO cu_correspondances (article, article_saisi, pid) VALUES ('lait', 'Lait', '11')")
    return db


def _export(db):
    return json.loads(json.dumps(asyncio.run(backup.export_all(db))))


@pytest.mark.parametrize("mode", ["replace", "merge"])
def test_base_vide_retrouve_tout(tmp_path, mode):
    source, cible = _peuplee(tmp_path / "a.db"), _db(tmp_path / "b.db")
    asyncio.run(backup.import_all(cible, _export(source), mode))
    assert _lire(cible) == _lire(source)
    assert all(_lire(cible).values())


def test_fusion_n_ecrase_ni_ne_recompte_rien(tmp_path):
    cible = _db(tmp_path / "b.db")
    _executer(cible,
              "INSERT INTO cu_produits (pid, libelle, frequence) VALUES ('22', 'Beurre', 2)",
              "INSERT INTO cu_correspondances (article, article_saisi, pid) VALUES ('lait', 'Lait', '99')")
    avant = _lire(cible)
    asyncio.run(backup.import_all(cible, _export(_peuplee(tmp_path / "a.db")), "merge"))
    assert _lire(cible) == avant


def test_ancienne_sauvegarde_ne_vide_pas_les_choix(tmp_path):
    db = _peuplee(tmp_path / "a.db")
    ancienne = _export(db)
    ancienne.pop("coursesu", None)   # sauvegarde d'avant la 1.19.1
    avant = _lire(db)
    asyncio.run(backup.import_all(db, ancienne, "replace"))
    assert _lire(db) == avant


@pytest.mark.parametrize("section", [
    [], {"produits": "x"}, {"produits": [1]}, {"produits": [{"libelle": "sans pid"}]},
    {"correspondances": [{"article": "lait", "article_saisi": "Lait", "pid": {"a": 1}}]},
    {"commandes": [{"order_id": "c1"}, {"order_id": "c1"}]},
])
def test_section_invalide_refusee_sans_rien_ecrire(tmp_path, section):
    db = _peuplee(tmp_path / "a.db")
    avant = _lire(db)
    with pytest.raises(backup.BackupError):
        asyncio.run(backup.import_all(db, {**_export(db), "coursesu": section}, "replace"))
    assert _lire(db) == avant
