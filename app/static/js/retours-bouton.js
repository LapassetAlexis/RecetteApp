// « Faire un retour » (retours.js) : dans la barre du haut sur ordinateur, en
// bulle au-dessus de ce qui est collé en bas sur mobile.
(function () {
    const BAS = ['.tabbar', '.build-actions', '.detail-actions', '.actionbar', '.rf-actions', '.cu-barre-action', '.bulk'];
    const large = matchMedia('(min-width:768px)');
    const r = window.Retours.installer({
        version: document.currentScript.dataset.version,
        ecran: () => document.title.replace(/ — Tristabeau$/, ''),
        ancre: () => (large.matches ? document.querySelector('.nav-links') : null),
        obstacles: BAS,
        bibliotheque: '/static/js/vendor/html-to-image-1.11.13.js',
    });
    large.addEventListener('change', () => {
        document.querySelectorAll('.fb-inbar').forEach(b => b.remove());
        r.synchroniser();
    });
    // Une barre du bas apparaît ou change de taille : la bulle suit.
    const suivi = new ResizeObserver(() => r.synchroniser());
    document.querySelectorAll(BAS.join()).forEach(el => suivi.observe(el));
})();
