"""Scripts de organización: la poda del Registro no pierde entradas y la suite por archivos aguanta una caída."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def test_podar_registro_saca_repetidos_y_archiva_lo_viejo_sin_perder_nada(tmp_path):
    (tmp_path / "docs/historial").mkdir(parents=True)
    log = tmp_path / "PROJECT_LOG.md"
    nueva, vieja, leccion = "- **2026-12-22 · A.** uno\n  sigue", "- **2026-12-01 · B.** dos", "- [2026-12-01] Regla."
    parte = f"## Registro\n{nueva}\n{vieja}\n\n## Lecciones aprendidas\n{leccion}\n\n"
    log.write_text(parte * 2, encoding="utf-8")
    for _ in range(2):      # la segunda pasada no cambia nada
        subprocess.run([sys.executable, SCRIPTS / "podar_registro.py", "2026-12-21", "--escribir"], cwd=tmp_path, check=True)
        assert log.read_text(encoding="utf-8") == f"## Registro\n{nueva}\n\n## Lecciones aprendidas\n{leccion}\n"
        assert (tmp_path / "docs/historial/registro_2026-12.md").read_text(encoding="utf-8").count(vieja) == 1


@pytest.mark.skipif(sys.platform != "linux", reason="suite_rapida.sh corre en el servidor (bash, xargs, xvfb-run)")
def test_suite_rapida_una_caida_no_corta_y_lo_rojo_se_repite_solo(tmp_path):
    falso = tmp_path / "python"     # hace de Python: contesta según el nombre del archivo de test
    falso.write_text(f"""#!/usr/bin/env bash
f=$(printf '%s\\n' "$@" | grep '^tests/')
case $f in
  *cae*) exit 139;;
  *carga*) [ -e {tmp_path}/ya ] && exit 0; touch {tmp_path}/ya; exit 1;;
esac
""", encoding="utf-8")
    falso.chmod(0o755)
    archivos = [f"tests/test_{n}.py" for n in ("bien", "cae", "carga", "otro")]
    r = subprocess.run(["bash", SCRIPTS / "suite_rapida.sh", tmp_path / "sal", *archivos],
                       env={**os.environ, "OMNICAD_PY": str(falso)}, capture_output=True, text=True)
    assert r.returncode == 1
    assert (tmp_path / "sal/rojos").read_text().split() == ["tests/test_cae.py"]
    assert sorted((tmp_path / "sal/fallaron").read_text().split()) == ["tests/test_cae.py", "tests/test_carga.py"]
