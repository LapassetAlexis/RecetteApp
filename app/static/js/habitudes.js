// Page « Mes habitudes » : réglages du soir, plats à proposer ou non, leurs
// accompagnements. Chaque changement est enregistré aussitôt.
(function () {
    'use strict';
    const { postJson } = window.Common;

    async function regler(corps, message) {
        let d;
        try { d = await postJson('/api/habitudes', corps); } catch (e) { d = { error: 'Erreur réseau' }; }
        window.toast(d.success ? message : d.error || 'Erreur', d.success ? 'success' : 'error');
        return !!d.success;
    }
    async function reglerPuisRecharger(corps, message) {
        if (await regler(corps, message)) setTimeout(() => window.location.reload(), 500);
    }
    const plat = el => { const s = el.closest('[data-nom]'); return { nom: s.dataset.nom, moment: s.dataset.moment }; };

    document.querySelectorAll('[data-bascule]').forEach(c => c.addEventListener('change', async () => {
        if (!await regler({ [c.dataset.bascule]: c.checked }, 'Réglage enregistré')) c.checked = !c.checked;
    }));
    document.querySelectorAll('.hab-form').forEach(f => f.addEventListener('submit', e => {
        e.preventDefault();
        const noms = f.elements.accompagnements.value.split(',').map(s => s.trim()).filter(Boolean);
        reglerPuisRecharger({ ...plat(f), accompagnements: noms.length ? noms : null }, 'Accompagnements enregistrés');
    }));
    document.querySelectorAll('.hab-ajout').forEach(f => f.addEventListener('submit', e => {
        e.preventDefault();
        const nom = f.elements.nom.value.trim();
        if (nom) reglerPuisRecharger({ nom, moment: f.dataset.moment, ajoute: true, masque: false }, 'Plat ajouté');
    }));
    const ACTIONS = {
        masquer: [{ masque: true }, 'Il ne sera plus proposé'],
        reproposer: [{ masque: false }, 'Il sera de nouveau proposé'],
        retirer: [{ retirer: true }, 'Plat retiré'],
    };
    document.querySelectorAll('[data-hab]').forEach(b => b.addEventListener('click', () => {
        const [corps, message] = ACTIONS[b.dataset.hab];
        reglerPuisRecharger({ ...plat(b), ...corps }, message);
    }));
})();
