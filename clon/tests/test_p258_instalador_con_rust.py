"""P-258: `instalador/armar.py` compila Rust antes de congelar y no arma un instalador sin `omnicad._rs`."""
import importlib.util
from pathlib import Path

import pytest

RUTA = Path(__file__).resolve().parents[2] / "instalador" / "armar.py"


@pytest.fixture
def armar(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("armar_p258", RUTA)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    monkeypatch.setattr(modulo, "DIST", tmp_path)
    (tmp_path / "OmniCAD" / "_internal" / "omnicad").mkdir(parents=True)
    return modulo


def test_compila_rust_antes_de_congelar(armar, monkeypatch):
    ordenes = []
    monkeypatch.setattr(armar, "_correr", lambda argv, **kw: ordenes.append(argv[2]))
    with pytest.raises(SystemExit, match="_rs"):          # nada compilado en la carpeta falsa
        armar.main([])
    assert ordenes == ["maturin", "PyInstaller"]


def test_no_empaqueta_con_solo_el_pdb(armar):
    (armar.DIST / "OmniCAD" / "_internal" / "omnicad" / "_rs.pdb").touch()
    with pytest.raises(SystemExit, match="_rs"):
        armar.main(["--sin-pyinstaller"])


@pytest.mark.parametrize("nombre", ["_rs.cp312-win_amd64.pyd", "_rs.cpython-312-x86_64-linux-gnu.so"])
def test_acepta_el_modulo(armar, nombre):
    (armar.DIST / "OmniCAD" / "_internal" / "omnicad" / nombre).touch()
    armar.comprobar_rust()
