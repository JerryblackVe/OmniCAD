"""B-1254: con una malla en el diseño, un plugin aislado lee `estado.cuerpos` (antes fallaba entero con
«No se puede mandar un Malla»), mira sus vértices y la puede devolver."""
import pytest

from omnicad import api, sdk, sdk_aprobaciones
from omnicad.api import registro
from omnicad.nucleo import geometria as geo
from omnicad.nucleo.malla import Malla
from omnicad.timeline import operaciones
from omnicad.timeline.documento import Documento
from omnicad.timeline.ops_malla import OpInsertarMalla

NOMBRE, TIPO = "malla", "plugin_malla__caja_v1"
PROYECTO = """[project]
name = "omnicad-plugin-malla"
version = "1.0.0"
requires-python = ">=3.12"

[project.entry-points."omnicad.plugins"]
malla = "omnicad_plugin_malla:plugin"

[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"
"""
CODIGO = '''from omnicad import sdk
from omnicad.sdk import Operacion, aplicar_resultado, geo

plugin = sdk.Plugin(2, sdk_minimo="1.45", descripcion="Lee las mallas del diseño.")


@plugin.operacion
class CajaDeMalla(Operacion):
    """Una caja del tamaño de la malla, y una copia de la malla."""
    TIPO = "plugin_malla__caja_v1"
    ETIQUETA, ICONO = "Caja de la malla", "M"
    PARAMS = {}

    def ejecutar(self, estado, ctx):
        (malla,) = [c for c in estado.cuerpos.values() if c.tipo == "malla"]
        v = malla.forma.vertices
        aplicar_resultado(estado, ctx, self.id, geo.caja(*(v.max(axis=0) - v.min(axis=0))), "nuevo")
        estado.nuevo_cuerpo(self.id, malla.forma, "malla")
'''


@pytest.fixture
def activo(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    fuente = tmp_path / "fuente"
    fuente.mkdir()
    (fuente / "pyproject.toml").write_text(PROYECTO, encoding="utf-8")
    (fuente / "omnicad_plugin_malla.py").write_text(CODIGO, encoding="utf-8")
    r = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(fuente), "output": str(tmp_path / "dist")})
    assert r["ok"], r
    sdk.instalar_plugin(r["result"]["path"])
    sdk.guardar_autorizados([NOMBRE])
    sdk_aprobaciones.aprobar(NOMBRE, tmp_path / "plugins" / f"{NOMBRE}.whl", ["lee", "cambia"])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and TIPO in operaciones.TIPOS_OPERACION, sdk.ERRORES_CARGA
    yield
    for cargado in list(sdk.CARGADOS.values()):
        host = getattr(cargado, "_anfitrion", None)
        if host is not None:
            host.cerrar()
    operaciones.TIPOS_OPERACION.pop(TIPO, None)


def test_el_plugin_aislado_lee_y_devuelve_una_malla(activo):
    malla = Malla([(0, 0, 0), (10, 0, 0), (0, 20, 0), (0, 0, 30)], [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)])
    doc = Documento()
    doc.agregar(OpInsertarMalla(doc.nuevo_id(), "tetra", archivo="tetra", datos=malla.a_dict()))
    paso = doc.agregar(operaciones.TIPOS_OPERACION[TIPO](doc.nuevo_id()))
    assert paso.estado == "ok", paso.mensaje
    _, caja, copia = doc.estado_final.cuerpos.values()
    assert geo.volumen(caja.forma) == pytest.approx(10 * 20 * 30)
    assert copia.tipo == "malla" and copia.forma.caras.tolist() == malla.caras.tolist()
