// Minuteurs de cuisine, communs à toute l'application : lancés depuis une
// étape, ils continuent quand on change de recette ou de page, et plusieurs
// recettes les partagent. Rangés dans localStorage ({id, label, recette, nom,
// url, end, done, rang}), affichés par `afficher(zone, …)` :
// - mode cuisine : dans l'en-tête ;
// - autres pages : bandeau en haut (gabarit base.html).
(function (root) {
    'use strict';
    const CLE = 'minuteurs';
    const VIEUX = 12 * 3600 * 1000;               // oublié depuis 12 h : retiré
    const SONNE_TOUS = 5000, SONNE_PENDANT = 60000;

    // Affichage du décompte : 1200 → « 20:00 » ; 5400 → « 1:30:00 ».
    function formatClock(seconds) {
        const t = Math.max(0, Math.ceil(seconds));
        const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60;
        const mm = String(m).padStart(2, '0'), ss = String(sec).padStart(2, '0');
        return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
    }
    const Minuteurs = {formatClock};
    root.Minuteurs = Minuteurs;
    if (typeof module !== 'undefined' && module.exports) module.exports = Minuteurs;
    if (typeof document === 'undefined') return;

    let memoire = [];                             // repli si le stockage est refusé
    function lire() {
        try { memoire = JSON.parse(localStorage.getItem(CLE)) || []; } catch (e) { /* mémoire seule */ }
        if (!Array.isArray(memoire)) memoire = [];
        return memoire.filter(t => t && t.id && Date.now() - t.end < VIEUX);
    }
    function ecrire(liste) {
        memoire = liste;
        try {
            if (liste.length) localStorage.setItem(CLE, JSON.stringify(liste));
            else localStorage.removeItem(CLE);
        } catch (e) { /* mémoire seule */ }
    }

    // ── Son et vibreur ──
    // Le contexte audio doit naître d'un geste (sinon le navigateur le bloque).
    let audio = null;
    function debloquerSon() {
        if (audio) return;
        const AC = root.AudioContext || root.webkitAudioContext;
        if (!AC) return;
        try { audio = new AC(); } catch (e) { audio = null; }
    }
    function sonner() {
        if (audio) {
            try {
                if (audio.state === 'suspended') audio.resume().catch(() => {});
                const t0 = audio.currentTime;
                for (let k = 0; k < 3; k++) {
                    const osc = audio.createOscillator(), gain = audio.createGain();
                    osc.type = 'sine'; osc.frequency.value = 880;
                    gain.gain.setValueAtTime(0.0001, t0 + k * 0.4);
                    gain.gain.exponentialRampToValueAtTime(0.4, t0 + k * 0.4 + 0.02);
                    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + k * 0.4 + 0.3);
                    osc.connect(gain).connect(audio.destination);
                    osc.start(t0 + k * 0.4); osc.stop(t0 + k * 0.4 + 0.32);
                }
            } catch (e) { /* son indisponible */ }
        }
        const ua = navigator.userActivation;
        if (typeof navigator.vibrate === 'function' && (!ua || ua.hasBeenActive)) {
            try { navigator.vibrate([400, 200, 400, 200, 400]); } catch (e) { /* pas de vibreur */ }
        }
    }

    // ── Affichage ──
    let zone = null, ici = '', ticker = null, surChangement = null;
    // Le nom de la recette n'est dit que hors de cette recette.
    const titre = t => (t.recette && t.recette === ici ? t.label : `${t.nom || 'Recette'} · ${t.label}`);
    function rendre() {
        const liste = lire();
        if (zone) {
            zone.hidden = !liste.length;
            zone.replaceChildren(...liste.map(t => {
                const el = document.createElement('div');
                el.className = 'ck-timer';
                el.dataset.id = t.id;
                el.setAttribute('role', 'timer');
                const l = document.createElement(t.url && t.recette !== ici ? 'a' : 'span');
                l.className = 'ck-timer-l';
                l.textContent = titre(t);
                if (l.tagName === 'A') l.href = t.url;
                const c = document.createElement('span');
                c.className = 'ck-timer-c';
                const x = document.createElement('button');
                x.type = 'button';
                x.className = 'ck-timer-x';
                x.textContent = '✕';
                x.setAttribute('aria-label', 'Arrêter le minuteur ' + t.label);
                x.addEventListener('click', () => { ecrire(lire().filter(y => y.id !== t.id)); rendre(); });
                el.append(l, c, x);
                return el;
            }));
        }
        if (surChangement) surChangement(liste.length);
        battre();
    }
    function battre() {
        const liste = lire(), now = Date.now();
        let change = false;
        for (const t of liste) {
            const reste = (t.end - now) / 1000;
            if (reste <= 0 && !t.done) { t.done = true; t.rang = 0; change = true; }
            if (t.done && now - t.end < SONNE_PENDANT && now - (t.rang || 0) >= SONNE_TOUS) {
                t.rang = now; change = true; sonner();
            }
            const el = zone && zone.querySelector(`.ck-timer[data-id="${CSS.escape(t.id)}"]`);
            if (!el) continue;
            el.classList.toggle('done', !!t.done);
            el.querySelector('.ck-timer-c').textContent = t.done ? 'Terminé !' : formatClock(reste);
            const x = el.querySelector('.ck-timer-x');
            if (t.done && x.textContent !== 'OK') x.textContent = 'OK';
        }
        if (change) ecrire(liste);
        if (liste.length && !ticker) ticker = setInterval(battre, 250);
        if (!liste.length && ticker) { clearInterval(ticker); ticker = null; }
    }

    // `recette` : id de la recette affichée ('' ailleurs) ; `change(n)` : appelé
    // quand le nombre de minuteurs change.
    Minuteurs.afficher = function (el, {recette = '', change = null} = {}) {
        zone = el; ici = recette; surChangement = change;
        rendre();
    };
    Minuteurs.lancer = function (seconds, label, {recette = '', nom = '', url = ''} = {}) {
        debloquerSon();
        const id = String(Date.now()) + Math.random().toString(36).slice(2, 6);
        ecrire([...lire(), {id, label, recette, nom, url, end: Date.now() + seconds * 1000, done: false}]);
        rendre();
    };
    // Minuteurs déjà lancés : le son se débloque au premier geste sur la page.
    document.addEventListener('pointerdown', () => { if (lire().length) debloquerSon(); }, {passive: true});
    // Autre onglet, ou page ressortie du cache du navigateur.
    root.addEventListener('storage', e => { if (e.key === CLE) rendre(); });
    root.addEventListener('pageshow', e => { if (e.persisted) rendre(); });
})(typeof window !== 'undefined' ? window : globalThis);
