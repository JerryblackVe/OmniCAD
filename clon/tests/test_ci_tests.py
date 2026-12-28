# -*- coding: utf-8 -*-
"""scripts/ci_tests.py corta un archivo trabado en Windows y en Linux (los dos runners de .github/workflows/pruebas.yml)."""
import importlib.util
from pathlib import Path

RUTA = Path(__file__).resolve().parents[2] / "scripts" / "ci_tests.py"


def _ci():
    espec = importlib.util.spec_from_file_location("ci_tests", RUTA)
    ci = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(ci)
    return ci


def test_los_que_quedan_para_la_pc_existen():
    """Un nombre viejo en la lista no saltea nada y la publicación vuelve a caerse sin aviso."""
    for prueba in _ci().SOLO_EN_LA_PC:
        archivo, nombre = prueba.split("::")
        assert f"def {nombre.split('[')[0]}(" in (RUTA.parents[1] / "clon" / archivo).read_text(encoding="utf-8")


def test_archivo_trabado_se_corta(tmp_path, monkeypatch):
    ci = _ci()
    archivo = tmp_path / "test_trabado.py"
    archivo.write_text("import time\n\n\ndef test_x():\n    time.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(ci, "TOPE", 5)
    assert ci.correr(archivo) == "TRABADO"
