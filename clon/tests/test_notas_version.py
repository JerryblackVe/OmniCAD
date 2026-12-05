"""`scripts/notas_version.py`: las notas de la Release salen del CHANGELOG."""

import importlib.util
from pathlib import Path

import pytest

from omnicad import VERSION

_spec = importlib.util.spec_from_file_location(
    "notas_version", Path(__file__).resolve().parents[2] / "scripts" / "notas_version.py")
nv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nv)


def test_la_version_actual_tiene_notas_en_el_changelog():
    texto = nv.notas(VERSION)
    assert "### " in texto and f"OmniCAD-{VERSION}-windows-instalador.exe" in texto


def test_corta_en_la_seccion_siguiente():
    cl = "## [No publicada]\n\n## [1.1] — x\n- nuevo\n\n## [1.0] — y\n- viejo\n"
    texto = nv.notas("1.1", cl)
    assert "nuevo" in texto and "viejo" not in texto


@pytest.mark.parametrize("version", ["9.9.9", "No publicada"])
def test_sin_seccion_o_vacia_falla(version):
    with pytest.raises(SystemExit):
        nv.notas(version, "## [No publicada]\n\n## [1.0]\n- algo\n")
