// Page planning : un repas proposé dans chaque case vide à venir. « Garder »
// l'enregistre (le serveur régénère les courses) puis recharge la page ;
// « Annuler » le retire tant qu'il n'a pas changé.
// À charger après common.js et propositions.js.
(function () {
    'use strict';
    const { pageData, postJson } = window.Common;
    const { moteur, remplir, barre } = window.Propositions;
    const DATA = pageData();
    const elBarre = document.getElementById('props-barre');
    if (!elBarre) return;
    const jours = DATA.day_labels || [];

    // Ce qu'il faut retrouver après le rechargement : idées à l'écran, idées
    // refusées, repas qu'on vient de garder (annulables sur cette page seulement).
    const CLE = 'propositions:' + DATA.pid;
    let depart = {};
    try { depart = JSON.parse(sessionStorage.getItem(CLE)) || {}; } catch (e) { depart = {}; }
    const gardes = depart.gardes || [];
    const memoriser = x => { try { sessionStorage.setItem(CLE, JSON.stringify({ ...m.memoire(), ...x })); } catch (e) { /* sans mémoire */ } };

    const vides = () => [...document.querySelectorAll('.meal-empty')].map(el => {
        const b = el.querySelector('.meal-add');
        return { el, bouton: b, cle: `${b.dataset.jour}:${b.dataset.moment}` };
    });
    const m = moteur({ corps: () => (vides().length ? { planning_id: DATA.pid } : null), rendu: afficher, depart });
    memoriser();

    async function envoyer(repas, annuler) {
        elBarre.querySelectorAll('button').forEach(b => { b.disabled = true; });
        document.querySelectorAll('.prop-acts button').forEach(b => { b.disabled = true; });
        let d;
        try { d = await postJson(`/api/planning/${DATA.pid}/repas`, { repas, annuler }); } catch (e) { d = { error: 'Erreur réseau' }; }
        if (d.success) {
            memoriser(annuler ? {} : { gardes: repas });
            window.location.reload();
            return;
        }
        window.toast(d.error || 'Erreur', 'error');
        document.querySelectorAll('.prop-acts button').forEach(b => { b.disabled = false; });
        afficher();
    }
    function garder(cles) {
        const props = m.props();
        // Des restes d'un repas lui aussi proposé : les deux ensemble.
        const tous = [...new Set(cles.flatMap(k => [props[k].avec, k]).filter(k => k && props[k]))];
        envoyer(tous.map(k => ({ jour: parseInt(k), moment: k.split(':')[1], main: props[k].main,
                                 accompagnements: props[k].accompagnements })), false);
    }

    function afficher() {
        const props = m.props();
        vides().forEach(({ el, bouton, cle }) => {
            const p = props[cle];
            el.classList.toggle('a-prop', !!p);
            remplir(bouton, el.querySelector('.prop-acts'), p, {
                garder: () => garder([cle]), autre: () => m.autre(cle), lie: !!(p && props[p.avec]),
                ou: `${((jours[parseInt(cle) - 1] || {}).long || '').toLowerCase()} ${cle.split(':')[1]}`,
            });
        });
        barre(elBarre, Object.keys(props).length, gardes.length,
              { tout: () => garder(Object.keys(props)), annuler: () => envoyer(gardes, true) });
        if (m.props() !== rien) memoriser();
    }
    const rien = m.props();
    afficher();
    m.demander(0);
})();
