// Déplacer un plat à la main : on le glisse sur un autre repas. À la souris, dès
// qu'elle bouge ; au doigt, après un appui long, pour ne pas gêner le défilement.
//   data-glisse  repas dont le plat se déplace ;  data-depot  repas qui peut le recevoir.
//   data-etire   poignée : tirée sur un des repas listés, le plat s'y mange aussi.
// Au clavier, le même geste est dans la feuille du repas (« Déplacer ou échanger », « Le manger aussi »).
// Lâché au bon endroit, envoie l'évènement « repas:deplacer » ou « repas:etirer » (cf. table.js).
(function () {
    'use strict';
    const APPUI = 350, SEUIL = 6, BORD = 70;
    let g = null;       // {source, x, y, dx, dy, id, doigt, fantome, cible, minuteur, defile}

    function commencer() {
        const r = g.source.getBoundingClientRect();
        g.dx = g.x - r.left;
        g.dy = g.y - r.top;
        g.fantome = g.source.cloneNode(true);
        g.fantome.querySelectorAll('[id]').forEach(e => e.removeAttribute('id'));
        g.fantome.removeAttribute('data-repas');
        g.fantome.classList.add('fantome');
        g.fantome.setAttribute('aria-hidden', 'true');
        g.fantome.style.width = `${r.width}px`;
        document.body.append(g.fantome);
        document.body.classList.add('glisse');
        if (g.etire) {
            document.querySelectorAll('[data-repas]').forEach(r => r.classList.toggle('possible', g.etire.includes(r.dataset.repas)));
        } else g.source.classList.add('partant');
        if (g.doigt) navigator.vibrate?.(15);
        const pas = () => {
            if (!g?.fantome) return;
            const v = g.y < BORD ? g.y - BORD : g.y > innerHeight - BORD ? g.y - innerHeight + BORD : 0;
            if (v) { scrollBy(0, v / 5); viser(); }
            g.defile = requestAnimationFrame(pas);
        };
        pas();
        bouger();
    }
    function viser() {
        const sous = document.elementFromPoint(g.x, g.y)?.closest(g.etire ? '.possible' : '[data-depot]');
        const cible = sous && sous.dataset.repas !== g.source.dataset.repas ? sous : null;
        if (cible === g.cible) return;
        g.cible?.classList.remove('accueil');
        cible?.classList.add('accueil');
        g.cible = cible;
    }
    function bouger() {
        g.fantome.style.transform = `translate(${g.x - g.dx}px, ${g.y - g.dy}px) rotate(1.5deg)`;
        viser();
    }
    function finir(poser) {
        if (!g) return;
        const {source, cible, fantome, minuteur, defile, etire} = g;
        clearTimeout(minuteur);
        cancelAnimationFrame(defile);
        g = null;
        if (!fantome) return;
        fantome.remove();
        document.body.classList.remove('glisse');
        source.classList.remove('partant');
        document.querySelectorAll('.possible').forEach(r => r.classList.remove('possible'));
        cible?.classList.remove('accueil');
        // Le « clic » qui suit le lâcher n'ouvre pas la fiche du plat.
        const avaler = e => { e.preventDefault(); e.stopPropagation(); };
        window.addEventListener('click', avaler, {capture: true, once: true});
        setTimeout(() => window.removeEventListener('click', avaler, {capture: true}), 60);
        if (poser && cible) {
            document.dispatchEvent(new CustomEvent(etire ? 'repas:etirer' : 'repas:deplacer',
                {detail: {de: source.dataset.repas, vers: cible.dataset.repas, el: source}}));
        }
    }

    document.addEventListener('pointerdown', e => {
        const source = e.target.closest('[data-glisse]');
        if (g) { finir(false); return; }
        if (!source || e.button || !e.isPrimary || e.target.closest('button:not(.nom, .poignee), a, label, input, select')) return;
        g = {source, x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, id: e.pointerId,
            doigt: e.pointerType !== 'mouse', etire: e.target.closest('[data-etire]')?.dataset.etire.split(' ')};
        if (g.doigt && !g.etire) g.minuteur = setTimeout(commencer, APPUI);
    });
    document.addEventListener('pointermove', e => {
        if (!g || e.pointerId !== g.id) return;
        g.x = e.clientX;
        g.y = e.clientY;
        if (g.fantome) { bouger(); return; }
        if (Math.hypot(g.x - g.x0, g.y - g.y0) < SEUIL) return;
        if (g.doigt && !g.etire) finir(false);          // le doigt fait défiler la page
        else commencer();
    });
    document.addEventListener('pointerup', e => { if (g && e.pointerId === g.id) finir(true); });
    document.addEventListener('pointercancel', () => finir(false));
    document.addEventListener('keydown', e => { if (e.key === 'Escape') finir(false); });
    window.addEventListener('blur', () => finir(false));
    // Plat en main : la page ne défile plus sous le doigt, et pas de menu d'appui long.
    document.addEventListener('touchmove', e => { if (g?.fantome) e.preventDefault(); }, {passive: false});
    document.addEventListener('contextmenu', e => { if (g?.doigt) e.preventDefault(); });
    document.addEventListener('dragstart', e => { if (e.target.closest?.('[data-glisse]')) e.preventDefault(); });
})();
