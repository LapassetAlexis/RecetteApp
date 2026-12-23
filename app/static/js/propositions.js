// Propositions de repas des cases vides : moteur commun au constructeur et à la
// page planning. Rien n'est enregistré ici : le serveur calcule, la page affiche.
// À charger après common.js.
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

    const texteHtml = p => `💡 <span class="prop-nom">${esc(p.texte)}</span>`
        + (p.proteines ? ` <small class="prop-prot">${esc(p.proteines)} par part</small>` : '');

    // Remplit une case vide : `bouton` (ouvre toujours le sélecteur) montre la
    // proposition, `actes` porte « Garder » et « Autre ». Sans proposition, la
    // case reprend son libellé d'origine. Mise à jour sur place : le focus reste.
    function remplir(bouton, actes, p, { garder, autre, lie, ou }) {
        if (bouton.dataset.vide === undefined) {
            bouton.dataset.vide = bouton.textContent;
            bouton.dataset.nom = bouton.getAttribute('aria-label') || '';
        }
        bouton.classList.toggle('prop', !!p);
        actes.hidden = !p;
        if (!p) {
            bouton.textContent = bouton.dataset.vide;
            if (bouton.dataset.nom) bouton.setAttribute('aria-label', bouton.dataset.nom);
            else bouton.removeAttribute('aria-label');
            return;
        }
        bouton.innerHTML = texteHtml(p);
        bouton.setAttribute('aria-label', `${bouton.dataset.nom || 'Choisir un repas'}. Proposition : ${p.texte}`);
        if (!actes.childElementCount) {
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
        const [ok, non] = actes.children;
        ok.textContent = lie ? '✓ Garder les deux' : '✓ Garder';
        ok.title = lie ? 'Garde aussi le repas dont ce sont les restes' : '';
        ok.setAttribute('aria-label', `${lie ? 'Garder les deux repas' : 'Garder'} ${ou} : ${p.texte}`);
        non.setAttribute('aria-label', `Autre proposition ${ou}`);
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
