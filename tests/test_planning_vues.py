"""Page planning en trois vues : titre court, jours rangés pour la vue
mobile (jour courant en premier, jours passés à part), ?vue= lu sans
confiance."""

from datetime import date

from app.services.planning_vues import jours_vue, nav_planning, titre_court, vue_demandee

LABELS = [{"long": n, "date": ""} for n in ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")]


def test_titre_court():
    assert titre_court("2026-12-14", 7) == "Semaine du 14 au 20 déc."
    assert titre_court("2026-12-28", 7) == "Semaine du 28 déc. au 3 janv."
    assert titre_court("2026-12-17", 1) == "17 déc."
    assert titre_court("", 7) == "Semaine du "
    assert titre_court("pas-une-date", 7) == "Semaine du pas-une-date"


def test_vue_demandee():
    assert [vue_demandee(v) for v in ("repas", "courses", "nutrition")] == ["repas", "courses", "nutrition"]
    assert vue_demandee(None) == vue_demandee("") == vue_demandee("<script>") == "repas"


def test_nav_planning():
    assert nav_planning(True, "repas") == "semaine"
    assert nav_planning(True, "courses") == "courses"
    assert nav_planning(False, "courses") == "historique"


def _jours(today, nb=7, rows=None, off=()):
    return jours_vue(rows or {}, LABELS, nb, off, "2026-12-14", today)


def test_semaine_a_venir_tous_les_jours_dans_l_ordre():
    v = _jours(date(2026, 12, 1))
    assert [j["long"] for j in v["a_venir"]] == [lab["long"] for lab in LABELS]
    assert v["passes"] == []
    assert [j["date"] for j in v["a_venir"]][:2] == ["14", "15"]


def test_jour_courant_en_premier_jours_passes_a_part():
    v = _jours(date(2026, 12, 17))
    assert v["a_venir"][0]["long"] == "Jeudi" and v["a_venir"][0]["aujourdhui"]
    assert [j["long"] for j in v["passes"]] == ["Lundi", "Mardi", "Mercredi"]
    assert len(v["a_venir"]) == 4


def test_repas_du_jour_fusion_et_absence():
    run = {"jours": [1, 2], "plat": {"nom_recette": "Poulet"}}
    v = _jours(date(2026, 12, 1), nb=3, rows={"midi": [run], "soir": []}, off={"3:soir"})
    jours = v["a_venir"]
    assert len(jours) == 3
    assert jours[0]["repas"][0]["run"] is run and jours[1]["repas"][0]["run"] is run
    assert jours[2]["repas"][0]["run"] is None
    assert jours[2]["repas"][1]["off"] and not jours[0]["repas"][1]["off"]
