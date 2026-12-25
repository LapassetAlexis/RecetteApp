// Mode cuisine : ingrédients cochables, étapes une à une (boutons, balayage,
// flèches du clavier), écran maintenu allumé et minuteurs détectés dans le texte.
// Fonctions pures exposées sur `window.Cuisine` (testables sans DOM, y compris
// sous Node : `require('app/static/js/cuisine.js')` remplit `globalThis.Cuisine`).
(function (root) {
    'use strict';

    // ── Fonctions pures ──────────────────────────────────────────────────────

    // Durées : « 20 min », « 45 minutes », « 10 mn », « 1 h 30 », « 1h30 »,
    // « 2 heures », « 1,5 h », « 30 secondes ». Pour une fourchette
    // (« 15 à 20 min », « 15-20 min »), seule la borne haute porte l'unité et
    // est retenue. Les lettres qui suivent l'unité l'invalident (« 2 huiles »,
    // « 2 minces »), un nombre collé à un chiffre ou une virgule aussi.
    const NOT_LETTER = '(?![a-zà-ÿœæ])';
    const DUR_RE = new RegExp(
        '(?<![\\d.,])(\\d+(?:[.,]\\d+)?)\\s*(?:' +
            '(?:h(?:eures?)?)' + NOT_LETTER +
                '(?:\\s*(\\d{1,2})(?!\\d)(?:\\s*(?:min(?:utes?)?|mn)' + NOT_LETTER + ')?)?' +
            '|(min(?:utes?)?|mn)' + NOT_LETTER +
            '|(sec(?:ondes?)?)' + NOT_LETTER +
        ')',
        'gi'
    );
    const MAX_SECONDS = 24 * 3600;

    // Liste des durées trouvées dans `text` :
    // [{start, end, text, seconds, label}] (positions dans la chaîne d'origine).
    function parseDurations(text) {
        const out = [];
        const s = String(text == null ? '' : text);
        DUR_RE.lastIndex = 0;
        let m;
        while ((m = DUR_RE.exec(s)) !== null) {
            const n = parseFloat(m[1].replace(',', '.'));
            let seconds;
            if (m[3]) seconds = n * 60;                   // minutes
            else if (m[4]) seconds = n;                   // secondes
            else seconds = n * 3600 + (m[2] ? parseInt(m[2], 10) * 60 : 0);  // heures
            seconds = Math.round(seconds);
            if (seconds <= 0 || seconds > MAX_SECONDS) continue;
            out.push({start: m.index, end: m.index + m[0].length, text: m[0],
                seconds, label: formatDuration(seconds)});
        }
        return out;
    }

    // 1200 → « 20 min » ; 5400 → « 1 h 30 » ; 3600 → « 1 h » ; 90 → « 1 min 30 ».
    function formatDuration(seconds) {
        const t = Math.max(0, Math.round(seconds));
        const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60;
        if (h) return m ? `${h} h ${String(m).padStart(2, '0')}` : `${h} h`;
        if (m) return sec ? `${m} min ${String(sec).padStart(2, '0')}` : `${m} min`;
        return `${sec} s`;
    }

    const formatClock = (root.Minuteurs || require('./minuteurs.js')).formatClock;

    // HTML d'une étape : texte échappé, chaque durée devient un bouton minuteur.
    function stepHtml(text, esc) {
        const s = String(text == null ? '' : text);
        let html = '', pos = 0;
        for (const d of parseDurations(s)) {
            html += esc(s.slice(pos, d.start));
            html += `<button type="button" class="ck-dur" data-s="${d.seconds}" data-label="${esc(d.label)}"` +
                ` aria-label="Lancer un minuteur de ${esc(d.label)}">⏱ ${esc(d.label)}</button>`;
            pos = d.end;
        }
        return html + esc(s.slice(pos));
    }

    // Ingrédients cités par une étape, pour les rappeler dessous avec leur
    // quantité. On compare le mot qui désigne l'ingrédient : le premier (« lait »
    // pour « lait de coco »), sauf si c'est un contenant (« pavés de saumon »).
    const CONTENANTS = new Set(['pave', 'gousse', 'branche', 'feuille', 'tranche', 'pincee', 'filet', 'morceau',
        'bouquet', 'botte', 'sachet', 'boite', 'brin', 'tete', 'cube', 'pot', 'paquet', 'escalope']);
    function ingredientsCites(texte, noms) {
        const {mots} = root.Recherche || require('./recherche.js');
        const dits = new Set(mots(texte));
        const cites = [];
        noms.forEach((nom, i) => {
            const m = mots(nom);
            const cle = CONTENANTS.has(m[0]) && m[1] ? m[1] : m[0];
            if (cle && cle.length > 2 && dits.has(cle)) cites.push(i);
        });
        return cites;
    }

    const Cuisine = {parseDurations, formatDuration, formatClock, stepHtml, ingredientsCites};
    root.Cuisine = Cuisine;
    if (typeof module !== 'undefined' && module.exports) module.exports = Cuisine;
    if (typeof document === 'undefined') return;

    // ── Page ─────────────────────────────────────────────────────────────────

    const esc = (root.Common && root.Common.esc) ||
        (v => String(v).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c])));
    const data = (root.Common && root.Common.pageData()) || {};
    const KEY = 'cuisine:' + (data.recette_id || location.pathname);
    const body = document.body;
    body.classList.add('js');

    // Où on en est (étape, ingrédients cochés), gardé 12 h sur l'appareil : on
    // reprend même après avoir fermé l'application. localStorage peut être
    // refusé (navigation privée) : on se contente alors de la mémoire.
    const VIEUX = 12 * 3600 * 1000;
    const lire = cle => {
        try { return JSON.parse(localStorage.getItem(cle)) || {}; } catch (e) { return {}; }
    };
    const avant = lire(KEY);
    const state = Object.assign({ings: [], step: 0, tab: null}, Date.now() - (avant.t || 0) < VIEUX ? avant : {});
    if (!Array.isArray(state.ings)) state.ings = [];
    function save() {
        Object.assign(state, {t: Date.now(), nom: data.nom, url: location.pathname + location.search});
        // Page seulement ouverte : pas encore « en cours ».
        if (!state.step && !state.ings.length && !localStorageA(KEY)) return;
        try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* stockage indisponible */ }
    }
    function localStorageA(cle) {
        try { return localStorage.getItem(cle) !== null; } catch (e) { return false; }
    }
    // Autres recettes commencées : passer de l'une à l'autre en un geste.
    (function () {
        const el = document.getElementById('ck-autres');
        if (!el) return;
        let cles = [];
        try { cles = Object.keys(localStorage).filter(k => k.startsWith('cuisine:') && k !== KEY); } catch (e) { cles = []; }
        const memeRepas = [...document.querySelectorAll('.ck-avec a')].map(a => 'cuisine:' + a.dataset.id);
        const autres = cles.filter(k => !memeRepas.includes(k)).map(k => [k, lire(k)]).filter(([k, a]) => {
            const vivant = Date.now() - (a.t || 0) < VIEUX && a.url && a.nom;
            if (!vivant) { try { localStorage.removeItem(k); } catch (e) { /* rien */ } }
            return vivant;
        });
        el.hidden = !autres.length;
        // Les deux dernières suffisent : au-delà, elles repoussent la recette ouverte.
        el.append(...autres.sort((a, b) => (b[1].t || 0) - (a[1].t || 0)).slice(0, 2).map(([, a]) => {
            const l = document.createElement('a');
            l.href = a.url;
            l.textContent = `Aussi en cours : ${a.nom} ›`;
            return l;
        }));
    })();

    // Quitter ramène d'où l'on vient (accueil, semaine, fiche), sans empiler
    // de pages ; à défaut, la fiche.
    function quitter(e) {
        let de = '';
        try { const u = new URL(document.referrer); de = u.origin === location.origin ? u.pathname : ''; } catch (_) { de = ''; }
        if (!de || /\/cuisine$|^\/login/.test(de) || history.length < 2) {
            if (!e) location.href = data.retour || '/recettes';
            return;
        }
        if (e) e.preventDefault();
        history.back();
    }
    document.querySelector('.ck-close')?.addEventListener('click', quitter);

    // ── Volets (onglets sur mobile, côte à côte sur grand écran) ──
    const ingBoxes = Array.from(document.querySelectorAll('.ck-ing input[type=checkbox]'));
    function setTab(tab) {
        state.tab = tab;
        body.dataset.tab = tab;
        document.getElementById('tab-ings')?.setAttribute('aria-selected', String(tab === 'ings'));
        document.getElementById('tab-steps')?.setAttribute('aria-selected', String(tab === 'steps'));
        save();
    }
    document.getElementById('tab-ings')?.addEventListener('click', () => setTab('ings'));
    document.getElementById('tab-steps')?.addEventListener('click', () => setTab('steps'));
    document.getElementById('ck-go')?.addEventListener('click', () => { setTab('steps'); root.scrollTo(0, 0); });

    // ── Ingrédients cochables ──
    const count = document.getElementById('ings-count');
    function refreshIngs() {
        let left = 0;
        ingBoxes.forEach(b => {
            b.closest('.ck-ing').classList.toggle('done', b.checked);
            if (!b.checked) left++;
        });
        if (count) count.textContent = left ? String(left) : '✓';
    }
    ingBoxes.forEach(b => {
        b.checked = state.ings.includes(Number(b.dataset.i));
        b.addEventListener('change', () => {
            state.ings = ingBoxes.filter(x => x.checked).map(x => Number(x.dataset.i));
            refreshIngs(); save();
        });
    });
    refreshIngs();

    // ── Étapes ──
    const steps = Array.from(document.querySelectorAll('.ck-step'));
    const ings = ingBoxes.map(b => {
        const li = b.closest('.ck-ing');
        return {nom: li.querySelector('.ck-ing-n').textContent.trim(),
                qte: li.querySelector('.ck-ing-q').textContent.replace(/\s+/g, ' ').trim(),
                sr: b.closest('.ck-ing-list').dataset.sr || ''};
    });
    steps.forEach(li => {
        const texte = li.textContent.trim(), sr = li.dataset.sr || '';
        li.innerHTML = stepHtml(texte, esc);
        const memes = ings.filter(i => i.sr === sr && i.qte);
        const cites = ingredientsCites(texte, memes.map(i => i.nom));
        if (!cites.length) return;
        li.insertAdjacentHTML('beforeend', `<ul class="ck-rappel" aria-label="Ingrédients de cette étape">${
            cites.map(i => `<li><b>${esc(memes[i].qte)}</b> ${esc(memes[i].nom)}</li>`).join('')}</ul>`);
    });
    const prev = document.getElementById('ck-prev');
    const next = document.getElementById('ck-next');
    const bar = document.getElementById('ck-bar');
    const posEl = document.getElementById('ck-pos');
    const skips = Array.from(document.querySelectorAll('.ck-skip'));
    let cur = 0;
    function go(i) {
        if (!steps.length) return;
        cur = Math.max(0, Math.min(steps.length - 1, i | 0));
        steps.forEach((li, k) => li.classList.toggle('on', k === cur));
        // Étapes d'une sous-recette : « Pâte à pizza · étape 2 / 4 · Étape 2 / 12 ».
        const label = steps[cur].dataset.label;
        if (posEl) posEl.textContent = `${label ? label + ' · ' : ''}Étape ${cur + 1} / ${steps.length}`;
        skips.forEach(b => { b.hidden = b.dataset.sr !== steps[cur].dataset.sr; });
        if (bar) bar.style.width = `${((cur + 1) / steps.length) * 100}%`;
        if (prev) prev.disabled = cur === 0;
        if (next) next.textContent = cur === steps.length - 1 ? '✓ Terminer' : 'Suivant →';
        state.step = cur; save();
    }
    function finish() {
        // Les minuteurs lancés continuent : ils restent visibles sur les autres pages.
        try { localStorage.removeItem(KEY); } catch (e) { /* rien à nettoyer */ }
        quitter();
    }
    // « J'ai déjà … » : saute les étapes de la sous-recette, coche ses ingrédients.
    skips.forEach(b => b.addEventListener('click', () => {
        const sr = b.dataset.sr;
        let last = -1;
        steps.forEach((li, k) => { if (li.dataset.sr === sr) last = k; });
        document.querySelectorAll(`.ck-ing-list[data-sr="${CSS.escape(sr)}"] input[type=checkbox]`)
            .forEach(x => { x.checked = true; });
        state.ings = ingBoxes.filter(x => x.checked).map(x => Number(x.dataset.i));
        refreshIngs();
        go(last + 1);
        next?.focus();
    }));
    prev?.addEventListener('click', () => go(cur - 1));
    next?.addEventListener('click', () => (cur === steps.length - 1 ? finish() : go(cur + 1)));
    const stepsVisible = () => body.dataset.tab === 'steps' ||
        root.matchMedia('(min-width: 900px)').matches;
    document.addEventListener('keydown', e => {
        if (!steps.length || !stepsVisible() || e.altKey || e.ctrlKey || e.metaKey) return;
        if (e.target.closest && e.target.closest('input, textarea, select')) return;
        if (e.key === 'ArrowRight') { e.preventDefault(); go(cur + 1); }
        else if (e.key === 'ArrowLeft') { e.preventDefault(); go(cur - 1); }
    });
    // Balayage horizontal sur le volet des étapes.
    const pane = document.getElementById('pane-steps');
    let sx = null, sy = 0;
    pane?.addEventListener('touchstart', e => {
        if (e.touches.length !== 1) { sx = null; return; }
        sx = e.touches[0].clientX; sy = e.touches[0].clientY;
    }, {passive: true});
    pane?.addEventListener('touchend', e => {
        if (sx === null) return;
        const t = e.changedTouches[0];
        const dx = t.clientX - sx, dy = t.clientY - sy;
        sx = null;
        if (Math.abs(dx) < 50 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
        go(dx < 0 ? cur + 1 : cur - 1);
    }, {passive: true});

    // ── Écran allumé (Wake Lock) : absent en HTTP simple → rien ne se passe ──
    // On le dit alors, pour ne pas découvrir un écran noir les mains sales.
    let lock = null;
    function direEcran() {
        const el = document.getElementById('ck-ecran');
        if (el) el.textContent = lock ? '🔆 L\'écran reste allumé' : 'L\'écran peut s\'éteindre';
    }
    async function keepAwake() {
        if (document.visibilityState !== 'visible') return;
        if (!lock && 'wakeLock' in navigator) {
            try {
                lock = await navigator.wakeLock.request('screen');
                lock.addEventListener('release', () => { lock = null; });
            } catch (e) { lock = null; }
        }
        direEcran();
    }
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') keepAwake();
    });

    // ── Minuteurs ──
    // Affichage, décompte et sonnerie : minuteurs.js (communs à toute l'application).
    document.addEventListener('click', e => {
        const d = e.target.closest('.ck-dur');
        if (!d) return;
        const step = steps.length ? `Étape ${cur + 1} · ` : '';
        root.Minuteurs.lancer(Number(d.dataset.s), step + d.dataset.label,
            {recette: String(data.recette_id || ''), nom: data.nom, url: location.pathname + location.search});
    });

    // ── Démarrage ──
    const hasIngs = ingBoxes.length > 0;
    setTab(state.tab === 'ings' || state.tab === 'steps' ? state.tab : (hasIngs ? 'ings' : 'steps'));
    go(state.step || 0);
    root.Minuteurs.afficher(document.getElementById('ck-timers'), {recette: String(data.recette_id || '')});
    keepAwake();
})(typeof window !== 'undefined' ? window : globalThis);
