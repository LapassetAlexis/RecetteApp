"""Recherche de recettes (`static/js/recherche.js`) : accents, pluriels et
petites fautes de frappe, sans noyer les bons résultats (via Node)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app import main

JS = Path(main.__file__).resolve().parent / "static" / "js" / "recherche.js"
RECETTES = [["Crêpes", "farine lait"], ["Curry de lentilles", "lait de coco"], ["Œufs cocotte", "crème"],
            ["Bœuf bourguignon", "tomates"], ["Riz cantonais", "jambon"], ["Pâtes au chorizo", "chorizo"],
            ["Tarte aux poires", "beurre"], ["Steak au poivre", "poivre"], ["Gratin dauphinois", "pommes de terre"]]


@pytest.mark.skipif(not shutil.which("node"), reason="Node absent")
@pytest.mark.parametrize("q, attendus", [
    ("crepe", ["Crêpes"]), ("CRÊPES", ["Crêpes"]), ("oeuf", ["Œufs cocotte"]),
    ("lentile", ["Curry de lentilles"]), ("letnille", ["Curry de lentilles"]), ("bourgignon", ["Bœuf bourguignon"]),
    ("riz", ["Riz cantonais"]), ("poire", ["Tarte aux poires"]), ("lait curry", ["Curry de lentilles"]),
    ("pomme de terre", ["Gratin dauphinois"]), ("xyz", []), ("tarte aux", ["Tarte aux poires"]),
    ("lait", ["Crêpes", "Curry de lentilles"]), ("", [r[0] for r in RECETTES]),
])
def test_recherche(q, attendus):
    code = ("const R = require(process.argv[1]); const [l, q] = JSON.parse(process.argv[2]);"
            "console.log(JSON.stringify(R.filtrer(l, q, r => r[0], r => r[1]).map(r => r[0])))")
    out = subprocess.run(["node", "-e", code, str(JS), json.dumps([RECETTES, q])], capture_output=True, text=True)
    assert json.loads(out.stdout) == attendus, out.stderr
