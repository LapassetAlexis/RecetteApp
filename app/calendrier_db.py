"""Tables de la version 2 : le calendrier des repas (une ligne par date et par
moment), les passages au magasin, les avis et le journal de la migration.

Les tables d'avant (`planning_history`, `planning_recipes`) ne sont ni modifiées
ni vidées : la migration les lit (`services.migration_v2`)."""

import json
from datetime import date
from typing import Any

import aiosqlite

SCHEMA = """
    -- Un repas = une date et un moment. Présences, plats et lien d'un reste
    -- vers son repas d'origine sont dans `data_json` (cf. `services.calendrier`).
    CREATE TABLE IF NOT EXISTS calendrier_repas (
        date TEXT NOT NULL,
        moment TEXT NOT NULL CHECK (moment IN ('midi', 'soir')),
        data_json TEXT NOT NULL,
        PRIMARY KEY (date, moment)
    );
    -- Un passage au magasin ; `appoint` = petite liste d'un seul jour.
    CREATE TABLE IF NOT EXISTS calendrier_passages (
        cle TEXT PRIMARY KEY,
        date TEXT NOT NULL,
        appoint INTEGER NOT NULL DEFAULT 0,
        share_token TEXT,
        data_json TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_passages_jeton ON calendrier_passages(share_token);
    -- Avis d'une personne sur un plat mangé tel jour (date vide : donné sur la fiche).
    CREATE TABLE IF NOT EXISTS calendrier_avis (
        date TEXT NOT NULL,
        moment TEXT NOT NULL,
        plat TEXT NOT NULL,
        personne TEXT NOT NULL,
        avis TEXT NOT NULL,
        nom TEXT NOT NULL DEFAULT '',
        quand TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (date, moment, plat, personne)
    );
    -- Précisions données sur une fiche (parts, poids…), sans la modifier (`services.corrections`).
    CREATE TABLE IF NOT EXISTS calendrier_corrections (
        notion_id TEXT PRIMARY KEY,
        data_json TEXT NOT NULL,
        quand TEXT NOT NULL DEFAULT (datetime('now'))
    );
    -- Ce que la migration a fait de chaque ancien planning.
    CREATE TABLE IF NOT EXISTS calendrier_migration (
        planning_id INTEGER PRIMARY KEY,
        statut TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        quand TEXT NOT NULL DEFAULT (datetime('now'))
    );
"""

# {section exportée: (table, colonnes, clé)}
TABLES = {
    "repas": ("calendrier_repas", ("date", "moment", "data_json"), ("date", "moment")),
    "passages": ("calendrier_passages", ("cle", "date", "appoint", "share_token", "data_json"), ("cle",)),
    "avis": ("calendrier_avis", ("date", "moment", "plat", "personne", "avis", "nom", "quand"),
             ("date", "moment", "plat", "personne")),
    "corrections": ("calendrier_corrections", ("notion_id", "data_json", "quand"), ("notion_id",)),
    "migration": ("calendrier_migration", ("planning_id", "statut", "detail", "quand"), ("planning_id",)),
}


