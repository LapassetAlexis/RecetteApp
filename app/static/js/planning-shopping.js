// Page planning : liste de courses (coches persistées + file hors-ligne,
// rafraîchissement des coches, articles ajoutés à la main, rayon, masques,
// placard, recettes liées, copie, partage révocable, génération).
// Données serveur lues dans #page-data : {pid}. L'état coché est rendu côté
// serveur dans les cases ; chaque ligne porte sa clé d'article (data-item).
(function () {
    'use strict';
    const {copyText, postJson, pageData, requestJson, modal, esc} = window.Common;
    const pid = pageData().pid;
    const $ = id => document.getElementById(id);
    const REFRESH_MS = 20000;

    // ── Coches (côté serveur, file d'attente hors-ligne) ───────────────
    // Même format de file que la page publique : objet {clé: état voulu}.
    // On envoie l'ÉTAT voulu (pas une bascule) : rejouer ne change rien.
    // Chaque coche passe par la file, envoyée un article après l'autre : le
    // dernier geste gagne, même si le réseau hésite. Ce qui n'est pas parti
    // (réseau HS) est rejoué au chargement et à chaque rafraîchissement.
    const SHOP_KEY = 'shop_checked_' + pid;      // ancien cache local, purgé à la régénération
    const SHOP_QUEUE = 'shop_queue_' + pid;      // file des coches en attente
    let fileMem = {}, stockage = true;           // stockage refusé : file en mémoire
    let envoi = false;                           // un seul envoi de la file à la fois

    function loadQueue() {
        if (!stockage) return {...fileMem};
        let q;
        try { q = JSON.parse(localStorage.getItem(SHOP_QUEUE) || '{}'); } catch (e) { return {}; }
        // Ancienne file (liste [{item, checked}]) : reprise, le dernier état gagne.
        if (Array.isArray(q)) {
            const obj = {};
            q.forEach(e => { if (e && e.item) obj[e.item] = !!e.checked; });
            saveQueue(obj);
            return obj;
        }
        return q && typeof q === 'object' ? q : {};
    }
    function saveQueue(q) {
        fileMem = q;
        try {
            if (Object.keys(q).length) localStorage.setItem(SHOP_QUEUE, JSON.stringify(q));
            else localStorage.removeItem(SHOP_QUEUE);
        } catch (e) { stockage = false; }
    }
    async function postCheck(item, checked) {
        // Sans réponse au bout de 10 s : comme une coupure, la file repart plus tard.
        const stop = new AbortController();
        const delai = setTimeout(() => stop.abort(), 10000);
        let d;
        try {
            d = await requestJson(`/api/shopping-check/${pid}`, {method: 'POST', body: {item, checked}, signal: stop.signal});
        } finally { clearTimeout(delai); }
        if (stop.signal.aborted) throw new Error('Pas de réponse');   // coupé pendant la lecture de la réponse
        if (!d.success) throw Object.assign(new Error(d.error || 'Erreur serveur'), {refus: true});
    }
    function enqueue(item, checked) {
        saveQueue({...loadQueue(), [item]: checked});
    }
    function checkbox(item) {
        return document.querySelector(`.shop-i[data-item="${CSS.escape(item)}"] .shop-c`);
    }
    // ── Rangement ──
    // Un article coché reste À SA PLACE, barré : rien ne bouge sous le doigt.
    // Il descend dans « Déjà pris » quand on le demande (« Ranger ») ou au
    // prochain chargement. Décoché, il retrouve son rayon.
    function insertSorted(grid, el) {
        const ord = Number(el.dataset.ord);
        const next = [...grid.children].find(c => Number(c.dataset.ord) > ord);
        grid.insertBefore(el, next || null);
    }
    function place(el, ranger) {
        const cb = el.querySelector('.shop-c');
        let grid = $('shop-pris-g');
        if (cb.checked && !ranger) return;
        if (!cb.checked) {
            const sec = [...document.querySelectorAll('#shop-g .shop-rayon')].find(r => r.dataset.rayon === el.dataset.rayon);
            grid = sec && sec.querySelector('.shop-grid');
        }
        if (grid && el.parentElement !== grid) insertSorted(grid, el);
    }
    // Compteurs « n restants sur N », onglet « Courses (n) », rayons vides masqués.
    function refreshCounts() {
        if (!$('shop-g')) return;
        let restants = 0, enPlace = 0;
        document.querySelectorAll('#shop-g .shop-rayon').forEach(sec => {
            const tous = sec.querySelectorAll('.shop-i').length;
            const n = tous - sec.querySelectorAll('.shop-c:checked').length;
            restants += n;
            enPlace += tous - n;
            sec.hidden = tous === 0;
            const badge = sec.querySelector('.rayon-n');
            if (badge) badge.textContent = n || '✓';
        });
        const pris = document.querySelectorAll('#shop-pris-g .shop-i').length;
        const total = restants + enPlace + pris;
        if ($('shop-rest')) $('shop-rest').textContent = restants;
        if ($('shop-n')) $('shop-n').textContent = total;
        if ($('shop-n-tab')) $('shop-n-tab').textContent = restants;
        if ($('shop-pris-n')) $('shop-pris-n').textContent = pris;
        if ($('shop-pris')) $('shop-pris').hidden = pris === 0;
        if ($('shop-fini')) $('shop-fini').hidden = restants > 0;
        if ($('shop-ranger')) $('shop-ranger').classList.toggle('invisible', enPlace === 0);
        const compte = document.querySelector('.shop-compte');
        if (compte) compte.hidden = total === 0;
        if ($('shop-rest-l')) $('shop-rest-l').textContent = restants > 1 ? 'restants' : 'restant';
        if ($('btn-coursesu')) $('btn-coursesu').hidden = restants === 0;
    }
    // Remet à leur place les articles dont l'état a changé ; `ranger` : descend
    // aussi les articles cochés.
    function rangerTout(ranger) {
        document.querySelectorAll('#shop-g .shop-i').forEach(el => place(el, ranger));
        refreshCounts();
    }
    // Pas de réseau : on le dit, et on dit que rien n'est perdu.
    function horsLigne(oui) {
        if ($('shop-offline')) $('shop-offline').hidden = !oui;
    }

    async function flushQueue() {
        const q = loadQueue();
        const items = Object.keys(q);
        if (!items.length) { horsLigne(navigator.onLine === false); return; }
        // Affiche d'abord l'état en attente (le serveur ne l'a pas encore).
        items.forEach(item => { const cb = checkbox(item); if (cb) cb.checked = !!q[item]; });
        rangerTout();
        await envoyerFile();
    }
    // Envoie la file. Réseau coupé : on s'arrête là ; refus du serveur : on
    // passe au suivant. Ce qui échoue reste dans la file.
    async function envoyerFile() {
        if (envoi) return;
        envoi = true;
        const refuses = new Set();
        try {
            for (;;) {
                const q = loadQueue();
                const item = Object.keys(q).find(k => !refuses.has(k));
                if (item === undefined) break;
                try { await postCheck(item, !!q[item]); }
                catch (err) {
                    if (!err.refus) break;
                    refuses.add(item);
                    continue;
                }
                const cur = loadQueue();
                if (cur[item] === q[item]) { delete cur[item]; saveQueue(cur); }   // pas recoché entre-temps
            }
        } finally { envoi = false; }
        horsLigne(Object.keys(loadQueue()).length > 0);
    }
    function onToggle(item, checked) {
        enqueue(item, checked);
        envoyerFile();
    }

    // Rafraîchissement : coches faites ailleurs (lien public, autre appareil)
    // appliquées toutes les 20 s quand l'onglet est visible. Les articles en
    // file gardent leur état local.
    async function poll() {
        if (document.visibilityState !== 'visible' || !$('shop-g')) return;
        await flushQueue();
        let d;
        try { d = await requestJson(`/api/courses/${pid}/etat`); } catch (e) { return; }
        if (!d || !Array.isArray(d.checked)) return;
        const q = loadQueue();
        const checked = new Set(d.checked);
        document.querySelectorAll('#shop-g .shop-i').forEach(el => {
            const k = el.dataset.item;
            if (k in q) return;
            const cb = el.querySelector('.shop-c');
            if (cb && cb.checked !== checked.has(k)) cb.checked = checked.has(k);
        });
        rangerTout();
    }

    // ── Articles manuels, masques et placard ────────────────────────────
    // Chaque action renvoie la liste re-rendue côté serveur ({html, nb}).
    function renderList(d) {
        if (typeof d.html !== 'string') return;
        const body = $('shop-body');
        const wasOpen = $('shop-masques')?.open;
        // Le serveur range les articles cochés ; ceux cochés sur place y restent.
        const surPlace = new Set([...document.querySelectorAll('#shop-g .shop-rayon .shop-c:checked')]
            .map(c => c.closest('.shop-i').dataset.item));
        body.innerHTML = d.html;
        document.querySelectorAll('#shop-pris-g .shop-i').forEach(el => {
            if (!surPlace.has(el.dataset.item)) return;
            const sec = [...document.querySelectorAll('#shop-g .shop-rayon')].find(r => r.dataset.rayon === el.dataset.rayon);
            if (sec) insertSorted(sec.querySelector('.shop-grid'), el);
        });
        if (wasOpen && $('shop-masques')) $('shop-masques').open = true;
        rangerTout();
        if ($('placard-n') && typeof d.nb_placard === 'number') $('placard-n').textContent = d.nb_placard;
        // Une liste faite seulement d'articles manuels se partage aussi.
        if ($('shop-share') && d.nb > 0) $('shop-share').hidden = false;
        if ($('btn-copy') && d.nb > 0) $('btn-copy').hidden = false;
    }
    async function listAction(url, body, method) {
        try {
            const d = await requestJson(url, {method: method || 'POST', body});
            if (d.success) { renderList(d); return d; }
            toast(d.error || 'Erreur', 'error');
        } catch (e) { toast('Pas de réseau : réessaie dans un instant', 'error'); }
        return false;
    }
    const masquer = (key, masque) => listAction(`/api/courses/${pid}/masquer`, {key, masque});
    const auPlacard = (key, present) => listAction(`/api/courses/${pid}/placard`, {key, present});
    const changerRayon = (key, rayon) => listAction(`/api/courses/${pid}/extra/${encodeURIComponent(key)}/rayon`, {rayon});
    // Un article retiré se rattrape : « Annuler » le remet comme il était.
    const annulable = (msg, annuler) => ok => ok && toast(msg, 'success', {label: 'Annuler', onClick: annuler});
    const ACTIONS = {
        suppr: (key, l) => listAction(`/api/courses/${pid}/extra/${encodeURIComponent(key)}`, undefined, 'DELETE')
            .then(annulable(`${l.nom} retiré`, async () => {
                const d = await listAction(`/api/courses/${pid}/extra`, {texte: `${l.qte} ${l.nom}`.trim()});
                if (d && d.item && l.rayon && d.item.rayon !== l.rayon) changerRayon(d.item.key, l.rayon);
            })),
        masquer: (key, l) => masquer(key, true).then(annulable(`${l.nom} retiré de la liste`, () => masquer(key, false))),
        restaurer: key => masquer(key, false),
        placard: (key, l) => auPlacard(key, true)
            .then(annulable(`${l.nom} : toujours à la maison`, () => auPlacard(key, false))),
        deplacard: key => auPlacard(key, false),
    };

    async function addExtra(e) {
        e.preventDefault();
        const input = $('shop-add-t');
        const texte = input.value.trim();
        if (!texte) return;
        input.disabled = true;
        const ok = await listAction(`/api/courses/${pid}/extra`, {texte});
        input.disabled = false;
        if (ok) input.value = '';
        input.focus();
    }

    function setRayon(sel) {
        const key = sel.closest('[data-item]').dataset.item;
        sel.disabled = true;
        changerRayon(key, sel.value)
            .then(ok => { if (!ok) sel.disabled = false; });
    }

    // ── Placard : liste complète, retrait sans ouvrir le planning concerné ──
    function renderPlacard(noms) {
        const ul = $('placard-l');
        ul.innerHTML = noms.map(n => `<li data-nom="${esc(n)}"><span>${esc(n.charAt(0).toUpperCase() + n.slice(1))}</span>`
            + `<button type="button" class="shop-act" data-placard-del>Retirer du placard</button></li>`).join('');
        $('placard-vide').hidden = noms.length > 0;
        if ($('placard-n')) $('placard-n').textContent = noms.length;
    }
    async function openPlacard() {
        const el = $('placard-modal');
        renderPlacard([]);
        $('placard-vide').hidden = true;
        const m = modal(el, {initialFocus: '.modal-x'});
        el.querySelectorAll('[data-close]').forEach(b => { b.onclick = () => m.close(); });
        try {
            const d = await requestJson('/api/placard');
            if (Array.isArray(d.placard)) renderPlacard(d.placard);
            else toast(d.error || 'Erreur', 'error');
        } catch (e) { toast('Erreur réseau', 'error'); }
    }
    async function retirerPlacard(btn) {
        const li = btn.closest('li');
        btn.disabled = true;
        try {
            const d = await requestJson(
                `/api/placard/${encodeURIComponent(li.dataset.nom)}?planning=${pid}`, {method: 'DELETE'});
            if (d.success) {
                renderList(d);
                renderPlacard(d.placard || []);
                ($('placard-l').querySelector('button') || $('placard-modal').querySelector('.modal-x')).focus();
                return;
            }
            toast(d.error || 'Erreur', 'error');
        } catch (e) { toast('Erreur réseau', 'error'); }
        btn.disabled = false;
    }

    // ── Partage public de la liste (coches partagées, lien révocable) ───
    async function partagerListe() {
        const b = $('btn-share');
        if (b) b.disabled = true;
        try {
            const d = await postJson(`/planning/${pid}/partager`);
            if (d.url) {
                if ($('btn-unshare')) $('btn-unshare').hidden = false;
                const abs = window.location.origin + d.url;
                const ok = await copyText(abs);
                toast(ok ? 'Lien copié ✓ (la personne pourra cocher)' : abs, ok ? 'success' : 'info');
            } else { toast(d.error || 'Erreur', 'error'); }
        } catch (e) { toast('Erreur réseau', 'error'); }
        finally { if (b) b.disabled = false; }
    }
    async function revoquerLien() {
        if (!window.confirm('Révoquer le lien de partage ? Il ne fonctionnera plus. « Partager » en créera un nouveau.')) return;
        const b = $('btn-unshare');
        b.disabled = true;
        try {
            const d = await postJson(`/planning/${pid}/partager`, {action: 'revoquer'});
            if (!d.error) {
                b.hidden = true;
                toast('Lien révoqué ✓', 'success');
            } else { toast(d.error, 'error'); }
        } catch (e) { toast('Erreur réseau', 'error'); }
        finally { b.disabled = false; }
    }

    // ── Copie de la liste (non cochés uniquement, hors masqués) ─────────
    function copyShop() {
        const lines = [];
        lines.push(...repasSansRecette(), ...lignesParRayon());
        copyText(lines.join('\n').trim()).then(ok => toast(ok ? 'Liste copiée ✓' : 'Copie impossible', ok ? 'success' : 'error'));
    }
    const ligneTexte = l => {
        const q = l.querySelector('small')?.textContent.trim();
        return `- ${l.querySelector('.shop-nom').textContent.trim()}${q ? ` (${q})` : ''}`;
    };
    // Repas sans recette à part, en tête : Courses U les montre sans les chercher.
    function repasSansRecette() {
        const l = [...document.querySelectorAll('#shop-g .shop-rayon .shop-libre')].filter(x => !x.querySelector('.shop-c').checked);
        return l.length ? ['📝 Repas sans recette (à acheter) :', ...l.map(ligneTexte), ''] : [];
    }
    // Articles NON cochés, rangés par rayon (« — Rayon — » puis « - Nom (qté) »).
    // Sans titres (titres=false) : format remis à Courses U, « - nom (quantité
    // unité) » que parse_liste convertit selon le conditionnement.
    function lignesParRayon(titres = true) {
        const lines = [];
        document.querySelectorAll('#shop-g .shop-rayon').forEach(sec => {
            const items = [];
            sec.querySelectorAll('.shop-i').forEach(l => {
                if (l.querySelector('.shop-c')?.checked || l.classList.contains('shop-libre')) return;
                items.push(ligneTexte(l));
            });
            if (!items.length) return;   // rayon entièrement coché → omis
            if (titres) lines.push(`\n— ${sec.dataset.rayon} —`);
            lines.push(...items);
        });
        return lines;
    }

    // ── Vers Courses U : articles non cochés, repas sans recette à part ─────
    function commanderCoursesU() {
        const texte = [...repasSansRecette(), ...lignesParRayon(false)].join('\n').trim();
        if (!texte) { toast('Plus rien à acheter : tout est coché', 'info'); return; }
        try { sessionStorage.setItem('cu-liste', texte); }
        catch (e) { toast('Impossible de préparer la liste', 'error'); return; }
        window.navStart?.();
        location.href = '/coursesu';
    }

    // ── Génération / régénération de la liste ───────────────────────────
    async function genShop(regen) {
        // Régénérer efface les coches des articles de recette : on demande avant.
        const coches = document.querySelectorAll('#shop-g .shop-i:not(.shop-extra) .shop-c:checked').length;
        if (regen && coches && !window.confirm(
            `Régénérer la liste ? Les ${coches} article(s) coché(s) seront décochés (les articles ajoutés à la main gardent leur coche).`)) return;
        const btn = $('btn-shop') || $('btn-regen');
        const st = $('shop-status');
        if (btn) { btn.disabled = true; if (!regen) btn.textContent = '⏳ Génération...'; }
        if (st) st.textContent = 'Extraction des ingrédients en cours...';
        if (regen) toast('Régénération de la liste…', 'info');
        try {
            const d = await postJson(`/generate-shopping/${pid}`);
            if (d.success) {
                // Nouveaux items : on repart de zéro côté cache local aussi.
                localStorage.removeItem(SHOP_KEY);
                saveQueue({});
                if (d.non_enrichis && d.non_enrichis.length) {
                    sessionStorage.setItem('shop_warn_' + pid,
                        `${d.non_enrichis.length} recette(s) non enrichie(s), ingrédients manquants : ${d.non_enrichis.join(', ')}`);
                }
                window.location.reload();
            }
            else {
                toast('Erreur : ' + (d.error || '?'), 'error');
                if (st) st.textContent = 'Erreur: ' + (d.error || '?');
                if (btn) { btn.disabled = false; btn.textContent = '🛒 Réessayer'; }
            }
        } catch (e) {
            toast('Erreur réseau', 'error');
            if (st) st.textContent = 'Erreur réseau';
            if (btn) { btn.disabled = false; btn.textContent = '🛒 Réessayer'; }
        }
    }

    // ── Branchements (délégation : la liste est re-rendue après chaque action) ──
    const body = $('shop-body');
    body?.addEventListener('change', e => {
        if (e.target.classList.contains('shop-rayon-sel')) { setRayon(e.target); return; }
        const cb = e.target.closest('.shop-c');
        if (!cb) return;
        const line = cb.closest('.shop-i');
        onToggle(line.dataset.item, cb.checked);
        place(line);
        refreshCounts();
    });
    body?.addEventListener('click', e => {
        const b = e.target.closest('button');
        if (!b || !body.contains(b)) return;
        if (b.id === 'btn-shop') { genShop(); return; }
        const line = b.closest('[data-item]');
        if (!line) return;
        // Bouton dans un <label> : ne pas cocher la case au passage.
        e.preventDefault();
        if (b.classList.contains('shop-more')) {
            // « ⋯ » : recettes liées et actions de la ligne, dépliées dessous.
            const open = line.classList.toggle('acts-open');
            b.setAttribute('aria-expanded', String(open));
        } else if (ACTIONS[b.dataset.act]) {
            b.disabled = true;
            ACTIONS[b.dataset.act](line.dataset.item, {
                nom: line.querySelector('.shop-nom')?.textContent.trim() || '',
                qte: line.querySelector('small')?.textContent.trim() || '', rayon: line.dataset.rayon,
            });
        }
    });
    flushQueue();  // rejoue les changements offline en attente
    $('shop-add')?.addEventListener('submit', addExtra);
    $('btn-copy')?.addEventListener('click', copyShop);
    $('btn-coursesu')?.addEventListener('click', commanderCoursesU);
    $('btn-share')?.addEventListener('click', partagerListe);
    $('btn-unshare')?.addEventListener('click', revoquerLien);
    $('btn-placard')?.addEventListener('click', openPlacard);
    $('placard-l')?.addEventListener('click', e => {
        const b = e.target.closest('[data-placard-del]');
        if (b) retirerPlacard(b);
    });
    $('shop-ranger')?.addEventListener('click', () => rangerTout(true));
    window.addEventListener('offline', () => horsLigne(true));
    window.addEventListener('online', () => flushQueue());
    // Liste partagée : on en garde une copie sur ce téléphone, lisible sans
    // réseau (la page privée, elle, n'est jamais mise en cache).
    const partage = pageData().partage;
    if (partage && 'serviceWorker' in navigator && window.isSecureContext) {
        navigator.serviceWorker.ready.then(reg => reg.active?.postMessage(
            {type: 'cache-urls', urls: [`/courses/${partage}`, `/courses/${partage}/etat`]})).catch(() => {});
    }
    setInterval(poll, REFRESH_MS);
    document.addEventListener('visibilitychange', poll);
    $('btn-print')?.addEventListener('click', () => window.print());
    $('btn-regen')?.addEventListener('click', () => genShop(true));
    // Avertissement recettes non enrichies (posé avant reload par genShop).
    const w = sessionStorage.getItem('shop_warn_' + pid);
    if (w) { sessionStorage.removeItem('shop_warn_' + pid); toast(w, 'error'); }
})();
