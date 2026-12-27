// Livre de recettes : recherche, raccourcis (≤ 30 min, tris), feuille
// « Filtres » (nature / type / base / état / tag + tri) et tri. L'état est
// recopié dans l'URL (history.replaceState) : il survit au retour arrière
// depuis une fiche. La carte entière ouvre la fiche via le lien étiré du
// titre (voir recettes.css) ; la note se donne sur la fiche.
(function () {
    'use strict';
    const grid = document.getElementById('recettes-grid');
    if (!grid) return;
    const $ = id => document.getElementById(id);

    // Recette tout juste supprimée depuis sa fiche : on le dit, avec « Annuler ».
    (function () {
        let s = null;
        try {
            s = JSON.parse(sessionStorage.getItem('recette-supprimee') || 'null');
            sessionStorage.removeItem('recette-supprimee');
        } catch (e) { /* stockage indisponible */ }
        if (!s || !s.id) return;
        const annuler = async () => {
            const url = `/recette/${encodeURIComponent(s.id)}`;
            try {
                const d = await window.Common.postJson(url + '/restaurer');
                if (d.success) { location.href = url; return; }
                window.toast(d.error || 'Erreur', 'error', {label: 'Réessayer', onClick: annuler});
            } catch (e) { window.toast('Pas de réseau : rien n\'est restauré.', 'error', {label: 'Réessayer', onClick: annuler}); }
        };
        window.toast(`« ${s.nom} » supprimée`, 'success', {label: 'Annuler', onClick: annuler});
    })();
    const search = $('recipe-search');
    const noResult = $('no-result');
    const sortSel = $('recipe-sort');
    const GROUPES = ['nature', 'type', 'base', 'etat', 'tag'];
    // Par défaut : nature = "Recette" → les briques (Ingrédient) sont masquées.
    const DEFAUT = {nature: 'Recette', type: '', base: '', etat: '', tag: ''};
    const active = {...DEFAUT, rapide: false};
    let tri = '';

    // ── Filtrage ────────────────────────────────────────────────────────
    const cartes = [...grid.querySelectorAll('.recipe-card')];
    // Texte cherché, préparé une fois : le nom, puis les ingrédients.
    const ixs = cartes.map(c => window.Recherche.index(c.dataset.name, c.dataset.ings));
    let rangs = new Map();
    function correspond(card) {
        if (active.nature && (card.dataset.nature || 'Recette') !== active.nature) return false;
        if (active.type && !(card.dataset.type || '').split('|').includes(active.type)) return false;
        if (active.base && !(card.dataset.base || '').split('|').includes(active.base)) return false;
        if (active.etat && card.dataset.etat !== active.etat) return false;
        if (active.tag && !(card.dataset.tags || '').split('|').includes(active.tag.toLowerCase())) return false;
        const duree = parseInt(card.dataset.duree || '0', 10);
        return !active.rapide || (duree > 0 && duree <= 30);
    }
    function applyFilters() {
        // Chaque mot doit se trouver dans le nom OU les ingrédients (accents,
        // pluriels et petites fautes tolérés, cf. recherche.js). Le tri de la
        // recherche porte sur les cartes que les filtres laissent passer.
        const q = search.value.trim();
        const passent = cartes.map((c, i) => [c, ixs[i]]).filter(([c]) => correspond(c));
        const notes = window.Recherche.classer(passent.map(x => x[1]), q);
        rangs = new Map(passent.map(([c], i) => [c, notes[i]]));
        let visible = 0;
        cartes.forEach(card => {
            const show = !!rangs.get(card);
            card.classList.toggle('hidden', !show);
            if (show) visible++;
        });
        if (!tri) ranger();
        noResult.hidden = visible > 0 || !cartes.length;
        if (!noResult.hidden) {
            const filtres = active.rapide || GROUPES.some(g => active[g] !== DEFAUT[g]);
            $('no-result-t').textContent = q ? `Aucune recette pour « ${q} »${filtres ? ' avec ces filtres' : ''}.`
                : 'Aucune recette avec ces filtres.';
            $('vide-filtres').hidden = !filtres;
            $('vide-recherche').hidden = !q;
        }
        $('filtres-compte').textContent = visible;
        // « Filtres (n) » : groupes de la feuille qui s'écartent du défaut.
        const n = GROUPES.filter(g => active[g] !== DEFAUT[g]).length + (tri && !document.querySelector(`[data-tri="${tri}"]`) ? 1 : 0);
        $('filtres-n').textContent = n ? ` (${n})` : '';
        $('btn-filtres').classList.toggle('active', n > 0);
        memoriser();
    }

    // ── État dans l'URL (retour arrière) ────────────────────────────────
    function memoriser() {
        const p = new URLSearchParams();
        const q = search.value.trim();
        if (q) p.set('q', q);
        GROUPES.forEach(g => { if (active[g] !== DEFAUT[g]) p.set(g, active[g]); });
        if (active.rapide) p.set('rapide', '1');
        if (tri) p.set('tri', tri);
        const s = p.toString();
        history.replaceState(history.state, '', location.pathname + (s ? '?' + s : ''));
    }
    function restaurer() {
        const p = new URLSearchParams(location.search);
        if (p.has('q')) search.value = p.get('q');
        GROUPES.forEach(g => { if (p.has(g)) choisir(g, p.get(g)); });
        if (p.get('rapide') === '1') basculerRapide(true);
        if (p.get('tri')) trier(p.get('tri'));
    }

    // ── Contrôles ───────────────────────────────────────────────────────
    function choisir(groupe, valeur) {
        const chips = document.querySelectorAll(`.stat-chip[data-filter="${groupe}"]`);
        const cible = [...chips].find(c => c.dataset.value === valeur);
        if (!cible) return;
        chips.forEach(c => { c.classList.toggle('active', c === cible); c.setAttribute('aria-pressed', String(c === cible)); });
        active[groupe] = valeur;
    }
    function basculerRapide(on) {
        active.rapide = on;
        const b = $('chip-rapide');
        b.classList.toggle('active', on);
        b.setAttribute('aria-pressed', String(on));
    }

    // ── Tri : protéines / pas faite depuis longtemps / mieux notées / nom ───────────
    // « Pas faite depuis longtemps » : recettes déjà cuisinées, la plus
    // ancienne d'abord ; celles jamais planifiées viennent ensuite.
    const noteOf = card => parseInt(card.dataset.note || '0', 10);
    // Protéines : valeurs fiables d'abord (la plus haute en tête), puis les
    // valeurs peu fiables, puis les inconnues.
    const protOf = card => [card.dataset.prot ? 2 : (card.dataset.protDoute ? 1 : 0),
        parseFloat(card.dataset.prot || card.dataset.protDoute || '0')];
    const SORTS = {
        '': (a, b) => a.dataset.order - b.dataset.order,
        nom: (a, b) => a.dataset.name.localeCompare(b.dataset.name, 'fr'),
        notees: (a, b) => noteOf(b) - noteOf(a) || a.dataset.name.localeCompare(b.dataset.name, 'fr'),
        proteines: (a, b) => {
            const [ra, ga] = protOf(a), [rb, gb] = protOf(b);
            return rb - ra || gb - ga || a.dataset.name.localeCompare(b.dataset.name, 'fr');
        },
        oubliees: (a, b) => {
            const la = a.dataset.last, lb = b.dataset.last;
            if (!la !== !lb) return la ? -1 : 1;
            return la.localeCompare(lb) || a.dataset.name.localeCompare(b.dataset.name, 'fr');
        },
    };
    function trier(valeur) {
        tri = SORTS[valeur] ? valeur : '';
        sortSel.value = tri;
        document.querySelectorAll('[data-tri]').forEach(b => {
            const on = b.dataset.tri === tri;
            b.classList.toggle('active', on);
            b.setAttribute('aria-pressed', String(on));
        });
        ranger();
    }
    // Sans tri choisi, la recherche met les noms avant les ingrédients.
    function ranger() {
        const ordre = SORTS[tri];
        cartes.slice().sort((a, b) => (tri ? 0 : (rangs.get(b) || 0) - (rangs.get(a) || 0)) || ordre(a, b))
            .forEach(c => grid.insertBefore(c, noResult));
    }

    // ── Feuille « Filtres » ─────────────────────────────────────────────
    const feuille = $('filtres');
    let handle = null;
    $('btn-filtres').addEventListener('click', () => {
        handle = window.Common.modal(feuille, {
            initialFocus: '.stat-chip.active',
            onClose: () => { feuille.hidden = true; feuille.style.display = ''; handle = null; },
        });
    });
    feuille.addEventListener('click', e => { if (e.target.closest('[data-filtres-close]') && handle) handle.close(); });
    function effacerFiltres() {
        GROUPES.forEach(g => choisir(g, DEFAUT[g]));
        basculerRapide(false);
        trier('');
        applyFilters();
    }
    $('filtres-effacer').addEventListener('click', effacerFiltres);
    $('vide-filtres').addEventListener('click', effacerFiltres);
    $('vide-recherche').addEventListener('click', () => { search.value = ''; applyFilters(); search.focus(); });

    // ── Branchements ────────────────────────────────────────────────────
    $('chip-rapide').addEventListener('click', () => { basculerRapide(!active.rapide); applyFilters(); });
    document.querySelectorAll('[data-tri]').forEach(b => b.addEventListener('click', () => {
        trier(tri === b.dataset.tri ? '' : b.dataset.tri);
        applyFilters();
    }));
    // Recherche temporisée (120 ms) : on ne refiltre pas à chaque frappe.
    let searchTimer = null;
    search.addEventListener('input', () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(applyFilters, 120);
    });
    document.querySelectorAll('.stat-chip[data-filter]').forEach(chip => {
        chip.addEventListener('click', () => { choisir(chip.dataset.filter, chip.dataset.value); applyFilters(); });
    });
    sortSel.addEventListener('change', () => { trier(sortSel.value); applyFilters(); });

    restaurer();
    applyFilters();  // au chargement : masque les briques (nature=Recette par défaut)
})();