def _objet(texte: str | None) -> dict[str, Any]:
    try:
        data = json.loads(texte or "{}")
    except (json.JSONDecodeError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def verifier(section: Any) -> dict[str, list[dict[str, Any]]] | None:
    """Section « calendrier » (absente des sauvegardes d'avant la 2.0 : None).
    Un repas illisible ferait tomber toutes les pages : on refuse le fichier."""
    if section is None:
        return None
    if not isinstance(section, dict):
        raise ValueError("Section « calendrier » : objet attendu")
    out: dict[str, list[dict[str, Any]]] = {}
    for nom, (_table, cols, cle) in TABLES.items():
        lignes = section.get(nom, [])
        if not isinstance(lignes, list):
            raise ValueError(f"calendrier, {nom} : liste attendue")
        for i, lg in enumerate(lignes):
            ou = f"calendrier, {nom} n°{i + 1}"
            if not isinstance(lg, dict) or any(lg.get(c) is None for c in cle):
                raise ValueError(f"{ou} : ligne invalide")
            if not all(lg.get(c) is None or isinstance(lg[c], str | int) for c in cols):
                raise ValueError(f"{ou} : ligne invalide")
            if nom in ("repas", "passages"):
                _check_date(ou, lg.get("date"))
            if "data_json" in cols:
                try:
                    objet = json.loads(lg.get("data_json") or "")
                except (json.JSONDecodeError, TypeError):
                    objet = None
                if not isinstance(objet, dict):
                    raise ValueError(f"{ou} : data_json illisible")
            if nom == "repas" and lg["moment"] not in ("midi", "soir"):
                raise ValueError(f"{ou} : moment midi ou soir attendu")
        if len({tuple(lg[c] for c in cle) for lg in lignes}) != len(lignes):
            raise ValueError(f"calendrier, {nom} : lignes en double")
        out[nom] = lignes
    return out


def _check_date(ou: str, valeur: Any) -> None:
    try:
        date.fromisoformat(valeur)
    except (TypeError, ValueError) as e:
        raise ValueError(f"{ou} : date invalide") from e


async def exporter(db: aiosqlite.Connection) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for nom, (table, cols, cle) in TABLES.items():
        lignes = await db.execute_fetchall(f"SELECT {', '.join(cols)} FROM {table} ORDER BY {', '.join(cle)}")
        out[nom] = [dict(zip(cols, tuple(lg), strict=True)) for lg in lignes]
    return out


async def restaurer(db: aiosqlite.Connection, sections: dict[str, list[dict[str, Any]]], replace: bool) -> None:
    """Sans commit. Remplacement : tables vidées puis réinsérées. Fusion : une
    ligne déjà là n'est jamais écrasée."""
    for nom, (table, cols, _cle) in TABLES.items():
        if replace:
            await db.execute(f"DELETE FROM {table}")
        for ligne in sections.get(nom, []):
            valeurs = {c: ligne[c] for c in cols if ligne.get(c) is not None}
            await db.execute(
                f"INSERT OR IGNORE INTO {table} ({', '.join(valeurs)}) VALUES ({', '.join('?' * len(valeurs))})",
                tuple(valeurs.values()))


class CalendrierDB:
    """Méthodes du calendrier, mêlées à `Database` (même fichier SQLite)."""

    path: str

    async def lire_repas(self, du: str = "", au: str = "9999") -> dict[str, dict[str, Any]]:
        """{« 2026-01-05:midi »: données} des repas de `du` à `au` inclus, dans l'ordre."""
        async with aiosqlite.connect(self.path) as db:
            lignes = await db.execute_fetchall(
                "SELECT date, moment, data_json FROM calendrier_repas WHERE date BETWEEN ? AND ? "
                "ORDER BY date, moment", (du, au))
        return {f"{d}:{m}": _objet(j) for d, m, j in lignes}

    async def ecrire_repas(self, repas: dict[str, dict[str, Any] | None]) -> None:
        """Écrit (ou efface, valeur None) plusieurs repas en une transaction."""
        async with aiosqlite.connect(self.path) as db:
            for cle, data in repas.items():
                jour, _, moment = cle.partition(":")
                if data is None:
                    await db.execute("DELETE FROM calendrier_repas WHERE date = ? AND moment = ?", (jour, moment))
                else:
                    await db.execute(
                        "INSERT OR REPLACE INTO calendrier_repas (date, moment, data_json) VALUES (?, ?, ?)",
                        (jour, moment, json.dumps(data, ensure_ascii=False)))
            await db.commit()

    @staticmethod
    def _passage(ligne) -> dict[str, Any]:
        cle, jour, appoint, jeton, brut = tuple(ligne)
        return {"cle": cle, "date": jour, "appoint": bool(appoint), "jeton": jeton or "", "data": _objet(brut)}

    async def lire_passages(self, du: str = "") -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.path) as db:
            lignes = await db.execute_fetchall(
                "SELECT cle, date, appoint, share_token, data_json FROM calendrier_passages "
                "WHERE date >= ? ORDER BY date, appoint", (du,))
        return [self._passage(lg) for lg in lignes]

    async def lire_passage(self, cle: str = "", jeton: str = "") -> dict[str, Any] | None:
        colonne, valeur = ("share_token", jeton) if jeton else ("cle", cle)
        if not valeur:
            return None
        async with aiosqlite.connect(self.path) as db:
            lignes = await db.execute_fetchall(
                f"SELECT cle, date, appoint, share_token, data_json FROM calendrier_passages WHERE {colonne} = ?",
                (valeur,))
        for lg in lignes:
            return self._passage(lg)
        return None

    async def ecrire_passages(self, passages: list[dict[str, Any]], retirer: list[str] | None = None) -> None:
        async with aiosqlite.connect(self.path) as db:
            for cle in retirer or []:
                await db.execute("DELETE FROM calendrier_passages WHERE cle = ?", (cle,))
            for p in passages:
                await db.execute(
                    "INSERT OR REPLACE INTO calendrier_passages (cle, date, appoint, share_token, data_json) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (p["cle"], p["date"], int(p["appoint"]), p["jeton"] or None,
                     json.dumps(p["data"], ensure_ascii=False)))
            await db.commit()

    async def lire_corrections(self) -> dict[str, dict[str, Any]]:
        """{notion_id: corrections} de toutes les fiches précisées."""
        async with aiosqlite.connect(self.path) as db:
            lignes = await db.execute_fetchall("SELECT notion_id, data_json FROM calendrier_corrections")
        return {i: _objet(j) for i, j in lignes}

    async def ecrire_corrections(self, notion_id: str, data: dict[str, Any] | None) -> None:
        """Enregistre les corrections d'une fiche ; None : les efface."""
        async with aiosqlite.connect(self.path) as db:
            await db.execute("DELETE FROM calendrier_corrections WHERE notion_id = ?", (notion_id,))
            if data:
                await db.execute("INSERT INTO calendrier_corrections (notion_id, data_json) VALUES (?, ?)",
                                 (notion_id, json.dumps(data, ensure_ascii=False)))
            await db.commit()

    async def lire_avis(self) -> list[dict[str, Any]]:
        """Tous les avis, du plus ancien au plus récent."""
        cols = TABLES["avis"][1]
        async with aiosqlite.connect(self.path) as db:
            lignes = await db.execute_fetchall(
                f"SELECT {', '.join(cols)} FROM calendrier_avis ORDER BY quand, rowid")
        return [dict(zip(cols, tuple(lg), strict=True)) for lg in lignes]

    async def ecrire_avis(self, jour: str, moment: str, plat: str, personne: str, avis: str, nom: str = "") -> None:
        """Pose un avis ; `avis` vide : le retire."""
        async with aiosqlite.connect(self.path) as db:
            await db.execute("DELETE FROM calendrier_avis WHERE date = ? AND moment = ? AND plat = ? AND personne = ?",
                             (jour, moment, plat, personne))
            if avis:
                await db.execute(
                    "INSERT INTO calendrier_avis (date, moment, plat, personne, avis, nom) VALUES (?, ?, ?, ?, ?, ?)",
                    (jour, moment, plat, personne, avis, nom))
            await db.commit()
