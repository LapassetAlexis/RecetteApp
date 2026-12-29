// Constructeur : un repas proposé dans chaque case vide. « Garder » le pose
// dans la grille (rien n'est enregistré avant « Enregistrer »), « Autre » passe
// au suivant, « Choisir… » ouvre le sélecteur, un nom de plat ouvre sa recette.
// API : window.BuilderPropositions = {apresRendu(), soupe()}.
// À charger après builder.js et propositions.js.
(function () {
    'use strict';
    const page = window.BuilderPage;
    if (!page) return;
    const { platItem, sideItem, serialize, parseDate, dayInfo, daySummary } = window.Builder;
    const { state, activeDays } = page;
    const { moteur, remplir, barre } = window.Propositions;
    const elBarre = document.getElementById('props-barre');
    let gardes = [];       // [{cle, empreinte}] : dernier « Garder », pour l'annuler

    const cases = () => [...document.querySelectorAll('.b-cell')].filter(c => c.querySelector('[data-act="pick-main"]'));
    const m = moteur({
        corps: () => (parseDate(page.weekStart()) && (cases().length || !m.soupe())
            ? { week_start: page.weekStart(), nb_jours: activeDays.size, meals: serialize(state, activeDays) } : null),
        rendu: afficher,
    });
    const contenu = c => JSON.stringify([c.main, c.autres, c.accompagnements]);
    const visibles = () => cases().map(c => c.dataset.key).filter(k => m.props()[k]);
    const ou = cle => {
        const i = dayInfo(parseDate(page.weekStart()), parseInt(cle));
        return `${i.long.toLowerCase()} ${cle.split(':')[1]}`;
    };

    function garder(cles) {
        const vides = new Set(visibles());
        // Des restes d'un repas lui aussi proposé : les deux ensemble.
        const tous = new Set(cles.flatMap(k => [m.props()[k].avec, k]).filter(k => k && vides.has(k)));
        const poses = [...tous].map(cle => {
            const p = m.props()[cle], c = state[cle];
            c.main = platItem(p.main);
            c.autres = [];
            c.accompagnements = p.accompagnements.map(sideItem);
            return cle;
        });
        if (!poses.length) return;
        window.Builder.syncRestes(state, activeDays);
        gardes = poses.map(cle => ({ cle, empreinte: contenu(state[cle]) }));
        page.renderGrid();
        const n = poses.length;
        window.toast(n > 1 ? `${n} repas gardés` : 'Repas gardé', 'success', { label: 'Annuler', onClick: annuler });
        const suite = document.querySelector(`.b-cell[data-key="${poses[n - 1]}"] .b-more`);
        if (suite && n < 3) suite.focus({ preventScroll: true });
    }
    // Un repas modifié depuis reste en place.
    function annuler() {
        gardes.forEach(({ cle, empreinte }) => {
            if (contenu(state[cle]) === empreinte) window.Builder.clearMeal(state[cle]);
        });
        gardes = [];
        page.renderGrid();
    }

    function afficher() {
        const props = m.props(), dispo = new Set(visibles());
        cases().forEach(el => {
            const cle = el.dataset.key, p = props[cle];
            remplir(el.querySelector('[data-act="pick-main"]'), el.querySelector('.prop-acts'), p, {
                garder: () => garder([cle]), autre: () => m.autre(cle), lie: !!(p && dispo.has(p.avec)), ou: ou(cle),
                portions: state[cle].persons,
            });
        });
        // Jour replié (mobile) : l'idée du jour, plus discrète qu'un repas choisi.
        document.querySelectorAll('.b-day').forEach(el => {
            el.querySelector('.b-day-s').textContent = daySummary(state, activeDays, parseInt(el.dataset.jour), props);
        });
        const restants = gardes.filter(g => contenu(state[g.cle]) === g.empreinte).length;
        barre(elBarre, dispo.size, restants, { tout: () => garder(visibles()), annuler });
    }
    window.BuilderPropositions = {
        apresRendu() { afficher(); m.demander(250); },
        soupe: m.soupe,
    };
    afficher();
    m.demander(0);
})();
