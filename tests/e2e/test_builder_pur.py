"""Fonctions pures du constructeur (`window.Builder`), exécutées dans la page
« / » par `page.evaluate` : groupes de midis, sérialisation, période, copie,
restes, filtres du picker."""

import pytest
from playwright.sync_api import Page

from tests.e2e.outils import attendre

pytestmark = pytest.mark.e2e


@pytest.fixture
def B(page: Page, server):
    page.goto(server + "/planifier")
    attendre(page, "() => window.Builder && window.BuilderPicker")

    def run(corps: str):
        return page.evaluate(f"() => {{ const B = window.Builder; {corps} }}")
    return run


def test_groupes_de_midis(B):
    r = B("""
        const s = B.initialState(), all = B.activeDaysFor(7);
        const meal = n => ({notion_id: n, nom: n, nature: 'Recette'});
        // Repas posé sur un suiveur (mardi, groupe 1) → remonté sur lundi.
        s['2:midi'].main = meal('Gratin');
        B.consolidateGroups(s, all);
        const apres = [s['1:midi'].main && s['1:midi'].main.nom, s['2:midi'].main];
        // Lundi absent → mardi devient l'éditeur du groupe 1.
        s['1:midi'].persons = 0;
        return {apres, editeur: B.midiEditorDay(s, all, 1), groupes: [1,2,3,4,5,6,7].map(d => s[d + ':midi'].group)};
    """)
    assert r["apres"] == ["Gratin", None]
    assert r["editeur"] == 2
    assert r["groupes"] == [1, 1, 2, 2, 2, 3, 4]


def test_serialisation_et_reouverture(B):
    r = B("""
        const s = B.initialState(), days = B.activeDaysFor(3);
        s['1:midi'].main = {notion_id: 'p1', nom: 'Poulet', nature: 'Recette'};
        s['1:midi'].accompagnements = [{notion_id: '', nom: 'Salade', nature: 'Libre', libre: true}];
        s['3:soir'].main = {notion_id: 'c1', nom: 'Curry', nature: 'Recette'};
        s['5:soir'].main = {notion_id: 'g1', nom: 'Gratin', nature: 'Recette'};   // hors période
        const ser = B.serialize(s, days);
        const re = B.hydrateBuilder(B.initialState(), ser);
        return {
            n: ser.length,
            hors: ser.filter(c => c.jour > 3).map(c => [c.persons, !!c.main, c.accompagnements.length]),
            midi1: ser.find(c => c.jour === 1 && c.moment === 'midi'),
            soirSansGroupe: !('group' in ser.find(c => c.jour === 1 && c.moment === 'soir')),
            nbJours: B.nbDaysInitial(ser),
            reMain: re['3:soir'].main.nom, reSide: re['1:midi'].accompagnements[0],
            gardeEnMemoire: s['5:soir'].main.nom,
        };
    """)
    assert r["n"] == 14
    assert all(h == [0, False, 0] for h in r["hors"])        # jours hors période : absents, sans repas
    assert r["midi1"]["group"] == 1 and r["midi1"]["main"]["notion_id"] == "p1"
    assert r["midi1"]["accompagnements"] == [{"notion_id": "", "nom": "Salade", "nature": "Libre", "libre": True}]
    assert r["soirSansGroupe"]
    assert r["nbJours"] == 3
    assert r["reMain"] == "Curry"
    assert r["reSide"]["libre"] is True
    assert r["gardeEnMemoire"] == "Gratin"                   # re-sélectionner le jour restaure le repas


