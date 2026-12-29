"""2.0 : remplir le calendrier depuis une base 1.24.0 fictive. Rien n'est
détruit, on peut recommencer, et une copie fraîche redonne le même résultat."""

import asyncio
import json
import shutil
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app.database import Database
from app.services import foyer, migration_v2
from scripts import migrer_v2

SCHEMA = Path(__file__).parent / "base_1_24_0.sql"
AUJ = date(2027, 1, 6)                      # un mercredi


def plat(nom, jour, moment, nb=2, **champs):
    return {"nom_recette": nom, "notion_id": "" if champs.get("reste_de") else f"id-{nom.lower()}", "jour": jour,
            "moment": moment, "persons": nb, **champs}


def _planning(debut, plats, valide=1, cree="2026-12-01", nb_jours=7, **data):
    return (debut, f"{cree} 10:00:00", valide, json.dumps({"nb_jours": nb_jours, "plats": plats, **data}),
            data.get("share_token"))


PLANNINGS = [
    # 1. Semaine passée, avec un reste et des midis groupés.
    _planning("2026-12-21", [plat("Rôti", 1, "midi", 4), plat("Restes de Rôti", 2, "soir", reste_de="1:midi"),
                             plat("Salade", 3, "midi"), plat("Salade", 4, "midi"), plat("Soupe", 4, "soir")]),
    # 2. Recouverte en entier par la 3, créée après.
    _planning("2026-12-28", [plat("Vieux", 1, "soir")], cree="2026-12-20"),
    _planning("2026-12-28", [plat("Neuf", 1, "soir"), plat("Neuf 2", 7, "soir")], cree="2026-12-27"),
    # 4. Brouillon. 5. Semaine à ignorer. 6. Illisible.
    _planning("2027-01-11", [plat("Brouillon", 1, "soir")], valide=0),
    _planning("2026-03-02", [plat("Faux", 1, "soir")]),
    ("2026-11-02", "2026-11-01 10:00:00", 1, "{cassé", None),
    # 7. Semaine en cours : liste à moitié cochée et lien public.
    _planning("2027-01-04", [plat("Poisson", 1, "soir"), plat("Gratin", 4, "soir")], cree="2027-01-03",
              liste_courses=[{"nom": "riz", "quantite": "200", "unite": "g", "key": "riz|poids"},
                             {"nom": "colin", "quantite": "300", "unite": "g", "key": "colin|poids"}],
              courses_checked=["riz|poids"], share_token="jeton-fictif-1234567890"),
]
ANCIENNES = ("planning_history", "planning_recipes", "enriched_recipes", "coupures", "cu_produits", "cu_commandes",
             "cu_correspondances")


@pytest.fixture
def base(tmp_path) -> str:
    chemin = str(tmp_path / "copie.db")
    with sqlite3.connect(chemin) as db:
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
        db.executemany("INSERT INTO planning_history (week_start, created_at, valide, data_json, share_token) "
                       "VALUES (?, ?, ?, ?, ?)", PLANNINGS)
        db.execute("INSERT INTO planning_recipes (planning_id, notion_id, recipe_name, jour, moment) "
                   "VALUES (1, 'id-rôti', 'Rôti', 1, 'midi')")
        db.execute("INSERT INTO enriched_recipes (notion_id, recipe_name, ingredients) "
                   "VALUES ('id-rôti', 'Rôti', '[]')")
        db.execute("INSERT INTO app_prefs (id, data_json) VALUES (1, ?)", (json.dumps({"placard": ["sel"]}),))
    db.close()
    return chemin


def lire(chemin, sql):
    db = sqlite3.connect(chemin)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


def anciennes(chemin):
    return {t: lire(chemin, f"SELECT * FROM {t}") for t in ANCIENNES}


def migrer(chemin, ignorer=frozenset({"2026-03-02"}), auj=AUJ):
    async def tout():
        db = Database()
        db.path = chemin
        await db.init()
        return await migration_v2.migrer(chemin, set(ignorer), auj)
    return asyncio.run(tout())


def calendrier_de(chemin):
    return {f"{d}:{m}": json.loads(j) for d, m, j in lire(chemin, "SELECT * FROM calendrier_repas")}


