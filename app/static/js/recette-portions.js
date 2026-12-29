// Portions d'une fiche recette : boutons − / +, quantités des ingrédients et des
// sous-recettes. Commun à la fiche et à son aperçu (recette-apercu.js).
// API : window.RecettePortions.brancher(racine, {base, portions, change}) ;
// `change(portions, lignesCooklang)` est appelé à chaque calcul, dès le premier.
// À charger après common.js.
(function () {
    'use strict';
    if (!window.Common) return;
    const {qtyFr} = window.Common;

    // Parse une quantité : décimales (1,5) et fractions (1/2). null si non numérique.
    function parseQty(s) {
        s = (s || '').toString().trim().replace(',', '.');
        if (!s) return null;
        const frac = s.match(/^(\d+(?:\.\d+)?)\s*\/\s*(\d+(?:\.\d+)?)$/);
        if (frac) { const d = parseFloat(frac[2]); return d ? parseFloat(frac[1]) / d : null; }
        if (/^\d+(?:\.\d+)?$/.test(s)) return parseFloat(s);
        return null;
    }
    function fmtQty(n) {
        if (Number.isInteger(n)) return String(n);
        return String(Math.round(n * 100) / 100);
    }

    // Quantité d'une sous-recette : « 1 recette (4 portions) », « ½ recette (2 portions) », « 3 portions ».
    function libellePortions(p, base) {
        const nb = `${qtyFr(fmtQty(p))} portion${p > 1 ? 's' : ''}`;
        if (base && p === base) return `1 recette (${nb})`;
        if (base && p * 2 === base) return `½ recette (${nb})`;
        if (base && p === base * 2) return `2 recettes (${nb})`;
        return nb;
    }

    function brancher(racine, {base, portions, change}) {
        let servings = portions;
        function render() {
            const ratio = servings / base;
            racine.querySelectorAll('.sr-q').forEach(el => {
                const p = parseFloat(el.dataset.portions) * ratio;
                if (p > 0) el.textContent = libellePortions(Math.round(p * 100) / 100, parseFloat(el.dataset.base) || 0);
            });
            const cookLines = [`>> Serves: ${servings}`, ''];
            racine.querySelectorAll('.ing').forEach(li => {
                const raw = li.dataset.qty, unit = li.dataset.unit || '';
                const n = parseQty(raw);
                const scaled = n !== null ? fmtQty(n * ratio) : raw;
                // Affichage : virgule décimale (« 1,5 kg ») ; Cooklang garde le point.
                const shown = qtyFr(scaled || '');
                li.querySelector('.ing-q').textContent = shown ? (unit ? `${shown} ${unit}` : shown) : '';
                const nom = li.querySelector('.ing-n').textContent;
                if (scaled && unit) cookLines.push(`@${nom}{${scaled}%${unit}}`);
                else if (scaled) cookLines.push(`@${nom}{${scaled}}`);
                else cookLines.push(`@${nom}`);
            });
            const srvN = racine.querySelector('#srv-n');
            if (srvN) srvN.textContent = servings;  // absent sans ingrédients
            if (change) change(servings, cookLines);
        }
        racine.querySelector('#srv-minus')?.addEventListener('click', () => {
            servings = Math.max(1, servings - 1); render();
        });
        racine.querySelector('#srv-plus')?.addEventListener('click', () => {
            servings = Math.min(50, servings + 1); render();
        });
        render();
    }

    window.RecettePortions = {brancher};
})();