def test_periode(B):
    r = B("""
        const d = B.parseDate;
        return {
            quatre: B.rangeDays(d('2026-11-25'), d('2026-11-28'), 7).n,
            inverse: B.rangeDays(d('2026-11-28'), d('2026-11-25'), 7).n,
            trop: B.rangeDays(d('2026-11-01'), d('2026-11-20'), 7).n,
            sansFin: B.rangeDays(d('2026-11-01'), null, 5),
            jour3: B.dayInfo(d('2026-11-25'), 3),
            vide: B.nbDaysInitial([]),
            invalide: B.parseDate('25/11/2026'),
        };
    """)
    assert (r["quatre"], r["inverse"], r["trop"]) == (4, 1, 7)
    assert r["sansFin"] == {"n": 5, "hint": None}
    assert r["jour3"] == {"court": "Ven", "long": "Vendredi", "date": "27/11"}
    assert r["vide"] == 7
    assert r["invalide"] is None


def test_copier_deplacer_restes(B):
    r = B("""
        const s = B.initialState(), all = B.activeDaysFor(7);
        const meal = n => ({notion_id: n, nom: n, nature: 'Recette'});
        s['1:midi'].main = meal('Lundi'); s['1:soir'].main = meal('Curry');
        s['1:soir'].accompagnements = [meal('Riz')];
        const cible = B.leftoversTarget(s, all, '1:soir');
        B.applyLeftovers(s, all, '1:soir'); B.consolidateGroups(s, all);
        const restes = [s['2:midi'].main.nom, s['1:midi'].main.nom, s['2:midi'].group !== s['1:midi'].group];
        s['2:midi'].accompagnements.push(meal('X'));            // copies indépendantes
        const independant = s['1:soir'].accompagnements.length === 1;
        const copie = B.copyMeal(s, all, '1:soir', '4:soir');
        const deplace = B.moveMeal(s, all, '4:soir', '6:soir');
        return {cible, restes, independant, copie, deplace,
                quatre: s['4:soir'].main, six: s['6:soir'].main.nom,
                dimanche: (s['7:soir'].main = meal('D'), B.leftoversTarget(s, all, '7:soir'))};
    """)
    assert r["cible"] == "2:midi"
    assert r["restes"] == ["Restes de Curry", "Lundi", True]
    assert r["independant"]
    assert r["copie"] and r["deplace"]
    assert r["quatre"] is None and r["six"] == "Curry"
    assert r["dimanche"] is None


def test_filtres_du_picker_et_nom_piege(B, page: Page):
    attendre(page, "() => fetch('/api/catalogue').then(r => r.ok)")
    r = page.evaluate("""async () => {
        const B = window.Builder;
        const cat = await (await fetch('/api/catalogue')).json();
        const noms = o => B.sortCatalogue(B.filterCatalogue(cat, o)).map(x => x.nom);
        return {
            total: cat.length,
            plats: noms({mode: 'main'}),
            accomp: noms({mode: 'side'}),
            cesar: noms({mode: 'main', q: '"césar" <b>'}),
            rapide: noms({mode: 'main', extra: new Set(['rapide'])}),
            briques: noms({mode: 'main', nature: 'Ingrédient'}),
            esc: window.Common.esc('Salade "César" <b>x</b>'),
        };
    }""")
    assert r["total"] == 15
    assert "Tarte aux pommes" not in r["plats"] and len(r["plats"]) == 14
    assert sorted(r["accomp"]) == ["Haricots verts sautés", "Riz", "Soupe de potiron"]
    assert r["cesar"] == ['Salade "César" <b>x</b>']
    assert r["rapide"] == ["Poulet rôti"]
    assert r["briques"] == ["Pâte à pizza", "Riz"]
    assert r["esc"] == "Salade &quot;César&quot; &lt;b&gt;x&lt;/b&gt;"


