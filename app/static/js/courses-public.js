// Page publique de la liste de courses (/courses/<jeton>) : coches partagées,
// articles cochés repliés sous « Déjà pris », rafraîchissement toutes les 20 s
// quand l'onglet est visible, copie texte. Le jeton ne permet que de cocher.
// Utilisable hors ligne : les coches passent par une file d'attente
// (localStorage) rejouée au retour du réseau ; avec un service worker (HTTPS
// ou localhost), la page se recharge aussi sans réseau.
// Lien révoqué (404 sur la page, l'état ou une coche) : file vidée, message
// « Ce lien n'est plus valide », lien retiré du cache du service worker.
// Les requêtes passent par fetch et non Common.requestJson : il faut le
// statut HTTP (5xx et 429 : on garde la file ; 400 : article disparu ; 404 :
// lien révoqué) et l'en-tête X-SW-Cache ; et la page n'a pas de session.
// Données serveur lues dans #page-data : {version} ou {revoque: true} ; la page
// privée /courses ajoute {base, prive} (adresse des coches de ce passage).
(function () {
    'use strict';
    const {copyText} = window.Common;
    // Lu à chaque fois : la page privée remplace son contenu sans se recharger.
    function donnees() {
        const el = document.getElementById('page-data');
        try { return el ? JSON.parse(el.textContent) : {}; } catch (e) { return {}; }
    }
    // Page privée (/courses) : {base, prive}. Mêmes coches et même file d'attente.
    const PRIVE = !!donnees().prive;
    const BASE = donnees().base || window.location.pathname.replace(/\/+$/, '');
    const REFRESH_MS = 20000;
    let version = donnees().version;
    const recharger = () => (PRIVE && window.Table ? window.Table.rafraichir() : window.location.reload());
    const $ = id => document.getElementById(id);

    function status(msg) {
        const el = $('pub-status');
        if (!el) return;
        el.textContent = msg || '';
        el.hidden = !msg;
    }

    // Insère `el` dans `grid` en respectant l'ordre d'origine (data-ord).
    function insertSorted(grid, el) {
        const ord = Number(el.dataset.ord);
        const next = [...grid.children].find(c => Number(c.dataset.ord) > ord);
        grid.insertBefore(el, next || null);
    }

    // Un article coché reste à sa place, barré (rien ne bouge sous le doigt) ; il
    // descend dans « Déjà pris » sur demande (« Ranger ») ou au prochain
    // chargement. Décoché, il retrouve son rayon.
    function place(el, ranger) {
        const checked = el.querySelector('.shop-c').checked;
        if (!checked) { dansSonRayon(el); return; }
        const grid = $('pub-pris-g');
        if (ranger && grid && el.parentElement !== grid) insertSorted(grid, el);
    }
    function dansSonRayon(el) {
        const sec = [...document.querySelectorAll('#shop-g .shop-rayon')]
            .find(s => s.dataset.rayon === el.dataset.rayon);
        const grid = sec && sec.querySelector('.shop-grid');
        if (grid && el.parentElement !== grid) insertSorted(grid, el);
    }

    // Compteurs, rayons vides masqués, section « Déjà pris » et message final.
    function refreshCounts() {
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
        if ($('pub-ranger')) $('pub-ranger').classList.toggle('invisible', enPlace === 0);
        const pris = document.querySelectorAll('#pub-pris-g .shop-i').length;
        if ($('pub-n')) $('pub-n').textContent = restants;
        if ($('pub-pris-n')) $('pub-pris-n').textContent = pris;
        if ($('pub-pris')) $('pub-pris').hidden = pris === 0;
        if ($('pub-done')) $('pub-done').hidden = restants > 0;
    }

    // Descend tous les articles cochés dans « Déjà pris ».
    function ranger() {
        document.querySelectorAll('#shop-g .pub-i').forEach(el => place(el, true));
        refreshCounts();
    }

    // Applique un état {clé: coché} aux cases concernées (sans rien envoyer).
    function applyState(want) {
        let moved = false;
        document.querySelectorAll('.pub-i').forEach(el => {
            const k = el.dataset.item;
            if (!(k in want)) return;
            const cb = el.querySelector('.shop-c');
            const v = !!want[k];
            if (cb.checked !== v) { cb.checked = v; place(el); moved = true; }
        });
        if (moved) refreshCounts();
    }

    // ── Stockage local (toujours en try/catch : navigation privée, quota…) ──
    function lsGet(key) {
        try { return JSON.parse(window.localStorage.getItem(key) || 'null'); } catch (e) { return null; }
    }
    function lsSet(key, val) {
        try { window.localStorage.setItem(key, JSON.stringify(val)); } catch (e) { /* mémoire seule */ }
    }
    function lsDel(key) {
        try { window.localStorage.removeItem(key); } catch (e) { /* rien */ }
    }

    // ── File d'attente des coches ──────────────────────────────────────────
    // Chaque coche est d'abord écrite dans la file {clé: état voulu}, puis
    // envoyée. On envoie l'ÉTAT voulu (pas une bascule) : rejouer deux fois la
    // même coche ne change rien côté serveur. Recocher un article remplace son
    // entrée : ni doublon ni perte. Sans localStorage, la file reste en
    // mémoire et couvre une coupure brève sur la page déjà chargée.
    const QKEY = `courses-file:${BASE}`;
    const SKEY = `courses-etat:${BASE}`;   // dernier état connu du serveur
    let memQueue = {};
    let flushing = false;
    let revoque = false;

    // Lien révoqué (404 sur la page, l'état ou une coche) : file et dernier
    // état oubliés, message affiché, et le service worker retire ce lien de
    // son cache (il ne doit plus s'ouvrir hors ligne).
    function revoked() {
        revoque = true;
        if (PRIVE) { memQueue = {}; lsDel(QKEY); lsDel(SKEY); window.location.href = '/courses'; return; }
        memQueue = {};
        lsDel(QKEY);
        lsDel(SKEY);
        setOffline(false);
        status('');
        if ($('pub-liste')) $('pub-liste').hidden = true;
        if ($('pub-revoque')) $('pub-revoque').hidden = false;
        if ('serviceWorker' in navigator && navigator.serviceWorker.controller) {
            navigator.serviceWorker.controller.postMessage({type: 'forget-page', path: BASE});
        }
    }

    function readQueue() {
        const q = lsGet(QKEY);
        return {...memQueue, ...(q && typeof q === 'object' ? q : {})};
    }
    function writeQueue(q) {
        memQueue = q;
        if (Object.keys(q).length) lsSet(QKEY, q); else lsDel(QKEY);
    }
    const queued = () => Object.keys(readQueue()).length > 0;

    function saveSnapshot(checked) {
        lsSet(SKEY, {version, checked: [...checked]});
    }
    function snapshotSet(item, checked) {
        const snap = lsGet(SKEY);
        if (!snap || snap.version !== version || !Array.isArray(snap.checked)) return;
        const s = new Set(snap.checked);
        if (checked) s.add(item); else s.delete(item);
        saveSnapshot(s);
    }

    function setOffline(v) {
        const el = $('pub-offline');
        if (el) el.hidden = !v;
    }

    // Envoie la file, article par article. S'arrête à la première erreur
    // réseau : on réessaiera au retour du réseau (`online`), au chargement et
    // à chaque rafraîchissement.
    async function flush() {
        if (flushing) return;
        // Navigateur sûr d'être hors ligne : inutile d'essayer, `online` relancera.
        if (navigator.onLine === false) { setOffline(true); return; }
        flushing = true;
        let reload = false;
        try {
            for (;;) {
                const q = readQueue();
                const item = Object.keys(q)[0];
                if (item === undefined) break;
                const checked = !!q[item];
                let r;
                try {
                    r = await fetch(`${BASE}/check`, {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({item, checked}),
                    });
                } catch (e) {
                    setOffline(true);
                    return;
                }
                // Session fermée : la file reste, elle partira après la connexion.
                if (r.status === 401) { window.Common.sessionExpired(); return; }
                // 5xx (serveur indisponible) : on garde la file pour plus tard.
                if (r.status >= 500) { setOffline(true); return; }
                // 404 : lien révoqué → tout est oublié.
                if (r.status === 404) { revoked(); return; }
                // 429 : trop de coches d'affilée → la file repartira plus tard.
                if (r.status === 429) return;
                // 400 : article disparu (liste modifiée) → abandonné, page
                // rechargée ensuite.
                if (r.status === 400) reload = true;
                if (r.ok) snapshotSet(item, checked);
                const cur = readQueue();
                if (cur[item] === checked) {   // pas recoché pendant l'envoi
                    delete cur[item];
                    writeQueue(cur);
                }
            }
            setOffline(false);
            status('');
        } finally {
            flushing = false;
        }
        if (reload) recharger();
    }

    function onChange(e) {
        const cb = e.target.closest('.shop-c');
        if (!cb) return;
        const el = cb.closest('.shop-i');
        place(el);
        refreshCounts();
        writeQueue({...readQueue(), [el.dataset.item]: cb.checked});
        flush();
    }

    // Rafraîchissement : nouvelles coches de l'autre appareil ; liste modifiée
    // → rechargement. Les articles encore en file gardent leur état local.
    // Renvoie true si l'état a été appliqué depuis le réseau.
    async function poll(force) {
        if (revoque) return false;
        if (!force && document.visibilityState !== 'visible') return false;
        if (navigator.onLine === false) { setOffline(true); return false; }
        if (queued()) await flush();
        let d, fromCache;
        try {
            const r = await fetch(`${BASE}/etat`, {cache: 'no-store'});
            if (r.status === 404) { revoked(); return false; }
            if (r.status === 401) { window.Common.sessionExpired(); return false; }
            if (!r.ok) return false;
            // Réponse servie par le service worker faute de réseau.
            fromCache = r.headers.get('X-SW-Cache') === '1';
            d = await r.json();
        } catch (e) {
            setOffline(true);
            return false;
        }
        if (fromCache) {
            setOffline(true);
            // On préfère le dernier état mémorisé par la page, plus récent.
            if (lsGet(SKEY) || d.version !== version) return false;
        } else {
            setOffline(queued());
            if (d.version !== version) { await flush(); recharger(); return true; }
            saveSnapshot(d.checked || []);
        }
        const q = readQueue();
        const checked = new Set(d.checked || []);
        const want = {};
        document.querySelectorAll('.pub-i').forEach(el => {
            const k = el.dataset.item;
            if (!(k in q)) want[k] = checked.has(k);
        });
        applyState(want);
        return !fromCache;
    }

    // Au chargement : état du serveur, ou hors ligne le dernier état
    // mémorisé ; puis coches en attente par-dessus ; puis envoi de la file.
    async function init() {
        applyState(readQueue());
        ranger();
        const fresh = await poll(true);
        if (!fresh) {
            const snap = lsGet(SKEY);
            if (snap && snap.version === version && Array.isArray(snap.checked)) {
                const want = {};
                document.querySelectorAll('.pub-i').forEach(el => { want[el.dataset.item] = false; });
                snap.checked.forEach(k => { if (k in want) want[k] = true; });
                applyState(want);
            }
            applyState(readQueue());
        }
        if (queued()) { setOffline(true); flush(); }
    }

    // Service worker : seulement en contexte sécurisé (HTTPS ou localhost),
    // sans bruit sinon. Une fois actif, il met en cache cette page et ses
    // CSS/JS (lors de la première visite, la page n'est pas encore contrôlée).
    function registerSW() {
        if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
        navigator.serviceWorker.register('/sw.js')
            .then(() => navigator.serviceWorker.ready)
            .then(reg => {
                const urls = [window.location.href.split('#')[0], `${window.location.origin}${BASE}/etat`];
                document.querySelectorAll('link[rel="stylesheet"][href], script[src]')
                    .forEach(n => urls.push(n.href || n.src));
                if (reg.active) reg.active.postMessage({type: 'cache-urls', urls});
            })
            .catch(() => { /* hors ligne ou refusé : la file d'attente suffit */ });
    }

    // Export texte : repas sans recette, puis articles restant à prendre, par rayon.
    function copyList() {
        const lines = [];
        const nomDe = l => l.querySelector('span').firstChild.textContent.trim();
        const libre = l => !!l.querySelector('.sans-recette');
        const libres = [...document.querySelectorAll('#shop-g .shop-rayon .shop-i')].filter(l => libre(l) && !l.querySelector('.shop-c').checked);
        if (libres.length) lines.push('📝 Repas sans recette (à acheter) :', ...libres.map(l => `- ${nomDe(l)}`), '');
        document.querySelectorAll('#shop-g .shop-rayon').forEach(sec => {
            const items = [...sec.querySelectorAll('.shop-i')].filter(l => !l.querySelector('.shop-c').checked && !libre(l)).map(l => {
                const nom = nomDe(l);
                const q = l.querySelector('small')?.textContent.trim();
                return `- ${nom}${q ? ` (${q})` : ''}`;
            });
            if (items.length) lines.push(`— ${sec.dataset.rayon} —`, ...items, '');
        });
        const btn = $('pub-copy');
        copyText(lines.join('\n').trim()).then(ok => {
            btn.textContent = ok ? '✓ Copié' : '✗ Échec';
            setTimeout(() => { btn.textContent = '📋 Copier'; }, 1500);
        });
    }

    // 🍽 « recettes liées » : au doigt, aucun survol possible → un tap déplie la
    // liste des recettes sous l'ingrédient (sans cocher la case du label).
    document.addEventListener('click', e => {
        const b = e.target.closest('.shop-src');
        if (!b) return;
        e.preventDefault();
        b.closest('.shop-i')?.classList.toggle('src-open');
    });
    // Lien révoqué dès l'ouverture (page 404) : on oublie, rien d'autre.
    if (donnees().revoque) { revoked(); return; }
    document.addEventListener('change', onChange);
    document.addEventListener('click', e => {
        if (e.target.closest('#pub-ranger')) ranger();
        if (e.target.closest('#pub-copy')) copyList();
    });
    // Contenu remplacé (page privée) : nouvelle empreinte, coches en attente par-dessus.
    // Les articles cochés pas encore rangés restent dans leur rayon : rien ne disparaît sous le doigt.
    function relire(enPlace = []) {
        version = donnees().version;
        applyState(readQueue());
        document.querySelectorAll('#pub-pris-g .pub-i').forEach(el => {
            if (enPlace.includes(el.dataset.item)) dansSonRayon(el);
        });
        refreshCounts();
    }
    if (PRIVE) {
        window.CoursesListe = {relire, enPlace: () => [...document.querySelectorAll('#shop-g .pub-i')]
            .filter(el => el.querySelector('.shop-c').checked).map(el => el.dataset.item)};
    }
    setInterval(() => poll(false), REFRESH_MS);
    document.addEventListener('visibilitychange', () => poll(false));
    window.addEventListener('online', () => { flush().then(() => poll(true)); });
    window.addEventListener('offline', () => setOffline(true));
    init();
    if (document.readyState === 'complete') registerSW();
    else window.addEventListener('load', registerSW);
})();
