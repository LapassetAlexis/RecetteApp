// Détail d'une recette ouvert par-dessus la page, sans la quitter : la grille
// en cours reste telle quelle dessous. ✕, Échap, le fond et le bouton Retour
// (du téléphone ou du navigateur) le ferment. Contenu : /recette/<id>/apercu.
// API : window.RecetteApercu = {lienHtml(item, portions)} ; tout lien `.ap-lien`
// de la page ouvre sa recette.
// À charger après common.js et recette-portions.js.
(function () {
    'use strict';
    const {esc, modal, sessionExpired} = window.Common;

    // Nom d'un plat : lien vers sa recette, ou simple texte sans fiche. Ctrl-clic
    // ouvre la fiche entière dans un onglet, comme tout lien.
    function lienHtml({notion_id: id, nom}, portions) {
        if (!id) return esc(nom);
        const url = `/recette/${encodeURIComponent(id)}${portions > 0 ? `?portions=${portions}` : ''}`;
        return `<a class="ap-lien" href="${esc(url)}" target="_blank" rel="noopener" aria-haspopup="dialog" title="Voir la recette">${esc(nom)}</a>`;
    }

    let feuille = null, handle = null, requete = null, parRetour = false;
    const $ = s => feuille.querySelector(s);

    function creer() {
        feuille = document.createElement('div');
        feuille.className = 'sheet ap-sheet';
        feuille.id = 'recette-apercu';
        feuille.hidden = true;
        feuille.setAttribute('role', 'dialog');
        feuille.setAttribute('aria-modal', 'true');
        feuille.setAttribute('aria-labelledby', 'ap-t');
        feuille.innerHTML = `<div class="sheet-bg"></div>
            <div class="sheet-box">
            <div class="sheet-h"><h2 id="ap-t"></h2><button type="button" class="btn btn-icon ap-x" aria-label="Fermer">✕</button></div>
            <div class="ap-corps" tabindex="0" role="region" aria-labelledby="ap-t"></div>
            <div class="ap-acts" hidden><button type="button" class="btn btn-secondary ap-autre">↻ Autre idée</button>
            <button type="button" class="btn btn-primary ap-garder"></button></div></div>`;
        document.body.appendChild(feuille);
        $('.sheet-bg').addEventListener('click', () => handle?.close());
        $('.ap-x').addEventListener('click', () => handle?.close());
    }

    async function charger(url) {
        const corps = $('.ap-corps');
        requete?.abort();
        const demande = requete = new AbortController();
        corps.innerHTML = '<p class="ap-etat" role="status">⏳ Chargement de la recette…</p>';
        let html = '', erreur = '';
        try {
            const r = await fetch(url.pathname + '/apercu' + url.search, {signal: demande.signal});
            if (r.redirected && new URL(r.url).pathname === '/login') { sessionExpired(); return; }
            if (r.ok) html = await r.text();
            else erreur = r.status === 404 ? 'Cette recette n\'existe plus.' : 'La recette n\'a pas pu être lue.';
        } catch (e) { erreur = 'Pas de réseau : la recette n\'a pas pu être lue.'; }
        if (demande !== requete || demande.signal.aborted) return;       // fermé, ou une autre recette ouverte
        if (erreur) {
            corps.innerHTML = `<div class="ap-etat" role="alert"><p>${erreur}</p><button type="button" class="btn btn-secondary">Réessayer</button></div>`;
            corps.querySelector('button').addEventListener('click', () => { $('.ap-x').focus(); charger(url); });
            return;
        }
        corps.innerHTML = html + `<p class="ap-fiche"><a href="${esc(url.pathname + url.search)}" target="_blank" rel="noopener">Ouvrir la fiche complète dans un nouvel onglet</a></p>`;
        const d = corps.querySelector('.detail');
        $('#ap-t').textContent = d.dataset.nom;
        window.RecettePortions.brancher(d, {base: Number(d.dataset.base), portions: Number(d.dataset.portions)});
    }

    // Idée de repas : « Garder » et « Autre » valent ceux de sa case.
    function actions(zone) {
        const acts = $('.ap-acts');
        acts.hidden = !zone;
        if (!zone) return;
        const idee = zone.dataset.idee, boutons = zone.parentNode.querySelector('.prop-acts');
        $('.ap-garder').textContent = boutons.dataset.lie ? '✓ Garder les deux repas' : '✓ Garder ce repas';
        const relayer = classe => () => {
            const bouton = boutons.querySelector(classe);
            // Une fois l'entrée d'historique retirée : « Garder » peut recharger la page.
            window.addEventListener('popstate', () => {
                if (!zone.isConnected || zone.dataset.idee !== idee) { window.toast('L\'idée a changé entre-temps : regarde la nouvelle', 'info'); return; }
                bouton.focus({preventScroll: true});
                bouton.click();
            }, {once: true});
            handle.close();
        };
        $('.ap-garder').onclick = relayer('.prop-garder');
        $('.ap-autre').onclick = relayer('.prop-autre');
    }

    function ouvrir(lien) {
        if (handle) return;
        if (!feuille) creer();
        $('#ap-t').textContent = lien.textContent;
        actions(lien.closest('.prop'));
        lien.focus({preventScroll: true});      // Safari ne donne pas le focus au clic : il y reviendra
        handle = modal(feuille, {
            initialFocus: '.ap-x',
            onClose: () => {
                handle = null;
                feuille.hidden = true;
                requete?.abort();
                if (!parRetour && history.state?.apercu) history.back();
            },
        });
        // Une entrée d'historique de plus : « Retour » ferme le détail, pas la page.
        history.pushState({...history.state, apercu: true}, '');
        charger(new URL(lien.href));
        $('.ap-corps').scrollTop = 0;
    }
    window.addEventListener('popstate', () => {
        if (!handle || history.state?.apercu) return;
        parRetour = true;
        handle.close();
        parRetour = false;
    });
    document.addEventListener('click', e => {
        const lien = e.target.closest('a.ap-lien');
        if (!lien || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button) return;
        e.preventDefault();
        ouvrir(lien);
    });

    window.RecetteApercu = {lienHtml};
})();
