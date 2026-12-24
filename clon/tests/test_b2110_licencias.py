"""B-2110 · La app instalada reparte las licencias de las bibliotecas que NumPy, SciPy y Pillow llevan adentro."""
import importlib.util
import shutil
from pathlib import Path

import pytest

pytest.importorskip("PyInstaller")      # solo en el Python que arma el instalador (instalador/requisitos.txt)

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def armar(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("armar_b2110", REPO / "instalador" / "armar.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    monkeypatch.setattr(modulo, "DIST", tmp_path)
    return modulo


def _datos_de_la_receta():
    """Los `datas` que la receta de PyInstaller le pasa al análisis de la app, sin congelar nada."""
    vistos = []

    class Falso:
        def __init__(self, *a, datas=(), **kw):
            vistos.append(datas)
            self.pure = self.scripts = self.binaries = self.datas = []

    nada = lambda *a, **kw: None    # noqa: E731
    ruta = REPO / "instalador" / "omnicad.spec"
    exec(compile(ruta.read_text(encoding="utf-8"), str(ruta), "exec"),
         {"SPECPATH": str(ruta.parent), "DISTPATH": "dist", "Analysis": Falso, "PYZ": nada, "EXE": nada, "COLLECT": nada})
    return vistos[0]


def test_la_receta_copia_cada_licencia_y_el_armado_falla_si_falta_una(armar):
    interno = armar.DIST / "OmniCAD" / "_internal"
    for origen, destino in _datos_de_la_receta():
        if destino.endswith(".dist-info"):
            shutil.copytree(origen, interno / destino)
    armar.comprobar_licencias()                                   # están todas
    textos = {p: "".join(f.locate().read_text(encoding="utf-8", errors="replace") for f in armar.licencias_de(p))
              for p in armar.PAQUETES_CON_LICENCIA}
    for paquete in ("numpy", "scipy"):
        for nombre in ("OpenBLAS", "libgfortran", "GCC RUNTIME LIBRARY EXCEPTION"):
            assert nombre.lower() in textos[paquete].lower(), (paquete, nombre)
    assert "freetype" in textos["pillow"].lower() and "libjpeg" in textos["pillow"].lower()
    for paquete in armar.PAQUETES_CON_LICENCIA:
        falta = interno / armar.licencias_de(paquete)[0]
        falta.rename(falta.with_suffix(".fuera"))
        with pytest.raises(SystemExit, match=paquete):
            armar.comprobar_licencias()
        falta.with_suffix(".fuera").rename(falta)


def test_un_paquete_sin_texto_de_licencia_frena_el_armado(armar, monkeypatch):
    monkeypatch.setattr(armar.metadata, "distribution", lambda _p: type("D", (), {"files": []}))
    with pytest.raises(SystemExit, match="scipy"):
        armar.licencias_de("scipy")
