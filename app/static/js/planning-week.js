// Page planning : semaine (validation, sélection, modale « Changer »,
// accompagnements, repas libre, brique, enrichissement, copie du menu).
// Données serveur lues dans #page-data : {pid, day_labels}.
(function () {
    'use strict';
    const {copyText, requestJson, postJson, postRepas, pageData, modal, menu} = window.Common;
    const DATA = pageData();
    const pid = DATA.pid;
    const $ = id => document.getElementById(id);

    // Libellés des jours 1..7 dérivés de la date du jour 1 (week_start), fournis
    // par le serveur : [{jour, court, long, date}]. Indexé par (jour-1).
    const DAY_LABELS = DATA.day_labels || [];
    const dayShort = i => (DAY_LABELS[i - 1] || {}).court || ('J' + i);
    const dayLong = i => (DAY_LABELS[i - 1] || {}).long || ('Jour ' + i);

    // ── Validation du brouillon ─────────────────────────────────────────
    async function validerSemaine() {
        const b = $('btn-valider');
        if (b) { b.disabled = true; b.textContent = '⏳ Validation...'; }
        try {
            const d = await postJson(`/planning/${pid}/valider`);
            if (d.success) { toast('Semaine validée ✓', 'success'); setTimeout(() => location.reload(), 700); }
            else { toast(d.error || 'Erreur', 'error'); if (b) { b.disabled = false; b.textContent = '✅ Valider la semaine'; } }
        } catch (e) { toast('Erreur réseau', 'error'); if (b) { b.disabled = false; b.textContent = '✅ Valider la semaine'; } }
    }

    // ── Sélection des repas à changer (une case = 1+ jours fusionnés) ──
    let selection = [];
    const parseJours = el => (el.dataset.jours || '').split(',').filter(Boolean).map(Number);
    const slotLabel = s => (s.jours.length > 1 ? dayShort(s.jours[0]) + '–' + dayShort(s.jours[s.jours.length - 1]) : dayShort(s.jours[0])) + ' ' + s.m;

    function updateBulkBar() {
        selection = [];
        document.querySelectorAll('.ck:checked').forEach(c => selection.push({jours: parseJours(c), m: c.dataset.moment}));
        const b = $('bulk');
        if (selection.length) { b.style.display = 'flex'; $('bulk-nb').textContent = selection.length + ' sélectionné' + (selection.length > 1 ? 's' : ''); }
        else b.style.display = 'none';
    }

    // Ouvre la modale en mode « changer le repas » pour la sélection courante.
    function openChange(ctx, index) {
        sideMode = false; addMode = false; platMode = false; changeIndex = index || 0;
        document.querySelector('#modal h3').textContent = '↻ Changer';
        $('modal-ctx').textContent = ctx;
        openModal();
        $('alt-list').innerHTML = '<p class="empty">⏳</p>';
        loadAlternatives();
    }
    // Créneau vide de la période : même modale, `set_main` crée le plat.
    function openAdd(jour, m) {
        selection = [{jours: [jour], m}];
        sideMode = false; addMode = true; platMode = false; changeIndex = 0;
        document.querySelector('#modal h3').textContent = '＋ Ajouter un repas';
        $('modal-ctx').textContent = dayLong(jour) + ' ' + ((DAY_LABELS[jour - 1] || {}).date || '') + ' — ' + m;
        openModal();
        $('alt-list').innerHTML = '<p class="empty">⏳</p>';
        loadAlternatives();
    }

    // ── Accompagnements (multiples) : ajouter / changer / retirer ──────
    // sideSlot={jours:[...],m} ; sideReplace = nom de l'accompagnement à remplacer
    // (mode ↻) ou null (mode ➕ ajout).
    // addMode : créneau encore vide (pas de repas libre avec ingrédients ni de
    // brique : ces deux créations ne visent que des créneaux déjà remplis).
    let sideMode = false, sideSlot = null, sideReplace = null, sideEntree = false, addMode = false;
    // platMode : « Ajouter un plat » (un plat de plus sur le repas, même une
    // recette déjà au planning) ; changeIndex : plat visé par « Changer ».
    let platMode = false, changeIndex = 0;
    function openPlatPicker(slot) {
        sideMode = false; addMode = false; platMode = true; sideSlot = slot; changeIndex = 0;
        $('modal-ctx').textContent = slotLabel(slot) + ' — un plat de plus';
        document.querySelector('#modal h3').textContent = '＋ Ajouter un plat';
        openModal();
        $('alt-list').innerHTML = '<p class="empty">⏳</p>';
        loadAlternatives();
    }
    async function addPlat(slot, nom) {
        if (await batchMeals([slot], 'add_plat', nom)) recharger('Plat ajouté');
    }
    async function platAction(slot, action, extra, msg) {
        if (await batchMeals([slot], action, '', extra)) recharger(msg);
    }
    function openSidePicker(slot, replace, entree) {
        sideMode = true; sideEntree = !!entree; addMode = false; platMode = false; sideSlot = slot; sideReplace = replace || null;
        $('modal-ctx').textContent = slotLabel(slot) + ' — accompagnement';
        document.querySelector('#modal h3').textContent = replace ? '🥦 Changer l\'accompagnement' : '🥦 Ajouter un accompagnement';
        openModal();
        $('alt-list').innerHTML = '<p class="empty">⏳</p>';
        loadAlternatives();
    }
    // Après une modification : la page se recharge au même endroit, puis dit ce
    // qui a changé, avec « Annuler ». `jeton` : rendu par le serveur.
    let jeton = '', aReprendre = [];
    const retenir = d => { jeton = d.annuler || ''; aReprendre = d.a_reprendre || []; };
    const SUITE = 'semaine-suite';
    // Premier jour visible et sa hauteur à l'écran : les idées des cases vides
    // arrivent après la page, une simple distance depuis le haut tomberait à côté.
    const joursAffiches = () => [...document.querySelectorAll('.week-list .pl-day')].filter(j => j.offsetParent);
    function repere() {
        const i = joursAffiches().findIndex(j => j.getBoundingClientRect().bottom > 80);
        return i < 0 ? null : {i, haut: joursAffiches()[i].getBoundingClientRect().top};
    }
    function recharger(msg) {
        if (aReprendre.length) msg += '. À racheter : ' + aReprendre.join(', ');   // déjà pris, mais il en faut plus
        try {
            sessionStorage.setItem(SUITE, JSON.stringify({pid, msg, jeton, y: window.scrollY,
                h: document.documentElement.scrollHeight, repere: repere(), passes: !!document.querySelector('.pl-passes[open]')}));
        } catch (e) { /* stockage plein ou refusé : rechargement simple */ }
        window.addEventListener('pagehide', () => { history.scrollRestoration = 'manual'; });   // elle se replace seule
        window.location.reload();
    }
    async function annuler(j) {
        try {
            const d = await postJson(`/api/planning/${pid}/annuler`, {jeton: j});
            if (d.success) { jeton = ''; recharger('C\'est annulé'); return; }
            toast(d.error || 'Erreur', 'error');
        } catch (e) { toast('Pas de réseau : rien n\'a été annulé.', 'error'); }
    }
    (function () {
        let s = null;
        try { s = JSON.parse(sessionStorage.getItem(SUITE) || 'null'); sessionStorage.removeItem(SUITE); } catch (e) { /* rien */ }
        if (!s || s.pid !== pid) return;
        window.addEventListener('pagehide', () => { history.scrollRestoration = 'auto'; }, {once: true});
        const passes = document.querySelector('.pl-passes');
        if (passes && s.passes) passes.open = true;
        document.body.style.minHeight = s.h + 'px';   // même hauteur : on peut rester en bas de page
        const jour = s.repere && joursAffiches()[s.repere.i];
        window.scrollTo({top: jour ? window.scrollY + jour.getBoundingClientRect().top - s.repere.haut : s.y, behavior: 'instant'});
        toast(s.msg, 'success', s.jeton ? {label: 'Annuler', onClick: () => annuler(s.jeton)} : null);
    })();
    // Édition groupée : UNE requête pour tous les créneaux (jours fusionnés,
    // sélection multiple) ; le serveur applique tout ou rien.
    // sel = [{jours:[...], m}] ; extra = champs en plus (ex. remplace).
    async function batchMeals(sel, action, nom, extra) {
        const slots = toSlots(sel);
        try {
            const d = await postRepas(`/api/planning/${pid}/meals`, {slots, action, nom, vu: DATA.vu, ...extra}, pid);
            if (d.success) { retenir(d); return true; }
            toast(d.error || 'Erreur lors de la modification', 'error');
        } catch (e) { toast('Erreur réseau', 'error'); }
        return false;
    }
    // Depuis le picker : ➕ append ; ↻ remplace (retire l'ancien puis ajoute).
    async function setSide(slot, nom) {
        const extra = sideReplace ? {remplace: sideReplace, entree: sideEntree} : null;
        if (await batchMeals([slot], 'add_side', nom, extra)) recharger(sideReplace ? 'Accompagnement changé' : 'Accompagnement ajouté');
    }
    async function removeSide(slot, nom) {
        if (await batchMeals([slot], 'remove_side', nom)) recharger('Accompagnement retiré');
    }

    // ── Alternatives (modale) ──────────────────────────────────────────
    // Message d'état de la liste (chargement, vide, erreur), en texte brut.
    function altMessage(el, txt, erreur) {
        const p = document.createElement('p');
        p.className = erreur ? 'empty alt-erreur' : 'empty';
        if (erreur) p.setAttribute('role', 'alert');
        p.textContent = txt;
        el.replaceChildren(p);
    }
    async function loadAlternatives() {
        resetFree();
        const el = $('alt-list');
        let d;
        try {
            d = await requestJson(`/api/alternatives/${pid}${platMode ? '?tous=1' : ''}`);
        } catch (e) {
            d = {error: 'Erreur réseau'};
        }
        // Notion indisponible (502) ou autre erreur : message dans la modale.
        if (d.error) {
            altMessage(el, `⚠️ ${d.error}`, true);
            return;
        }
        let alts = d.alternatives || [];
        // Accompagnement : recettes ET briques dont la Base contient Légume.
        if (sideMode) alts = alts.filter(a => (a.base || []).includes('Légume'));
        if (!alts.length) { el.innerHTML = '<p class="empty">Aucune alternative.</p>'; return; }
        // Plat du repas : les vrais plats d'abord, puis ce qui sert plutôt à côté.
        const aCote = a => a.nature === 'Ingrédient' || ((a.repas || []).length > 0 && !a.repas.includes('Plat'));
        if (!sideMode) alts = [...alts.filter(a => !aCote(a)), ...alts.filter(aCote)];
        // Construction DOM (textContent) : un nom contenant « " < > » reste intact
        // et le bouton « Choisir » envoie le nom exact (pas d'injection HTML).
        el.replaceChildren(...alts.map(a => {
            const row = document.createElement('div');
            row.className = 'alt';
            const name = document.createElement('span');
            name.className = 'alt-nom';
            name.textContent=a.nom;
            if (a.proteines) {
                const prot = document.createElement('small');
                prot.className = 'prot alt-prot' + (a.proteines.fiable ? '' : ' prot-doute');
                prot.textContent = a.proteines.libelle;
                const txt = document.createElement('div');
                txt.className = 'alt-txt';
                txt.append(name, prot);
                row.appendChild(txt);
            } else row.appendChild(name);
            let chipTxt = '';
            if (a.nature === 'Ingrédient') chipTxt = '🧱 ' + (((a.base || []).join('/')) || 'brique');
            else if ((a.repas || []).length) chipTxt = a.repas.join('/');
            if (chipTxt) {
                const chip = document.createElement('span');
                chip.className = 'chip chip-r';
                chip.textContent = chipTxt;
                row.appendChild(chip);
            }
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-sm btn-primary selt';
            btn.textContent = 'Choisir';
            btn.setAttribute('aria-label', 'Choisir ' + a.nom);
            btn.addEventListener('click', () => {
                if (sideMode) setSide(sideSlot, a.nom);
                else if (platMode) addPlat(sideSlot, a.nom);
                else replaceMeals(a.nom);
            });
            row.appendChild(btn);
            return row;
        }));
        const lignes = [...el.children];
        const ixs = alts.map(a => window.Recherche.index(a.nom));
        const vide = document.createElement('p');
        vide.className = 'empty';
        vide.hidden = true;
        el.appendChild(vide);
        const filtrer = () => {
            const q = $('flt').value.trim(), rangs = window.Recherche.classer(ixs, q);
            lignes.map((l, i) => [l, rangs[i], i]).sort((a, b) => b[1] - a[1] || a[2] - b[2])
                .forEach(([l, r]) => { l.style.display = r ? 'flex' : 'none'; el.insertBefore(l, vide); });
            vide.hidden = rangs.some(Boolean);
            vide.textContent = `Aucune recette pour « ${q} ».`;
        };
        $('flt').oninput = filtrer;
        if ($('flt').value) filtrer();   // tapé pendant le chargement
    }
    async function replaceMeals(n) {
        $('alt-list').innerHTML = '<p class="empty">⏳ Mise à jour...</p>';
        if (await batchMeals(selection, 'set_main', n, changeIndex ? {index: changeIndex} : null)) recharger(addMode ? 'Repas ajouté' : 'Plat changé');
        else loadAlternatives();
    }

    // Sélection [{jours:[...], m}] → créneaux [{jour, moment}] (un par jour).
    const toSlots = sel => sel.flatMap(s => s.jours.map(j => ({jour: j, moment: s.m})));
    // POST d'une création (repas libre, brique) : true si réussie, sinon toast.
    async function postCreation(url, body, fallback) {
        try {
            const d = await postRepas(url, {...body, vu: DATA.vu}, pid);
            if (d.success) return true;
            toast(d.error || fallback, 'error');
        } catch (e) { toast('Erreur réseau', 'error'); }
        return false;
    }

    // ── Repas libre : crée une recette minimale et la place dans le(s) créneau(x) ──
    function resetFree() {
        // Libre : plat (crée une recette minimale) OU accompagnement (simple titre
        // sans recette, rappelé dans la liste de courses).
        $('free-meal').style.display = 'block';
        $('free-toggle').textContent = sideMode ? '➕ Accompagnement libre' : (platMode ? '➕ Plat libre' : '➕ Repas libre');
        $('free-form').style.display = 'none';
        $('free-nom').value = '';
        $('free-nom').placeholder = sideMode
            ? "Nom de l'accompagnement (ex. Salade verte)"
            : 'Nom du repas (ex. Steak + haricots verts)';
        // Pas d'ingrédients pour un accompagnement libre ni pour un créneau vide
        // (repas libre par son seul nom) : rien n'est créé en base.
        const simple = sideMode || addMode || platMode;
        $('free-ings').style.display = simple ? 'none' : 'block';
        $('free-go').textContent = simple ? 'Ajouter' : 'Créer et placer';
        $('free-ings').value = '';
        // Brique : plat ou accompagnement d'un créneau déjà rempli.
        $('brique-box').style.display = (addMode || platMode) ? 'none' : 'block';
        $('brique-form').style.display = 'none';
        $('brique-nom').value = '';
        $('brique-qte').value = '';
        $('brique-unite').value = '';
        // En accompagnement, la Base pertinente est « Légume » (pré-cochée).
        document.querySelectorAll('.brique-base').forEach(cb => { cb.checked = (sideMode && cb.value === 'Légume'); });
    }
    function toggleForm(formId, focusId) {
        const f = $(formId);
        const open = f.style.display !== 'none';
        f.style.display = open ? 'none' : 'block';
        if (!open) $(focusId).focus();
    }
    async function createFreeMeal() {
        const nom = $('free-nom').value.trim();
        const ingredients = $('free-ings').value;
        if (!nom) { toast(sideMode ? "Donne un nom à l'accompagnement" : 'Donne un nom au repas', 'error'); return; }
        // Accompagnement libre : simple ajout (aucune recette Notion créée).
        if (sideMode) {
            if (!sideSlot) { toast('Aucun créneau sélectionné', 'error'); return; }
            this.disabled = true; this.textContent = '⏳ Ajout...';
            await setSide(sideSlot, nom);   // recharge la page si l'ajout a réussi
            this.disabled = false; this.textContent = 'Ajouter';
            return;
        }
        // Plat de plus, libre : son seul nom (rappelé dans la liste de courses).
        if (platMode) {
            this.disabled = true; this.textContent = '⏳ Ajout...';
            await addPlat(sideSlot, nom);   // recharge la page si l'ajout a réussi
            this.disabled = false; this.textContent = 'Ajouter';
            return;
        }
        if (!selection.length) { toast('Aucun créneau sélectionné', 'error'); return; }
        // Créneau vide : `set_main` avec un nom hors catalogue = repas libre.
        if (addMode) {
            this.disabled = true; this.textContent = '⏳ Ajout...';
            if (await batchMeals(selection, 'set_main', nom)) { recharger('Repas ajouté'); return; }
            this.disabled = false; this.textContent = 'Ajouter';
            return;
        }
        this.disabled = true; this.textContent = '⏳ Création...';
        // Une requête pour tous les jours (case fusionnée, sélection) : une
        // seule recette créée, appliquée à tous les créneaux ou à aucun.
        const ok = await postCreation(`/api/free-meal/${pid}`, {slots: toSlots(selection), nom, ingredients}, 'Erreur repas libre');
        if (ok) { jeton = ''; recharger('Repas libre créé'); }
        else { this.disabled = false; this.textContent = 'Créer et placer'; }
    }

    // ── Brique : crée un composant simple (Nature=Ingrédient) et le place ──
    async function createBrique() {
        const nom = $('brique-nom').value.trim();
        const base = [...document.querySelectorAll('.brique-base:checked')].map(cb => cb.value);
        const quantite = $('brique-qte').value.trim();
        const unite = $('brique-unite').value.trim();
        if (!nom) { toast('Donne un nom à la brique', 'error'); return; }
        const slots = sideMode ? [sideSlot] : selection;
        if (!slots.length) { toast('Aucun créneau sélectionné', 'error'); return; }
        const slot = sideMode ? 'accompagnement' : 'plat';
        this.disabled = true; this.textContent = '⏳ Création...';
        const ok = await postCreation(`/api/brique/${pid}`, {slots: toSlots(slots), slot, nom, base, quantite, unite}, 'Erreur brique');
        if (ok) { jeton = ''; recharger('Brique créée'); }
        else { this.disabled = false; this.textContent = 'Créer et placer'; }
    }

    // ── Enrichissement des recettes de la semaine ───────────────────────
    async function enrichWeek() {
        const b = $('btn-enrich-week');
        const old = b ? b.textContent : '';
        if (b) { b.disabled = true; b.textContent = '⏳ Enrichissement...'; }
        toast('Enrichissement des recettes de la semaine…', 'info');
        try {
            const d = await postJson(`/api/enrich-week/${pid}`);
            if (d.success) {
                toast(`✅ ${d.enriched} enrichie(s), ${d.skipped} ignorée(s), ${d.errors} erreur(s)`, 'success');
                setTimeout(() => location.reload(), 900);
            } else {
                toast('Erreur : ' + (d.error || '?'), 'error');
                if (b) { b.disabled = false; b.textContent = old; }
            }
        } catch (e) {
            toast('Erreur réseau', 'error');
            if (b) { b.disabled = false; b.textContent = old; }
        }
    }

    // ── Copie du menu de la semaine ─────────────────────────────────────
    function copyMenu() {
        const days = {};  // jour -> {midi, soir}
        document.querySelectorAll('.meal').forEach(cell => {
            const moment = cell.dataset.moment;
            const jours = (cell.dataset.jours || '').split(',').filter(Boolean).map(Number);
            // Plusieurs plats : « Pizza 4 fromages & Pizza reine ».
            let txt = [...cell.querySelectorAll('.meal-name')].map(n => n.textContent.trim()).join(' & ');
            const entree = cell.querySelector('.meal-entree');   // « Soupe puis Quiche »
            if (entree) txt = entree.textContent.replace(/[🥣📝⚠]/gu, '').trim() + ' puis ' + txt;
            cell.querySelectorAll('.meal-side .side-txt').forEach(side => {
                txt += ' ' + side.textContent.trim().replace(/\s+/g, ' ');
            });
            jours.forEach(j => { (days[j] = days[j] || {})[moment] = txt.trim(); });
        });
        const lines = ['🍽️ Menu de la semaine', ''];
        for (let j = 1; j <= 7; j++) {
            if (!days[j]) continue;
            lines.push(`${dayLong(j)} :`);
            if (days[j].midi) lines.push(`  ☀️ ${days[j].midi}`);
            if (days[j].soir) lines.push(`  🌙 ${days[j].soir}`);
        }
        copyText(lines.join('\n').trim()).then(ok => toast(ok ? 'Menu copié ✓' : 'Copie impossible', ok ? 'success' : 'error'));
    }

    // ── Modale : ouverture / fermeture accessibles (Common.modal) ────────
    // Piège Tab, Échap, focus rendu au déclencheur à la fermeture.
    let modalHandle = null;
    function openModal() {
        $('flt').value = '';
        if (modalHandle) return;   // déjà ouverte : on ne change que le contenu
        // Pointeur précis (desktop) : focus sur le filtre. Tactile : sur « Fermer »,
        // pour ne pas ouvrir le clavier virtuel d'office.
        const fine = window.matchMedia && window.matchMedia('(pointer: fine)').matches;
        modalHandle = modal($('modal'), {
            initialFocus: fine ? '#flt' : '.modal-x',
            onClose: () => { modalHandle = null; sideMode = false; addMode = false; platMode = false; sideSlot = null; changeIndex = 0; },
        });
    }
    function closeModal() {
        if (modalHandle) modalHandle.close();
    }

    // ── Branchements ────────────────────────────────────────────────────
    $('btn-valider')?.addEventListener('click', validerSemaine);
    $('btn-copy-menu').addEventListener('click', copyMenu);
    $('btn-enrich-week').addEventListener('click', enrichWeek);
    document.querySelectorAll('.ck').forEach(c => c.addEventListener('change', updateBulkBar));
    $('bulk-clr').onclick = () => { document.querySelectorAll('.ck:checked').forEach(c => c.checked = false); updateBulkBar(); };
    $('bulk-go').onclick = () => {
        if (!selection.length) return;
        openChange(selection.map(slotLabel).join(', '));
    };
    document.querySelectorAll('.meal-ch').forEach(b => b.onclick = function () {
        selection = [{jours: parseJours(this), m: this.dataset.moment}];
        openChange(slotLabel(selection[0]), Number(this.dataset.i || 0));
    });
    document.querySelectorAll('.meal-add').forEach(b => b.onclick = function () {
        openAdd(Number(this.dataset.jour), this.dataset.moment);
    });
    // Entrées du menu « ⋯ » d'un repas : le créneau vient du menu (data-jours, data-moment).
    const slotOf = el => { const s = el.closest('[data-moment]'); return {jours: parseJours(s), m: s.dataset.moment}; };
    document.querySelectorAll('.side-add').forEach(b => b.onclick = function () { openSidePicker(slotOf(this)); });
    document.querySelectorAll('.side-ch').forEach(b => b.onclick = function () { openSidePicker(slotOf(this), this.dataset.nom, this.dataset.entree); });
    // Soupe avant le plat : la fiche habituelle si elle existe (serveur).
    document.querySelectorAll('.soupe-add').forEach(b => b.onclick = async function () {
        if (await batchMeals([slotOf(this)], 'add_side', 'Soupe', {entree: true})) recharger('Soupe ajoutée');
    });
    document.querySelectorAll('.side-rm').forEach(b => b.onclick = function () { removeSide(slotOf(this), this.dataset.nom); });
    // Plusieurs plats : ajouter, retirer, parts d'un plat (− / +).
    document.querySelectorAll('.plat-add').forEach(b => b.onclick = function () { openPlatPicker(slotOf(this)); });
    document.querySelectorAll('.plat-rm').forEach(b => b.onclick = function () {
        platAction(slotOf(this), 'remove_plat', {index: Number(this.dataset.i)}, 'Plat retiré');
    });
    document.querySelectorAll('.plat-parts-open').forEach(b => b.onclick = function () { openParts(this); });

    // ── Retirer ou déplacer un repas entier ─────────────────────────────
    document.querySelectorAll('.meal-rm').forEach(b => b.onclick = function () {
        const slot = slotOf(this);
        platAction(slot, 'vider', null, slot.jours.length > 1 ? `Repas retiré (${slot.jours.length} jours)` : 'Repas retiré');
    });
    const noms = cell => [...cell.querySelectorAll('.meal-name')].map(n => n.textContent.trim()).join(' & ');
    // Ce qui est prévu dans un créneau (lu dans la grille, toujours complète).
    function prevu(jour, m) {
        const cell = [...document.querySelectorAll('.week-wrapper .meal[data-jours]')]
            .find(c => c.dataset.moment === m && parseJours(c).includes(jour));
        return cell ? noms(cell) : '';
    }
    let moveHandle = null;
    function openMove(item) {
        const cell = item.closest('.meal');
        const de = {jour: Number(cell.dataset.jour || parseJours(cell)[0]), moment: cell.dataset.moment};
        const jourDate = j => dayLong(j) + ' ' + ((DAY_LABELS[j - 1] || {}).date || '');
        $('move-info').textContent = `« ${noms(cell)} », ${jourDate(de.jour).trim()} ${de.moment}. `
            + 'Si la place est prise, les deux repas s\'échangent.';
        const passes = DATA.passes || [];
        const jours = Array.from({length: DATA.nb_jours || 7}, (_, i) => i + 1)
            .filter(j => !passes.includes(j) || j === de.jour);
        $('move-list').replaceChildren(...jours.map(j => {
            const row = document.createElement('div');
            row.className = 'move-j';
            const h = document.createElement('h3');
            h.textContent = jourDate(j);
            row.append(h, ...['midi', 'soir'].map(m => {
                const ici = j === de.jour && m === de.moment, nom = prevu(j, m);
                const b = document.createElement('button');
                b.type = 'button';
                b.className = 'move-b' + (nom ? '' : ' move-libre');
                b.disabled = ici;
                const lib = document.createElement('small');
                lib.textContent = m === 'midi' ? 'Midi' : 'Soir';
                const quoi = document.createElement('span');
                quoi.textContent = ici ? 'Ici' : (nom || 'Libre');
                b.append(lib, quoi);
                b.addEventListener('click', () => move(de, {jour: j, moment: m}, nom, jourDate(j)));
                return b;
            }));
            return row;
        }));
        const sheet = $('move-sheet');
        moveHandle = modal(sheet, {initialFocus: '[data-move-close].btn',
            onClose: () => { sheet.hidden = true; moveHandle = null; }});
    }
    async function move(de, vers, nom, libelle) {
        const boutons = [...$('move-list').querySelectorAll('button:not(:disabled)')];
        boutons.forEach(b => { b.disabled = true; });
        try {
            const d = await postRepas(`/api/planning/${pid}/deplacer`, {de, vers, vu: DATA.vu}, pid);
            if (d.success) {
                retenir(d);
                recharger(nom ? 'Repas échangés' : `Déplacé à ${libelle.trim().toLowerCase()} ${vers.moment}`);
                return;
            }
            toast(d.error || 'Erreur', 'error');
        } catch (e) { toast('Pas de réseau : rien n\'a bougé.', 'error'); }
        boutons.forEach(b => { b.disabled = false; });
    }
    document.querySelectorAll('.meal-move').forEach(b => b.onclick = function () { openMove(this); });
    document.querySelectorAll('[data-move-close]').forEach(b => b.addEventListener('click', () => moveHandle && moveHandle.close()));

    // ── Parts par plat (feuille) : un compteur par plat, une seule requête ──
    let partsSlot = null, partsHandle = null, partsUnitesSeules = false;
    function openParts(item) {
        const sheet = $('parts-sheet');
        const cell = item.closest('.meal');
        partsSlot = slotOf(item);
        const plats = [...cell.querySelectorAll('.meal-plat')];
        // Plat d'une recette à l'unité : compteur d'unités (« 2 pizzas »), pas de parts.
        const enUnites = li => !!li.dataset.unite;
        const pluriel = (u, k) => (k > 1 && !/[sxz]$/i.test(u) ? u + 's' : u);
        partsUnitesSeules = plats.every(enUnites);
        $('parts-t').textContent = partsUnitesSeules
            ? '🍕 Nombre de ' + pluriel(plats[0].dataset.unite, 2) : '👤 Parts par plat';
        $('parts-egal').style.display = partsUnitesSeules ? 'none' : '';   // .btn l'emporte sur [hidden]
        const total = plats.filter(li => !enUnites(li)).reduce((n, li) => n + Number(li.dataset.parts), 0);
        $('parts-info').textContent = slotLabel(partsSlot) + ' — ' + (plats.length > 1 ? plats.length + ' plats' : plats[0].dataset.nom)
            + (total ? ', ' + total + ' parts en tout.' : '.');
        const list = $('parts-list');
        list.replaceChildren(...plats.map((li, i) => {
            const row = document.createElement('div');
            row.className = 'parts-l';
            const nom = document.createElement('span');
            nom.textContent = li.dataset.nom;
            const st = document.createElement('span');
            st.className = 'stepper';
            st.setAttribute('role', 'group');
            const unite = li.dataset.unite || '';
            const max = unite ? 20 : 99;
            st.setAttribute('aria-label', (unite ? 'Nombre de ' + pluriel(unite, 2) + ' : ' : 'Parts de ') + li.dataset.nom);
            const n = document.createElement('span');
            n.className = 'stepper-n';
            n.dataset.i = i;
            n.dataset.parts = li.dataset.parts;
            if (unite) n.dataset.unite = unite;
            n.textContent = unite ? li.dataset.unites : li.dataset.parts;
            const suffixe = document.createElement('small');
            const majSuffixe = () => { suffixe.textContent = unite ? ' ' + pluriel(unite, Number(n.textContent)) : ''; };
            const bouton = (txt, d, label) => {
                const b = document.createElement('button');
                b.type = 'button';
                b.textContent = txt;
                b.setAttribute('aria-label', label + ' : ' + li.dataset.nom);
                b.addEventListener('click', () => {
                    n.textContent = Math.max(1, Math.min(max, Number(n.textContent) + d));
                    sync();
                });
                return b;
            };
            const moins = bouton('−', -1, unite ? 'Une ' + unite + ' de moins' : 'Une part de moins');
            const plus = bouton('+', 1, unite ? 'Une ' + unite + ' de plus' : 'Une part de plus');
            const sync = () => { moins.disabled = Number(n.textContent) <= 1; plus.disabled = Number(n.textContent) >= max; majSuffixe(); };
            sync();
            st.append(moins, n, plus);
            row.append(nom, st, suffixe);
            return row;
        }));
        partsHandle = modal(sheet, {
            initialFocus: '#parts-ok',
            onClose: () => { sheet.hidden = true; partsHandle = null; partsSlot = null; },
        });
    }
    async function saveParts(parts, unites = []) {
        const btn = $('parts-ok');
        btn.disabled = true;
        if (await batchMeals([partsSlot], 'set_parts', '', {parts, unites})) { recharger('Quantités changées'); return; }
        btn.disabled = false;
    }
    // Plats à l'unité : leurs unités (0 pour un plat en portions) ; leurs
    // parts restent celles affichées. Un repas fait que de pizzas garde ses
    // parts par défaut.
    $('parts-ok').addEventListener('click', () => {
        const ns = [...$('parts-list').querySelectorAll('.stepper-n')];
        const unites = ns.map(n => (n.dataset.unite ? Number(n.textContent) : 0));
        const parts = partsUnitesSeules ? [] : ns.map(n => Number(n.dataset.unite ? n.dataset.parts : n.textContent));
        saveParts(parts, unites.some(Boolean) ? unites : []);
    });
    $('parts-egal').addEventListener('click', () => saveParts([]));
    document.querySelectorAll('[data-parts-close]').forEach(b => b.addEventListener('click', () => { if (partsHandle) partsHandle.close(); }));

    // ── Menus « ⋯ » (semaine, liste de courses, chaque repas) ───────────
    menu($('pl-more'), $('pl-menu'));
    menu($('shop-menu-btn'), $('shop-menu'));
    document.querySelectorAll('.meal-more').forEach(b => menu(b, b.parentElement.querySelector('.meal-menu')));
    document.querySelectorAll('.meal-cook-more').forEach(b => menu(b, b.parentElement.querySelector('.meal-cook-menu')));

    // Sélection groupée : cases masquées tant que « Sélectionner » n'est pas actif.
    $('btn-select')?.addEventListener('click', function () {
        const on = $('vue-repas').classList.toggle('pl-selecting');
        this.setAttribute('aria-pressed', String(on));
        this.textContent = on ? '☑️ Terminer la sélection' : '☑️ Sélectionner des repas';
        if (!on) { document.querySelectorAll('.ck:checked').forEach(c => { c.checked = false; }); updateBulkBar(); }
        showVue('repas');
    });

    // ── Vues Repas · Courses · Nutrition (?vue=, gardée au rechargement) ──
    // Onglets du bas : « Courses » actif sur la vue Courses de la semaine en
    // cours, « Semaine » sur les autres vues (si l'un des deux l'était déjà).
    function syncTabbar(vue) {
        const sem = document.querySelector('.tabbar a[href="/semaine"]');
        const crs = document.querySelector('.tabbar a[href="/semaine?vue=courses"]');
        if (!sem || !crs || !(sem.hasAttribute('aria-current') || crs.hasAttribute('aria-current'))) return;
        const actif = vue === 'courses' ? crs : sem, autre = vue === 'courses' ? sem : crs;
        actif.setAttribute('aria-current', 'page');
        autre.removeAttribute('aria-current');
    }
    function showVue(vue) {
        const box = $('pl-vues');
        if (!box || !['repas', 'courses', 'nutrition'].includes(vue)) return;
        box.dataset.vue = vue;
        document.querySelectorAll('.pl-tab').forEach(t => t.setAttribute('aria-selected', String(t.dataset.vue === vue)));
        const url = new URL(location.href);
        url.searchParams.set('vue', vue);
        history.replaceState(null, '', url);
        document.querySelectorAll('.pl-voisine').forEach(a => { a.href = a.pathname + '?vue=' + vue; });
        syncTabbar(vue);
    }
    document.querySelectorAll('.pl-tab').forEach(t => t.addEventListener('click', e => {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        showVue(t.dataset.vue);
    }));
    // Flèches gauche / droite entre les onglets (role="tablist").
    document.querySelector('.pl-seg')?.addEventListener('keydown', e => {
        if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
        const tabs = [...document.querySelectorAll('.pl-tab')].filter(t => t.offsetParent !== null);
        const i = tabs.indexOf(document.activeElement);
        if (i < 0) return;
        const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
        next.focus();
        showVue(next.dataset.vue);
    });
    window.PlanningVues = {showVue};
    $('free-toggle').onclick = () => toggleForm('free-form', 'free-nom');
    $('free-go').onclick = createFreeMeal;
    $('brique-toggle').onclick = () => toggleForm('brique-form', 'brique-nom');
    $('brique-go').onclick = createBrique;
    $('modal-close').addEventListener('click', closeModal);
    $('modal-cancel').addEventListener('click', closeModal);
    document.querySelector('#modal .modal-bg')?.addEventListener('click', closeModal);

    // Lien de l'accueil : `?ajouter=5:soir` ou `?changer=5:soir` ouvre tout de
    // suite le choix du plat. Le paramètre est retiré de l'adresse : recharger
    // la page ne rouvre pas la fenêtre.
    (function () {
        const url = new URL(location.href);
        const [jour, m] = (url.searchParams.get('ajouter') || url.searchParams.get('changer') || '').split(':');
        if (!m) return;
        const change = url.searchParams.has('changer');
        url.searchParams.delete('ajouter');
        url.searchParams.delete('changer');
        history.replaceState(null, '', url);
        const cible = change
            ? [...document.querySelectorAll('.meal-ch')].find(b => b.dataset.moment === m && parseJours(b).includes(Number(jour)))
            : document.querySelector(`.meal-add[data-jour="${CSS.escape(jour)}"][data-moment="${CSS.escape(m)}"]`);
        if (cible) cible.click();
    })();
})();
