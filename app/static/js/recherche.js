// Recherche commune à toutes les listes de recettes (livre, sélecteur du
// constructeur, « Changer » du planning) : accents, majuscules, pluriels et
// petites fautes de frappe ne comptent pas. Fonctions pures, sans DOM, exposées
// sur `window.Recherche` (et testables sous Node).
(function (root) {
    'use strict';
    // « Crêpes », « Œufs à la coque » → « crepes », « oeufs a la coque ».
    function normaliser(s) {
        return String(s == null ? '' : s).toLowerCase().replace(/œ/g, 'oe').replace(/æ/g, 'ae')
            .normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
    }
    const VIDES = new Set(['a', 'au', 'aux', 'de', 'des', 'du', 'd', 'et', 'l', 'la', 'le', 'les', 'en', 'un', 'une']);
    const racine = m => (m.length > 3 && /[sx]$/.test(m) ? m.slice(0, -1) : m);
    // Mots cherchés ; les petits mots sont ignorés (sauf s'il n'y a qu'eux).
    function mots(q) {
        const tous = normaliser(q).split(' ').filter(Boolean);
        const utiles = tous.filter(m => !VIDES.has(m));
        return (utiles.length ? utiles : tous).map(racine);
    }
    // Une seule faute entre deux mots : lettre en trop, en moins, changée, ou
    // deux lettres voisines inversées.
    function uneFaute(a, b) {
        if (Math.abs(a.length - b.length) > 1) return false;
        let i = 0;
        while (i < a.length && a[i] === b[i]) i++;
        const ra = a.slice(i), rb = b.slice(i);
        return ra.slice(1) === rb.slice(1) || ra === rb.slice(1) || ra.slice(1) === rb
            || (ra[0] === rb[1] && ra[1] === rb[0] && ra.slice(2) === rb.slice(2));
    }
    // Texte préparé une fois par recette : {nom, tout} (chaînes normalisées).
    function index(nom, autres) {
        const n = normaliser(nom), t = (n + ' ' + normaliser(autres)).trim();
        return {nom: n, tout: t, mots: t.split(' ').map(racine)};
    }
    // Qualité de la correspondance d'un mot : 3 début d'un mot, 2 au milieu
    // (« dauphin » dans « dauphinois »…), 1 à une faute près (4 lettres et plus,
    // première lettre juste), 0 rien.
    function qualite(ix, t) {
        if ((' ' + ix.tout).includes(' ' + t)) return 3;
        if (t.length > 2 && ix.tout.includes(t)) return 2;
        const proche = t.length > 3 && ix.mots.some(m => m[0] === t[0]
            && (uneFaute(m, t) || (m.length > t.length && uneFaute(m.slice(0, t.length), t))));
        return proche ? 1 : 0;
    }
    // Rang de chaque texte pour la recherche `q` (0 = écarté, plus grand =
    // mieux). Seule la meilleure qualité trouvée est gardée : « riz » ne montre
    // pas « chorizo » s'il existe un riz, et une faute n'est tolérée que si
    // l'orthographe exacte ne donne rien. Le nom passe avant les ingrédients.
    function classer(ixs, q) {
        const termes = mots(q);
        if (!termes.length) return ixs.map(() => 1);
        const notes = ixs.map(ix => Math.min(...termes.map(t => qualite(ix, t))));
        const meilleure = Math.max(0, ...notes);
        return ixs.map((ix, i) => {
            if (!notes[i] || notes[i] < meilleure) return 0;
            return 1 + termes.filter(t => (' ' + ix.nom).includes(' ' + t)).length * 2
                + (ix.nom.startsWith(termes[0]) ? 1 : 0);
        });
    }
    // Éléments retenus, les plus pertinents d'abord (ordre d'origine sinon).
    function filtrer(items, q, nom, autres) {
        if (!mots(q).length) return items.slice();
        const rangs = classer(items.map(it => index(nom(it), autres ? autres(it) : '')), q);
        return items.map((it, i) => [it, rangs[i]]).filter(x => x[1]).sort((x, y) => y[1] - x[1]).map(x => x[0]);
    }
    const Recherche = {normaliser, mots, index, classer, filtrer};
    root.Recherche = Recherche;
    if (typeof module !== 'undefined' && module.exports) module.exports = Recherche;
})(typeof window !== 'undefined' ? window : globalThis);
