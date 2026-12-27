// Page Courses U : assistant en trois étapes, une seule visible.
//  1 Liste    : saisie (préremplie par « Courses U »), réglages repliés.
//  2 Vérifier : lignes rangées À choisir, Promo, Repris ; candidats en cartes
//               radio ; barre collante « Remplir le panier (n) ».
//  3 Panier   : échecs d'abord, jauge du minimum, « Ouvrir mon panier Courses U ».
// La page ne valide jamais de commande ni de créneau : elle ne fait que
// remplir le panier, après confirmation par la modale de l'app.
(function () {
    'use strict';
    const {esc, requestJson, postJson, confirmModal, menu, pageData} = window.Common;
    const $ = (id) => document.getElementById(id);
    const toast = (m, t) => { if (window.toast) window.toast(m, t); };

    const STATUTS = {
        a_choisir: ['À choisir', 'cu-st-choisir'],
        promo: ['Promo', 'cu-st-promo'],
        repris: ['Repris', 'cu-st-repris'],
    };
    const ORDRE = ['a_choisir', 'promo', 'repris'];
    const VISIBLES = 4;          // cartes candidates visibles avant « Voir les n autres »

    let lignes = [];             // état de l'étape 2
    let filtre = '';             // statut filtré ('' = tous, 'echecs' après un remplissage)
    let resultat = null;         // compte rendu de l'étape 3
    let minimum = null;          // minimum de commande connu (dernier panier lu)
    let enCours = false;         // opération longue en cours

    // ── Formats ─────────────────────────────────────────────────────
    function euros(v) { return typeof v === 'number' ? v.toFixed(2).replace('.', ',') + ' €' : '—'; }
    function unite(per) { return per === 'piece' ? 'pce' : per === 'l' ? 'L' : (per || ''); }
    function parUnite(pu) { return pu && typeof pu.value === 'number' ? `${euros(pu.value)}/${esc(unite(pu.per))}` : ''; }
    // Raison lisible : pas de détail technique (« IA non configurée »).
    function raisonLisible(r) {
        return String(r || '').replace(/\s*\(IA non configurée\)/g, '')
            .replace('Plusieurs candidats : choisis le bon.', 'Plusieurs produits possibles.').trim();
    }

    // Même ordre que le serveur : au kg / L croissant, puis à la pièce, puis sans prix unitaire.
    function rangPrix(c) {
        const pc = c.prix_comparable;
        if (!pc || typeof pc.value !== 'number') return [2, 0];
        return [(pc.per === 'kg' || pc.per === 'l') ? 0 : 1, pc.value];
    }
    function trierParPrix(liste) {
        return liste.map((c, i) => [rangPrix(c), i, c])
            .sort((a, b) => a[0][0] - b[0][0] || a[0][1] - b[0][1] || a[1] - b[1]).map(x => x[2]);
    }

    // ── Étapes ──────────────────────────────────────────────────────
    function etape(n) {
        [1, 2, 3].forEach(k => { $('cu-etape-' + k).hidden = k !== n; });
        document.querySelectorAll('.cu-fil-b').forEach(b => {
            const k = +b.dataset.etape;
            if (k === n) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current');
            b.disabled = k === 2 ? !lignes.length : k === 3 ? !resultat : false;
        });
    }
    document.querySelectorAll('.cu-fil-b').forEach(b => b.addEventListener('click', () => {
        if (b.disabled) return;
        if (+b.dataset.etape === 2 && filtre === 'echecs') filtre = '';
        etape(+b.dataset.etape);
        if (+b.dataset.etape === 2) rendre();
    }));

    // ── Session : une ligne ; indisponible → un seul bandeau ─────────
    function bandeau(message, lien) {
        const box = $('cu-expiree');
        box.hidden = !message;
        $('cu-expiree-msg').textContent = message || '';
        const a = $('cu-novnc');
        a.hidden = !lien;
        if (lien) a.href = lien;
        $('cu-liste').disabled = !!message;
        majBoutons();
    }

    async function chargerEtat() {
        $('cu-session').textContent = 'Vérification de la session…';
        $('cu-dot').className = 'cu-dot';
        let e;
        try { e = await requestJson('/api/coursesu/etat'); } catch (_) {
            $('cu-session').textContent = 'Réseau indisponible'; return;
        }
        if (!pageData().configure) {
            $('cu-session').textContent = 'Courses U non activé';
            $('cu-dot').className = 'cu-dot cu-dot-off';
        } else if (e.ok) {
            $('cu-session').textContent = `Connecté · magasin ${e.magasin}`;
            $('cu-dot').className = 'cu-dot cu-dot-ok';
            bandeau('');
        } else {
            $('cu-session').textContent = 'Session indisponible';
            $('cu-dot').className = 'cu-dot cu-dot-ko';
            bandeau(e.message || 'Session Courses U indisponible.', e.lien);
        }
        const q = $('cu-quota');
        q.hidden = e.requetes == null;
        if (e.requetes != null) q.textContent = `Requêtes aujourd'hui : ${e.requetes} / ${e.quota}`;
        const h = e.historique || {};
        $('cu-histo').textContent = `Historique : ${h.produits || 0} produits, ${h.commandes || 0} commandes lues, ${h.correspondances || 0} articles retenus.`;
        majBoutons();
    }
    $('cu-verifier').addEventListener('click', chargerEtat);
    $('cu-reessayer').addEventListener('click', chargerEtat);

    // ── Opérations longues : barre qui suit `avancement` (« i/n : … ») ──
    function progression(texte) {
        const box = $('cu-progression');
        if (texte === null) { box.hidden = true; return; }
        box.hidden = false;
        const m = /(\d+)\s*\/\s*(\d+)\s*:?\s*(.*)$/.exec(texte || '');
        const pct = m ? Math.round(100 * (+m[1]) / Math.max(1, +m[2])) : 5;
        $('cu-barre-v').style.width = pct + '%';
        $('cu-barre').setAttribute('aria-valuenow', String(pct));
        $('cu-prog-t').textContent = m ? `${m[1]} / ${m[2]}${m[3] ? ' · ' + m[3] : ''}` : (texte || 'Démarrage…');
    }

    async function suivre(tid, partiel) {
        for (;;) {
            let t;
            try { t = await requestJson('/api/coursesu/taches/' + tid); } catch (_) { t = null; }
            if (t && t.error) { toast(t.error, 'error'); return null; }
            if (t && t.etat === 'fini') return t.resultat;
            if (t && t.etat === 'erreur') {
                if (t.lien) bandeau(t.erreur, t.lien); else toast(t.erreur, 'error');
                return null;
            }
            progression(t ? t.avancement : '');
            if (partiel && t && t.partiel) partiel(t.partiel);
            await new Promise(r => setTimeout(r, 1500));
        }
    }

    async function lancer(url, body, partiel) {
        enCours = true; majBoutons();
        progression('');
        try {
            const r = await postJson(url, body);
            if (r.error) {
                if (r.lien) bandeau(r.error, r.lien); else toast(r.error, 'error');
                return null;
            }
            return await suivre(r.tache, partiel);
        } catch (_) {
            toast('Réseau indisponible', 'error'); return null;
        } finally { enCours = false; progression(null); majBoutons(); }
    }

    // Compte rendu affiché : le serveur peut oublier d'où cet envoi partait. Gardé
    // sur l'appareil tant que ce n'est pas passé, et retenté avant un autre envoi.
    const A_CONFIRMER = 'cu-a-confirmer';
    function aConfirmer(changer) {
        try {
            const avant = JSON.parse(localStorage.getItem(A_CONFIRMER) || '[]');
            if (!changer) return avant;
            localStorage.setItem(A_CONFIRMER, JSON.stringify(changer(avant).slice(-20)));
        } catch (_) { /* stockage indisponible */ }
        return [];
    }
    async function confirmer(envoi) {
        if (envoi) aConfirmer(l => [...l, envoi]);
        for (const e of new Set([...aConfirmer(), ...(envoi ? [envoi] : [])])) {
            try {
                if ((await postJson('/api/coursesu/recu', {envoi: e})).success) aConfirmer(l => l.filter(x => x !== e));
            } catch (_) { return; }
        }
    }

    // ── Étape 1 ─────────────────────────────────────────────────────
    function preparer(l) {
        // Ligne sans produit : décochée (elle serait ignorée).
        return {...l, raison: raisonLisible(l.raison), retiree: !(l.choix && l.choix.pid), ouvert: false, tous: false};
    }

    $('cu-rapprocher').addEventListener('click', async () => {
        const texte = $('cu-liste').value;
        if (!texte.trim()) { toast('Liste vide', 'error'); $('cu-liste').focus(); return; }
        lignes = []; resultat = null; filtre = '';
        rendreACote(null);
        const r = await lancer('/api/coursesu/rapprocher', {texte}, part => {
            // Lignes affichées au fil de l'eau, à l'étape 2.
            lignes = part.map(preparer);
            if ($('cu-etape-2').hidden) etape(2);
            rendre();
        });
        if (!r) { if (!lignes.length) etape(1); return; }
        lignes = r.lignes.map(preparer);
        rendreACote(r);
        if (!lignes.length) { toast('Aucun article à chercher dans cette liste', 'error'); etape(1); return; }
        etape(2); rendre();
        $('cu-e2-t').focus?.();
    });

    $('cu-importer').addEventListener('click', async () => {
        const n = parseInt($('cu-nb-cmd').value, 10) || 10;
        const r = await lancer('/api/coursesu/historique', {commandes: n});
        if (r) toast(`${r.commandes_importees} commandes et ${r.achats_recents} achats récents lus` +
            (r.commandes_restantes ? ` (${r.commandes_restantes} commandes restantes)` : ''), 'success');
        chargerEtat();
    });

    // ── Étape 2 ─────────────────────────────────────────────────────
    function rendreACote(r) {
        const repas = (r && r.repas) || [], titres = (r && r.ignorees) || [];
        const box = $('cu-a-cote');
        box.hidden = !repas.length && !titres.length;
        box.innerHTML = (repas.length ? `<div><strong>Repas sans liste d'ingrédients</strong> (non cherchés) : ${repas.map(esc).join(' · ')}</div>` : '') +
            (titres.length ? `<div class="cu-aide">Titres ignorés : ${titres.map(esc).join(' · ')}</div>` : '');
    }

    function choisir(l, p) {
        l.choix = p || null;
        l.conversion = p && p.conversion ? p.conversion : null;
        if (l.conversion && !l.qteManuelle) l.quantite = l.conversion.quantite;
        l.retiree = !l.choix;
    }
    function produitParPid(l, pid) {
        return (l.candidats || []).find(c => c.pid === pid) || (l.promo && l.promo.pid === pid ? l.promo : null);
    }

    function carte(l, i, p, extra) {
        const coche = l.choix && l.choix.pid === p.pid;
        const achat = p.frequence > 0 ? `<span class="cu-deja">déjà acheté ${p.frequence}×</span>` : '';
        const offre = p.offre ? `<span class="cu-offre">${esc(p.offre.libelle)}${p.offre.carte_u ? ' · Carte U' : ''}</span>` : '';
        const pu = parUnite(p.prix_comparable) || parUnite(p.prix_unite);
        return `<label class="cu-carte${coche ? ' on' : ''}">
            <input type="radio" name="cand-${i}" value="${esc(p.pid)}" data-cand="${i}"${coche ? ' checked' : ''}>
            <span class="cu-carte-c">
                <span class="cu-carte-nom">${esc(p.libelle || p.pid)}</span>
                <span class="cu-carte-prix"><strong>${euros(p.prix)}</strong>${pu ? ` · ${pu}` : ''}</span>
                ${achat || offre || extra ? `<span class="cu-carte-tags">${achat}${offre}${extra || ''}</span>` : ''}
            </span>
        </label>`;
    }

    function stepper(l, i) {
        return `<span class="stepper cu-qte" role="group" aria-label="Quantité de ${esc(l.article)}">
            <button type="button" data-moins="${i}" aria-label="Un de moins"${l.quantite <= 1 ? ' disabled' : ''}>−</button>
            <span class="stepper-n" data-n="${i}">${l.quantite}</span>
            <button type="button" data-plus="${i}" aria-label="Un de plus"${l.quantite >= 24 ? ' disabled' : ''}>+</button>
        </span>`;
    }

    function ligneRepliee(l, i) {
        const p = l.choix;
        return `<div class="cu-ligne cu-repliee${l.retiree ? ' cu-retiree' : ''}" data-i="${i}">
            <button type="button" class="cu-deplier" data-ouvrir="${i}" aria-expanded="false">
                <span class="cu-ok" aria-hidden="true">✓</span>
                <span class="cu-repl-t"><strong>${esc(l.article)}</strong> — ${esc(p ? p.libelle || p.pid : 'aucun produit')}${p ? ` · ${euros(p.prix)}` : ''}</span>
            </button>
            ${stepper(l, i)}
        </div>`;
    }

    function ligneOuverte(l, i) {
        const [label, cls] = STATUTS[l.statut] || STATUTS.a_choisir;
        let cartes;
        if (l.statut === 'promo' && l.promo && l.choix) {
            // Choix habituel et promo côte à côte.
            const per = unite((l.promo.prix_effectif || {}).per) || 'kg';
            cartes = `<div class="cu-duo">${carte(l, i, l.choix, '<span class="cu-tag">Habituel</span>')}${carte(l, i, l.promo,
                `<span class="cu-gain">≈ ${Math.round((l.promo.gain || 0) * 100)} % moins cher au ${esc(per)}</span>`)}</div>`;
        } else {
            const cands = l.candidats || [];
            const vis = l.tous ? cands : cands.slice(0, VISIBLES);
            // Le produit choisi reste visible même s'il est plus loin dans la liste.
            if (l.choix && !vis.some(c => c.pid === l.choix.pid) && cands.some(c => c.pid === l.choix.pid)) vis.push(l.choix);
            const reste = cands.length - vis.length;
            cartes = cands.length
                ? `<div class="cu-cartes" role="radiogroup" aria-label="Produit pour ${esc(l.article)}">${vis.map(c => carte(l, i, c)).join('')}</div>` +
                  (reste > 0 ? `<button type="button" class="btn btn-ghost btn-sm" data-tous="${i}">Voir les ${reste} autres</button>` : '')
                : `<p class="cu-introuvable">Aucun produit trouvé pour « ${esc(l.article)} ».</p>`;
        }
        const conv = l.conversion && l.conversion.detail
            ? `<p class="cu-conv">📦 ${esc(l.conversion.detail)}${l.qteManuelle ? ' (quantité modifiée)' : ''}</p>` : '';
        const besoin = l.texte && l.texte !== l.article ? ` <span class="cu-besoin">${esc(l.texte)}</span>` : '';
        const chercheOuverte = l.cherche || !(l.candidats || []).length;
        return `<div class="cu-ligne${l.retiree ? ' cu-retiree' : ''}${l.echec ? ' cu-echec' : ''}" data-i="${i}">
            <div class="cu-tete">
                <h3 class="cu-article">${esc(l.article)}${besoin}</h3>
                <span class="cu-st ${cls}">${label}</span>
            </div>
            ${l.echec ? `<p class="cu-raison cu-raison-echec">${esc(l.echec)}</p>` : ''}
            ${l.raison && (l.candidats || []).length ? `<p class="cu-raison">${esc(l.raison)}</p>` : ''}
            ${cartes}
            ${conv}
            <div class="cu-ctrl">
                ${stepper(l, i)}
                <button type="button" class="btn btn-ghost btn-sm" data-cherche="${i}" aria-expanded="${chercheOuverte}">🔎 Chercher autre chose</button>
                <button type="button" class="btn btn-ghost btn-sm" data-retirer="${i}">${l.retiree ? '↩ Remettre' : 'Retirer de la commande'}</button>
                ${l.statut === 'repris' ? `<button type="button" class="btn btn-ghost btn-sm" data-replier="${i}">Replier</button>` : ''}
            </div>
            <div class="cu-cherche" ${chercheOuverte ? '' : 'hidden'}>
                <input type="search" data-q="${i}" value="${esc(l.q || l.article)}" aria-label="Autre recherche pour ${esc(l.article)}">
                <button type="button" class="btn btn-secondary btn-sm" data-chercher="${i}">Chercher</button>
            </div>
        </div>`;
    }

    function lignesValidees() {
        return lignes.filter(l => !l.retiree && !l.ajoutee && l.choix && l.choix.pid).map(l => ({
            article: l.article, pid: l.choix.pid, quantite: l.quantite, libelle: l.choix.libelle,
        }));
    }

    function majBoutons() {
        const v = lignesValidees();
        const btn = $('cu-remplir');
        btn.textContent = `🛒 Remplir le panier (${v.length})`;
        btn.disabled = !v.length || enCours;
        const total = lignes.filter(l => !l.retiree && !l.ajoutee && l.choix && typeof l.choix.prix === 'number')
            .reduce((s, l) => s + l.choix.prix * l.quantite, 0);
        $('cu-resume').textContent = `${v.length} produit${v.length > 1 ? 's' : ''}`;
        $('cu-minimum').textContent = `≈ ${euros(total)}${minimum ? ` · minimum ${euros(minimum)}` : ''}`;
        const bloque = enCours || !pageData().configure || !$('cu-expiree').hidden;
        $('cu-rapprocher').disabled = bloque;
        $('cu-importer').disabled = bloque;
    }

    function rendreFiltres() {
        const n = s => lignes.filter(l => l.statut === s && !l.ajoutee).length;
        const pastilles = ORDRE.filter(s => n(s)).map(s =>
            `<button type="button" class="cu-filtre ${STATUTS[s][1]}" data-filtre="${s}" aria-pressed="${filtre === s}">${STATUTS[s][0]} (${n(s)})</button>`);
        const echecs = lignes.filter(l => l.echec).length;
        if (echecs) pastilles.unshift(`<button type="button" class="cu-filtre cu-st-echec" data-filtre="echecs" aria-pressed="${filtre === 'echecs'}">Échecs (${echecs})</button>`);
        $('cu-filtres').innerHTML = pastilles.join('');
    }

    function rendre() {
        rendreFiltres();
        const ordre = lignes.map((l, i) => [l, i])
            .filter(([l]) => !l.ajoutee || l.echec)
            .filter(([l]) => !filtre || (filtre === 'echecs' ? l.echec : l.statut === filtre))
            .sort((a, b) => (b[0].echec ? 1 : 0) - (a[0].echec ? 1 : 0) ||
                ORDRE.indexOf(a[0].statut) - ORDRE.indexOf(b[0].statut) || a[1] - b[1]);
        $('cu-lignes').innerHTML = ordre.map(([l, i]) =>
            (l.statut === 'repris' && !l.ouvert && !l.echec) ? ligneRepliee(l, i) : ligneOuverte(l, i)).join('') ||
            '<p class="cu-aide">Aucune ligne pour ce filtre.</p>';
        majBoutons();
    }

    $('cu-filtres').addEventListener('click', e => {
        const b = e.target.closest('[data-filtre]');
        if (!b) return;
        filtre = filtre === b.dataset.filtre ? '' : b.dataset.filtre;
        rendre();
    });

    $('cu-lignes').addEventListener('change', e => {
        const t = e.target;
        if (t.dataset.cand === undefined) return;
        const l = lignes[+t.dataset.cand];
        choisir(l, produitParPid(l, t.value));
        l.modifiee = true;
        rendre();
        document.querySelector(`input[name="cand-${t.dataset.cand}"][value="${CSS.escape(t.value)}"]`)?.focus();
    });

    function quantite(i, delta) {
        const l = lignes[i];
        l.quantite = Math.max(1, Math.min(24, (l.quantite || 1) + delta));
        l.qteManuelle = !(l.conversion && l.conversion.quantite === l.quantite);
        rendre();
        document.querySelector(`[data-${delta > 0 ? 'plus' : 'moins'}="${i}"]`)?.focus();
    }

    $('cu-lignes').addEventListener('click', async e => {
        const b = e.target.closest('button');
        if (!b) return;
        const d = b.dataset;
        if (d.moins !== undefined) quantite(+d.moins, -1);
        else if (d.plus !== undefined) quantite(+d.plus, +1);
        else if (d.ouvrir !== undefined) { lignes[+d.ouvrir].ouvert = true; rendre(); document.querySelector(`[data-replier="${d.ouvrir}"]`)?.focus(); }
        else if (d.replier !== undefined) { lignes[+d.replier].ouvert = false; rendre(); document.querySelector(`[data-ouvrir="${d.replier}"]`)?.focus(); }
        else if (d.tous !== undefined) { lignes[+d.tous].tous = true; rendre(); }
        else if (d.retirer !== undefined) {
            const l = lignes[+d.retirer];
            l.retiree = !l.retiree || !l.choix;
            rendre();
            document.querySelector(`[data-retirer="${d.retirer}"]`)?.focus();
        } else if (d.cherche !== undefined) {
            const l = lignes[+d.cherche];
            l.cherche = !(l.cherche || !(l.candidats || []).length);
            rendre();
            if (l.cherche) document.querySelector(`[data-q="${d.cherche}"]`)?.focus();
        } else if (d.chercher !== undefined) {
            const i = +d.chercher, l = lignes[i];
            const q = document.querySelector(`[data-q="${i}"]`).value.trim();
            if (q.length < 2) return;
            l.q = q;
            b.disabled = true;
            try {
                const r = await postJson('/api/coursesu/rechercher', {q, ligne: l.texte || l.article});
                if (r.error) { if (r.lien) bandeau(r.error, r.lien); else toast(r.error, 'error'); return; }
                const vus = new Set((l.candidats || []).map(c => c.pid));
                l.candidats = trierParPrix([...(l.candidats || []), ...r.produits.filter(p => !vus.has(p.pid))]);
                l.tous = true;
                toast(r.produits.length ? `${r.produits.length} produits trouvés` : 'Aucun produit trouvé', r.produits.length ? 'success' : 'error');
                rendre();
            } catch (_) { toast('Réseau indisponible', 'error'); }
            finally { b.disabled = false; }
        }
    });

    menu($('cu-plus'), $('cu-menu'));
    $('cu-retenir').addEventListener('click', async () => {
        const v = lignesValidees();
        if (!v.length) { toast('Aucune ligne avec un produit', 'error'); return; }
        try {
            const r = await postJson('/api/coursesu/correspondances', {lignes: v});
            if (r.error) toast(r.error, 'error'); else { toast(`${r.enregistrees} choix retenus`, 'success'); chargerEtat(); }
        } catch (_) { toast('Réseau indisponible', 'error'); }
    });

    $('cu-remplir').addEventListener('click', async () => {
        const v = lignesValidees();
        if (!v.length) return;
        const sans = lignes.filter(l => !l.ajoutee && !(l.choix && l.choix.pid)).length;
        $('cu-confirm-msg').textContent = `Ajouter ${v.length} produit${v.length > 1 ? 's' : ''} à ton panier Courses U ?` +
            (sans ? ` ${sans} ligne${sans > 1 ? 's' : ''} sans produit ${sans > 1 ? 'seront ignorées' : 'sera ignorée'}.` : '');
        if (!(await confirmModal($('cu-confirm')))) return;
        await confirmer();
        const r = await lancer('/api/coursesu/remplir', {lignes: v, confirme: true});
        if (!r) return;
        resultat = r;
        const p = r.panier || {};
        if (typeof p.minimum === 'number') minimum = p.minimum;
        // Lignes ajoutées : jamais renvoyées une seconde fois ; échecs marqués.
        const echecs = new Map((r.echecs || []).map(x => [String(x.pid), x]));
        lignes.forEach(l => {
            if (l.retiree || !l.choix || l.ajoutee) return;
            const ko = echecs.get(String(l.choix.pid));
            l.echec = ko ? `${ko.libelle || l.choix.libelle} — ${String(ko.raison || '').replace(/\.$/, '').toLowerCase()}` : '';
            l.ajoutee = !ko;
            if (ko) l.ouvert = true;
        });
        rendreCompteRendu();
        etape(3);
        confirmer(r.envoi);
        chargerEtat();
    });

    // ── Étape 3 ─────────────────────────────────────────────────────
    function rendreCompteRendu() {
        const r = resultat, p = r.panier || {};
        const n = r.ajoutes.length, deja = r.deja || [];
        let jauge = '';
        if (typeof p.minimum === 'number' && typeof p.total === 'number' && p.minimum > 0) {
            const pct = Math.min(100, Math.round(100 * p.total / p.minimum));
            const manque = p.minimum - p.total;
            jauge = `<div class="cu-jauge">
                <div class="cu-barre" role="progressbar" aria-label="Minimum de commande" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><div class="cu-barre-v${manque <= 0 ? ' cu-barre-ok' : ''}" style="width:${pct}%"></div></div>
                <p class="cu-aide">${manque > 0 ? `Il manque ${euros(manque)} pour atteindre ${euros(p.minimum)}.` : `Minimum de commande atteint (${euros(p.minimum)}).`}</p>
            </div>`;
        }
        const echecs = (r.echecs || []).length ? `<div class="card cu-echecs">
            <h3>${r.echecs.length} produit${r.echecs.length > 1 ? 's' : ''} non ajouté${r.echecs.length > 1 ? 's' : ''}</h3>
            <ul>${r.echecs.map(x => `<li><strong>${esc(x.libelle || x.pid)}</strong> — ${esc(String(x.raison || '').replace(/\.$/, '').toLowerCase())}</li>`).join('')}</ul>
            <button type="button" class="btn btn-secondary" id="cu-autre-produit">Choisir un autre produit</button>
        </div>` : '';
        $('cu-cr').innerHTML = `${echecs}
            <div class="card cu-resultat">
                <p class="cu-resultat-t">✅ ${n} produit${n > 1 ? 's' : ''} ajouté${n > 1 ? 's' : ''}</p>
                ${deja.length ? `<p id="cu-deja-la">Déjà au panier depuis le remplissage interrompu, pas ajouté${deja.length > 1 ? 's' : ''} une seconde fois : ${deja.map(x => esc(x.libelle || x.pid)).join(', ')}.</p>` : ''}
                <p>Panier : ${p.articles ?? '?'} article${p.articles > 1 ? 's' : ''} · ${euros(p.total)}</p>
                ${jauge}
            </div>`;
        $('cu-autre-produit')?.addEventListener('click', () => { filtre = 'echecs'; etape(2); rendre(); });
    }

    function nouvelleListe() {
        lignes = []; resultat = null; filtre = '';
        $('cu-liste').value = '';
        rendreACote(null);
        etape(1);
        $('cu-liste').focus();
    }
    $('cu-nouvelle').addEventListener('click', nouvelleListe);
    $('cu-nouvelle-2').addEventListener('click', nouvelleListe);

    // Liste envoyée par « Courses U » (page planning) : articles
    // non cochés, lue une seule fois, sans écraser une saisie en cours.
    try {
        const recue = sessionStorage.getItem('cu-liste');
        if (recue) {
            sessionStorage.removeItem('cu-liste');
            if (!$('cu-liste').value.trim()) {
                $('cu-liste').value = recue;
                toast('Liste reprise de ton planning : vérifie-la puis « Trouver les produits »', 'info');
            }
        }
    } catch (e) { /* stockage indisponible : saisie à la main */ }

    window.CoursesU = {raisonLisible, trierParPrix, euros, unite};
    etape(1);
    majBoutons();
    chargerEtat();
    confirmer();
})();
