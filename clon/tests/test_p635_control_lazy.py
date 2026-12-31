"""P-635: `control.py` de la skill `omnicad-lazy` aprueba una pieza paramétrica sana, rechaza una que no lo es y no toca el archivo."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from omnicad.cli import main

CLON = Path(__file__).resolve().parents[1]
SKILL = CLON.parent / ".claude" / "skills" / "omnicad-lazy"


@pytest.fixture(scope="module")
def cli(tmp_path_factory):
    """La CLI de ESTE código como un ejecutable, que es lo que `control.py` espera encontrar."""
    carpeta = tmp_path_factory.mktemp("cli")
    if os.name == "nt":
        ruta = carpeta / "omnicad.bat"
        ruta.write_text(f'@"{sys.executable}" -m omnicad.cli %*\n', encoding="utf-8")
    else:
        ruta = carpeta / "omnicad"
        ruta.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m omnicad.cli "$@"\n', encoding="utf-8")
        ruta.chmod(0o755)
    return ruta


def _pieza(ruta, alto):
    assert main(["new", str(ruta)]) == 0
    assert main(["call", "create_parameter", "--doc", str(ruta), "name=alto", "expression=20 mm"]) == 0
    assert main(["call", "create_box", "--doc", str(ruta), "--args", json.dumps({"length": 40, "width": 30, "height": alto})]) == 0
    ruta.with_suffix(".control.json").write_text(json.dumps({"prueba": {"alto": 35}}), encoding="utf-8")


def _control(cli, ruta):
    return subprocess.run([sys.executable, str(SKILL / "scripts" / "control.py"), str(ruta)], capture_output=True, text=True,
                          encoding="utf-8", timeout=300, env={**os.environ, "OMNICAD_CLI": str(cli), "PYTHONPATH": str(CLON)})


@pytest.mark.parametrize("alto, codigo", [("alto", 0), ("20 mm", 1)], ids=["parametrica", "medida_suelta"])
def test_control_aprueba_la_sana_y_rechaza_la_que_no_cambia(cli, tmp_path, alto, codigo):
    ruta = tmp_path / "caja.omnicad"
    _pieza(ruta, alto)
    antes = ruta.read_bytes()
    r = _control(cli, ruta)
    assert r.returncode == codigo, r.stdout + r.stderr
    assert ("PASS" if codigo == 0 else "FAIL") + " C6 paramétrico" in r.stdout
    assert ("RESULTADO: TODO PASS" in r.stdout) == (codigo == 0)
    assert len(list((tmp_path / "control_vistas").glob("caja_*.png"))) == 4
    assert ruta.read_bytes() == antes


def test_la_skill_se_puede_cargar_y_no_trae_rutas_de_una_pc():
    texto = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert re.match(r"---\nname: omnicad-lazy\ndescription: .{100,1024}\n---\n", texto)
    for ruta in SKILL.rglob("*.*"):
        if ruta.suffix in (".md", ".py"):
            assert not re.search(r"mosos|D:[\\/]PROGRAMA|relog\b", ruta.read_text(encoding="utf-8")), ruta.name
    assert "omnicad-lazy" in (SKILL.parent / "omnicad" / "SKILL.md").read_text(encoding="utf-8")
