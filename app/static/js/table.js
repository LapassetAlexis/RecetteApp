// Écrans de la 2.0. Tout passe par des attributs, posés dans les gabarits :
//   data-post="/api/…" data-corps='{…}'  envoie, puis remet la page à jour sans la recharger ;
//   data-form / data-personnes           même chose depuis un formulaire ;
//   data-feuille="/repas/…/fiche"        ouvre un fragment dans la feuille (dialog) ;
//   data-feuille-locale="#id"            ouvre un <template> de la page ;
//   data-plier="id"                      au téléphone, montre ou cache le détail de ce bloc ;
//   data-rester (la feuille reste, à jour), data-fermer, data-aller="/adresse".
// Réponse : {message, annuler?, aller?} ou {error}. Les envois partent l'un
// après l'autre : deux appuis rapides ne se marchent pas dessus.
(function () {
    'use strict';
    const {postJson, sessionExpired, copyText} = window.Common;
    const ecran = document.getElementById('ecran');
    const feuille = document.getElementById('feuille');
    const contenu = document.getElementById('feuille-c');
    if (!ecran || !feuille) return;
    let feuilleUrl = '', file = Promise.resolve(), attente = 0;

    // Un mot à montrer sur la page suivante.
    const MOT = 'mot';
    function direPlusTard(texte) { try { sessionStorage.setItem(MOT, texte); } catch (e) { /* tant pis */ } }
    try {
        const m = sessionStorage.getItem(MOT);
        sessionStorage.removeItem(MOT);
        if (m) window.toast(m, 'info');
    } catch (e) { /* sans mémoire */ }

    async function lire(url) {
        const r = await fetch(url, {headers: {Accept: 'text/html'}, cache: 'no-store'});
        if (r.redirected && new URL(r.url).pathname === '/login') { sessionExpired(); return new Promise(() => {}); }
        if (!r.ok) throw new Error(String(r.status));
        return r.text();
    }

    // Ce que la personne était en train de faire : champ rempli, volet ouvert, focus.
    function garder(racine) {
        const champs = [...racine.querySelectorAll('input[id], select[id]')]
            .filter(c => c.type !== 'checkbox' && c.value !== (c.defaultValue ?? c.value)).map(c => [c.id, c.value]);
        const volets = [...racine.querySelectorAll('details[id]')].map(d => [d.id, d.open]);
        const plis = [...racine.querySelectorAll('[data-plier]')].map(b => [b.id, b.getAttribute('aria-expanded') === 'true']);
        const actif = racine.contains(document.activeElement) ? document.activeElement.id : '';
        return () => {
            champs.forEach(([id, v]) => { const c = document.getElementById(id); if (c) c.value = v; });
            volets.forEach(([id, o]) => { const d = document.getElementById(id); if (d && !d.hidden) d.open = o; });
            plis.forEach(([id, o]) => { const b = document.getElementById(id); if (b) plier(b, o); });
            const a = actif && document.getElementById(actif);
            if (a) a.focus({preventScroll: true});
        };
    }
    function plier(b, ouvert) {
        b.setAttribute('aria-expanded', String(ouvert));
        document.getElementById(b.dataset.plier).classList.toggle('replie', !ouvert);
    }
    ecran.addEventListener('click', e => {
        const b = e.target.closest('[data-plier]');
        if (b) plier(b, b.getAttribute('aria-expanded') !== 'true');
    });
    async function rafraichir() {
        const doc = new DOMParser().parseFromString(await lire(location.href), 'text/html');
        const neuf = doc.getElementById('ecran');
        if (!neuf) { location.reload(); return; }
        const remettre = garder(ecran), enPlace = window.CoursesListe?.enPlace();
        ecran.innerHTML = neuf.innerHTML;
        remettre();
        montrerChoisis();
        window.CoursesListe?.relire(enPlace);
    }

    // ── Plats cochés, à changer ensemble ────────────────────────────────
    const choisis = new Set(), barre = document.getElementById('choisis');
    function montrerChoisis() {
        if (!barre) return;                 // page sans repas (une recette)
        const cases = [...ecran.querySelectorAll('[data-choix]')];
        [...choisis].filter(c => !cases.some(x => x.dataset.choix === c)).forEach(c => choisis.delete(c));
        cases.forEach(x => {
            x.checked = choisis.has(x.dataset.choix);
            x.closest('[data-repas]').classList.toggle('coche-oui', x.checked);
        });
        barre.hidden = !choisis.size;
        document.getElementById('changer-choisis').textContent =
            choisis.size > 1 ? `Changer les ${choisis.size} plats` : 'Changer ce plat';
    }
    ecran.addEventListener('change', e => {
        const c = e.target.dataset?.choix;
        if (!c) return;
        if (e.target.checked) choisis.add(c); else choisis.delete(c);
        montrerChoisis();
    });
    document.getElementById('vider-choisis')?.addEventListener('click', () => { choisis.clear(); montrerChoisis(); });
    document.getElementById('changer-choisis')?.addEventListener('click', e => {
        const {du, nb} = ecran.querySelector('main').dataset;
        const cles = [...choisis];
        if (!cles.length || attente) return;
        choisis.clear();
        envoyer('/api/repas/changer', du ? {cles, du, nb} : {cles}, e.currentTarget);
        barre.hidden = true;
    });

    // ── Feuille ─────────────────────────────────────────────────────────
    async function remplirFeuille(url) {
        const html = await lire(url);
        const remettre = garder(contenu);
        contenu.innerHTML = html;
        feuilleUrl = url;
        if (feuille.open) { remettre(); return; }
        montrer();
    }
    // Les messages suivent : une feuille ouverte couvre tout le reste de la page.
    const messages = document.getElementById('toast-zone');
    function montrer() {
        feuille.append(messages);
        feuille.showModal();
        feuille.scrollTop = 0;
    }
    function fermer() { if (feuille.open) feuille.close(); }
    feuille.addEventListener('close', () => { document.body.append(messages); contenu.textContent = ''; feuilleUrl = ''; });
    feuille.addEventListener('click', e => { if (e.target === feuille) fermer(); });

    // ── Envois ──────────────────────────────────────────────────────────
    function annuler(jeton) { envoyer('/api/annuler', {jeton}, document.createElement('button')); }
    function remettre(el, corps) {
        const nb = el.closest('.compteur')?.querySelector('output');
        if (nb) nb.textContent = Math.max(0, Number(nb.textContent) - corps.plus);
    }
    function envoyer(url, corps, el) {
        const {rester, fermer: ferme, aller} = {rester: el.hasAttribute('data-rester'),
            fermer: el.hasAttribute('data-fermer'), aller: el.dataset.aller};
        attente++;
        ecran.dataset.etat = 'attente';
        el.setAttribute('aria-busy', 'true');
        if (aller) window.navStart?.();
        file = file.then(async () => {
            let d;
            try {
                d = await postJson(url, corps);
            } catch (e) {
                window.toast("Pas de réseau : rien n'a changé.", 'error');
                remettre(el, corps);
                return;
            }
            if (d.error) { window.toast(d.error, 'error'); remettre(el, corps); return; }
            const cible = d.aller || aller;
            if (cible) {
                if (d.message) direPlusTard(d.message);
                location.href = cible;
                return;
            }
            if (el.matches('form')) el.reset();
            if (ferme) fermer();
            if (d.message) {
                window.toast(d.message, 'info', d.annuler ? {label: 'Annuler', onClick: () => annuler(d.annuler)} : null);
            }
            // Le dernier envoi de la file met tout à jour, une seule fois.
            if (attente > 1) return;
            try {
                await Promise.all([rafraichir(), rester && feuille.open && feuilleUrl ? remplirFeuille(feuilleUrl) : null]);
            } catch (e) { location.reload(); }
        }).catch(e => { console.warn(e); }).finally(() => {
            attente--;
            el.removeAttribute('aria-busy');
            document.getElementById('nav-progress')?.classList.remove('active');
            if (!attente) ecran.dataset.etat = 'pret';
        });
    }

    async function partager(btn) {
        const d = await postJson(btn.dataset.partager, {});
        if (d.error) { window.toast(d.error, 'error'); return; }
        const url = location.origin + d.url;
        if (navigator.share && window.isSecureContext) {
            try { await navigator.share({title: 'Liste de courses', url}); await rafraichir(); return; } catch (e) {
                if (e && e.name === 'AbortError') return;
            }
        }
        const ok = await copyText(url);
        window.toast(ok ? 'Lien copié : il montre cette liste et permet de cocher.' : url, 'info');
        await rafraichir();
    }

    document.addEventListener('click', e => {
        const b = e.target.closest('[data-post], [data-feuille], [data-feuille-locale], [data-ferme], [data-partager]');
        if (!b || b.disabled || b.matches('form')) return;
        if (b.hasAttribute('data-ferme')) { fermer(); return; }
        if (b.dataset.partager) { partager(b).catch(() => window.toast('Pas de réseau.', 'error')); return; }
        if (b.dataset.feuilleLocale) {
            contenu.replaceChildren(document.querySelector(b.dataset.feuilleLocale).content.cloneNode(true));
            montrer();
            return;
        }
        if (b.dataset.feuille) {
            remplirFeuille(b.dataset.feuille).catch(() => window.toast("Impossible d'ouvrir, réessaie.", 'error'));
            return;
        }
        const nb = b.parentElement.matches('.compteur') && b.parentElement.querySelector('output');
        if (!nb && b.getAttribute('aria-busy') === 'true') return;
        const corps = JSON.parse(b.dataset.corps || '{}');
        // Le chiffre suit le doigt ; chaque appui compte, et la page relue le confirme.
        if (nb) nb.textContent = Math.max(0, Number(nb.textContent) + corps.plus);
        envoyer(b.dataset.post, corps, b);
    });

    document.addEventListener('submit', e => {
        const f = e.target;
        if (!f.dataset.form && !f.dataset.personnes) return;
        e.preventDefault();
        if (f.dataset.personnes) {
            const personnes = [...f.querySelectorAll('input[name=nom]')].map(i => ({
                id: i.dataset.id, nom: i.value, portion: i.parentElement.querySelector('select')?.value}));
            envoyer(f.dataset.personnes, {personnes}, f);
            return;
        }
        const corps = JSON.parse(f.dataset.fixe || '{}');
        [...f.elements].filter(c => c.name).forEach(c => { corps[c.name] = c.type === 'checkbox' ? c.checked : c.value; });
        envoyer(f.dataset.form, corps, f);
    }, true);

    // ── Recherche dans « Choisir un plat » (mêmes règles que le livre) ──
    document.addEventListener('input', e => {
        const champ = e.target.closest('[data-cherche]');
        if (!champ) return;
        const liste = document.querySelector(champ.dataset.cherche);
        const lignes = [...liste.children];
        const rangs = window.Recherche.classer(
            lignes.map(l => window.Recherche.index(l.dataset.nom, l.dataset.ings)), champ.value.trim());
        lignes.forEach((l, i) => { l.hidden = !rangs[i]; l.style.order = String(-rangs[i]); });
        document.getElementById('plats-rien').hidden = rangs.some(Boolean);
    });

    // Retour sur la page (autre onglet, autre téléphone entre-temps) : à jour.
    let quitte = 0;
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'hidden') { quitte = Date.now(); return; }
        if (quitte && Date.now() - quitte > 60000 && !feuille.open && !attente) rafraichir().catch(() => {});
    });
    // Un plat glissé sur un autre repas (cf. glisser.js).
    document.addEventListener('repas:deplacer', e => {
        const {de, vers, el} = e.detail;
        envoyer(`/api/repas/${de}/echanger`, {avec: vers}, el);
    });
    document.addEventListener('repas:etirer', e => {
        const {de, vers, el} = e.detail;
        envoyer(`/api/repas/${de}/etirer`, {vers}, el);
    });
    montrerChoisis();
    window.Table = {rafraichir};
})();
