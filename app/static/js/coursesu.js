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
    function parUnite(pu) { return pu && typeof pu.value === 'number' ? euros(pu.value) + '/' + esc(pu.per === 'piece' ? 'pce' : pu.per) : ''; }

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

    // Produit choisi : la quantité suit sa conversion, sauf si elle a été saisie à la main.
    function choisir(l, p) {
        l.choix = p || null;
        l.conversion = p && p.conversion ? p.conversion : null;
        if (l.conversion && !l.qteManuelle) l.quantite = l.conversion.quantite;
    }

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
        const options = (l.candidats || []).map(c => {
            const pu = parUnite(c.prix_comparable) || 'prix au kg inconnu';
            const achat = c.deja_achete ? ` ★ acheté ${c.frequence || 1}×` : '';
            return `<option value="${esc(c.pid)}"${c.pid === choixPid(l) ? ' selected' : ''}>${pu} · ${esc(c.libelle || c.pid)} — ${euros(c.prix)}${achat}${c.offre ? ' · ' + esc(c.offre.libelle) : ''}</option>`;
        }).join('');
        const conv = l.conversion && l.conversion.detail
            ? `<div class="cu-conv">📦 ${esc(l.conversion.detail)}${l.qteManuelle ? ' (quantité modifiée à la main)' : ''}</div>` : '';
        const besoin = l.texte && l.texte !== l.article ? ` <span class="cu-besoin">${esc(l.texte)}</span>` : '';
        const rayon = l.rayon ? `<span class="cu-rayon">${esc(l.rayon)}</span>` : '';
        const promo = l.promo ? `<div class="cu-promo">💡 ${produitHtml(l.promo)}
            <br>≈ ${Math.round(l.promo.gain * 100)} % moins cher au ${esc((l.promo.prix_effectif || {}).per || 'kg/L')}
            <button type="button" class="btn btn-sm btn-secondary" data-promo="${i}">Prendre la promo</button></div>` : '';
        return `<div class="cu-ligne${l.retiree ? ' cu-retiree' : ''}" data-i="${i}">
            <div class="cu-tete">
                <label class="cu-garde"><input type="checkbox" data-garde="${i}"${l.retiree ? '' : ' checked'}> <strong>${esc(l.article)}</strong>${besoin}</label>
                <span class="cu-tags">${rayon}<span class="cu-st ${cls}">${label}</span></span>
            </div>
            <div class="cu-raison">${esc(l.raison || '')}</div>
            <div class="cu-choix">${produitHtml(l.choix)}</div>
            ${conv}
            <div class="cu-ctrl">
                <label>Qté <input type="number" min="1" max="24" value="${l.quantite}" data-qte="${i}"></label>
                ${options ? `<select data-cand="${i}" aria-label="Produit pour ${esc(l.article)}"><option value="">— choisir —</option>${options}</select>` : ''}
                <span class="cu-cherche"><input type="search" placeholder="Autre recherche" data-q="${i}" value="${esc(l.article)}" aria-label="Autre recherche pour ${esc(l.article)}">
                <button type="button" class="btn btn-sm btn-ghost" data-chercher="${i}">🔎</button></span>
            </div>
            ${promo}
        </div>`;
    }

    function rendre() {
        $('cu-validation').hidden = !lignes.length;
        $('cu-lignes').innerHTML = lignes.map(rendreLigne).join('');
    }

    // Repas sans liste d'ingrédients et titres de la liste : jamais rapprochés.
    function rendreACote(r) {
        const repas = (r && r.repas) || [], titres = (r && r.ignorees) || [];
        const box = $('cu-a-cote');
        box.hidden = !repas.length && !titres.length;
        box.innerHTML = (repas.length ? `<div><strong>🍽️ Repas sans liste d'ingrédients</strong> (non cherchés) : ${repas.map(esc).join(' · ')}</div>` : '') +
            (titres.length ? `<div class="cu-titres">Titres ignorés : ${titres.map(esc).join(' · ')}</div>` : '');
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
        else if (t.dataset.qte !== undefined) {
            const l = lignes[+t.dataset.qte];
            l.quantite = Math.max(1, Math.min(24, parseInt(t.value, 10) || 1));
            l.qteManuelle = !(l.conversion && l.conversion.quantite === l.quantite);
            rendre();
        }
        else if (t.dataset.cand !== undefined) {
            const l = lignes[+t.dataset.cand];
            choisir(l, produitParPid(l, t.value));
            l.modifiee = true; rendre();
        }
    });

    $('cu-lignes').addEventListener('click', async (e) => {
        const b = e.target.closest('button');
        if (!b) return;
        if (b.dataset.promo !== undefined) {
            const l = lignes[+b.dataset.promo];
            if (!(l.candidats || []).some(c => c.pid === l.promo.pid)) l.candidats = trierParPrix([l.promo, ...(l.candidats || [])]);
            choisir(l, l.promo); l.modifiee = true; rendre();
        } else if (b.dataset.chercher !== undefined) {
            const i = +b.dataset.chercher;
            const q = document.querySelector(`[data-q="${i}"]`).value.trim();
            if (q.length < 2) return;
            b.disabled = true;
            try {
                const r = await postJson('/api/coursesu/rechercher', {q, ligne: lignes[i].texte || lignes[i].article});
                if (r.error) { window.toast(r.error, 'error'); if (r.lien) montrerLien(r.error, r.lien); return; }
                const l = lignes[i];
                const vus = new Set((l.candidats || []).map(c => c.pid));
                l.candidats = trierParPrix([...(l.candidats || []), ...r.produits.filter(p => !vus.has(p.pid))]);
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
        lignes = []; rendre(); rendreACote(null);
        const r = await lancer('/api/coursesu/rapprocher', {texte}, 'Recherche des produits', e.currentTarget);
        if (r) {
            lignes = r.lignes; rendre(); rendreACote(r);
            if (!lignes.length) window.toast('Aucun article à chercher dans cette liste', 'error');
        }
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

    // Liste envoyée par « Commander sur Courses U » (page planning) : articles
    // non cochés, lue une seule fois, sans écraser une saisie en cours.
    try {
        const recue = sessionStorage.getItem('cu-liste');
        if (recue) {
            sessionStorage.removeItem('cu-liste');
            if (!$('cu-liste').value.trim()) {
                $('cu-liste').value = recue;
                window.toast('Liste reprise de ton planning : vérifie-la puis « Trouver les produits »', 'info');
            }
        }
    } catch (e) { /* stockage indisponible : saisie à la main */ }

    chargerEtat();
})();