def test_tout_est_repris_rien_n_est_detruit(base):
    avant = anciennes(base)
    bilan = migrer(base)
    assert dict(bilan.statuts) == {"repris": 3, "recouvert": 1, "brouillon": 1, "ignore": 1, "illisible": 1}
    assert anciennes(base) == avant
    cal = calendrier_de(base)
    assert bilan.repas == len(cal) == 9
    assert cal["2026-12-28:soir"]["plats"][0]["nom"] == "Neuf"
    assert not any(k.startswith(("2026-03", "2027-01-11")) for k in cal)
    assert cal["2026-12-22:soir"]["reste_de"] == "2026-12-21:midi"
    assert cal["2026-12-24:midi"]["reste_de"] == "2026-12-23:midi" and cal["2026-12-24:midi"]["duo"]


def test_personnes_sans_inventer_qui_etait_absent(base):
    migrer(base)
    cal = calendrier_de(base)
    assert (cal["2026-12-28:soir"]["personnes"], cal["2026-12-28:soir"]["invites"]) == (["p1", "p2"], 0)
    assert (cal["2026-12-21:midi"]["personnes"], cal["2026-12-21:midi"]["invites"]) == (["p1", "p2"], 2)
    prefs = json.loads(lire(base, "SELECT data_json FROM app_prefs")[0][0])
    assert prefs["placard"] == ["sel"]
    assert [p["nom"] for p in foyer.lire(prefs)["personnes"]] == ["Personne 1", "Personne 2"]


def test_relancer_ne_change_rien(base):
    migrer(base)
    with sqlite3.connect(base) as db:           # changé dans la 2.0 depuis
        db.execute("UPDATE calendrier_repas SET data_json = '{}' WHERE date = '2026-12-28'")
    db.close()
    avant = calendrier_de(base)
    bilan = migrer(base)
    assert (bilan.deja, bilan.repas, bilan.passages) == (7, 0, 0) and calendrier_de(base) == avant


def test_copie_fraiche_meme_resultat(base, tmp_path):
    copie = str(tmp_path / "copie2.db")
    shutil.copy(base, copie)
    migrer(base)
    migrer(copie)
    assert calendrier_de(copie) == calendrier_de(base)


def test_liste_en_cours_reprise_avec_coches_et_lien(base):
    assert migrer(base).passages == 1
    ((cle, jeton, data),) = lire(base, "SELECT cle, share_token, data_json FROM calendrier_passages")
    data = json.loads(data)
    assert (cle, jeton, data["courses_checked"]) == ("2027-01-06", "jeton-fictif-1234567890", ["riz|poids"])


def test_liste_finie_pas_rachetee(base):
    with sqlite3.connect(base) as db:
        db.execute("UPDATE planning_history SET data_json = json_set(data_json, '$.courses_checked', "
                   "json('[\"riz|poids\", \"colin|poids\"]')) WHERE id = 7")
    db.close()
    migrer(base)
    data = json.loads(lire(base, "SELECT data_json FROM calendrier_passages")[0][0])
    assert data["fait"] and {a["id"] for a in data["achats"]} == {"id-poisson", "id-gratin"}


def test_commande_a_blanc_puis_pour_de_vrai(base, capsys):
    args = ["--base", base, "--ignorer-semaine", "2026-03-02"]
    avant = Path(base).read_bytes()
    assert migrer_v2.main([*args, "--a-blanc"]) == 0
    assert "rien n'a été écrit" in capsys.readouterr().out and Path(base).read_bytes() == avant
    assert migrer_v2.main(args) == 0
    sortie = capsys.readouterr().out
    assert "3 plannings repris" in sortie and "1 plannings ignorés" in sortie
    assert lire(base + ".avant-v2", "SELECT COUNT(*) FROM planning_history") == [(7,)]
    assert not lire(base + ".avant-v2", "SELECT name FROM sqlite_master WHERE name = 'calendrier_repas'")
    assert migrer_v2.main(args) == 0
    assert "sautés" in capsys.readouterr().out
    assert migrer_v2.main(["--base", base + ".absente"]) == 2


def test_base_sans_planning(tmp_path):
    chemin = str(tmp_path / "vide.db")
    with sqlite3.connect(chemin) as db:
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
    db.close()
    bilan = migrer(chemin)
    assert bilan.repas == bilan.passages == 0


def test_signale_une_migration_a_faire(base):
    async def attend():
        db = Database()
        db.path = base
        await db.init()
        return await migration_v2.a_faire(base)
    assert asyncio.run(attend())
    migrer(base)
    assert not asyncio.run(migration_v2.a_faire(base))