def test_convives_globaux_et_meme_repas(B):
    r = B("""
        const s = B.initialState(), all = B.activeDaysFor(7);
        s['3:soir'].persons = 0;
        B.setAllPersons(s, 5);
        const pers = [s['1:midi'].persons, s['3:soir'].persons, B.globalPersons(s, all)];
        // Lundi porte le repas du groupe 1 (lun + mar) ; samedi le rejoint.
        s['1:midi'].main = {notion_id: 'p1', nom: 'Poulet', nature: 'Recette'};
        s['6:midi'].main = {notion_id: 'g1', nom: 'Gratin', nature: 'Recette'};
        B.joinGroup(s, all, 6, 1);
        const apres = {g6: s['6:midi'].group, main6: s['6:midi'].main, jours: B.groupDays(s, all, 1)};
        // Lundi part « à part » : mardi garde le poulet.
        B.joinGroup(s, all, 1, null);
        B.consolidateGroups(s, all);
        return {pers, apres, mardi: s['2:midi'].main && s['2:midi'].main.nom, g1: s['1:midi'].group,
                resume: B.daySummary(s, all, 2), ouvert: B.openDayFor(s, all, 9)};
    """)
    assert r["pers"] == [5, 0, 5]
    assert r["apres"] == {"g6": 1, "main6": None, "jours": [1, 2, 6]}
    assert r["mardi"] == "Poulet" and r["g1"] != 1
    assert r["resume"] == "Midi : Poulet · Soir : —"
    assert r["ouvert"] == 1                     # aujourd'hui hors période : 1er jour à remplir


def test_plusieurs_plats_parts_serialisation_et_copie(B):
    r = B("""
        const s = B.initialState(), days = B.activeDaysFor(2);
        const it = (id, nom) => ({notion_id: id, nom, nature: 'Recette'});
        const c = s['1:soir'];
        c.persons = 5;
        c.main = it('pz', 'Pizza 4 fromages');
        c.accompagnements = [it('sv', 'Salade')];
        B.addPlat(c, it('pz', 'Pizza 4 fromages'));          // même recette deux fois
        B.addPlat(c, it('pr', 'Pizza reine'));
        const defaut = [0, 1, 2].map(i => B.partsFor(c, i));   // 5 ÷ 3 → 2
        B.stepParts(c, 2, 2);                                 // reine : 4 parts
        const ser = B.serialize(s, days).find(x => x.jour === 1 && x.moment === 'soir');
        const re = B.hydrateBuilder(B.initialState(), [ser])['1:soir'];
        B.copyMeal(s, days, '1:soir', '2:soir');
        const copie = B.platsOf(s['2:soir']).map(p => p.nom);
        B.removePlat(c, 0);                                   // le principal retiré
        const apres = {plats: B.platsOf(c).map(p => p.nom), accs: c.accompagnements.length};
        B.removePlat(c, 1);
        return {defaut, ser, rePlats: B.platsOf(re).map(p => [p.nom, p.parts || 0]), copie, apres,
                seul: B.platsOf(c).map(p => [p.nom, 'parts' in p]), resume: B.daySummary(s, days, 2)};
    """)
    assert r["defaut"] == [2, 2, 2]
    assert r["ser"]["main"] == {"notion_id": "pz", "nom": "Pizza 4 fromages", "nature": "Recette", "libre": False}
    assert [a["nom"] for a in r["ser"]["autres"]] == ["Pizza 4 fromages", "Pizza reine"]
    assert r["ser"]["autres"][1]["parts"] == 4
    assert r["rePlats"] == [["Pizza 4 fromages", 0], ["Pizza 4 fromages", 0], ["Pizza reine", 4]]
    assert r["copie"] == ["Pizza 4 fromages", "Pizza 4 fromages", "Pizza reine"]
    assert r["apres"] == {"plats": ["Pizza 4 fromages", "Pizza reine"], "accs": 1}
    assert r["seul"] == [["Pizza 4 fromages", False]]
    assert "Pizza 4 fromages & Pizza 4 fromages & Pizza reine" in r["resume"]


def test_un_plat_seul_serialise_comme_avant(B):
    r = B("""
        const s = B.initialState(), days = B.activeDaysFor(1);
        s['1:soir'].main = {notion_id: 'p1', nom: 'Poulet', nature: 'Recette', parts: 3};
        return B.serialize(s, days).find(x => x.jour === 1 && x.moment === 'soir');
    """)
    assert "autres" not in r and "parts" not in r["main"]
