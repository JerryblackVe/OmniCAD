# -*- coding: utf-8 -*-
"""scripts/ci_tests.py corta un archivo trabado en Windows y en Linux (los dos runners de .github/workflows/pruebas.yml)."""
import importlib.util
from pathlib import Path

RUTA = Path(__file__).resolve().parents[2] / "scripts" / "ci_tests.py"


def test_archivo_trabado_se_corta(tmp_path, monkeypatch):
    espec = importlib.util.spec_from_file_location("ci_tests", RUTA)
    ci = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(ci)
    archivo = tmp_path / "test_trabado.py"
    archivo.write_text("import time\n\n\ndef test_x():\n    time.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(ci, "TOPE", 5)
    assert ci.correr(archivo) == "TRABADO"
