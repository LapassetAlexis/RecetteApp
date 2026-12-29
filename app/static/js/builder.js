// Constructeur de planning (page « /planifier ») : état, grille, groupes de midis,
// période « Du / Au », sérialisation et envoi du formulaire.
// Données serveur lues dans #page-data : {builder, saved, valide, nb_jours}.
//
// Les fonctions pures (sans accès au DOM) sont exposées sur `window.Builder`
// pour être testables : initialState, hydrateBuilder, nbDaysInitial,
// activeDaysFor, midiEditorDay, consolidateGroups, rangeDays, serialize…
(function () {
    'use strict';

    // ══ Fonctions pures ═════════════════════════════════════════════════
    const JOURS_FR = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'];
    const cap1 = s => s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
    // Une couleur distincte par groupe possible (7 midis au plus = 7 groupes).
    // Fond des pastilles « G1… » en texte blanc : chaque teinte atteint 4,5:1
    // (tests/test_jetons_contraste.py).
    const GROUP_COLORS = ['#b25e14', '#1e864a', '#8e44ad', '#277ab1', '#c0392b', '#d52f81', '#6d4c41'];
    // Convives par défaut, du lundi au dimanche (sans semaine précédente à suivre).
    const DEFAULT_PERS = [2, 2, 2, 2, 2, 4, 4];
    // Convives du jour `d` (1..7) d'une période : ceux du VRAI jour de la semaine.
    function persDuJour(convives, start, d) {
        const c = Array.isArray(convives) && convives.length === 7 ? convives : DEFAULT_PERS;
        return c[((start ? (start.getDay() + 6) % 7 : 0) + d - 1) % 7];
    }
    // Jours de la période (début, n jours) déjà prévus par une semaine validée :
    // {jours: [Date], titre, libre: Date} (libre : premier jour non prévu), ou null.
    function recouvrement(prevues, start, n) {
        if (!start || !(prevues || []).length) return null;
        const jour = i => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
        const de = dt => prevues.find(s => s.debut <= isoDate(dt) && isoDate(dt) <= s.fin);
        const jours = Array.from({length: n}, (_, i) => jour(i)).filter(de);
        if (!jours.length) return null;
        let i = 0;
        while (de(jour(i))) i++;
        return {jours, titre: de(jours[0]).titre, libre: jour(i)};
    }
    const DEFAULT_GROUPS = [1, 1, 2, 2, 2, 3, 4];
    const BASES = ['Viande', 'Poisson', 'Œuf', 'Légume', 'Féculent', 'Végé'];
    // Repas qui NE sont PAS un plat principal midi/soir (exclus du picker « principal »).
    const NON_REPAS = ['Dessert', 'Boisson', 'Apéro', 'Goûter', 'Petit dej'];

    // « AAAA-MM-JJ » → Date locale, ou null si vide/invalide.
    function parseDate(v) {
        const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v || '');
        if (!m) return null;
        const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
        return isNaN(d.getTime()) ? null : d;
    }
    function isoDate(d) {
        return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    }
    // Libellé du jour `idx` (1..7) du planning, DÉRIVÉ de la date de début :
    // vrai jour de semaine + date. {court:'Lun', long:'Lundi', date:'13/07'}.
    function dayInfo(start, idx) {
        if (!start) return { court: 'J' + idx, long: 'Jour ' + idx, date: '' };
        const dt = new Date(start);
        dt.setDate(dt.getDate() + (idx - 1));
        const nom = JOURS_FR[(dt.getDay() + 6) % 7];   // JS: 0=dimanche → 0=lundi
        const dd = String(dt.getDate()).padStart(2, '0');
        const mm = String(dt.getMonth() + 1).padStart(2, '0');
        return { court: cap1(nom.slice(0, 3)), long: cap1(nom), date: `${dd}/${mm}` };
    }

    // Bases acceptées comme accompagnement : légume/féculent (briques) + recettes légume.
    function isSideItem(it) {
        const base = it.base || [];
        if (it.nature === 'Ingrédient') return base.includes('Légume') || base.includes('Féculent');
        return base.includes('Légume');  // recette : accompagnement = garniture de légume
    }
    function isMainItem(it) {
        if (it.nature === 'Ingrédient') return true;          // brique = composant de repas
        const repas = it.repas || [];
        if (!repas.length) return true;                        // non classé : on garde
        return repas.some(r => !NON_REPAS.includes(r));        // au moins un type « repas »
    }

    // Entrée : recette classée « Entrée » ou soupe.
    const isEntreeItem = it => (it.repas || []).includes('Entrée') || (it.tags || []).includes('Soupe')
        || /soupe|velout|potage/i.test(it.nom || '');

    // État : 14 cases indexées "jour:moment".
    function initialState() {
        const state = {};
        for (let d = 1; d <= 7; d++) {
            for (const m of ['midi', 'soir']) {
                state[d + ':' + m] = {
                    jour: d, moment: m,
                    persons: DEFAULT_PERS[d - 1],
                    group: m === 'midi' ? DEFAULT_GROUPS[d - 1] : null,
                    main: null, autres: [], accompagnements: [],
                };
            }
        }
        return state;
    }

    // Brouillon rouvert : période enregistrée (`saved`, 1..7) si connue, sinon
    // dernier jour porteur d'un repas (anciens brouillons). Sinon semaine pleine.
    function nbDaysInitial(builder, saved) {
        const n = parseInt(saved);
        if (Number.isFinite(n) && n >= 1 && n <= 7) return n;
        let maxJour = 0;
        if (Array.isArray(builder)) {
            for (const c of builder) {
                if (c && (parseInt(c.persons) || 0) > 0) maxJour = Math.max(maxJour, parseInt(c.jour) || 0);
            }
        }
        return maxJour > 0 ? maxJour : 7;
    }
    // Remplit `activeDays` avec {1..n} (n borné 1..7).
    function setNbDays(activeDays, n) {
        n = Math.max(1, Math.min(7, n));
        activeDays.clear();
        for (let d = 1; d <= n; d++) activeDays.add(d);
        return activeDays;
    }
    const activeDaysFor = n => setNbDays(new Set(), n);

    // Hydratation depuis un brouillon : on écrase les cases avec les données
    // sauvegardées (persons/group/main/accompagnements). Les noms sont dans le
    // JSON, pas besoin du catalogue.
    function hydrateBuilder(state, cases) {
        if (!Array.isArray(cases)) return state;
        for (const c of cases) {
            if (!c || typeof c !== 'object') continue;
            const key = c.jour + ':' + c.moment;
            const cell = state[key];
            if (!cell) continue;
            const p = parseInt(c.persons);
            cell.persons = Number.isFinite(p) && p >= 0 ? p : cell.persons;
            if (c.moment === 'midi') {
                const g = parseInt(c.group);
                if (Number.isFinite(g)) cell.group = g;
            }
            cell.main = (c.main && c.main.nom) ? platItem(c.main) : null;
            cell.autres = Array.isArray(c.autres) ? c.autres.filter(a => a && a.nom).map(platItem) : [];
            if (!cell.main && cell.autres.length) cell.main = cell.autres.shift();
            cell.accompagnements = Array.isArray(c.accompagnements)
                ? c.accompagnements.filter(a => a && a.nom).map(sideItem)
                : [];
        }
        return state;
    }

    // Accompagnement d'une case ; `entree` : servi avant le plat (soupe).
    function sideItem(a) {
        const it = { notion_id: a.notion_id || '', nom: a.nom, nature: a.nature || 'Recette',
                     libre: !!a.libre || !a.notion_id };
        if (a.entree) it.entree = true;
        return it;
    }
    // Pose l'entrée du repas (une seule, en tête des accompagnements).
    function setEntree(c, item) {
        c.accompagnements = [{ ...sideItem(item), entree: true },
                             ...c.accompagnements.filter(a => !a.entree && a.nom !== item.nom)];
        return c;
    }

    // Plat à l'unité : « 1 pizza », « 2 pizzas ».
    const UNITES_MAX = 20;
    const plurielUnite = (u, n) => (n > 1 && !/[sxz]$/i.test(u) ? u + 's' : u);
    const uniteLabel = it => `${it.unites || 1} ${plurielUnite(it.unite, it.unites || 1)}`;
    const cloneItem = it => ({ ...it });
    // Plat d'une case : {notion_id, nom, nature, libre[, parts]} (`parts` :
    // parts réglées à la main quand le repas a plusieurs plats).
    function platItem(m) {
        const it = { notion_id: m.notion_id || '', nom: m.nom, nature: m.nature || 'Recette',
                     libre: !!m.libre || !m.notion_id };
        // Restes d'un autre repas (« 3:midi ») : ni recette, ni repas libre.
        if (m.reste_de) return { notion_id: '', nom: m.nom, nature: 'Restes', libre: false, reste_de: String(m.reste_de) };
        const p = parseInt(m.parts);
        if (Number.isFinite(p) && p > 0) it.parts = Math.min(99, p);
        // Recette à l'unité (« pizza ») : le plat se compte en unités (1 par défaut).
        if (m.unite) {
            it.unite = String(m.unite);
            const u = parseInt(m.unites);
            it.unites = Number.isFinite(u) && u > 0 ? Math.min(UNITES_MAX, u) : 1;
        }
        return it;
    }
    function stepUnites(c, i, delta) {
        const it = platsOf(c)[i];
        if (!it || !it.unite) return c;
        it.unites = Math.max(1, Math.min(UNITES_MAX, (it.unites || 1) + delta));
        return c;
    }

    // ── Plusieurs plats sur un repas ───────────────────────────────────
    // Une case porte un plat principal (`main`, avec les accompagnements) et
    // des plats en plus (`autres`, « Ajouter un plat »). Les convives de la case
    // se répartissent sur les plats : convives ÷ plats, arrondi au supérieur,
    // sauf parts réglées à la main.
    const platsOf = c => (c.main ? [c.main, ...(c.autres || [])] : []);
    function defaultParts(persons, n) {
        if (n <= 1) return Math.max(0, persons);
        return Math.max(1, Math.ceil(Math.max(0, persons) / n));
    }
    function partsFor(c, i) {
        const plats = platsOf(c);
        const it = plats[i];
        if (!it) return 0;
        return plats.length > 1 && it.parts > 0 ? it.parts : defaultParts(c.persons, plats.length);
    }
    // Parts d'un plat − / + (1..99) : le réglage devient manuel.
    function stepParts(c, i, delta) {
        const it = platsOf(c)[i];
        if (!it) return c;
        it.parts = Math.max(1, Math.min(99, partsFor(c, i) + delta));
        return c;
    }
    function addPlat(c, item) {
        if (!c.main) c.main = item;
        else (c.autres = c.autres || []).push(item);
        return c;
    }
    // Retire le plat n° i ; le principal retiré, le suivant prend sa place
    // (et garde les accompagnements). Un plat seul n'a plus de parts propres.
    function removePlat(c, i) {
        const autres = c.autres || [];
        if (i === 0) c.main = autres.length ? autres.shift() : null;
        else autres.splice(i - 1, 1);
        c.autres = autres;
        if (!c.main) c.accompagnements = [];
        else if (!autres.length) delete c.main.parts;
        return c;
    }
    function clearMeal(c) { c.main = null; c.autres = []; c.accompagnements = []; }
    // Repas de `src` recopié dans `dst` (plats, parts, accompagnements).
    function copyMealInto(dst, src) {
        dst.main = src.main ? cloneItem(src.main) : null;
        dst.autres = (src.autres || []).map(cloneItem);
        dst.accompagnements = src.accompagnements.map(cloneItem);
    }

    // ── Groupes de midis : 1 seul repas par groupe ─────────────────────
    // Le repas d'un groupe est édité sur le PREMIER jour ACTIF du groupe ; les
    // autres midis du groupe le suivent en lecture seule.
    function midiEditorDay(state, activeDays, group) {
        for (let d = 1; d <= 7; d++) {
            const c = state[d + ':midi'];
            if (c.group === group && c.persons > 0 && activeDays.has(d)) return d;
        }
        return null;
    }
    // Rassemble le repas de chaque groupe sur son jour éditeur (migre depuis un
    // suiveur si besoin) et vide les suiveurs → un seul choix par groupe.
    function consolidateGroups(state, activeDays) {
        const byGroup = {};
        for (let d = 1; d <= 7; d++) {
            const c = state[d + ':midi'];
            (byGroup[c.group] = byGroup[c.group] || []).push(c);
        }
        for (const g in byGroup) {
            const all = byGroup[g];                      // triés par jour croissant
            const active = all.filter(c => c.persons > 0 && activeDays.has(c.jour));
            if (!active.length) continue;
            const editor = active[0];
            const src = all.find(c => c.main);           // repas existant (actif ou non)
            if (src && src !== editor) {
                editor.main = src.main;
                editor.autres = src.autres || [];
                editor.accompagnements = src.accompagnements;
            }
            all.forEach(c => { if (c !== editor) clearMeal(c); });
        }
        return state;
    }

    // Période « Du / Au » : nombre de jours (borné 1..7) et message d'aide.
    // Sans les deux dates, la durée courante est gardée et le message inchangé (null).
    function rangeDays(start, end, current) {
        if (!(start && end)) return { n: current, hint: null };
        const diff = Math.round((end - start) / 86400000);   // jours d'écart
        if (diff < 0) return { n: 1, hint: 'La date de fin doit suivre la date de début — période ramenée à 1 jour.' };
        if (diff > 6) return { n: 7, hint: 'Période limitée à 7 jours maximum.' };
        const n = diff + 1;
        return { n, hint: `Période du planning : ${n} jour${n > 1 ? 's' : ''} (jour 1 = date de début, max 7 jours).` };
    }

    // Grille → liste de cases envoyée au serveur (champ `meals`).
    function serialize(state, activeDays) {
        consolidateGroups(state, activeDays);  // 1 repas par groupe (sur le jour éditeur) avant envoi
        syncRestes(state, activeDays);
        return Object.values(state).map(c => {
            // Jour non sélectionné : émis « absent » (persons 0, sans repas) → il
            // atterrit dans off_meals côté serveur. L'état mémoire n'est pas muté :
            // re-sélectionner le jour restaure le repas saisi.
            const on = activeDays.has(c.jour);
            const o = { jour: c.jour, moment: c.moment, persons: on ? c.persons : 0 };
            if (c.moment === 'midi') o.group = c.group;
            const plats = on ? platsOf(c) : [];
            const ser = (it, multi) => {
                const x = { notion_id: it.notion_id, nom: it.nom, nature: it.nature, libre: !!it.libre };
                if (it.reste_de) x.reste_de = it.reste_de;
                if (multi && it.parts > 0) x.parts = it.parts;
                if (it.unite) { x.unite = it.unite; x.unites = it.unites || 1; }
                return x;
            };
            if (plats.length) o.main = ser(plats[0], plats.length > 1);
            if (plats.length > 1) o.autres = plats.slice(1).map(it => ser(it, true));
            o.accompagnements = on
                ? c.accompagnements.map(sideItem)
                : [];
            return o;
        });
    }
    // Au moins un repas principal sur une case active avec des convives.
    const hasMainMeal = (state, activeDays) =>
        Object.values(state).some(c => activeDays.has(c.jour) && c.persons > 0 && c.main);

    // Empreinte de la grille (période + cases sérialisées) : comparée à celle du
    // dernier enregistrement pour l'alerte « modifications non enregistrées ».
    function snapshot(state, activeDays, weekStart) {
        return JSON.stringify([weekStart || '', serialize(state, activeDays)]);
    }

    // Convives − / + : pas de 1, borné 0..20 (comme le champ numérique).
    function stepPersons(p, delta) {
        return Math.max(0, Math.min(20, (parseInt(p) || 0) + delta));
    }

    // ── Copier / déplacer / restes ─────────────────────────────────────
    // Case active : jour dans la période et convives > 0.
    const isActiveCell = (c, activeDays) => !!c && c.persons > 0 && activeDays.has(c.jour);

    // Groupe « propre » pour le midi du jour `day` : un groupe sans autre midi
    // actif (de préférence totalement inutilisé). Garde le groupe actuel s'il
    // est déjà seul. 7 couleurs pour 7 midis : il reste toujours un groupe libre.
    function freeGroup(state, activeDays, day) {
        const others = [];
        for (let d = 1; d <= 7; d++) if (d !== day) others.push(state[d + ':midi']);
        const usedActive = new Set(others.filter(c => isActiveCell(c, activeDays)).map(c => c.group));
        const usedAll = new Set(others.map(c => c.group));
        const own = state[day + ':midi'].group;
        if (!usedActive.has(own)) return own;
        const n = GROUP_COLORS.length;
        for (let g = 1; g <= n; g++) if (!usedAll.has(g)) return g;
        for (let g = 1; g <= n; g++) if (!usedActive.has(g)) return g;
        return Math.max(n, ...usedAll) + 1;
    }

    // Sort le midi du jour `day` de son groupe vers un groupe propre. S'il
    // portait le repas du groupe (jour éditeur), ce repas passe au midi actif
    // suivant du groupe pour que les autres jours le gardent.
    function detachMidi(state, activeDays, day) {
        const cell = state[day + ':midi'];
        const g = freeGroup(state, activeDays, day);
        if (g === cell.group) return state;
        if (midiEditorDay(state, activeDays, cell.group) === day && cell.main) {
            for (let d = 1; d <= 7; d++) {
                const c = state[d + ':midi'];
                if (d !== day && c.group === cell.group && isActiveCell(c, activeDays)) {
                    copyMealInto(c, cell);
                    break;
                }
            }
        }
        cell.group = g;
        return state;
    }

    // Midi qui ne porte pas lui-même le repas de son groupe (lecture seule).
    function isFollowerMidi(state, activeDays, c) {
        if (c.moment !== 'midi') return false;
        const ed = midiEditorDay(state, activeDays, c.group);
        return ed !== null && ed !== c.jour;
    }

    // Cases de la période vers lesquelles copier/déplacer le repas de `fromKey` :
    // cases actives, hors la source et hors les midis du même groupe qu'elle
    // (ils partagent déjà son repas). Ordre de la grille.
    function mealTargets(state, activeDays, fromKey) {
        const src = state[fromKey];
        const out = [];
        for (let d = 1; d <= 7; d++) {
            for (const m of ['midi', 'soir']) {
                const key = d + ':' + m;
                const c = state[key];
                if (key === fromKey || !isActiveCell(c, activeDays)) continue;
                if (src.moment === 'midi' && m === 'midi' && c.group === src.group) continue;
                out.push(key);
            }
        }
        return out;
    }

    // Copie le repas (plat + accompagnements) de `fromKey` vers `toKey`. Un midi
    // cible qui suivait le repas d'un autre jour est d'abord sorti de son groupe.
    // Renvoie false si la copie est impossible (source vide, cible invalide).
    function copyMeal(state, activeDays, fromKey, toKey) {
        const src = state[fromKey];
        const dst = state[toKey];
        if (!src || !src.main || !dst || fromKey === toKey) return false;
        if (!mealTargets(state, activeDays, fromKey).includes(toKey)) return false;
        if (isFollowerMidi(state, activeDays, dst)) detachMidi(state, activeDays, dst.jour);
        copyMealInto(dst, src);
        return true;
    }

    // Déplace : copie puis vide la source ; les restes prévus suivent le repas.
    function moveMeal(state, activeDays, fromKey, toKey) {
        const suivent = Object.values(state).filter(c => c.main && c.main.reste_de
            && mealSource(state, activeDays, c.main.reste_de) === state[fromKey]);
        if (!copyMeal(state, activeDays, fromKey, toKey)) return false;
        suivent.forEach(c => { if (c.main && c.main.reste_de) c.main.reste_de = toKey; });
        clearMeal(state[fromKey]);
        return true;
    }

    // ── Restes : un repas lié à celui dont il finit les restes ─────────
    // Case qui porte le repas de `key` (un midi suiveur renvoie au jour éditeur).
    function mealSource(state, activeDays, key) {
        const c = state[key];
        if (!c || !isActiveCell(c, activeDays)) return null;
        const ed = c.moment === 'midi' ? midiEditorDay(state, activeDays, c.group) : null;
        return ed ? state[ed + ':midi'] : c;
    }
    // « Restes de Couscous », « Restes d'Enchiladas » (même règle que le serveur).
    function nomRestes(noms) {
        const nom = noms.filter(Boolean).join(' & ');
        if (!nom) return 'Restes';
        return `Restes ${/^[aâàeéèêiîoôuyœ]/i.test(nom) ? "d'" : 'de '}${nom}`;
    }
    const rang = key => parseInt(key) * 2 + (key.endsWith('soir') ? 1 : 0);
    // Nom des restes = celui du repas d'origine ; « Restes » s'il n'existe plus
    // (le lien est gardé : choisir un autre plat suffit à le retrouver).
    function syncRestes(state, activeDays) {
        Object.keys(state).forEach(key => {
            const it = state[key].main;
            if (!it || !it.reste_de) return;
            const src = rang(it.reste_de) < rang(key) ? mealSource(state, activeDays, it.reste_de) : null;
            it.nom = nomRestes(src && src.main && !src.main.reste_de ? platsOf(src).map(p => p.nom) : []);
        });
        return state;
    }

    // Case qui peut finir les restes de `fromKey` : le midi du lendemain, ou
    // `quand` = 'soir' le soir même. null hors période, absent ou repas vide.
    function leftoversTarget(state, activeDays, fromKey, quand) {
        const src = mealSource(state, activeDays, fromKey);
        if (!src || !src.main) return null;
        const [d, m] = fromKey.split(':');
        if (quand === 'soir' && m !== 'midi') return null;
        const key = quand === 'soir' ? d + ':soir' : (parseInt(d) + 1) + ':midi';
        return isActiveCell(state[key], activeDays) ? key : null;
    }

    // Prévoit les restes de `fromKey` : un midi cible passe dans un groupe
    // propre, un soir garde sa soupe. Restes de restes : lien vers l'origine.
    function applyLeftovers(state, activeDays, fromKey, quand) {
        const toKey = leftoversTarget(state, activeDays, fromKey, quand);
        if (!toKey) return null;
        const lien = mealSource(state, activeDays, fromKey).main.reste_de || fromKey;
        const dst = state[toKey];
        if (dst.moment === 'midi') detachMidi(state, activeDays, dst.jour);
        dst.main = platItem({ nom: 'Restes', reste_de: lien });
        dst.autres = [];
        dst.accompagnements = dst.accompagnements.filter(a => a.entree);
        syncRestes(state, activeDays);
        return toKey;
    }

    // ── Picker : filtres et tri du catalogue ───────────────────────────
    const PICKER_PAGE = 60;           // cartes rendues par lot (« Afficher plus »)
    const QUICK_MINUTES = 30;
    const STALE_DAYS = 28;            // « Pas faite depuis 4 semaines »
    const RECENT_DAYS = 28;           // badge « il y a … » en deçà
    const SEASONS = ['Hiver', 'Hiver', 'Printemps', 'Printemps', 'Printemps', 'Été',
                     'Été', 'Été', 'Automne', 'Automne', 'Automne', 'Hiver'];

    // Saison (tag Notion) d'une date : découpage par mois.
    const seasonOf = d => SEASONS[d.getMonth()];
    // « ⭐⭐⭐ » → 3 (0 sans note).
    const noteValue = note => (String(note || '').match(/⭐/g) || []).length;
    // Jours écoulés depuis « AAAA-MM-JJ » (négatif si dans le futur), null si vide.
    function daysSince(iso, today) {
        const d = parseDate(iso);
        if (!d || !today) return null;
        const t = new Date(today.getFullYear(), today.getMonth(), today.getDate());
        return Math.round((t - d) / 86400000);
    }
    // Badge des recettes planifiées récemment, null au-delà de 4 semaines.
    function recencyLabel(last, today) {
        const n = daysSince(last, today);
        if (n === null || n >= RECENT_DAYS) return null;
        if (n < 0) return 'déjà prévue';
        if (n === 0) return "aujourd'hui";
        if (n < 7) return `il y a ${n} j`;
        return `il y a ${Math.floor(n / 7)} sem.`;
    }
    const lastOf = it => (it.usage && it.usage.last) || '';
    const isQuick = it => (it.tags || []).includes('Rapide')
        || ((it.duree || 0) > 0 && it.duree <= QUICK_MINUTES);
    // De saison : tag de la saison courante, ou aucun tag de saison (toutes saisons).
    function isInSeason(it, season) {
        const tags = it.tags || [];
        const seasonTags = tags.filter(t => SEASONS.includes(t));
        return !seasonTags.length || seasonTags.includes(season);
    }
    const isToTry = it => it.etat === 'À essayer';
    // Jamais planifiée, ou dernière fois il y a 4 semaines ou plus.
    function isStale(it, today) {
        const n = daysSince(lastOf(it), today);
        return n === null || n >= STALE_DAYS;
    }
    // Filtres supplémentaires du picker (cumulables).
    // Riche en protéines : 25 g par part ou plus, valeur fiable seulement.
    const PROT_RICHE = 25;
    const isProtein = it => !!(it.proteines && it.proteines.fiable && it.proteines.g >= PROT_RICHE);
    const EXTRA_FILTERS = [
        { id: 'rapide', label: '⏱️ Rapide', test: it => isQuick(it) },
        { id: 'proteines', label: '💪 Protéines', title: `${PROT_RICHE} g de protéines ou plus par part`, test: isProtein },
        { id: 'saison', label: 'De saison', test: (it, ctx) => isInSeason(it, ctx.season) },
        { id: 'essayer', label: '🧪 À essayer', test: it => isToTry(it) },
        { id: 'ancienne', label: '🕰️ Pas faite depuis 4 sem.', test: (it, ctx) => isStale(it, ctx.today) },
    ];

    // Filtre le catalogue : mode ('main'|'side'), nature, base, texte, filtres
    // supplémentaires (Set d'ids d'EXTRA_FILTERS), date du jour.
    function filterCatalogue(items, opts) {
        const o = opts || {};
        const today = o.today || new Date();
        const ctx = { today, season: o.season || seasonOf(today) };
        const extra = EXTRA_FILTERS.filter(f => o.extra && o.extra.has(f.id));
        const retenus = (items || []).filter(it =>
            (o.mode === 'side' ? isSideItem(it) : o.mode === 'entree' ? isEntreeItem(it) : isMainItem(it))
            && (!o.nature || it.nature === o.nature)
            && (!o.base || (it.base || []).includes(o.base))
            && extra.every(f => f.test(it, ctx)));
        return window.Recherche.filtrer(retenus, o.q, it => it.nom);
    }
    // Tri par défaut : jamais planifiées, puis planifiées il y a le plus
    // longtemps, puis meilleure note, puis nom. Renvoie une nouvelle liste.
    function sortCatalogue(items) {
        return (items || []).slice().sort((a, b) => {
            const la = lastOf(a), lb = lastOf(b);
            if (la !== lb) return la < lb ? -1 : 1;      // '' (jamais) en tête
            const na = noteValue(a.note), nb = noteValue(b.note);
            if (na !== nb) return nb - na;
            return a.nom.localeCompare(b.nom);
        });
    }

    // ── Convives : réglage global et absences ──────────────────────────
    // Valeur affichée par le réglage global : la plus fréquente parmi les
    // cases actives à convives (2 par défaut).
    function globalPersons(state, activeDays) {
        const n = {};
        Object.values(state).forEach(c => {
            if (isActiveCell(c, activeDays)) n[c.persons] = (n[c.persons] || 0) + 1;
        });
        let best = 2, max = 0;
        Object.keys(n).forEach(k => { if (n[k] > max) { max = n[k]; best = Number(k); } });
        return best;
    }
    // Réglage global : toutes les cases à convives passent à `n` (1..20) ; les
    // absences (0) restent des absences.
    function setAllPersons(state, n) {
        n = Math.max(1, Math.min(20, parseInt(n) || 1));
        Object.values(state).forEach(c => { if (c.persons > 0) c.persons = n; });
        return state;
    }

    // ── « Même repas que… » (groupes de midis) ──────────────────────────
    // Jours actifs (période, convives > 0) du groupe `group`, dans l'ordre.
    function groupDays(state, activeDays, group) {
        const out = [];
        for (let d = 1; d <= 7; d++) {
            const c = state[d + ':midi'];
            if (c.group === group && isActiveCell(c, activeDays)) out.push(d);
        }
        return out;
    }
    // Le midi du jour `day` rejoint le groupe du midi `targetDay` (même repas).
    // targetDay null : il sort de son groupe (« Repas à part »). S'il portait le
    // repas de son ancien groupe, ce repas reste aux autres jours de ce groupe.
    // Seul `group` change : le format enregistré est inchangé.
    function joinGroup(state, activeDays, day, targetDay) {
        const cell = state[day + ':midi'];
        if (targetDay === null) { detachMidi(state, activeDays, day); return state; }
        const target = state[targetDay + ':midi'];
        if (!target || target.group === cell.group) return state;
        detachMidi(state, activeDays, day);
        clearMeal(cell);
        cell.group = target.group;
        consolidateGroups(state, activeDays);
        return state;
    }

    // ── Mobile : un jour ouvert à la fois ──────────────────────────────
    // Jour ouvert au chargement : aujourd'hui s'il est dans la période, sinon
    // le premier jour qui a une case à remplir, sinon le premier jour.
    function openDayFor(state, activeDays, todayIdx) {
        if (activeDays.has(todayIdx)) return todayIdx;
        for (let d = 1; d <= 7; d++) {
            if (!activeDays.has(d)) continue;
            for (const m of ['midi', 'soir']) {
                const c = state[d + ':' + m];
                if (c.persons > 0 && !c.main && !(m === 'midi' && midiEditorDay(state, activeDays, c.group) !== d)) return d;
            }
        }
        return Math.min(...activeDays);
    }
    // Résumé d'un jour replié : « Midi : Poulet rôti +2 · Soir : Soupe ».
    // `props` ({clé: proposition}) : une case vide montre son idée, « 💡 … ».
    function daySummary(state, activeDays, d, props) {
        return ['midi', 'soir'].map(m => {
            let c = state[d + ':' + m];
            const lbl = m === 'midi' ? 'Midi' : 'Soir';
            if (c.persons === 0) return `${lbl} : absent`;
            if (m === 'midi') {
                const ed = midiEditorDay(state, activeDays, c.group);
                if (ed && ed !== d) c = state[ed + ':midi'];
            }
            const idee = props && props[c.jour + ':' + m];
            if (!c.main) return `${lbl} : ${idee ? '💡 ' + idee.main.nom : '—'}`;
            const n = c.accompagnements.filter(a => !a.entree).length;
            return `${lbl} : ${c.accompagnements.some(a => a.entree) ? '🥣 ' : ''}${platsOf(c).map(p => p.nom).join(' & ')}${n ? ' +' + n : ''}`;
        }).join(' · ');
    }

    // Groupes de midis à afficher dans la légende : [{group, days:[jours]}],
    // dans l'ordre du premier jour, limités aux jours de la période à convives.
    function legendGroups(state, activeDays) {
        const out = [];
        const byGroup = {};
        for (let d = 1; d <= 7; d++) {
            const c = state[d + ':midi'];
            if (!activeDays.has(d) || !(c.persons > 0)) continue;
            if (!byGroup[c.group]) { byGroup[c.group] = { group: c.group, days: [] }; out.push(byGroup[c.group]); }
            byGroup[c.group].days.push(d);
        }
        return out;
    }

    // Date de début par défaut d'un nouveau planning : aujourd'hui si la date
    // proposée est passée ou invalide (`today` : Date locale à minuit).
    function defaultStart(value, today) {
        const d = parseDate(value);
        return (!d || d < today) ? isoDate(today) : value;
    }

    window.Builder = {
        platItem, sideItem, setEntree, nomRestes, syncRestes, mealSource, platsOf, defaultParts, partsFor, stepParts, stepUnites, uniteLabel, addPlat, removePlat, clearMeal, copyMealInto,
        legendGroups, defaultStart, persDuJour, recouvrement, globalPersons, setAllPersons, groupDays, joinGroup, openDayFor, daySummary,
        GROUP_COLORS, BASES, NON_REPAS, parseDate, isoDate, dayInfo, isSideItem, isMainItem,
        initialState, nbDaysInitial, activeDaysFor, hydrateBuilder, midiEditorDay,
        consolidateGroups, rangeDays, serialize, hasMainMeal, snapshot, stepPersons,
        freeGroup, detachMidi, mealTargets, copyMeal, moveMeal, leftoversTarget, applyLeftovers,
        PICKER_PAGE, EXTRA_FILTERS, seasonOf, noteValue, daysSince, recencyLabel, isQuick,
        isInSeason, isToTry, isStale, filterCatalogue, sortCatalogue,
    };

    // ══ Page (DOM) ══════════════════════════════════════════════════════
    const form = document.getElementById('bf');
    if (!form) return;
    const { esc, pageData } = window.Common;
    const DATA = pageData();
    const $ = id => document.getElementById(id);

    // Grille d'un brouillon rouvert (?draft=<id>) : liste de cases sérialisées.
    // Vide pour un nouveau planning.
    const INITIAL_BUILDER = DATA.builder || [];
    const state = hydrateBuilder(initialState(), INITIAL_BUILDER);
    // Période du planning : jours 1..N contigus (N = 1..7), pilotée par le date
    // range « Du / Au ». `activeDays` reste l'ensemble consommé par la grille, la
    // sérialisation et les groupes de midis (jours hors période → « absent »).
    const activeDays = activeDaysFor(nbDaysInitial(INITIAL_BUILDER, DATA.nb_jours));

    // Nouveau planning (aucun brouillon ni semaine rouverts) : le serveur propose
    // le lundi de la semaine, déjà passé dès le mardi → aujourd'hui.
    if (!INITIAL_BUILDER.length && !$('draft-id-input').value) {
        const now = new Date();
        const start = defaultStart($('week_start').value, new Date(now.getFullYear(), now.getMonth(), now.getDate()));
        $('week_start').setAttribute('value', start);
        $('week_start').value = start;
    }
    // Nouveau planning : convives selon le vrai jour. Changer la date de début
    // les recale, sauf ceux réglés à la main.
    let persDepuis = null, persRegles = false;
    function recalerConvives() {
        if (INITIAL_BUILDER.length || persRegles) return;
        const start = startDate();
        if (!start) return;
        Object.values(state).forEach(c => {
            if (!persDepuis || c.persons === persDuJour(DATA.convives, persDepuis, c.jour)) c.persons = persDuJour(DATA.convives, start, c.jour);
        });
        persDepuis = start;
    }

    const startDate = () => parseDate($('week_start').value);
    const info = idx => dayInfo(startDate(), idx);
    // Libellé court « Lun 13/07 » pour les lignes de la grille.
    function dayLabel(idx) { const i = info(idx); return i.date ? `${i.court} ${i.date}` : i.court; }

    // Libellé d'un plat : son nom ouvre la recette par-dessus la grille
    // (recette-apercu.js), aux parts du repas. Sans fiche, simple texte.
    function mainLabel(m, parts) {
        if (m.reste_de) return `<span title="Aucun plat en plus à cuisiner : les quantités du repas d'origine augmentent">🍱 ${esc(m.nom)}</span>`;
        // Repas libre : titre saisi à la main, non lié à une recette.
        if (m.libre || !m.notion_id) {
            return `<span title="Repas libre (pense à acheter les ingrédients)">📝 ${esc(m.nom)}</span>`;
        }
        return `<span>🍽️ ${window.RecetteApercu.lienHtml(m, m.unite ? 0 : parts)}</span>`;
    }
    // Accompagnement libre (saisi à la main, sans recette) : même pictogramme que
    // le repas libre pour rappeler qu'il n'apporte aucun ingrédient en base.
    function sideIcon(a) { return a.entree ? '🥣' : (a.libre || !a.notion_id) ? '📝' : '🥗'; }
    const sideLabel = (a, c) => `<span>${sideIcon(a)} ${window.RecetteApercu.lienHtml(a, c.persons)}</span>`;

    // ── Rendu de la grille ─────────────────────────────────────────────
    // Case allégée : moment, pastille « 👤 2 » (ouvre le compteur de la case),
    // badge « = Lun » si le midi partage le repas d'autres jours, menu « ⋯ ».
    let persOpen = null;   // case dont le compteur de convives est ouvert
    function groupBadge(c) {
        if (c.moment !== 'midi' || c.persons === 0) return '';
        const days = groupDays(state, activeDays, c.group);
        if (days.length < 2) return '';
        const col = GROUP_COLORS[(c.group - 1) % GROUP_COLORS.length];
        const ed = days[0];
        const txt = ed === c.jour ? '+ ' + days.slice(1).map(d => info(d).court).join(', ') : '= ' + info(ed).court;
        const titre = ed === c.jour ? 'Même repas les midis : ' : 'Même repas que le midi de ';
        return `<span class="b-group" style="background:${col}" title="${titre}${esc(days.filter(d => d !== c.jour).map(d => info(d).long).join(', '))}">${esc(txt)}</span>`;
    }
    function cellHtml(c) {
        const off = c.persons === 0;
        const col = c.moment === 'midi' ? GROUP_COLORS[(c.group - 1) % GROUP_COLORS.length] : '';
        const shared = c.moment === 'midi' && !off && groupDays(state, activeDays, c.group).length > 1;
        const key = `${c.jour}:${c.moment}`;
        // data-moment-label : entête « ☀️ Midi / 🌙 Soir » affichée DANS la case en
        // mobile (les colonnes disparaissent, cf. media query).
        const momentLabel = c.moment === 'midi' ? '☀️ Midi' : '🌙 Soir';
        let h = `<div class="b-cell${off ? ' off' : ''}${persOpen === key ? ' pers-open' : ''}" data-moment-label="${momentLabel}" data-key="${key}"`
              + (shared ? ` style="border-color:${col}"` : '') + '>';
        const where = `${dayLabel(c.jour)} ${c.moment}`;
        h += '<div class="b-top">';
        h += `<span class="b-moment">${momentLabel}</span>`;
        h += `<button type="button" class="b-pers-btn" aria-expanded="${persOpen === key}" aria-label="Convives ${where} : ${off ? 'absent' : c.persons} (modifier)">${off ? 'Absent' : '👤 ' + c.persons}</button>`;
        h += groupBadge(c);
        h += `<button type="button" class="b-more" title="Copier, déplacer, restes, même repas que…, absent" aria-label="Actions sur le repas ${where}" aria-haspopup="menu" aria-expanded="false">⋯</button>`;
        h += '</div>';
        // Compteur de la case (0 = absent), ouvert par la pastille.
        h += `<div class="b-pers-wrap stepper" role="group" aria-label="Convives ${where}">`
            + `<button type="button" class="b-step" data-step="-1" aria-label="Un convive de moins ${where}"${c.persons <= 0 ? ' disabled' : ''}>−</button>`
            + `<input type="number" class="b-pers" min="0" max="20" value="${c.persons}" title="Convives (0 = absent)" aria-label="Convives ${where} (0 = absent)">`
            + `<button type="button" class="b-step" data-step="1" aria-label="Un convive de plus ${where}"${c.persons >= 20 ? ' disabled' : ''}>+</button></div>`;
        if (off) return h + '</div>';
        // Midi suiveur (pas le jour éditeur du groupe) : repas en lecture seule.
        if (c.moment === 'midi') {
            const ed = midiEditorDay(state, activeDays, c.group);
            if (ed && ed !== c.jour) {
                const src = state[ed + ':midi'];
                if (src.main) {
                    src.accompagnements.filter(a => a.entree).forEach(a => { h += `<div class="b-side ro">${sideLabel(a, src)}</div>`; });
                    platsOf(src).forEach((p, i) => {
                        const parts = p.unite ? ` <small class="b-parts-ro">· ${esc(uniteLabel(p))}</small>`
                            : platsOf(src).length > 1 ? ` <small class="b-parts-ro">· ${partsFor(src, i)} parts</small>` : '';
                        h += `<div class="b-main ro">${mainLabel(p, partsFor(src, i))}${parts}</div>`;
                    });
                    src.accompagnements.filter(a => !a.entree).forEach(a => { h += `<div class="b-side ro">${sideLabel(a, src)}</div>`; });
                    h += `<small class="b-follow-note">↳ même repas que ${info(ed).court}</small>`;
                } else {
                    h += `<small class="b-follow-note">↳ même repas que ${info(ed).court} <em>(à définir)</em></small>`;
                }
                return h + '</div>';
            }
        }
        if (c.main) {
            const sideHtml = (a, i) => `<div class="b-side${a.entree ? ' b-entree' : ''}">${sideLabel(a, c)}<button type="button" class="b-x" data-act="rm-side" data-i="${i}" title="Retirer" aria-label="Retirer ${a.entree ? "l'entrée" : "l'accompagnement"} ${esc(a.nom)}">✕</button></div>`;
            // Le soir en deux temps : la soupe, puis le plat ou les restes.
            c.accompagnements.forEach((a, i) => { if (a.entree) h += sideHtml(a, i); });
            // Un plat par ligne ; à partir de deux plats, ses parts (− n +).
            const plats = platsOf(c);
            plats.forEach((p, i) => {
                let parts = '';
                if (p.unite && persOpen !== key) {
                    // Recette à l'unité : « 1 pizza » au lieu des parts.
                    parts = ` <small class="b-parts-ro b-unites">· ${esc(uniteLabel(p))}</small>`;
                } else if (p.unite) {
                    const n = p.unites || 1;
                    parts = `<span class="b-parts b-unites stepper stepper-xs" role="group" aria-label="Nombre de ${esc(plurielUnite(p.unite, 2))} : ${esc(p.nom)}">`
                        + `<button type="button" data-act="unites" data-i="${i}" data-step="-1" aria-label="Une ${esc(p.unite)} de moins : ${esc(p.nom)}"${n <= 1 ? ' disabled' : ''}>−</button>`
                        + `<span class="stepper-n">${esc(uniteLabel(p))}</span>`
                        + `<button type="button" data-act="unites" data-i="${i}" data-step="1" aria-label="Une ${esc(p.unite)} de plus : ${esc(p.nom)}"${n >= UNITES_MAX ? ' disabled' : ''}>+</button></span>`;
                } else if (plats.length > 1 && persOpen !== key) {
                    // Case allégée : les parts en texte ; leurs compteurs s'ouvrent
                    // avec ceux des convives (pastille « 👤 »).
                    parts = ` <small class="b-parts-ro">· ${partsFor(c, i)} parts</small>`;
                } else if (plats.length > 1) {
                    const n = partsFor(c, i);
                    parts = `<span class="b-parts stepper stepper-xs" role="group" aria-label="Parts de ${esc(p.nom)}">`
                        + `<button type="button" data-act="parts" data-i="${i}" data-step="-1" aria-label="Une part de moins : ${esc(p.nom)}"${n <= 1 ? ' disabled' : ''}>−</button>`
                        + `<span class="stepper-n" title="${p.parts ? 'Parts réglées à la main' : 'Convives ÷ plats, arrondi au-dessus'}">${n}<span class="sr-only"> parts</span></span>`
                        + `<button type="button" data-act="parts" data-i="${i}" data-step="1" aria-label="Une part de plus : ${esc(p.nom)}"${n >= 99 ? ' disabled' : ''}>+</button></span>`;
                }
                h += `<div class="b-main${plats.length > 1 ? ' b-plat' : ''}">${mainLabel(p, partsFor(c, i))}${parts}<button type="button" class="b-x" data-act="${i ? 'rm-plat' : 'clear-main'}" data-i="${i}" title="Retirer" aria-label="Retirer ${esc(p.nom)}">✕</button></div>`;
            });
            c.accompagnements.forEach((a, i) => { if (!a.entree) h += sideHtml(a, i); });
            const soupe = c.moment === 'soir' && !c.accompagnements.some(a => a.entree)
                && !platsOf(c).some(p => /soupe|velout|potage/i.test(p.nom));
            h += '<div class="b-adds"><button type="button" class="b-add" data-act="add-side">+ accompagnement</button>'
                + (soupe ? '<button type="button" class="b-add" data-act="add-soupe" title="Une soupe avant le plat">+ soupe</button>' : '') + '</div>';
        } else {
            // Proposition de repas : posée ici par builder-propositions.js.
            h += `<button type="button" class="b-add" data-act="pick-main">+ choisir un repas</button><div class="prop-acts" hidden></div>`;
        }
        return h + '</div>';
    }

    // ── Date range « Du / Au » → période contiguë de N jours ───────────
    // Écrit la date de fin = début + (N-1 jours) dans le champ « Au ».
    function syncEndInput() {
        const start = startDate();
        const endEl = $('week_end');
        if (!start) { endEl.value = ''; return; }
        const end = new Date(start);
        end.setDate(end.getDate() + activeDays.size - 1);
        endEl.value = isoDate(end);
        endEl.min = $('week_start').value;
        const maxEnd = new Date(start); maxEnd.setDate(maxEnd.getDate() + 6);
        endEl.max = isoDate(maxEnd);
    }
    // Recalcule la période depuis les deux champs (borné 1..7 jours) puis re-render.
    function applyRange() {
        const { n, hint } = rangeDays(startDate(), parseDate($('week_end').value), activeDays.size);
        const hintEl = $('range-hint');
        if (hint !== null && hintEl) hintEl.textContent = hint;
        setNbDays(activeDays, n);
        renderGrid();   // renderGrid resynchronise le champ « Au » via syncEndInput
    }

    // Prévient quand la période recouvre des repas déjà validés.
    let jourLibre = null;
    function syncRecouvrement() {
        const r = recouvrement(DATA.prevues, startDate(), activeDays.size);
        $('recouvre').hidden = !r;
        if (!r) return;
        const lib = d => `${JOURS_FR[(d.getDay() + 6) % 7]} ${d.getDate()}`;
        const noms = r.jours.map(lib);
        const suivis = (r.jours[noms.length - 1] - r.jours[0]) / 86400000 < noms.length;   // jours d'affilée
        const liste = noms.length === 1 ? noms[0] : (noms.length > 2 && suivis ? `du ${noms[0]} au ${noms[noms.length - 1]}` : noms.join(', '));
        $('recouvre-t').textContent = `Déjà prévu : ${liste} (${r.titre}). Si tu valides cette période, ces repas seront remplacés.`;
        jourLibre = r.libre;
        $('recouvre-go').textContent = `Commencer ${lib(r.libre)}`;
    }

    // Re-rendu réentrant : retirer un champ « convives » qui a le focus déclenche
    // son blur, donc son `change` → renderGrid() en plein rendu, qui retirerait
    // les mêmes nœuds (« The node to be removed is no longer a child »). Un
    // appel imbriqué est différé : le rendu en cours est refait une fois fini.
    let rendering = false, renderAgain = false;
    function renderGrid() {
        if (rendering) { renderAgain = true; return; }
        rendering = true;
        try {
            do {
                renderAgain = false;
                renderGridOnce();
            } while (renderAgain);
        } finally {
            rendering = false;
        }
    }

    // Mobile : jour ouvert (les autres sont repliés en deux lignes). Sur
    // ordinateur, .b-day est en display: contents et tout reste visible.
    const todayIdx = () => {
        const st = startDate();
        if (!st) return 0;
        const now = new Date();
        return Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - st) / 86400000) + 1;
    };
    let openDay = null;
    function renderGridOnce() {
        consolidateGroups(state, activeDays);  // un seul repas par groupe (sur le 1er jour actif)
        syncRestes(state, activeDays);
        syncEndInput();
        syncRecouvrement();
        if (openDay === null || (openDay !== 0 && !activeDays.has(openDay))) openDay = openDayFor(state, activeDays, todayIdx());
        const grid = $('grid');
        grid.querySelectorAll('.b-row-el').forEach(e => e.remove());
        for (let d = 1; d <= 7; d++) {
            if (!activeDays.has(d)) continue;   // jour non sélectionné : masqué
            const day = document.createElement('section');
            day.className = 'b-day b-row-el' + (d === openDay ? ' open' : '');
            day.dataset.jour = d;
            day.setAttribute('aria-label', `${info(d).long} ${info(d).date}`);
            day.innerHTML = `<button type="button" class="b-day-h" aria-expanded="${d === openDay}">`
                + `<span class="b-day-t">${esc(dayLabel(d))}</span>`
                + `<span class="b-day-s">${esc(daySummary(state, activeDays, d))}</span></button>`
                + `<div class="b-rowlabel">${esc(dayLabel(d))}</div>`
                + cellHtml(state[d + ':midi']) + cellHtml(state[d + ':soir']);
            grid.appendChild(day);
        }
        $('conv-n').textContent = globalPersons(state, activeDays);
        bindCells();
        if (window.BuilderPropositions) window.BuilderPropositions.apresRendu();
    }

    // ── Interactions des cases ─────────────────────────────────────────
    function bindCells() {
        document.querySelectorAll('.b-day-h').forEach(hb => hb.addEventListener('click', () => {
            const d = parseInt(hb.closest('.b-day').dataset.jour);
            openDay = openDay === d ? 0 : d;
            renderGrid();
            const again = document.querySelector(`.b-day[data-jour="${d}"] .b-day-h`);
            if (again) { again.focus(); again.scrollIntoView({block: 'nearest'}); }
        }));
        document.querySelectorAll('.b-cell').forEach(cell => {
            const c = state[cell.dataset.key];
            const pers = cell.querySelector('.b-pers');
            // Saisie : maj légère (pas de re-render → on garde le focus).
            pers.addEventListener('input', e => {
                c.persons = Math.max(0, parseInt(e.target.value) || 0);
                cell.classList.toggle('off', c.persons === 0);
            });
            // Blur : re-render complet (recalcule éditeur/suiveurs des groupes).
            pers.addEventListener('change', () => renderGrid());
            cell.querySelectorAll('.b-step').forEach(sb => {
                sb.addEventListener('click', () => {
                    c.persons = stepPersons(c.persons, parseInt(sb.dataset.step));
                    renderGrid();
                    // Re-rendu : on rend le focus au même bouton de la nouvelle case.
                    const again = document.querySelector(`.b-cell[data-key="${cell.dataset.key}"] .b-step[data-step="${sb.dataset.step}"]`);
                    if (again && !again.disabled) again.focus();
                });
            });
            cell.querySelector('.b-pers-btn').addEventListener('click', () => {
                persOpen = persOpen === cell.dataset.key ? null : cell.dataset.key;
                renderGrid();
                const again = document.querySelector(`.b-cell[data-key="${cell.dataset.key}"] ${persOpen ? '.b-pers' : '.b-pers-btn'}`);
                if (again) again.focus();
            });
            const mb = cell.querySelector('.b-more');
            if (mb) mb.addEventListener('click', e => { e.stopPropagation(); openMealMenu(mb, cell.dataset.key); });
            cell.querySelectorAll('[data-act]').forEach(btn => {
                btn.addEventListener('click', () => {
                    const act = btn.dataset.act;
                    if (act === 'pick-main') window.BuilderPicker.open('main', c, renderGrid);
                    // ✕ du principal : le plat suivant prend sa place (accompagnements gardés).
                    else if (act === 'clear-main') { removePlat(c, 0); renderGrid(); }
                    else if (act === 'rm-plat') { removePlat(c, parseInt(btn.dataset.i)); renderGrid(); }
                    else if (act === 'parts') {
                        stepParts(c, parseInt(btn.dataset.i), parseInt(btn.dataset.step));
                        renderGrid();
                        const again = document.querySelector(`.b-cell[data-key="${cell.dataset.key}"] [data-act="parts"][data-i="${btn.dataset.i}"][data-step="${btn.dataset.step}"]`);
                        if (again && !again.disabled) again.focus();
                    }
                    else if (act === 'unites') {
                        stepUnites(c, parseInt(btn.dataset.i), parseInt(btn.dataset.step));
                        renderGrid();
                        const again = document.querySelector(`.b-cell[data-key="${cell.dataset.key}"] [data-act="unites"][data-i="${btn.dataset.i}"][data-step="${btn.dataset.step}"]`);
                        if (again && !again.disabled) again.focus();
                    }
                    else if (act === 'add-side') window.BuilderPicker.open('side', c, renderGrid);
                    else if (act === 'add-soupe') {
                        // La soupe habituelle (sa fiche si elle existe), sinon « Soupe » libre.
                        const s = window.BuilderPropositions && window.BuilderPropositions.soupe();
                        setEntree(c, s || { nom: 'Soupe', nature: 'Libre', libre: true });
                        renderGrid();
                    }
                    else if (act === 'rm-side') { c.accompagnements.splice(parseInt(btn.dataset.i), 1); renderGrid(); }
                });
            });
        });
    }

    // ── Menu « ⋯ » d'une case : copier, déplacer, restes ───────────────
    // Ouvert par Common.modal : piège Tab, Échap, focus rendu au bouton ⋯.
    let mealMenu = null;
    let mealMenuHandle = null;
    // refocus=false (clic ailleurs) : le focus reste là où l'utilisateur a cliqué.
    function closeMealMenu(refocus) {
        if (!mealMenuHandle) return;
        const keep = document.activeElement;
        mealMenuHandle.close();
        if (!refocus && keep && keep !== document.body && document.contains(keep)) keep.focus();
    }
    document.addEventListener('click', () => closeMealMenu(false));

    const cellLabel = key => {
        const [d, m] = key.split(':');
        return `${dayLabel(parseInt(d))} · ${m === 'midi' ? 'Midi' : 'Soir'}`;
    };
    function menuItem(label, onClick, disabled) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'b-menu-item';
        b.setAttribute('role', 'menuitem');
        b.innerHTML = label;
        if (disabled) b.disabled = true;
        else b.addEventListener('click', ev => { ev.stopPropagation(); onClick(); });
        return b;
    }
    // Remplit le menu : actions, ou liste des cases cibles (copier / déplacer).
    function fillMealMenu(fromKey, view) {
        const pop = mealMenu;
        pop.innerHTML = '';
        const done = (msg, focusKey) => {
            closeMealMenu(false);
            if (focusKey) openDay = parseInt(focusKey);   // mobile : jour de la case visée ouvert
            renderGrid();
            const target = focusKey && document.querySelector(`.b-cell[data-key="${focusKey}"]`);
            if (target) target.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
            if (window.toast) toast(msg, 'success');
        };
        if (view === 'copy' || view === 'move') {
            pop.appendChild(menuItem('← Retour', () => fillMealMenu(fromKey, 'root')));
            const targets = mealTargets(state, activeDays, fromKey);
            if (!targets.length) {
                pop.insertAdjacentHTML('beforeend', '<div class="b-menu-empty">Aucune autre case dans la période.</div>');
            }
            targets.forEach(key => {
                const c = state[key];
                const repl = c.main && !isFollowerMidi(state, activeDays, c)
                    ? ` <small>(remplace ${esc(c.main.nom)})</small>` : '';
                pop.appendChild(menuItem(esc(cellLabel(key)) + repl, () => {
                    const fn = view === 'copy' ? copyMeal : moveMeal;
                    if (fn(state, activeDays, fromKey, key)) {
                        done((view === 'copy' ? 'Copié vers ' : 'Déplacé vers ') + cellLabel(key), key);
                    }
                }));
            });
        } else if (view === 'join') {
            pop.appendChild(menuItem('← Retour', () => fillMealMenu(fromKey, 'root')));
            const c = state[fromKey];
            const autres = [];
            for (let d = 1; d <= 7; d++) {
                const m = state[d + ':midi'];
                if (d !== c.jour && isActiveCell(m, activeDays) && m.group !== c.group) autres.push(d);
            }
            // Un seul choix par groupe : son premier jour (celui qui porte le repas).
            const vus = new Set();
            autres.forEach(d => {
                const g = state[d + ':midi'].group;
                if (vus.has(g)) return;
                vus.add(g);
                const jours = groupDays(state, activeDays, g);
                const ed = state[jours[0] + ':midi'];
                const nom = ed.main ? ` <small>(${esc(ed.main.nom)})</small>` : '';
                pop.appendChild(menuItem(esc(jours.map(j => info(j).long).join(', ')) + ' · Midi' + nom, () => {
                    joinGroup(state, activeDays, c.jour, d);
                    done('Même repas que ' + info(jours[0]).long + ' midi', fromKey);
                }));
            });
            if (groupDays(state, activeDays, c.group).length > 1) {
                pop.appendChild(menuItem('✂️ Repas à part', () => {
                    joinGroup(state, activeDays, c.jour, null);
                    done(info(c.jour).long + ' midi : repas à part', fromKey);
                }));
            }
            if (!pop.querySelector('.b-menu-item:not(:first-child)')) {
                pop.insertAdjacentHTML('beforeend', '<div class="b-menu-empty">Aucun autre midi dans la période.</div>');
            }
        } else {
            const c = state[fromKey];
            if (c.persons > 0 && !isFollowerMidi(state, activeDays, c)) {
                const nom = platsOf(c).length > 1 ? ` <small>(${esc(c.main.nom)})</small>` : '';
                pop.appendChild(menuItem(c.main ? `↻ Changer le plat…${nom}` : '🔎 Choisir un repas…', () => {
                    closeMealMenu(false);
                    window.BuilderPicker.open('main', c, renderGrid);
                }));
            }
            if (c.main && c.persons > 0 && !isFollowerMidi(state, activeDays, c)) {
                // Un plat de plus sur ce repas (deux pizzas, même recette deux fois…).
                pop.appendChild(menuItem('➕ Ajouter un plat', () => {
                    closeMealMenu(false);
                    window.BuilderPicker.open('plat', c, renderGrid);
                }));
                if (c.moment === 'soir') {
                    pop.appendChild(menuItem('🥣 Choisir la soupe…', () => {
                        closeMealMenu(false);
                        window.BuilderPicker.open('entree', c, renderGrid);
                    }));
                }
                pop.appendChild(menuItem('📋 Copier vers…', () => fillMealMenu(fromKey, 'copy')));
                pop.appendChild(menuItem('➡️ Déplacer vers…', () => fillMealMenu(fromKey, 'move')));
            }
            // Restes : aussi depuis un midi qui suit le repas d'un autre jour.
            const porteur = mealSource(state, activeDays, fromKey);
            if (porteur && porteur.main) {
                const restes = (quand, libelle) => {
                    const to = leftoversTarget(state, activeDays, fromKey, quand);
                    const deja = to && state[to].main && !isFollowerMidi(state, activeDays, state[to])
                        ? ` <small>(remplace ${esc(state[to].main.nom)})</small>` : '';
                    pop.appendChild(menuItem(to ? `🍱 Restes → ${libelle}${deja}` : `🍱 Restes → ${libelle} <small>(hors période)</small>`, () => {
                        if (applyLeftovers(state, activeDays, fromKey, quand)) done('Restes prévus ' + cellLabel(to), to);
                    }, !to));
                };
                if (c.moment === 'midi') restes('soir', 'ce soir');
                restes('', 'midi suivant');
            }
            if (c.moment === 'midi' && c.persons > 0) {
                pop.appendChild(menuItem('🔗 Même repas que…', () => fillMealMenu(fromKey, 'join')));
            }
            if (c.persons > 0) {
                pop.appendChild(menuItem('🚫 Absent <small>(0 convive)</small>', () => {
                    c.persons = 0;
                    done(cellLabel(fromKey) + ' : absent', fromKey);
                }));
            } else {
                pop.appendChild(menuItem('✅ Présent', () => {
                    c.persons = globalPersons(state, activeDays);
                    done(cellLabel(fromKey) + ' : ' + c.persons + ' convives', fromKey);
                }));
            }
        }
        const first = pop.querySelector('.b-menu-item:not([disabled])');
        if (first) first.focus();
    }
    function openMealMenu(btn, fromKey) {
        closeMealMenu(false);
        const pop = document.createElement('div');
        pop.className = 'b-menu';
        pop.setAttribute('role', 'menu');
        pop.setAttribute('aria-label', 'Actions sur ' + cellLabel(fromKey));
        pop.addEventListener('click', ev => ev.stopPropagation());
        document.body.appendChild(pop);
        mealMenu = pop;
        btn.setAttribute('aria-expanded', 'true');
        fillMealMenu(fromKey, 'root');
        // Sous le bouton, aligné à droite, sans déborder de l'écran (mobile).
        const r = btn.getBoundingClientRect();
        const w = pop.offsetWidth;
        const left = Math.max(8, Math.min(r.right - w, document.documentElement.clientWidth - w - 8));
        pop.style.left = (window.scrollX + left) + 'px';
        pop.style.top = (window.scrollY + r.bottom + 4) + 'px';
        btn.focus();   // déclencheur : Common.modal lui rend le focus à la fermeture
        mealMenuHandle = window.Common.modal(pop, {
            initialFocus: pop.querySelector('.b-menu-item:not([disabled])'),
            onClose: () => {
                pop.remove();
                btn.setAttribute('aria-expanded', 'false');
                if (mealMenu === pop) { mealMenu = null; mealMenuHandle = null; }
            },
        });
    }

    // ── Sérialisation + submit ─────────────────────────────────────────
    // Le bouton cliqué détermine l'action (brouillon vs valider).
    let submitAction = 'valider';
    form.querySelectorAll('button[type="submit"]').forEach(btn => {
        btn.addEventListener('click', () => { submitAction = btn.dataset.action || 'valider'; });
    });
    form.addEventListener('submit', function (e) {
        $('meals-input').value = JSON.stringify(serialize(state, activeDays));
        $('action-input').value = submitAction;
        // Période explicite : un dernier jour à 0 convive en fait partie.
        $('nb-jours-input').value = activeDays.size;
        if (!hasMainMeal(state, activeDays)) {
            // base.html ignore un envoi annulé : ni spinner ni barre à défaire.
            e.preventDefault();
            toast('Choisis au moins un repas principal (case avec des convives).', 'error');
            return;
        }
        submitting = true;   // départ volontaire : pas d'alerte « non enregistré »
        const btn = $(submitAction === 'brouillon' ? 'btn-draft' : 'btn-b');
        btn.disabled = true;
        btn.textContent = '⏳ Enregistrement…';
    });

    // Message après un retour /planifier?draft=<id>&saved=1 (brouillon) ou
    // /planifier?planning=<id>&saved=1 (semaine validée rouverte, qui le reste).
    if (DATA.saved && window.toast) toast(DATA.valide ? 'Semaine mise à jour ✓' : 'Brouillon enregistré ✓', 'success');

    // Date de début : garde la durée (N jours), décale la fin, relabelle la grille.
    $('week_start').addEventListener('change', () => { recalerConvives(); renderGrid(); });
    $('recouvre-go').addEventListener('click', () => {
        $('week_start').value = isoDate(jourLibre);
        $('week_start').dispatchEvent(new Event('change'));
    });
    // Date de fin : recalcule la durée de la période depuis le range.
    $('week_end').addEventListener('change', applyRange);
    // Convives : réglage global (les absences restent des absences).
    ['conv-minus', 'conv-plus'].forEach(id => $(id).addEventListener('click', () => {
        const n = globalPersons(state, activeDays) + (id === 'conv-plus' ? 1 : -1);
        persRegles = true;
        setAllPersons(state, n);
        renderGrid();
    }));

    // Pour builder-propositions.js (chargé ensuite).
    window.BuilderPage = { state, activeDays, renderGrid, weekStart: () => $('week_start').value };
    recalerConvives();
    renderGrid();

    // ── Alerte « modifications non enregistrées » ──────────────────────
    // Empreinte prise après le premier rendu (état du dernier enregistrement) ;
    // l'alerte du navigateur ne part que si la grille ou la période a changé.
    let submitting = false;
    // Saisie ré-affichée après un refus : elle n'est enregistrée nulle part.
    const savedSnapshot = DATA.non_enregistre ? null : snapshot(state, activeDays, $('week_start').value);
    window.addEventListener('beforeunload', e => {
        if (submitting || snapshot(state, activeDays, $('week_start').value) === savedSnapshot) return;
        e.preventDefault();
        e.returnValue = '';
    });
})();
