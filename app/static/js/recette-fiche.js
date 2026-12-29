// Fiche recette : portions (calculées par recette-portions.js), menu
// « ⋯ » (Modifier, Partager, Imprimer, Supprimer…) et suppression
// confirmée par modale. « Planifier » : recette-planifier.js.
// Données serveur (#page-data) : {recette_id, base_servings, portions, drafts}
// (`portions` : parts demandées par ?portions=, sinon la base de la recette).
(function () {
    'use strict';
    if (!window.Common) return;
    const {pageData, postJson, copyText, menu} = window.Common;
    const data = pageData();
    const recetteId = String(data.recette_id || '');
    const BASE_SERVINGS = parseInt(data.base_servings, 10) > 0 ? parseInt(data.base_servings, 10) : 4;
    let servings = parseInt(data.portions, 10) > 0 ? parseInt(data.portions, 10) : BASE_SERVINGS;

    window.RecettePortions.brancher(document, {base: BASE_SERVINGS, portions: servings, change(n, cooklang) {
        servings = n;
        const ck = document.getElementById('btn-cuisine');
        if (ck) ck.href = `/recette/${encodeURIComponent(recetteId)}/cuisine?portions=${n}`;
        const raw = document.getElementById('cook-raw');
        if (raw) raw.textContent = cooklang.join('\n');
    }});

    menu(document.getElementById('fiche-more'), document.getElementById('fiche-menu'));
    document.getElementById('btn-cooklang')?.addEventListener('click', () => {
        const box = document.getElementById('cook-box');
        if (!box) return;
        box.open = true;
        box.scrollIntoView({block: 'start'});
        box.querySelector('summary')?.focus();
    });

    // ── Partage et impression ──
    // Texte lisible par n'importe qui (SMS, WhatsApp, mail), aux portions
    // affichées. Fonction pure, exposée pour les tests.
    function buildShareText(r) {
        const lines = [r.nom || 'Recette'];
        const meta = [`Pour ${r.portions} personne${r.portions > 1 ? 's' : ''}`];
        if (r.duree) meta.push(`⏱ ${r.duree}`);
        lines.push(meta.join(' · '));
        if (r.ingredients && r.ingredients.length) {
            lines.push('', 'Ingrédients :');
            r.ingredients.forEach(i => lines.push(`- ${i}`));
        }
        if (r.etapes && r.etapes.length) {
            lines.push('', 'Préparation :');
            r.etapes.forEach((e, n) => lines.push(`${n + 1}. ${e}`));
        }
        if (r.source) lines.push('', `Source : ${r.source}`);
        return lines.join('\n');
    }
    window.RecetteFiche = {buildShareText};

    // Une sous-recette tient sur une ligne : son nom et sa quantité.
    function ligneTexte(li) {
        const t = s => (li.querySelector(s)?.textContent || '').trim();
        if (li.classList.contains('ing-sr')) return `${t('.ing-n')} : ${t('.sr-q')}`;
        return `${t('.ing-q')} ${t('.ing-n')}`.trim();
    }
    // Menu de partage du téléphone, sinon copie. `contenu` : {text} ou {url}.
    async function envoyer(contenu, copie) {
        if (navigator.share && window.isSecureContext) {
            try {
                await navigator.share({title: data.nom || 'Recette', ...contenu});
                return;
            } catch (e) {
                if (e && e.name === 'AbortError') return;   // la personne a annulé
            }
        }
        const ok = await copyText(contenu.text || contenu.url);
        window.toast?.(ok ? copie : 'Copie impossible', ok ? 'success' : 'error');
    }
    document.getElementById('btn-share')?.addEventListener('click', () => envoyer({text: buildShareText({
        nom: data.nom, portions: servings, duree: data.duree, etapes: data.instructions || [], source: data.source || '',
        ingredients: [...document.querySelectorAll('.ing-list:not(.sr-ings) > li')].map(ligneTexte),
    })}, 'Recette copiée : colle-la dans un message'));

    const revoquer = document.getElementById('btn-revoquer');
    async function partage(corps) {
        try {
            const d = await postJson(`/api/recette/${encodeURIComponent(recetteId)}/partage`, corps);
            if (!d.error) { if (revoquer) revoquer.hidden = !d.url; return d; }
            window.toast?.(d.error, 'error');
        } catch (e) { window.toast?.('Erreur réseau', 'error'); }
        return null;
    }
    document.getElementById('btn-lien')?.addEventListener('click', async () => {
        const d = await partage({});
        if (!d) return;
        const suite = servings === BASE_SERVINGS ? '' : `?portions=${servings}`;
        await envoyer({url: location.origin + d.url + suite}, 'Lien copié : il ne montre que cette recette');
    });
    revoquer?.addEventListener('click', async () => {
        if (await partage({action: 'revoquer'})) window.toast?.('Lien révoqué : il ne marche plus', 'success');
    });

    // Sur le papier, les sous-recettes sont dépliées, puis repliées comme avant.
    let depliees = [];
    window.addEventListener('beforeprint', () => {
        depliees = [...document.querySelectorAll('.sr-det:not([open]), #sr-avant:not([open])')];
        depliees.forEach(d => { d.open = true; });
    });
    window.addEventListener('afterprint', () => { depliees.forEach(d => { d.open = false; }); });
    document.getElementById('btn-print')?.addEventListener('click', () => window.print());

    document.getElementById('btn-restaurer')?.addEventListener('click', async function () {
        this.disabled = true;
        try {
            const d = await postJson(`/recette/${encodeURIComponent(recetteId)}/restaurer`);
            if (d.success) { location.reload(); return; }
            window.toast?.(d.error || 'Erreur', 'error');
        } catch (e) { window.toast?.('Erreur réseau', 'error'); }
        this.disabled = false;
    });

    // ── Suppression (archive Notion), confirmée par modale ──
    const delModal = document.getElementById('del-modal');
    const delBtn = document.getElementById('btn-delete');
    if (!delModal || !delBtn) return;
    let handle = null;
    const closeDel = () => { if (handle) handle.close(); };
    delBtn.addEventListener('click', () => {
        handle = window.Common.modal(delModal, {
            initialFocus: '#del-cancel',
            onClose: () => { handle = null; },
        });
    });
    document.getElementById('del-x')?.addEventListener('click', closeDel);
    document.getElementById('del-cancel')?.addEventListener('click', closeDel);
    delModal.querySelector('.modal-bg')?.addEventListener('click', closeDel);
    document.getElementById('del-confirm')?.addEventListener('click', async function () {
        const label = this.textContent;
        this.disabled = true; this.textContent = '⏳ Suppression...';
        try {
            const d = await postJson(`/recette/${encodeURIComponent(recetteId)}/supprimer`);
            if (d.success) {
                // Le message et « Annuler » s'affichent sur la liste (recettes-liste.js).
                try {
                    sessionStorage.setItem('recette-supprimee', JSON.stringify({id: recetteId, nom: data.nom}));
                } catch (e) { /* stockage refusé : la fiche garde « Restaurer » */ }
                window.navStart?.();
                window.location.href = '/recettes';
                return;
            }
            window.toast?.(d.error || 'Erreur lors de la suppression', 'error');
        } catch (e) {
            window.toast?.('Erreur réseau', 'error');
        }
        this.disabled = false; this.textContent = label;
    });
})();
