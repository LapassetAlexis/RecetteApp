/* Faire un retour : bouton, capture de la page, fenêtre d'envoi. Repris de TrainingLog 3.79 (public/feedback.js), sans rien
   qui dépende d'une appli. Aucune dépendance, sauf html-to-image (vendor/) si la capture est voulue.
     const retours = Retours.installer({ version: '1.2.3', ecran: () => 'Accueil', profil: () => 'identifiant local' });
   Un retour envoyé sans réseau est gardé sur le téléphone (IndexedDB) et repart tout seul, sous le même identifiant.
   Le bouton et la fenêtre vivent dans <body>, hors de la racine de l'appli : un rendu ne perd pas le texte en cours. */
(() => {
  'use strict';
  const TEXTE_MAX = 2000;
  const PHOTOS_MAX = 3; // en plus de la capture
  const COTE_CAPTURE = 1280; // px, côté le plus long
  const COTE_PHOTO = 1600;
  const CAPTURE_MS = 6000; // au-delà, la fenêtre s'ouvre sans capture
  const VIDE = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
  const POIDS_MAX = 900 * 1024; // la limite du service est de 1 Mo
  const DEFINITIFS = [400, 409, 413, 415]; // renvoyer la même chose ne servirait à rien
  const ICONE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.2 3.6c-.5.4-1.3.1-1.3-.6V16A2.5 2.5 0 0 1 4 13.5z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M8.5 8.5h7M8.5 11.5h4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  const esc = (v) => String(v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // crypto.randomUUID n'existe pas en http (LivresAudio) : même format, fait à la main
  function uuid() {
    const o = crypto.getRandomValues(new Uint8Array(16));
    o[6] = (o[6] & 0x0f) | 0x40;
    o[8] = (o[8] & 0x3f) | 0x80;
    return [...o].map((x) => x.toString(16).padStart(2, '0')).join('').replace(/^(.{8})(.{4})(.{4})(.{4})/, '$1-$2-$3-$4-');
  }

  // ----- File gardée sur le téléphone : { id, profil, corps } -----
  let baseP = null;
  function magasin(mode, faire) {
    baseP ||= new Promise((ok, non) => {
      const r = indexedDB.open('retours', 1);
      r.onupgradeneeded = () => r.result.createObjectStore('attente', { keyPath: 'id' });
      r.onsuccess = () => ok(r.result);
      r.onerror = () => non(r.error);
    }).catch((e) => { baseP = null; throw e; });
    return baseP.then((b) => new Promise((ok, non) => {
      const t = b.transaction('attente', mode);
      const r = faire(t.objectStore('attente'));
      t.oncomplete = () => ok(r.result);
      t.onerror = t.onabort = () => non(t.error);
    }));
  }
  const file = {
    garder: (x) => magasin('readwrite', (s) => s.put(x)),
    oter: (id) => magasin('readwrite', (s) => s.delete(id)),
    tous: () => magasin('readonly', (s) => s.getAll()),
  };

  function installer(options) {
    const cfg = {
      url: '/api/retours',
      version: '?',
      ecran: () => document.title,
      profil: () => '', // identifiant local : retours gardés et brouillons sont séparés par profil ; le serveur peut le contrôler (profil_local)
      actif: () => true, // faux tant que la personne n'est pas connectée ou que le serveur n'a pas de clé
      ancre: () => null, // élément où ranger le bouton (barre du haut) ; null : bulle flottante
      avant: () => null, // dans l'ancre, élément devant lequel le poser
      obstacles: [], // sélecteurs de ce qui est fixé en bas : la bulle se pose au-dessus
      bibliotheque: null, // '/vendor/html-to-image-1.11.13.js' ; null : pas de capture
      message: null, // (texte, 'ok' | 'erreur') => … ; null : petit message du composant
      historique: true, // le bouton « retour » du téléphone ferme la fenêtre
      envoyer: null, // async (corps, ms) => ({ statut, corps }) ; null : fetch sur url, avec le cookie de l'appli
      ...options,
    };
    const F = { ouverte: false, occupe: false, envoi: false, capture: null, joindre: true, echecCapture: false, ecran: '', texte: '', erreur: '', photos: [], photoOccupe: false, photoErreur: '', id: null, profil: '', seance: 0 };

    const bulle = document.createElement('button');
    bulle.type = 'button';
    bulle.id = 'fb-bubble';
    bulle.className = 'fb-bubble';
    bulle.hidden = true;
    bulle.setAttribute('aria-label', 'Faire un retour');
    bulle.title = 'Faire un retour';
    bulle.innerHTML = ICONE;
    const racine = document.createElement('div');
    racine.id = 'fb-root';
    const annonce = document.createElement('div');
    annonce.className = 'fb-toast';
    annonce.setAttribute('role', 'status');
    annonce.hidden = true;
    document.body.append(bulle, racine, annonce);

    let minuterie = 0;
    function dire(texte, genre) {
      if (cfg.message) { cfg.message(texte, genre); return; }
      annonce.textContent = texte;
      annonce.hidden = false;
      clearTimeout(minuterie);
      minuterie = setTimeout(() => { annonce.hidden = true; }, 6000);
    }

    // ----- Bouton -----
    function placer() {
      let bas = 0;
      for (const sel of cfg.obstacles) {
        for (const el of document.querySelectorAll(sel)) {
          if (el.closest('[hidden]')) continue;
          const r = el.getBoundingClientRect();
          if (r.height > 0 && r.width > 0 && r.top < innerHeight) bas = Math.max(bas, innerHeight - r.top);
        }
      }
      bulle.style.setProperty('--fb-b', bas > 0 ? `${Math.round(bas)}px` : 'env(safe-area-inset-bottom, 0px)');
    }
    function ranger() {
      const barre = cfg.ancre();
      if (!barre) return false;
      if (barre.querySelector('.fb-inbar')) return true;
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'fb-inbar';
      b.setAttribute('aria-label', 'Faire un retour');
      b.title = 'Faire un retour';
      b.innerHTML = ICONE;
      barre.insertBefore(b, cfg.avant(barre));
      return true;
    }
    const profilActuel = () => { try { return String(cfg.profil() ?? ''); } catch { return ''; } }; // appli déconnectée
    let dernierProfil = null;
    // À appeler après chaque rendu de l'appli : le bouton est reposé s'il a disparu.
    function synchroniser() {
      const oui = !!cfg.actif();
      const range = oui && ranger();
      if (!oui) document.querySelectorAll('.fb-inbar').forEach((b) => b.remove());
      document.body.classList.toggle('has-fb', oui && !range);
      bulle.hidden = !oui || F.ouverte || range;
      if (!bulle.hidden) placer();
      const p = oui ? profilActuel() : null;
      if (F.ouverte && p !== F.profil) fermer(); // session finie ou autre profil : le texte reste en brouillon
      if (p !== dernierProfil) { dernierProfil = p; relancer(); }
    }

    // ----- Capture : ce que l'écran montre, sans le bouton ni la fenêtre ; codes masqués, blocs data-private absents -----
    let libP = null;
    function charger() {
      if (window.htmlToImage) return Promise.resolve(window.htmlToImage);
      libP ||= new Promise((ok, non) => {
        const s = document.createElement('script');
        s.src = cfg.bibliotheque;
        s.onload = () => (window.htmlToImage ? ok(window.htmlToImage) : non(new Error('lib')));
        s.onerror = () => { libP = null; s.remove(); non(new Error('lib')); };
        document.head.appendChild(s);
      });
      return libP;
    }
    const visible = (n) => !(['fb-bubble', 'fb-root'].includes(n.id) || (n.classList && (n.classList.contains('fb-inbar') || n.classList.contains('fb-toast'))) || (n.hasAttribute && n.hasAttribute('data-private')));
    // Les barres collantes n'ont pas de défilement dans la copie : rendues à part, posées là où l'écran les montre
    function collantes(H) {
      const l = [];
      for (const el of document.querySelectorAll('body *')) {
        if (getComputedStyle(el).position !== 'sticky' || l.some((o) => o.el.contains(el)) || el.closest('[data-private]')) continue;
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < H) l.push({ el, r, z: parseInt(getComputedStyle(el).zIndex, 10) || 0 });
      }
      return l.sort((a, b) => a.z - b.z);
    }
    // La copie d'une zone qui défile repart du haut. Son contenu est décalé d'autant pendant la copie, qui
    // finit avant l'image suivante : rien ne bouge à l'écran. Rend de quoi tout remettre.
    function decaler() {
      const faits = [];
      for (const el of document.querySelectorAll('body *')) {
        const { scrollLeft: x, scrollTop: y } = el;
        if (!x && !y) continue;
        for (const c of el.children) if (c.style) { faits.push([c, c.style.translate]); c.style.translate = `${-x}px ${-y}px`; }
      }
      return () => { for (const [c, avant] of faits.splice(0)) c.style.translate = avant; };
    }
    async function capturer() {
      const lib = await charger();
      const H = innerHeight;
      const k = Math.min(window.devicePixelRatio || 1, 2);
      // Sans ce qui est plus bas que l'écran (longue liste : plusieurs secondes) ni les images pas encore
      // chargées (un bouton coupé garde tout : il recentre son contenu) ; une image qui ne répond plus laisse un vide au lieu de faire échouer toute la capture
      const absents = new Set([...document.querySelectorAll('body *')].filter((el) => (el.getBoundingClientRect().top >= H && !el.parentElement.closest('button')) || (el.tagName === 'IMG' && !(el.complete && el.naturalWidth))));
      const opts = { pixelRatio: k, skipFonts: true, cacheBust: false, imagePlaceholder: VIDE, filter: (n) => !absents.has(n) && visible(n) };
      document.body.classList.add('fb-shot');
      let toile;
      let remettre = () => {};
      try {
        const barres = collantes(H);
        const fond = [document.body, document.documentElement].map((e) => getComputedStyle(e).backgroundColor).find((c) => c && c !== 'rgba(0, 0, 0, 0)') || '#ffffff';
        remettre = decaler();
        requestAnimationFrame(remettre);
        toile = await lib.toCanvas(document.body, { ...opts, backgroundColor: fond, width: document.documentElement.clientWidth || innerWidth, height: H, style: { margin: '0', marginTop: `${-Math.round(scrollY)}px` } });
        for (const { el, r } of barres) {
          const c = await lib.toCanvas(el, { ...opts, width: Math.round(r.width), height: Math.round(r.height), style: { margin: '0', position: 'static', top: 'auto' } });
          toile.getContext('2d').drawImage(c, r.left * k, r.top * k, r.width * k, r.height * k);
        }
      } finally { remettre(); document.body.classList.remove('fb-shot'); }
      return enJpeg(toile, toile.width, toile.height, COTE_CAPTURE);
    }

    // ----- Images : redessinées en JPEG, donc sans position GPS ni données de l'appareil -----
    const poids = (u) => Math.floor((u.length - u.indexOf(',') - 1) * 3 / 4);
    function enJpeg(source, l0, h0, cote) {
      const k = Math.min(1, cote / Math.max(l0, h0));
      const c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(l0 * k));
      c.height = Math.max(1, Math.round(h0 * k));
      const ctx = c.getContext('2d');
      ctx.fillStyle = '#fff';
      ctx.fillRect(0, 0, c.width, c.height);
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(source, 0, 0, c.width, c.height);
      for (let q = 0.86; q > 0.3; q -= 0.12) {
        const url = c.toDataURL('image/jpeg', q);
        if (poids(url) <= POIDS_MAX) return { url, w: c.width, h: c.height };
      }
      throw new Error('Photo trop lourde, même réduite');
    }
    async function lirePhoto(f) {
      let img;
      try { img = await createImageBitmap(f, { imageOrientation: 'from-image' }); } catch {
        const url = URL.createObjectURL(f);
        try {
          img = new Image();
          img.src = url;
          await img.decode();
        } catch { throw new Error('Photo illisible (format non pris en charge)'); } finally { URL.revokeObjectURL(url); }
      }
      const r = enJpeg(img, img.naturalWidth || img.width, img.naturalHeight || img.height, COTE_PHOTO);
      if (img.close) img.close();
      return r;
    }
    async function ajouterPhotos(fichiers) {
      const l = fichiers.slice(0, Math.max(0, PHOTOS_MAX - F.photos.length));
      if (!l.length) return;
      const { seance } = F;
      F.photoOccupe = true;
      F.photoErreur = '';
      F.id = null;
      afficher();
      for (const f of l) {
        try {
          const p = await lirePhoto(f);
          if (F.seance !== seance || !F.ouverte) return; // fermée entre-temps
          F.photos.push(p);
        } catch (e) {
          if (F.seance !== seance || !F.ouverte) return;
          F.photoErreur = e.message;
        }
      }
      if (fichiers.length > l.length) F.photoErreur = `${PHOTOS_MAX} photos au plus : les autres ne sont pas jointes.`;
      F.photoOccupe = false;
      afficher();
    }

    // ----- Fenêtre -----
    // Brouillon : ce qui est écrit et pas encore dans la file, à chaque lettre. Un par profil.
    const COMMUN = 'retours.brouillon'; // appli sans profils, ou version d'avant : le premier profil ouvert le reprend
    const cleBrouillon = (p) => (p ? `${COMMUN}:${p}` : COMMUN);
    function lireBrouillon(p) {
      try {
        const sien = localStorage.getItem(cleBrouillon(p)) || '';
        const ancien = p && !sien && localStorage.getItem(COMMUN);
        if (!ancien) return sien;
        localStorage.setItem(cleBrouillon(p), ancien);
        localStorage.removeItem(COMMUN);
        return ancien;
      } catch { return ''; }
    }
    const garderBrouillon = (t, p) => { try { if (t) localStorage.setItem(cleBrouillon(p), t); else localStorage.removeItem(cleBrouillon(p)); } catch { /* stockage plein */ } };
    // Texte refusé après coup : remis à la suite de ce qui est écrit, sans rien couper même s'il dépasse la limite
    function rendreTexte(texte, p) {
      const ici = F.ouverte && !F.envoi && F.profil === p;
      const tout = [ici ? F.texte : lireBrouillon(p), texte].filter(Boolean).join('\n\n');
      garderBrouillon(tout, p);
      if (!ici) return;
      const zone = document.getElementById('fb-text');
      const [a, b] = [zone.selectionStart, zone.selectionEnd];
      zone.value = tout;
      zone.setSelectionRange(a, b);
      zone.dispatchEvent(new Event('input', { bubbles: true }));
    }

    function afficher() {
      if (!F.ouverte) { racine.innerHTML = ''; return; }
      const n = F.texte.length;
      const capture = F.capture
        ? `<div class="fb-shot-box ${F.joindre ? '' : 'off'}"><img class="fb-preview" src="${F.capture.url}" alt="Capture de la page" width="${F.capture.w}" height="${F.capture.h}">
            <label class="fb-toggle"><input type="checkbox" id="fb-shot-on" ${F.joindre ? 'checked' : ''} ${F.envoi ? 'disabled' : ''}> <span>Joindre la capture d’écran</span></label></div>`
        : F.echecCapture ? '<p class="fb-doux">Capture impossible sur cet écran : le retour partira sans elle.</p>' : '';
      racine.innerHTML = `<div class="fb-backdrop" data-fb="annuler"></div>
        <div class="fb-modal" role="dialog" aria-modal="true" aria-labelledby="fb-title">
          <h2 id="fb-title">Faire un retour</h2>
          <p class="fb-doux">Écran : ${esc(F.ecran)}</p>
          <label class="fb-label" for="fb-text">Ton retour (bug, idée, remarque)</label>
          <textarea class="fb-text" id="fb-text" rows="5" maxlength="${TEXTE_MAX}" placeholder="Ce qui ne va pas, ce que tu aimerais…" ${F.envoi ? 'disabled' : ''}>\n${esc(F.texte)}</textarea>
          <div class="fb-count fb-doux ${n > TEXTE_MAX - 100 ? 'near' : ''}" id="fb-count">${n} / ${TEXTE_MAX}</div>
          ${capture}
          <div class="fb-photos"><p class="fb-label">Photos <span class="fb-doux">(${PHOTOS_MAX} au plus)</span></p>
            ${F.photos.length ? `<div class="fb-thumbs">${F.photos.map((p, i) => `<div class="fb-thumb"><img src="${p.url}" alt="Photo ${i + 1}"><button type="button" class="fb-thumb-del" data-fb="oter" data-i="${i}" aria-label="Retirer la photo ${i + 1}" ${F.envoi ? 'disabled' : ''}>×</button></div>`).join('')}</div>` : ''}
            ${F.photoOccupe ? '<p class="fb-doux">Préparation de la photo…</p>' : ''}
            ${F.photos.length < PHOTOS_MAX && !F.envoi ? `<div class="fb-photo-pick"><label class="fb-btn" for="fb-cam">Prendre une photo</label><label class="fb-btn" for="fb-gal">Galerie</label></div>
            <input type="file" id="fb-cam" accept="image/*" capture="environment" hidden><input type="file" id="fb-gal" accept="image/*" multiple hidden>` : ''}
            ${F.photoErreur ? `<p class="fb-photo-err" role="alert">${esc(F.photoErreur)}</p>` : ''}
            <p class="fb-doux">Réduites, sans position GPS ni données de l’appareil.</p></div>
          ${F.erreur ? `<p class="fb-error" role="alert">${esc(F.erreur)}</p>` : ''}
          <div class="fb-actions">
            <button type="button" class="fb-btn" data-fb="annuler" ${F.envoi ? 'disabled' : ''}>Annuler</button>
            <button type="button" class="fb-btn fb-btn-fort" data-fb="envoyer" ${F.envoi || F.photoOccupe || !F.texte.trim() ? 'disabled' : ''}>${F.envoi ? 'Envoi…' : F.erreur ? 'Réessayer' : 'Envoyer'}</button>
          </div></div>`;
    }

    // Bouton « retour » du téléphone. Une appli qui écoute popstate appelle retourArriere() en premier et s'arrête si c'est vrai.
    let entree = false; // notre entrée d'historique est en place
    let ignorer = 0; // retours en arrière faits par nous
    function retourArriere() {
      if (ignorer > 0) { ignorer--; return true; }
      if (!entree) return false;
      entree = false;
      if (F.ouverte) fermer(true);
      return true;
    }
    if (cfg.historique === true) addEventListener('popstate', retourArriere);

    async function ouvrir() {
      if (F.occupe || F.ouverte || !cfg.actif()) return;
      F.occupe = true;
      const profil = profilActuel();
      const bouton = document.querySelector('.fb-inbar') || bulle;
      bouton.classList.add('busy');
      Object.assign(F, { ecran: String(cfg.ecran() || '?').slice(0, 120), capture: null, echecCapture: false, photos: [], photoOccupe: false, photoErreur: '', erreur: '', id: null });
      if (cfg.bibliotheque) try { F.capture = await Promise.race([capturer(), new Promise((_, non) => { setTimeout(non, CAPTURE_MS, new Error('délai')); })]); } catch { F.echecCapture = true; }
      bouton.classList.remove('busy');
      F.occupe = false;
      if (!cfg.actif() || profilActuel() !== profil) { F.capture = null; return; } // déconnecté pendant la capture
      F.ouverte = true;
      F.seance++;
      F.profil = profil;
      F.joindre = !!F.capture;
      F.texte = lireBrouillon(profil);
      document.body.classList.add('fb-open');
      if (cfg.historique) { history.pushState({ ...history.state, fb: 1 }, ''); entree = true; }
      synchroniser();
      afficher();
      document.getElementById('fb-text').focus();
    }
    function fermer(parRetour) {
      Object.assign(F, { ouverte: false, envoi: false, capture: null, photos: [], photoOccupe: false, photoErreur: '' });
      document.body.classList.remove('fb-open');
      afficher();
      synchroniser();
      if (parRetour !== true && entree) { entree = false; ignorer++; history.back(); }
    }

    // ----- Envoi -----
    async function parFetch(corps, ms) {
      const r = await fetch(cfg.url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corps), signal: AbortSignal.timeout(ms) });
      return { statut: r.status, corps: await r.json().catch(() => null) };
    }
    // { etat: 'recu' | 'garde' } : le serveur l'a ; { refus } : il n'en veut pas ; { attente } : à renvoyer
    // seul : l'échec ne concerne que ce retour, les suivants peuvent partir
    const enCours = new Set();
    async function essayer(corps, profil) {
      enCours.add(corps.id);
      try { return await essayerUn(profil ? { ...corps, profil_local: profil } : corps); } finally { enCours.delete(corps.id); }
    }
    async function essayerUn(corps) {
      let r;
      try { r = await (cfg.envoyer || parFetch)(corps, corps.photos.length ? 60000 : 20000); } catch { return { attente: 'Pas de réseau' }; }
      const j = r.corps || {};
      if (r.statut >= 200 && r.statut < 300 && ['recu', 'garde'].includes(j.etat)) return { etat: j.etat };
      const message = [j.message, j.error].find((m) => typeof m === 'string' && m) || null; // « error » : TrainingLog et RecetteApp
      if (DEFINITIFS.includes(r.statut)) return { refus: message || 'Le serveur a refusé ce retour.' };
      return { attente: message || 'Le serveur ne répond pas', seul: ![401, 403, 429, 502, 503, 504].includes(r.statut) };
    }

    async function envoyer() {
      const texte = F.texte.trim();
      if (!texte || F.envoi || F.photoOccupe) return;
      const { seance, profil, texte: ecrit } = F;
      const ici = () => F.ouverte && F.seance === seance; // fermée entre-temps : la fenêtre suivante n'est pas la nôtre
      F.envoi = true;
      F.erreur = '';
      afficher();
      F.id ||= uuid();
      const corps = { id: F.id, texte, ecran: F.ecran, version: String(cfg.version), ecrit_le: new Date().toISOString(), photos: [...(F.capture && F.joindre ? [F.capture.url] : []), ...F.photos.map((p) => p.url)] };
      let garde = true;
      try { await file.garder({ id: corps.id, profil, corps }); } catch { garde = false; }
      if (garde && lireBrouillon(profil) === ecrit) garderBrouillon('', profil); // il est dans la file
      const r = await essayer(corps, profil);
      if (garde && !r.attente) await file.oter(corps.id).catch(() => {});
      if (r.refus || (r.attente && !garde)) {
        // Rien n'est gardé ailleurs : le texte reste dans la fenêtre, ou revient en brouillon si elle est fermée
        if (!ici()) {
          if (garde) rendreTexte(ecrit, profil);
          dire(r.refus ? `Ton retour a été refusé (${r.refus}). Son texte est revenu dans « Faire un retour ».` : `${r.attente}. Ton retour n’est pas parti : son texte est dans « Faire un retour ».`, 'erreur');
          return;
        }
        F.envoi = false;
        if (r.refus) F.id = null;
        F.erreur = r.refus || `${r.attente}. Rien n’est parti : ton texte reste ici, réessaie.`;
        const rendu = garde && lireBrouillon(profil); // un autre retour refusé pendant celui-ci
        if (rendu) F.texte += `\n\n${rendu}`;
        garderBrouillon(F.texte, profil);
        afficher();
        return;
      }
      if (!garde && lireBrouillon(profil) === ecrit) garderBrouillon('', profil);
      if (ici()) { F.texte = ''; fermer(); }
      if (r.etat === 'recu') dire('Merci ! Retour envoyé.', 'ok');
      else if (r.etat === 'garde') dire('Merci ! Retour bien enregistré. Il sera transmis tout seul.', 'ok');
      else dire(`${r.attente} : ton retour est gardé sur cet appareil. Il partira tout seul.`, 'ok');
    }

    // Renvoie ce qui attend sur le téléphone, pour le profil en cours seulement.
    let relance = null;
    function relancer() {
      relance ||= (async () => {
        if (!cfg.actif()) return;
        const profil = profilActuel();
        for (const x of (await file.tous()).filter((y) => y.profil === profil)) {
          if (F.envoi || !cfg.actif() || profilActuel() !== profil) return;
          if (enCours.has(x.id)) continue;
          const r = await essayer(x.corps, profil);
          if (r.attente && r.seul) continue;
          if (r.attente) return;
          await file.oter(x.id);
          if (r.etat) { dire('Ton retour gardé sur cet appareil est parti.', 'ok'); continue; }
          rendreTexte(x.corps.texte, profil);
          dire(`Un retour gardé a été refusé (${r.refus}). Son texte est revenu dans « Faire un retour ».`, 'erreur');
        }
      })().catch(() => { /* stockage indisponible */ }).finally(() => { relance = null; });
      return relance;
    }
    addEventListener('online', relancer);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) relancer(); });
    setInterval(() => { if (!document.hidden) relancer(); }, 5 * 60e3);

    // ----- Gestes -----
    addEventListener('resize', () => { if (!bulle.hidden) placer(); });
    document.addEventListener('click', (ev) => {
      if (ev.target.closest && ev.target.closest('.fb-inbar, #fb-bubble')) { ev.stopPropagation(); ouvrir(); }
    }, true);
    racine.addEventListener('click', (ev) => {
      ev.stopPropagation();
      const el = ev.target.closest('[data-fb]');
      if (!el || el.disabled) return;
      if (el.dataset.fb === 'annuler' && !F.envoi) {
        if (!F.erreur && !el.matches('.fb-backdrop')) garderBrouillon('', F.profil); // à côté de la fenêtre : le texte reste
        fermer();
      }
      if (el.dataset.fb === 'envoyer') envoyer();
      if (el.dataset.fb === 'oter') { F.photos.splice(Number(el.dataset.i), 1); F.photoErreur = ''; F.id = null; afficher(); }
    });
    racine.addEventListener('input', (ev) => {
      ev.stopPropagation();
      if (ev.target.id !== 'fb-text') return;
      F.texte = ev.target.value;
      garderBrouillon(F.texte, F.profil);
      F.id = null; // un autre texte est un autre retour
      const c = document.getElementById('fb-count');
      c.textContent = `${F.texte.length} / ${TEXTE_MAX}`;
      c.classList.toggle('near', F.texte.length > TEXTE_MAX - 100);
      racine.querySelector('[data-fb="envoyer"]').disabled = F.envoi || F.photoOccupe || !F.texte.trim();
    });
    racine.addEventListener('change', (ev) => {
      ev.stopPropagation();
      if (ev.target.id === 'fb-cam' || ev.target.id === 'fb-gal') {
        const l = [...ev.target.files];
        ev.target.value = '';
        ajouterPhotos(l);
      } else if (ev.target.id === 'fb-shot-on') {
        F.joindre = ev.target.checked;
        F.id = null;
        racine.querySelector('.fb-shot-box').classList.toggle('off', !F.joindre);
      }
    });
    racine.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && !F.envoi) { ev.preventDefault(); fermer(); } });

    synchroniser();
    return { ouvrir, fermer, synchroniser, retourArriere, relancer, etat: F };
  }

  window.Retours = { installer };
})();
