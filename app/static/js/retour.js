// Lien « ← » d'une fiche recette : ramène à la page d'où l'on vient (notée par
// base.html dans sessionStorage), avec ses filtres et son défilement.
(function () {
    'use strict';
    const a = document.getElementById('detail-back');
    let r = null, de = '';
    try { r = JSON.parse(sessionStorage.getItem('retour')); } catch (e) { r = null; }
    try { const u = new URL(document.referrer); de = u.origin === location.origin ? u.pathname : ''; } catch (e) { de = ''; }
    const fiche = /^\/recette\/[^/]+$/.test(de) && de !== location.pathname;
    if (r && /^\/(?!\/)/.test(r.url)) { a.href = r.url; a.textContent = '← ' + r.nom; }
    if (fiche) { a.href = de; a.textContent = '← Recette précédente'; }
    if (history.length > 1 && de === new URL(a.href, location.href).pathname) {
        a.addEventListener('click', e => {
            if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
            e.preventDefault();
            history.back();
        });
    }
})();
