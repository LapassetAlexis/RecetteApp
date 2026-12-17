// Page Courses U : état de la session, import de l'historique, rapprochement
// de la liste, écran de validation et remplissage du panier.
(function () {
    'use strict';
    const {esc, requestJson, postJson} = window.Common;
    const $ = (id) => document.getElementById(id);

    const STATUTS = {
        repris: ['Repris (déjà acheté)', 'cu-st-repris'],
        a_choisir: ['À choisir', 'cu-st-choisir'],
        promo: ['Promo plus intéressante', 'cu-st-promo'],
    };
    let lignes = [];   // état de l'écran de validation

    function euros(v) { return (typeof v === 'number') ? v.toFixed(2).replace('.', ',') + ' €' : '—'; }
    function parUnite(pu) { return pu && typeof pu.value === 'number' ? euros(pu.value) + '/' + esc(pu.per) : ''; }

    function montrerLien(message, lien) {
        const box = $('cu-lien');
        if (!message) { box.hidden = true; box.innerHTML = ''; return; }
        box.hidden = false;
        box.innerHTML = esc(message) + (lien
            ? `<br><a href="${esc(lien)}" target="_blank" rel="noopener">Ouvrir le navigateur Courses U (noVNC, réseau local)</a>`
            : '');
    }

    async function chargerEtat() {
        $('cu-session').textContent = 'Session Courses U : vérification…';
        let e;
        try { e = await requestJson('/api/coursesu/etat'); } catch (_) { $('cu-session').textContent = 'Réseau indisponible'; return; }
        $('cu-session').textContent = e.ok
            ? `Session Courses U : connectée ✅ (magasin ${e.magasin}${e.requetes != null ? `, ${e.requetes}/${e.quota} requêtes aujourd'hui` : ''})`
            : 'Session Courses U : indisponible ⚠️';
        montrerLien(e.ok ? '' : e.message, e.lien);
        const h = e.historique || {};
        $('cu-histo').textContent = `Historique : ${h.produits || 0} produits, ${h.commandes || 0} commandes lues, ${h.correspondances || 0} articles retenus`;
    }

    // Suit une tâche de fond jusqu'à sa fin ; renvoie son résultat ou null.
    async function suivre(tid, titre, partiel) {
        const box = $('cu-tache');
        box.hidden = false; box.className = 'alert';
        for (;;) {
            let t;
            try { t = await requestJson('/api/coursesu/taches/' + tid); } catch (_) { t = null; }
            if (t && t.error) { box.className = 'alert alert-error'; box.textContent = t.error; return null; }
            if (t && t.etat === 'fini') { box.hidden = true; return t.resultat; }
            if (t && t.etat === 'erreur') {
                box.className = 'alert alert-error';
                box.innerHTML = esc(t.erreur) + (t.lien ? `<br><a href="${esc(t.lien)}" target="_blank" rel="noopener">Ouvrir le navigateur Courses U (noVNC, réseau local)</a>` : '');
                return null;
            }
            box.textContent = `⏳ ${titre}${t && t.avancement ? ' — ' + t.avancement : ''} (le site impose quelques secondes entre deux requêtes)`;
            if (partiel && t && t.partiel) partiel(t.partiel);
            await new Promise(r => setTimeout(r, 2000));
        }
    }

    async function lancer(url, body, titre, bouton) {
        bouton.disabled = true;
        try {
            const r = await postJson(url, body);
            if (r.error) { window.toast(r.error, 'error'); return null; }
            return await suivre(r.tache, titre, body && body.texte ? afficherPartiel : null);
        } catch (_) {
            window.toast('Réseau indisponible', 'error'); return null;
        } finally { bouton.disabled = false; }
    }

    // ── Écran de validation ─────────────────────────────────────────

    function produitHtml(p) {
        if (!p) return '<em>Aucun produit</em>';
        const offre = p.offre ? ` <span class="cu-offre">${esc(p.offre.libelle)}${p.offre.carte_u ? ' (Carte U)' : ''}</span>` : '';
        const achat = p.deja_achete ? ` <span class="cu-deja">acheté ${p.frequence || ''}×</span>` : '';
        return `<span class="cu-nom">${esc(p.libelle || p.pid)}</span>${achat}<br>
            <span class="cu-prix">${euros(p.prix)} · ${parUnite(p.prix_unite)}${offre}</span>`;
    }

    function choixPid(l) { return l.choix ? l.choix.pid : ''; }

    function rendreLigne(l, i) {
        const [label, cls] = STATUTS[l.statut] || STATUTS.a_choisir;
        const options = (l.candidats || []).map(c =>
            `<option value="${esc(c.pid)}"${c.pid === choixPid(l) ? ' selected' : ''}>${esc(c.libelle || c.pid)} — ${euros(c.prix)}${c.deja_achete ? ' ★' : ''}${c.offre ? ' · ' + esc(c.offre.libelle) : ''}</option>`).join('');
        const promo = l.promo ? `<div class="cu-promo">💡 ${produitHtml(l.promo)}
            <br>≈ ${Math.round(l.promo.gain * 100)} % moins cher au ${esc((l.promo.prix_effectif || {}).per || 'kg/L')}
            <button type="button" class="btn btn-sm btn-secondary" data-promo="${i}">Prendre la promo</button></div>` : '';
        return `<div class="cu-ligne${l.retiree ? ' cu-retiree' : ''}" data-i="${i}">
            <div class="cu-tete">
                <label class="cu-garde"><input type="checkbox" data-garde="${i}"${l.retiree ? '' : ' checked'}> <strong>${esc(l.article)}</strong></label>
                <span class="cu-st ${cls}">${label}</span>
            </div>
            <div class="cu-raison">${esc(l.raison || '')}</div>
            <div class="cu-choix">${produitHtml(l.choix)}</div>
            <div class="cu-ctrl">
                <label>Qté <input type="number" min="1" max="24" value="${l.quantite}" data-qte="${i}"></label>
                ${options ? `<select data-cand="${i}" aria-label="Produit pour ${esc(l.article)}"><option value="">— choisir —</option>${options}</select>` : ''}
                <span class="cu-cherche"><input type="search" placeholder="Autre recherche" data-q="${i}" value="${esc(l.article)}">
                <button type="button" class="btn btn-sm btn-ghost" data-chercher="${i}">🔎</button></span>
            </div>
            ${promo}
        </div>`;
    }

    function rendre() {
        $('cu-validation').hidden = !lignes.length;
        $('cu-lignes').innerHTML = lignes.map(rendreLigne).join('');
    }

    function afficherPartiel(part) {
        lignes = part.map(l => ({...l}));
        rendre();
    }

    function produitParPid(l, pid) {
        return (l.candidats || []).find(c => c.pid === pid) || (l.promo && l.promo.pid === pid ? l.promo : null);
    }

    $('cu-lignes').addEventListener('change', (e) => {
        const t = e.target;
        if (t.dataset.garde !== undefined) { lignes[+t.dataset.garde].retiree = !t.checked; rendre(); }
        else if (t.dataset.qte !== undefined) { lignes[+t.dataset.qte].quantite = Math.max(1, Math.min(24, parseInt(t.value, 10) || 1)); }
        else if (t.dataset.cand !== undefined) {
            const l = lignes[+t.dataset.cand];
            l.choix = produitParPid(l, t.value) || null;
            l.modifiee = true; rendre();
        }
    });

    $('cu-lignes').addEventListener('click', async (e) => {
        const b = e.target.closest('button');
        if (!b) return;
        if (b.dataset.promo !== undefined) {
            const l = lignes[+b.dataset.promo];
            if (!(l.candidats || []).some(c => c.pid === l.promo.pid)) l.candidats.unshift(l.promo);
            l.choix = l.promo; l.modifiee = true; rendre();
        } else if (b.dataset.chercher !== undefined) {
            const i = +b.dataset.chercher;
            const q = document.querySelector(`[data-q="${i}"]`).value.trim();
            if (q.length < 2) return;
            b.disabled = true;
            try {
                const r = await postJson('/api/coursesu/rechercher', {q});
                if (r.error) { window.toast(r.error, 'error'); if (r.lien) montrerLien(r.error, r.lien); return; }
                const l = lignes[i];
                const vus = new Set((l.candidats || []).map(c => c.pid));
                l.candidats = [...(l.candidats || []), ...r.produits.filter(p => !vus.has(p.pid))];
                window.toast(`${r.produits.length} produits ajoutés à la liste déroulante`);
                rendre();
            } catch (_) { window.toast('Réseau indisponible', 'error'); }
            finally { b.disabled = false; }
        }
    });

    function lignesValidees() {
        return lignes.filter(l => !l.retiree && l.choix && l.choix.pid).map(l => ({
            article: l.article, pid: l.choix.pid, quantite: l.quantite, libelle: l.choix.libelle,
        }));
    }

    // ── Actions ────────────────────────────────────────────────────

    $('cu-verifier').addEventListener('click', chargerEtat);

    $('cu-importer').addEventListener('click', async (e) => {
        const n = parseInt($('cu-nb-cmd').value, 10) || 10;
        const r = await lancer('/api/coursesu/historique', {commandes: n}, "Import de l'historique", e.currentTarget);
        if (r) window.toast(`${r.commandes_importees} commandes et ${r.achats_recents} achats récents lus` +
            (r.commandes_restantes ? ` (${r.commandes_restantes} commandes restantes)` : ''), 'success');
        chargerEtat();
    });

    $('cu-rapprocher').addEventListener('click', async (e) => {
        const texte = $('cu-liste').value;
        if (!texte.trim()) { window.toast('Liste vide', 'error'); return; }
        $('cu-compte-rendu').hidden = true;
        lignes = []; rendre();
        const r = await lancer('/api/coursesu/rapprocher', {texte}, 'Recherche des produits', e.currentTarget);
        if (r) { lignes = r.lignes; rendre(); }
    });

    $('cu-retenir').addEventListener('click', async () => {
        const v = lignesValidees();
        if (!v.length) { window.toast('Aucune ligne avec un produit', 'error'); return; }
        const r = await postJson('/api/coursesu/correspondances', {lignes: v});
        if (r.error) window.toast(r.error, 'error'); else { window.toast(`${r.enregistrees} choix retenus`, 'success'); chargerEtat(); }
    });

    $('cu-remplir').addEventListener('click', async (e) => {
        const v = lignesValidees();
        const sans = lignes.filter(l => !l.retiree && !(l.choix && l.choix.pid)).length;
        if (!v.length) { window.toast('Aucune ligne validée avec un produit', 'error'); return; }
        const msg = `Ajouter ${v.length} produit(s) à ton panier Courses U ?` +
            (sans ? `\n${sans} ligne(s) sans produit seront ignorées.` : '') + '\nAucune commande ne sera passée.';
        if (!window.confirm(msg)) return;
        const r = await lancer('/api/coursesu/remplir', {lignes: v}, 'Remplissage du panier', e.currentTarget);
        if (!r) return;
        const p = r.panier || {};
        $('cu-compte-rendu').hidden = false;
        $('cu-cr').innerHTML = `
            <div class="alert ${r.echecs.length ? 'alert-warn' : 'alert-success'}">
                ${r.ajoutes.length} ajouté(s), ${r.echecs.length} échec(s). Panier réel : ${p.articles ?? '?'} articles,
                ${p.lignes ?? '?'} lignes, total estimé ${euros(p.total)}${p.minimum ? ` (minimum de commande ${euros(p.minimum)})` : ''}.
            </div>
            ${r.echecs.length ? `<h3>Échecs</h3><ul>${r.echecs.map(x => `<li>${esc(x.libelle || x.pid)} : ${esc(x.raison)}</li>`).join('')}</ul>` : ''}
            ${r.ajoutes.length ? `<h3>Ajoutés</h3><ul>${r.ajoutes.map(x => `<li>${esc(x.libelle || x.pid)} : ${x.avant} → ${x.apres}</li>`).join('')}</ul>` : ''}
            <p><a href="https://www.coursesu.com/panier" target="_blank" rel="noopener">Ouvrir mon panier sur Courses U</a> pour choisir le créneau et valider.</p>`;
        chargerEtat();
    });

    chargerEtat();
})();
