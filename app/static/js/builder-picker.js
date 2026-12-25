// Constructeur : modale de choix d'un repas ou d'un accompagnement
// (recettes / briques du catalogue, filtres Nature, Base et filtres rapides,
// saisie libre). Filtres et tri : fonctions pures de window.Builder.
// API : window.BuilderPicker = {open(mode, cell, onChange), close(), isOpen()}.
// À charger après builder.js (utilise window.Builder).
(function () {
    'use strict';
    const { esc, modal } = window.Common;
    const { BASES, PICKER_PAGE, EXTRA_FILTERS, seasonOf, filterCatalogue, sortCatalogue,
            recencyLabel, noteValue } = window.Builder;
    const $ = id => document.getElementById(id);

    let CATALOGUE = [];
    let catStatus = 'loading';   // 'loading' | 'ready' | 'error'
    let catError = '';
    let pkMode = 'main';   // 'main', 'plat' (un plat de plus sur le repas), 'side' ou 'entree' (soupe)
    let pkCell = null;
    let pkNature = '';     // '', 'Recette', 'Ingrédient'
    let pkBase = '';       // '' ou une base
    let pkExtra = new Set();   // ids d'EXTRA_FILTERS actifs
    let pkShown = PICKER_PAGE; // nombre de cartes affichées (« Afficher plus »)
    let onChange = null;   // rappel après un choix (re-rendu de la grille)
    let handle = null;     // modale ouverte (Common.modal : piège Tab, Échap, focus rendu)

    const SEASON_ICONS = { Printemps: '🌱', 'Été': '☀️', Automne: '🍂', Hiver: '❄️' };

    function chip(label, selected, onClick) {
        const b = document.createElement('button');
        b.type = 'button'; b.className = 'pk-f' + (selected ? ' sel' : '');
        b.setAttribute('aria-pressed', selected ? 'true' : 'false');
        b.textContent = label;
        b.addEventListener('click', onClick);
        return b;
    }
    const refilter = () => { pkShown = PICKER_PAGE; buildFilters(); renderPkList(); };
    // « Filtres (n) » : Nature et Base repliés ; n = filtres actifs du repli.
    function syncToggle() {
        const n = (pkNature ? 1 : 0) + (pkBase ? 1 : 0);
        $('pk-toggle-n').textContent = n ? ` (${n})` : '';
        $('pk-toggle').classList.toggle('sel', n > 0);
    }

    function buildFilters() {
        const nat = $('pk-nature');
        nat.innerHTML = '';
        [['', 'Tout'], ['Recette', 'Recette'], ['Ingrédient', 'Ingrédient']].forEach(([v, lbl]) => {
            nat.appendChild(chip(lbl, pkNature === v, () => { pkNature = v; refilter(); }));
        });
        const bs = $('pk-base');
        bs.innerHTML = '';
        [['', 'Toutes bases'], ...BASES.map(b => [b, b])].forEach(([v, lbl]) => {
            bs.appendChild(chip(lbl, pkBase === v, () => { pkBase = v; refilter(); }));
        });
        syncToggle();
        const ex = $('pk-extra');
        ex.innerHTML = '';
        const season = seasonOf(new Date());
        EXTRA_FILTERS.forEach(f => {
            const lbl = f.id === 'saison' ? `${SEASON_ICONS[season] || ''} ${season}`.trim() : f.label;
            const b = chip(lbl, pkExtra.has(f.id), () => {
                if (pkExtra.has(f.id)) pkExtra.delete(f.id); else pkExtra.add(f.id);
                refilter();
            });
            if (f.title) b.title = f.title;
            ex.appendChild(b);
        });
    }

    // Ligne de résultat (64 px) : vignette, nom, une ligne de faits.
    function cardHtml(it, today) {
        const img = it.image
            ? `<img class="pk-img" src="${esc(it.image)}" alt="" loading="lazy">`
            : `<span class="pk-img pk-img-ph" aria-hidden="true">🍽️</span>`;
        const faits = [];
        const prot = it.proteines;
        if (prot) faits.push(`<span class="prot${prot.fiable ? '' : ' prot-doute'}">${esc(prot.libelle)}</span>`);
        const recent = recencyLabel(it.usage && it.usage.last, today);
        if (recent) faits.push(`<span class="pk-recent">🕒 ${esc(recent)}</span>`);
        if (it.nature === 'Ingrédient') faits.push('🧱 Ingrédient');
        if (it.etat === 'À essayer') faits.push('🧪 À essayer');
        if (it.duree > 0) faits.push(`⏱ ${it.duree} min`);
        (it.repas || []).forEach(t => faits.push(esc(t)));
        (it.base || []).forEach(b => faits.push(esc(b)));
        const stars = noteValue(it.note);
        if (stars) faits.push(`<span class="pk-note" aria-label="Note ${stars} sur 5">★ ${stars}</span>`);
        return `${img}<span class="pk-txt"><span class="recipe-title">${esc(it.nom)}</span>`
            + `<span class="pk-meta">${faits.join(' · ')}</span></span>`;
    }

    function renderPkList() {
        const list = $('pk-list');
        const rawQ = $('pk-search').value.trim();
        list.innerHTML = '';
        // Libre : proposer d'utiliser le texte saisi comme titre non lié à une
        // recette — valable pour le plat principal ET l'accompagnement (même
        // pendant le chargement ou si le catalogue est indisponible).
        if (rawQ) {
            const free = document.createElement('button');
            free.type = 'button';
            free.className = 'btn btn-ghost pk-free';
            const lbl = { side: '📝 Accompagnement libre', entree: '📝 Entrée libre' }[pkMode] || '📝 Repas libre';
            free.innerHTML = `${lbl} : « <strong>${esc(rawQ)}</strong> » <small>(sans recette, ingrédients à acheter à la main)</small>`;
            free.addEventListener('click', () => chooseFree(rawQ));
            list.appendChild(free);
        }
        if (catStatus === 'loading') {
            list.insertAdjacentHTML('beforeend', '<div class="pk-empty" role="status">⏳ Chargement du catalogue…</div>');
            return;
        }
        if (catStatus === 'error') {
            const box = document.createElement('div');
            box.className = 'pk-empty pk-error';
            box.setAttribute('role', 'alert');
            box.innerHTML = `<p>⚠️ ${esc(catError || 'Catalogue indisponible.')}</p>`;
            const retry = document.createElement('button');
            retry.type = 'button';
            retry.className = 'btn btn-secondary';
            retry.textContent = '🔄 Réessayer';
            retry.addEventListener('click', () => { loadCatalogue(); });
            box.appendChild(retry);
            list.appendChild(box);
            return;
        }
        const today = new Date();
        const trouves = sortCatalogue(filterCatalogue(CATALOGUE, {
            mode: pkMode === 'plat' ? 'main' : pkMode, nature: pkNature, base: pkBase, q: rawQ, extra: pkExtra, today,
        }));
        const items = window.Recherche.filtrer(trouves, rawQ, it => it.nom);   // le plus proche d'abord
        if (!items.length) {
            const msg = list.childElementCount ? 'Aucune recette existante.' : 'Aucun résultat.';
            list.insertAdjacentHTML('beforeend', `<div class="pk-empty">${msg}</div>`);
            return;
        }
        // Résultats en lignes (<button>), le premier visible sans défiler en 390 × 844.
        const grid = document.createElement('div');
        grid.className = 'pk-rows';
        items.slice(0, pkShown).forEach(it => {
            const card = document.createElement('button');
            card.type = 'button';
            card.className = 'pk-card';
            card.innerHTML = cardHtml(it, today);
            card.addEventListener('click', () => choose(it));
            grid.appendChild(card);
        });
        list.appendChild(grid);
        if (items.length > pkShown) {
            const more = document.createElement('button');
            more.type = 'button';
            more.className = 'btn btn-secondary pk-more';
            more.textContent = `Afficher plus (${items.length - pkShown} restantes)`;
            more.addEventListener('click', () => {
                const firstNew = pkShown;
                pkShown += PICKER_PAGE;
                renderPkList();
                // Focus sur la première carte ajoutée (clavier / lecteur d'écran).
                const cards = $('pk-list').querySelectorAll('.pk-card');
                if (cards[firstNew]) cards[firstNew].focus();
            });
            list.appendChild(more);
        }
    }

    function open(mode, cell, cb) {
        pkMode = mode; pkCell = cell; pkNature = ''; pkBase = ''; pkExtra = new Set();
        pkShown = PICKER_PAGE; onChange = cb || null;
        $('pk-title').textContent = { main: 'Choisir le repas principal', plat: 'Ajouter un plat', entree: 'Choisir la soupe ou l\'entrée' }[mode] || 'Choisir un accompagnement';
        $('pk-search').value = '';
        $('pk-plus').hidden = true;
        $('pk-toggle').setAttribute('aria-expanded', 'false');
        buildFilters();
        renderPkList();
        if (handle) return;
        $('pk').classList.add('open');
        // Le focus est rendu au déclencheur à la fermeture (s'il existe encore :
        // après un choix, la grille est re-rendue).
        handle = modal($('pk'), {
            initialFocus: '#pk-search',
            onClose: () => { handle = null; pkCell = null; $('pk').classList.remove('open'); },
        });
    }

    function close() {
        if (handle) handle.close();
    }

    const isOpen = () => $('pk').classList.contains('open');

    // Applique l'élément choisi à la case puis ferme et re-rend la grille.
    function apply(item, isDup) {
        if (!pkCell) return;
        if (pkMode === 'main') pkCell.main = item;
        else if (pkMode === 'plat') window.Builder.addPlat(pkCell, item);   // même recette deux fois : permis
        else if (pkMode === 'entree') window.Builder.setEntree(pkCell, item);
        else if (!pkCell.accompagnements.some(isDup)) pkCell.accompagnements.push(item);
        const cb = onChange;
        close();
        if (cb) cb();
    }
    function choose(it) {
        apply(window.Builder.platItem({ notion_id: it.id, nom: it.nom, nature: it.nature, unite: it.unite || '' }),
              a => a.notion_id === it.id && a.nom === it.nom);
    }
    // Libre : titre saisi à la main, non lié à une recette Notion (plat ou
    // accompagnement). Aucun ingrédient en base → rappel dans la liste de courses.
    function chooseFree(nom) {
        apply({ notion_id: '', nom: nom, nature: 'Libre', libre: true }, a => a.nom === nom);
    }

    $('pk-close').addEventListener('click', close);
    $('pk-toggle').addEventListener('click', () => {
        const plus = $('pk-plus');
        plus.hidden = !plus.hidden;
        $('pk-toggle').setAttribute('aria-expanded', String(!plus.hidden));
    });
    $('pk').addEventListener('click', e => { if (e.target.id === 'pk') close(); });
    // Recherche temporisée (120 ms) : pas de re-rendu à chaque frappe.
    let searchTimer = null;
    $('pk-search').addEventListener('input', () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => { pkShown = PICKER_PAGE; renderPkList(); }, 120);
    });

    // ── Chargement du catalogue ────────────────────────────────────────
    // 502 {error} si Notion échoue : message + « Réessayer » dans le picker.
    function loadCatalogue() {
        catStatus = 'loading';
        if (isOpen()) renderPkList();
        return fetch('/api/catalogue')
            .then(r => r.json().catch(() => null).then(data => {
                if (!r.ok || !Array.isArray(data)) {
                    throw new Error((data && data.error) || 'Catalogue indisponible.');
                }
                CATALOGUE = data;
                catStatus = 'ready';
            }))
            .catch(err => {
                CATALOGUE = [];
                catStatus = 'error';
                catError = (err && err.message && err.message !== 'Failed to fetch')
                    ? err.message : 'Impossible de charger le catalogue (réseau).';
            })
            .then(() => { if (isOpen()) renderPkList(); });
    }
    loadCatalogue();

    window.BuilderPicker = { open, close, isOpen };
})();
