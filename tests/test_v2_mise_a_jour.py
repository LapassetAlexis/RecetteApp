"""De la 2.0.0 à la 2.1 : ce qui a été saisi dans l'essai est toujours là.

`base_2_0_0.sql` sort de la vraie 2.0.0 (cf. son en-tête) ; tout y est inventé."""

import asyncio
import sqlite3
import sys
from pathlib import Path

import pytest

from app.services import avis, calendrier, foyer, passages
from tests import livre_brouillon, livre_v2
from tests.test_v2_courses import vues
from tests.test_v2_semaine import poste

P1 = "2027-01-05"
SAISIES = ("calendrier_repas", "calendrier_avis", "app_prefs", "enriched_recipes")


def _tables(chemin: str) -> dict:
    with sqlite3.connect(chemin) as d:
        return {t: d.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in SAISIES}


@pytest.fixture
def base(client_v2, monkeypatch):
    """La base 2.0.0, ouverte par la version d'aujourd'hui comme au démarrage."""
    main = sys.modules["app.main"]

    async def livre(*_a, **_k):
        return livre_v2.recettes() + livre_brouillon.recettes()

    monkeypatch.setattr(main.notion, "get_all_recipes", livre)
    chemin = Path(main.db.path)
    for f in chemin.parent.glob(chemin.name + "*"):
        f.unlink()
    with sqlite3.connect(chemin) as d:
        d.executescript((Path(__file__).parent / "base_2_0_0.sql").read_text(encoding="utf-8"))
    client_v2.avant = _tables(str(chemin))

    async def demarrer():
        await main.db.init()
        await main._preparer_les_ecrans()

    asyncio.run(demarrer())
    client_v2.apres = lambda: _tables(str(chemin))
    return client_v2


def _ligne(vue, nom):
    return next(a for a in vue["shop"]["articles"] + vue["shop"]["masques"] if a["nom"] == nom)


def test_repas_avis_et_reglages_intacts(base):
    assert base.apres() == base.avant
    main = sys.modules["app.main"]
    repas = asyncio.run(calendrier.lire())
    assert repas["2027-01-06:soir"]["plats"][0]["id"] == "w01" and repas["2027-01-06:soir"]["choisi"]
    assert [p["nom"] for p in asyncio.run(foyer.charger())["personnes"]] == ["Camille", "Sacha"]
    assert avis.par_plat(asyncio.run(main.db.lire_avis()))["v06"] == {"p1": avis.ADORE}
    for page in ("/", "/repas", "/courses", "/reglages", "/preparer/semaine", "/corriger"):
        assert base.get(page).status_code == 200, page


def test_coches_masques_et_lien_suivent_les_nouveaux_noms(base):
    v = vues()[P1]
    # Deux oignons pris sous deux noms, deux demis arrondis à part : le compte y est.
    assert _ligne(v, "oignons")["checked"] and _ligne(v, "oignons")["qte"] == "2, dont 1 rouge"
    # Un œuf pris ; les jaunes et les blancs en demandent deux de plus.
    assert (_ligne(v, "œufs")["qte"], _ligne(v, "œufs")["deja_pris"]) == ("2", "1")
    assert not _ligne(v, "œufs")["checked"]
    assert "reserve|bananes" in v["shop"]["checked"] and "extra:pile|" in v["shop"]["checked"]
    raisons = {a["nom"]: a["raison"] for a in v["shop"]["masques"]}
    assert raisons == {"lait": "masque", "bouillon": "placard"}
    assert "Oignons" in base.get("/courses/lien-invente-2-0-0").text


def test_rien_n_est_rachete(base):
    """Oignons et œufs de mardi midi ont été pris le 2 janvier, sous d'autres noms."""
    v = vues()
    assert "2027-01-05:midi" not in _ligne(v[P1], "oignons")["pour"] + _ligne(v[P1], "œufs")["pour"]
    assert "2027-01-05:midi" in _ligne(v[P1], "blancs de poulet")["pour"]
    assert "Gros œufs" in {a["nom"] for a in v["2027-01-02"]["shop"]["articles"]}      # liste finie : intacte


def test_article_du_placard_d_avant_se_reprend(base):
    poste(base, "/api/placard/reprendre", {"nom": "bouillon"})
    assert "bouillon" in {a["nom"] for a in vues()[P1]["shop"]["basiques"]}


def test_relancer_ne_change_rien(base):
    async def passages_en_base():
        return await sys.modules["app.main"].db.lire_passages()
    avant = asyncio.run(passages_en_base())
    asyncio.run(passages.rafraichir())
    assert asyncio.run(passages_en_base()) == avant
