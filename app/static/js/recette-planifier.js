// Fiche recette : « 📅 Ajouter au planning ».
//
// Modale : choix d'une semaine validée pas finie ou d'un brouillon (ou « Autre
// date » : nouveau brouillon), du jour et du moment, puis POST /api/recette/{id}/planifier.
// Données serveur (#page-data) : {recette_id, drafts: [{id, label, valide,
// days: [{jour, label}], occupied: {"jour:moment": nom}}]}.
(function () {
    'use strict';

    const modal = document.getElementById('plan-modal');
    const openBtn = document.getElementById('btn-planifier');
    if (!modal || !openBtn || !window.Common || !window.Common.modal) return;

    const {pageData, postJson, postRepas} = window.Common;
    const data = pageData();
    const drafts = data.drafts || [];
    const draftSel = document.getElementById('plan-draft');
    const daySel = document.getElementById('plan-day');
    const dayGroup = document.getElementById('plan-day-g');
    const dateGroup = document.getElementById('plan-date-g');
    const dateInput = document.getElementById('plan-date');
    const warn = document.getElementById('plan-warn');
    const okBtn = document.getElementById('plan-ok');
    const done = document.getElementById('plan-done');
    const doneText = document.getElementById('plan-done-text');
    const doneLink = document.getElementById('plan-done-link');

    const today = () => {
        const d = new Date();
        const pad = n => String(n).padStart(2, '0');
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    };
    const currentDraft = () => drafts.find(d => String(d.id) === draftSel.value);
    const fermer = document.getElementById('plan-cancel');
    const momentSel = document.getElementById('plan-moment');
    const moment = () => momentSel.value || 'midi';

    // Jours du brouillon choisi, ou date libre pour un nouveau brouillon.
    function refreshDays(auto) {
        const d = currentDraft();
        const keep = daySel.value;
        dayGroup.hidden = !d;
        dateGroup.hidden = !!d;
        daySel.textContent = '';
        (d ? d.days : []).forEach(day => {
            const o = document.createElement('option');
            o.value = day.jour;
            o.textContent = day.label;
            daySel.appendChild(o);
        });
        // Premier jour où ce moment est libre : le cas courant ne demande qu'un geste.
        const libreA = m => d && d.days.find(day => !(d.occupied || {})[`${day.jour}:${m}`]);
        const autre = moment() === 'midi' ? 'soir' : 'midi';
        if (auto && !libreA(moment()) && libreA(autre)) momentSel.value = autre;
        const libre = libreA(moment());
        if (libre) daySel.value = libre.jour;
        if (keep && !auto && daySel.querySelector(`option[value="${keep}"]`)) daySel.value = keep;
        refreshWarn();
    }

    // Avertit si le créneau choisi porte déjà un plat (il sera remplacé).
    function refreshWarn() {
        const d = currentDraft();
        const nom = d && (d.occupied || {})[`${daySel.value}:${moment()}`];
        warn.hidden = !nom;
        warn.textContent = nom ? `Ce créneau contient « ${nom} » : il sera remplacé.` : '';
    }

    const libelle = d => d.label + (d.valide ? '' : ' (brouillon)');
    // Met à jour (ou ajoute en tête) le brouillon renvoyé par le serveur et le
    // sélectionne : un second ajout voit les créneaux à jour.
    function upsertDraft(d) {
        if (!d) return;
        const i = drafts.findIndex(x => x.id === d.id);
        if (i >= 0) {
            drafts[i] = d;
            const opt = draftSel.querySelector(`option[value="${d.id}"]`);
            if (opt) opt.textContent = libelle(d);
        } else {
            drafts.unshift(d);
            const o = document.createElement('option');
            o.value = d.id;
            o.textContent = libelle(d);
            draftSel.insertBefore(o, draftSel.firstChild);
        }
        draftSel.value = String(d.id);
        refreshDays();
    }

    // Ouverture par Common.modal : focus initial, piège Tab, Échap, focus rendu.
    let handle = null;
    function open() {
        if (!dateInput.value) dateInput.value = today();
        done.hidden = true;
        fermer.textContent = 'Annuler';
        refreshDays(true);
        handle = window.Common.modal(modal, {
            initialFocus: draftSel,
            onClose: () => { handle = null; },
        });
    }
    const close = () => { if (handle) handle.close(); };

    openBtn.addEventListener('click', open);
    document.getElementById('plan-x')?.addEventListener('click', close);
    document.getElementById('plan-cancel')?.addEventListener('click', close);
    modal.querySelector('.modal-bg')?.addEventListener('click', close);
    draftSel.addEventListener('change', () => refreshDays(true));
    daySel.addEventListener('change', refreshWarn);
    momentSel.addEventListener('change', refreshWarn);

    document.getElementById('plan-form').addEventListener('submit', async (e) => {
        e.preventDefault();
        const d = currentDraft();
        const body = d
            ? {planning_id: d.id, jour: parseInt(daySel.value, 10), moment: moment(), vu: d.vu}
            : {planning_id: 'new', date: dateInput.value || today(), moment: moment()};
        const label = okBtn.textContent;
        okBtn.disabled = true;
        okBtn.textContent = '⏳ Ajout...';
        try {
            const r = await postRepas(`/api/recette/${encodeURIComponent(data.recette_id)}/planifier`, body, d ? d.id : '');
            if (r.success) {
                const avant = d;
                upsertDraft(r.draft);
                doneText.textContent = `Ajoutée à « ${(r.draft || {}).label || 'brouillon'} ».`;
                doneLink.href = r.url || `/planifier?draft=${r.planning_id}`;
                done.hidden = false;
                warn.hidden = true;   // le plat « à remplacer » est maintenant celui-ci
                fermer.textContent = 'Fermer';
                const annuler = r.annuler && {label: 'Annuler', onClick: async () => {
                    try {
                        const a = await postJson(`/api/planning/${r.planning_id}/annuler`, {jeton: r.annuler});
                        if (!a.success) { window.toast(a.error || 'Erreur', 'error'); return; }
                        if (avant) upsertDraft(avant);
                        done.hidden = true;
                        fermer.textContent = 'Annuler';
                        window.toast('Ajout annulé', 'success');
                    } catch (err) { window.toast('Pas de réseau : rien n\'a été annulé.', 'error'); }
                }};
                const plus = r.a_reprendre || [];
                window.toast?.('Recette ajoutée' + (plus.length ? '. À racheter : ' + plus.join(', ') : ''), 'success', annuler);
                doneLink.focus();
            } else {
                window.toast?.(r.error || 'Erreur', 'error');
            }
        } catch (err) {
            window.toast?.('Erreur réseau', 'error');
        }
        okBtn.disabled = false;
        okBtn.textContent = label;
    });
})();
