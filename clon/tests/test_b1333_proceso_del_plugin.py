"""B-1333 · el proceso del plugin, ya aislado, puede usar lo que cualquier plugin usa sin trabarse: `tempfile`, la entrada
vacía, imprimir en el descriptor 1 e importar `omnicad.api` (que no carga plugins ahí adentro)."""
import os

import pytest
import test_sdk_ejemplos
from OCP.BRepTools import BRepTools

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import intercambio

activar = test_sdk_ejemplos.activar

PROYECTO = """[project]
name = "omnicad-plugin-sonda"
version = "1.0.0"
requires-python = ">=3.12"

[project.entry-points."omnicad.plugins"]
sonda = "omnicad_plugin_sonda:plugin"

[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"
"""

MODULO = """import os
import sys
import tempfile

from omnicad import sdk

plugin = sdk.Plugin(sdk.VERSION_API, descripcion="Sonda del proceso del plugin.")


@plugin.accion("mirar", "Mirar", [], ayuda="Prueba lo que el proceso del plugin puede hacer.")
def mirar(sesion, v):
    with tempfile.TemporaryDirectory() as carpeta:
        with open(os.path.join(carpeta, "x"), "w") as archivo:
            archivo.write("x")
    os.write(1, b"impreso en el descriptor 1")
    from omnicad import api  # noqa: F401
    return {"plugins": sorted(sdk.CARGADOS), "entrada": sys.stdin.read()}
"""


def test_el_plugin_usa_temporales_entrada_salida_y_la_api_sin_trabarse(activar, tmp_path):
    carpeta = tmp_path / "sonda"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(PROYECTO, encoding="utf-8")
    (carpeta / "omnicad_plugin_sonda.py").write_text(MODULO, encoding="utf-8")
    activar(carpeta)
    r = api.llamar(api.Sesion(), "plugin_sonda__mirar", {})
    assert r["ok"], r
    assert r["result"]["result"] == {"plugins": ["sonda"], "entrada": ""}


def test_leer_un_brep_sin_nul_lee_igual_y_no_deja_descriptores(monkeypatch, tmp_path):
    """Dentro del AppContainer `nul` puede no abrirse: la lectura sigue y el descriptor duplicado se cierra."""
    ruta = tmp_path / "caja.brep"
    BRepTools.Write_s(geo.caja(1, 2, 3), str(ruta))
    abrir, duplicar, cerrar, abiertos = os.open, os.dup, os.close, set()

    def sin_nul(camino, *a, **k):
        if camino == os.devnull:
            raise PermissionError(13, "Permission denied")
        return abrir(camino, *a, **k)

    def anotar(fd):
        nuevo = duplicar(fd)
        abiertos.add(nuevo)
        return nuevo

    def olvidar(fd):
        abiertos.discard(fd)
        cerrar(fd)

    monkeypatch.setattr(os, "open", sin_nul)
    monkeypatch.setattr(os, "dup", anotar)
    monkeypatch.setattr(os, "close", olvidar)
    assert geo.volumen(intercambio.leer_brep(ruta)) == pytest.approx(6)
    assert not abiertos
