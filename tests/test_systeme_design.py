"""Lot 1 du rapport UX : jetons, tailles minimales et composants de base."""

import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
FICHIERS = [STATIC / "style.css", *sorted((STATIC / "css").glob("*.css"))]


def _sans_print(css: str) -> str:
    """Retire les commentaires et les blocs @media print (accolades imbriquées)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    while (m := re.search(r"@media\s+print\s*\{", css)):
        prof, i = 1, m.end()
        while prof:
            prof += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        css = css[:m.start()] + css[i:]
    return css


def _root(css: str) -> dict[str, str]:
    bloc = re.search(r":root\s*\{(.*?)\}", css, re.DOTALL).group(1)
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", bloc))


def _px(val: str, jetons: dict[str, str]) -> float | None:
    val = val.strip()
    if (m := re.fullmatch(r"var\((--[\w-]+)\)", val)):
        val = jetons.get(m.group(1), "").strip()
    if (m := re.fullmatch(r"(\d*\.?\d+)(rem|px)", val)):
        return float(m.group(1)) * (16 if m.group(2) == "rem" else 1)
    return None  # em, %, clamp(), inherit… : relatifs, contrôlés à part


@pytest.mark.parametrize("fichier", FICHIERS, ids=lambda f: f.name)
def test_aucune_police_sous_13_px(fichier):
    jetons = _root((STATIC / "css" / "jetons.css").read_text(encoding="utf-8"))
    css = _sans_print(fichier.read_text(encoding="utf-8"))
    petites = [v for v in re.findall(r"font-size\s*:\s*([^;}]+)", css)
               if (px := _px(v, jetons)) is not None and px < 13]
    assert not petites, petites
    # Pas de taille relative qui réduirait le texte sous la taille du parent.
    relatives = [v for v in re.findall(r"font-size\s*:\s*(\d*\.?\d+)em\b", css) if float(v) < 1]
    assert not relatives, relatives


def test_jetons_du_systeme_presents():
    jetons = _root((STATIC / "css" / "jetons.css").read_text(encoding="utf-8"))
    attendus = """--bg --surface --surface-2 --text --text-2 --line --line-strong --accent --accent-text
        --accent-soft --ok --ok-soft --warn --warn-soft --danger --danger-soft --info --info-soft --soir
        --soir-soft --star --fs-xs --fs-sm --fs-md --fs-lg --fs-xl --sp-1 --sp-2 --sp-3 --sp-4 --sp-5
        --sp-6 --r-sm --r-md --r-lg --r-pill --sh-1 --sh-2 --tap""".split()
    assert not [j for j in attendus if j not in jetons]
    # anciens noms gardés en alias
    for alias in ("--pr", "--t2", "--bo", "--pr-text", "--sc-text", "--on-pr", "--prd", "--pri", "--ac"):
        assert alias in jetons, alias
    assert jetons["--tap"].strip() == "48px"
    assert jetons["--fs-xs"].strip() == "0.8125rem"


def _regle(css: str, selecteur: str) -> str:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
    m = re.search(r"(?:^|\})\s*" + re.escape(selecteur) + r"\s*\{([^}]*)\}", css)
    assert m, selecteur
    return m.group(1)


def test_bouton_et_champ_48_px():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "min-height:var(--tap)" in _regle(css, ".btn").replace(" ", "")
    sel = r"input:where\(:not\(\[type=checkbox\]\):not\(\[type=radio\]\)\), select, textarea"
    champs = re.search(sel + r"\s*\{([^}]*)\}", css).group(1).replace(" ", "")
    assert "min-height:var(--tap)" in champs and "var(--line-strong)" in champs
    assert "width:100%" in champs


def test_cases_et_radios_hors_largeur_pleine():
    """Plus de `input { width:100% }` qui toucherait aussi les cases à cocher."""
    css = _sans_print((STATIC / "style.css").read_text(encoding="utf-8"))
    for sel, corps in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if "width:100%" not in corps.replace(" ", ""):
            continue
        for part in sel.split(","):
            part = part.strip()
            assert part not in ("input", "input[type=checkbox]", "input[type=radio]"), sel


@pytest.mark.parametrize("classe", [".badge", ".row", ".stepper", ".seg", ".sheet", ".menu", ".actionbar",
                                    ".banner", ".empty-state", ".btn-primary", ".btn-secondary", ".btn-quiet",
                                    ".btn-danger", ".btn-icon"])
def test_composants_definis(classe):
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert re.search(re.escape(classe) + r"\s*[{,]", css), classe
