// Propositions de repas des cases vides : moteur commun au constructeur et à la
// page planning. Rien n'est enregistré ici : le serveur calcule, la page affiche.
// À charger après common.js et recette-apercu.js.
(function () {
    'use strict';
    const { esc, postJson } = window.Common;

    // `corps()` : {planning_id} ou {week_start, nb_jours, meals}, null = rien à
    // demander ; `rendu()` : appelé à chaque réponse ; `depart` : {affichees,
    // vues} d'avant un rechargement.
    function moteur({ corps, rendu, depart }) {
        let props = {}, soupe = null, numero = 0, minuteur = null, derniere = '';
        let affichees = (depart && depart.affichees) || {};
        const vues = (depart && depart.vues) || {};      // {clé: [plats refusés par « Autre »]}

        async function envoyer() {
            const c = corps();
            const cle = JSON.stringify([c, vues]);
            if (!c || cle === derniere) return;
            derniere = cle;
            const n = ++numero;
            let d;
            try { d = await postJson('/api/propositions', { ...c, affichees, vues }); } catch (e) { d = {}; }
            if (n !== numero) return;                    // une demande plus récente est partie
            if (!d.propositions) derniere = '';          // hors ligne : on retentera
            props = d.propositions || {};
            soupe = d.soupe || soupe;
            affichees = Object.fromEntries(Object.entries(props).map(([k, p]) => [k, p.id]));
            Object.entries(props).forEach(([k, p]) => { if (p.tour) vues[k] = []; });   // toutes vues : on repart
            rendu();
        }
        const demander = delai => { clearTimeout(minuteur); minuteur = setTimeout(envoyer, delai); };
        return {
            props: () => props,
            soupe: () => soupe,
            demander,
            memoire: () => ({ affichees, vues }),
            // « Autre » : la proposition suivante pour cette case seulement.
            autre(cle) {
                if (!props[cle]) return;
                (vues[cle] = vues[cle] || []).push(props[cle].plat);
                delete affichees[cle];
                demander(0);
            },
        };
    }

    const texteHtml = (p, portions) => `💡 <span class="prop-nom">${p.noms.map(n => window.RecetteApercu.lienHtml(n, portions)).join(' · ')}</span>`
        + (p.proteines ? ` <small class="prop-prot">${esc(p.proteines)} par part</small>` : '');

    // Remplit une case vide. Sans proposition : `bouton` (ouvre le sélecteur)
    // seul, avec son libellé d'origine. Avec : la zone `.prop` montre les plats,
    // dont chaque nom ouvre sa recette, et `actes` porte « Garder », « Autre » et
    // `bouton`, devenu « Choisir… ». Mise à jour sur place : le focus reste.
    function remplir(bouton, actes, p, { garder, autre, lie, ou, portions }) {
        if (bouton.dataset.vide === undefined) {
            bouton.dataset.vide = bouton.textContent;
            bouton.dataset.nom = bouton.getAttribute('aria-label') || '';
        }
        let zone = actes.parentNode.querySelector('.prop');
        actes.hidden = !p;
        if (!p) {
            zone?.remove();
            if (bouton.parentNode === actes) deplacer(bouton, () => actes.before(bouton));
            bouton.textContent = bouton.dataset.vide;
            if (bouton.dataset.nom) bouton.setAttribute('aria-label', bouton.dataset.nom);
            else bouton.removeAttribute('aria-label');
            return;
        }
        if (!zone) {
            zone = document.createElement('div');
            zone.className = 'prop';
            actes.before(zone);
        }
        const html = texteHtml(p, portions);
        if (zone.contenu !== html) zone.innerHTML = zone.contenu = html;
        zone.dataset.idee = p.id;
        if (!actes.querySelector('.prop-garder')) {
            const b = (classe, clic) => {
                const x = document.createElement('button');
                x.type = 'button';
                x.className = classe;
                x.addEventListener('click', clic);
                actes.appendChild(x);
                return x;
            };
            b('prop-garder', garder);
            b('prop-autre', autre).textContent = '↻ Autre';
        }
        if (bouton.parentNode !== actes) deplacer(bouton, () => actes.append(bouton));
        bouton.textContent = 'Choisir…';
        bouton.setAttribute('aria-label', `Choisir un autre repas ${ou}`);
        const ok = actes.querySelector('.prop-garder');
        actes.dataset.lie = lie ? '1' : '';
        ok.textContent = lie ? '✓ Garder les deux' : '✓ Garder';
        ok.title = lie ? 'Garde aussi le repas dont ce sont les restes' : '';
        ok.setAttribute('aria-label', `${lie ? 'Garder les deux repas' : 'Garder'} ${ou} : ${p.texte}`);
        actes.querySelector('.prop-autre').setAttribute('aria-label', `Autre proposition ${ou}`);
    }
    // Déplacer un bouton dans la page lui fait perdre le focus : on le lui rend.
    function deplacer(bouton, geste) {
        const actif = document.activeElement === bouton;
        geste();
        if (actif) bouton.focus({ preventScroll: true });
    }

    // Ligne au-dessus de la semaine : nombre de propositions, « Tout garder »,
    // puis « Annuler » après coup.
    function barre(el, n, gardes, { tout, annuler }) {
        el.hidden = !n && !gardes;
        if (el.hidden) return;
        const s = k => (k > 1 ? 's' : '');
        el.innerHTML = `<span class="prop-barre-t">${gardes ? `✓ ${gardes} repas gardé${s(gardes)}` : `💡 ${n} idée${s(n)}`}</span>`
            + (gardes ? '<button type="button" class="btn btn-sm btn-quiet" data-prop="annuler">↶ Annuler</button>' : '')
            + (n ? `<button type="button" class="btn btn-sm btn-secondary" data-prop="tout">✓ Tout garder${gardes ? ` (${n})` : ''}</button>` : '')
            + '<a class="prop-hab" href="/habitudes" title="Mes habitudes" aria-label="Mes habitudes">⚙️ Habitudes</a>';
        el.querySelector('[data-prop="tout"]')?.addEventListener('click', tout);
        el.querySelector('[data-prop="annuler"]')?.addEventListener('click', annuler);
    }

    window.Propositions = { moteur, remplir, barre };
})();
