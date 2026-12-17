// Formulaires recette (enrichir, ajouter) : résumé des sections repliées
// (« Plat · Végé · 0 tag », « lien · image ») tenu à jour, aperçu de l'image.
(function () {
    'use strict';
    const form = document.querySelector('#enrich-form, #step2');
    if (!form) return;
    const coches = name => [...form.querySelectorAll(`input[name="${name}"]:checked`)].map(i => i.value);
    const val = id => (document.getElementById(id)?.value || '').trim();

    function resumes() {
        const cl = form.querySelector('[data-resume="classement"]');
        if (cl) {
            const n = coches('tags').length;
            const parts = [...coches('repas'), ...coches('base')];
            const nature = coches('nature')[0];
            if (nature && nature !== 'Recette') parts.unshift(nature);
            parts.push(`${n} tag${n > 1 ? 's' : ''}`);
            cl.textContent = parts.join(' · ');
        }
        const src = form.querySelector('[data-resume="source"]');
        if (src) {
            const parts = [];
            if (val('source_url') || val('url-hidden')) parts.push('lien');
            if (val('image_url')) parts.push('image');
            src.textContent = parts.length ? parts.join(' · ') : 'aucune';
        }
    }
    form.addEventListener('change', resumes);
    form.addEventListener('input', resumes);
    window.FormRecette = {resumes};
    resumes();

    // Aperçu de l'image (URL saisie).
    const img = document.getElementById('image_url');
    const apercu = document.getElementById('recipe-preview-img');
    function refreshImg() {
        if (!img || !apercu) return;
        const v = img.value.trim();
        if (v) { apercu.src = v; apercu.hidden = false; } else { apercu.removeAttribute('src'); apercu.hidden = true; }
    }
    img?.addEventListener('input', refreshImg);
    window.FormRecette.refreshImg = refreshImg;
})();
