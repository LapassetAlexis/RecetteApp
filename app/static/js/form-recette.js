// Formulaires recette (enrichir, ajouter) : résumé des sections repliées
// (« Plat · Végé · 0 tag », « lien · image ») tenu à jour, aperçu de l'image.
(function () {
    'use strict';
    const form = document.querySelector('#enrich-form, #step2');
    if (!form) return;
    const coches = name => [...form.querySelectorAll(`input[name="${name}"]:checked`)].map(i => i.value);
    const val = id => (document.getElementById(id)?.value || '').trim();

    function resumes() {
        const cl = form.querySelector('[data-resume="classement"]');
        if (cl) {
            const n = coches('tags').length;
            const parts = [...coches('repas'), ...coches('base')];
            const nature = coches('nature')[0];
            if (nature && nature !== 'Recette') parts.unshift(nature);
            parts.push(`${n} tag${n > 1 ? 's' : ''}`);
            cl.textContent = parts.join(' · ');
        }
        const src = form.querySelector('[data-resume="source"]');
        if (src) {
            const parts = [];
            if (val('source_url') || val('url-hidden')) parts.push('lien');
            if (val('image_url')) parts.push('image');
            src.textContent = parts.length ? parts.join(' · ') : 'aucune';
        }
    }
    form.addEventListener('change', resumes);
    form.addEventListener('input', resumes);
    window.FormRecette = {resumes};

    // Rendement : « À l'unité » montre le nom de l'unité et renomme la base
    // (« Parts par unité ») ; « En portions » remet l'ancien libellé.
    const rd = form.querySelector('[data-rendement]');
    if (rd) {
        const majRendement = () => {
            const unite = rd.querySelector('input[name="rendement"]:checked')?.value === 'unite';
            rd.querySelector('.rd-unite').hidden = !unite;
            form.querySelector('.rd-l-portions').hidden = unite;
            form.querySelector('.rd-l-unite').hidden = !unite;
        };
        rd.addEventListener('change', majRendement);
    }
    resumes();

    // Aperçu de l'image (URL saisie).
    const img = document.getElementById('image_url');
    const apercu = document.getElementById('recipe-preview-img');
    function refreshImg() {
        if (!img || !apercu) return;
        const v = img.value.trim();
        if (v) { apercu.src = v; apercu.hidden = false; } else { apercu.removeAttribute('src'); apercu.hidden = true; }
    }
    img?.addEventListener('input', refreshImg);
    window.FormRecette.refreshImg = refreshImg;
})();

// Bloc « Recettes utilisées comme ingrédient » : liste ordonnée tenue dans
// le champ caché #sr-json ([{id, nom, portions, base}]). Quantité au choix :
// ½ recette, 1 recette, 2 recettes ou un nombre de portions.
(function () {
    'use strict';
    const champ = document.getElementById('sr-json');
    const liste = document.getElementById('sr-liste');
    if (!champ || !liste) return;
    const esc = window.Common?.esc || (s => String(s));
    let items = [];
    try { items = JSON.parse(champ.value || '[]'); } catch (e) { items = []; }
    if (!Array.isArray(items)) items = [];

    function fmt(n) { return String(Math.round(n * 100) / 100).replace('.', ','); }
    function libelle(p, base) {
        const nb = `${fmt(p)} portion${p > 1 ? 's' : ''}`;
        if (base && p === base) return `1 recette (${nb})`;
        if (base && p * 2 === base) return `½ recette (${nb})`;
        if (base && p === base * 2) return `2 recettes (${nb})`;
        return nb;
    }
    function choixPortions(base, actuel) {
        const vals = new Set();
        if (base / 2 > 0) vals.add(base / 2);
        for (let n = 1; n <= Math.max(base * 2, 8); n++) vals.add(n);
        vals.add(Number(actuel));
        return [...vals].filter(v => v > 0).sort((a, b) => a - b);
    }
    function sauver() {
        champ.value = JSON.stringify(items.map(i => ({id: i.id, nom: i.nom, portions: Number(i.portions), base: i.base})));
    }
    function rendre() {
        liste.innerHTML = items.map((it, k) => {
            const base = Number(it.base) || 4;
            const opts = choixPortions(base, it.portions).map(v =>
                `<option value="${v}"${v === Number(it.portions) ? ' selected' : ''}>${esc(libelle(v, base))}</option>`).join('');
            return `<li class="sr-ligne" data-k="${k}">
                <span class="sr-nom">${esc(it.nom)}</span>
                <select class="inp sr-portions" aria-label="Quantité de ${esc(it.nom)}">${opts}</select>
                <button type="button" class="btn btn-ghost btn-sm sr-retirer" aria-label="Retirer ${esc(it.nom)}">✕</button>
            </li>`;
        }).join('');
        sauver();
    }
    liste.addEventListener('change', e => {
        const sel = e.target.closest('.sr-portions');
        if (!sel) return;
        items[Number(sel.closest('.sr-ligne').dataset.k)].portions = Number(sel.value);
        sauver();
    });
    liste.addEventListener('click', e => {
        const b = e.target.closest('.sr-retirer');
        if (!b) return;
        items.splice(Number(b.closest('.sr-ligne').dataset.k), 1);
        rendre();
        document.getElementById('sr-ajouter')?.focus();
    });

    const ouvrir = document.getElementById('sr-ajouter');
    const choix = document.getElementById('sr-choix');
    const cherche = document.getElementById('sr-cherche');
    const norm = s => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    function filtrer() {
        const q = norm(cherche?.value);
        const pris = new Set(items.map(i => i.id));
        choix?.querySelectorAll('.sr-opt').forEach(o => {
            o.hidden = pris.has(o.dataset.id) || (q && !norm(o.dataset.nom).includes(q));
        });
    }
    function basculer(montrer) {
        if (!choix || !ouvrir) return;
        choix.hidden = !montrer;
        ouvrir.setAttribute('aria-expanded', String(montrer));
        if (montrer) { if (cherche) cherche.value = ''; filtrer(); cherche?.focus(); }
    }
    ouvrir?.addEventListener('click', () => basculer(choix.hidden));
    cherche?.addEventListener('input', filtrer);
    cherche?.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); basculer(false); ouvrir?.focus(); } if (e.key === 'Enter') e.preventDefault(); });
    choix?.addEventListener('click', e => {
        const o = e.target.closest('.sr-opt');
        if (!o) return;
        const base = parseInt(o.dataset.base, 10) || 4;
        items.push({id: o.dataset.id, nom: o.dataset.nom, portions: base, base});
        rendre();
        basculer(false);
        ouvrir?.focus();
    });
    rendre();
})();
