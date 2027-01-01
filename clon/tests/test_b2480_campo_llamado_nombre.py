# -*- coding: utf-8 -*-
"""B-2480: un plugin con un campo llamado como un argumento propio del paso («nombre», «id»…) crea su paso igual."""
from types import SimpleNamespace

from test_sdk_ejemplos import _llamar, activar  # noqa: F401 (activar es una fixture)

from omnicad import api, sdk
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import TIPOS_OPERACION, Operacion

CAMPOS = ("nombre", "id", "suprimida", "self", "v", "ctx", "clase")
PROYECTO = """[project]
name = "omnicad-plugin-maceta"
version = "1.0.0"
[project.entry-points."omnicad.plugins"]
maceta = "omnicad_plugin_maceta:plugin"
[build-system]
requires = ["setuptools>=61"]
build-backend = "setuptools.build_meta"
"""
MODULO = f'''from omnicad import sdk
plugin = sdk.Plugin(2, descripcion="Maceta con nombre.")


@plugin.operacion
class Maceta(sdk.Operacion):
    TIPO, ETIQUETA, ICONO = "plugin_maceta__maceta_v1", "Maceta", "M"
    PARAMS = dict.fromkeys({CAMPOS!r}, "a")

    def ejecutar(self, estado, ctx):
        largo = 10 + sum(len(self.p[k]) for k in self.PARAMS)
        sdk.aplicar_resultado(estado, ctx, self.id, sdk.geo.caja(largo, 10, 10), "nuevo")
'''


def test_un_campo_llamado_nombre_no_choca_con_el_paso(activar, tmp_path):  # noqa: F811
    carpeta = tmp_path / "maceta"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(PROYECTO, encoding="utf-8")
    (carpeta / "omnicad_plugin_maceta.py").write_text(MODULO, encoding="utf-8")
    activar(carpeta)
    valores = {k: "bb" for k in CAMPOS}
    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type="plugin_maceta__maceta_v1", params=valores)
    otro = Documento.desde_dict(sesion.doc.a_dict())
    (paso,) = otro.operaciones
    assert paso.p == valores and paso.nombre != "bb" and paso.id != "bb" and not paso.suprimida
    assert [r.estado for r in otro.resultados] == ["ok"], [r.mensaje for r in otro.resultados]
    from omnicad.ui.comando import Comando
    ctx = SimpleNamespace(op=paso, doc=otro)
    editado = Comando.crear_op(None, TIPOS_OPERACION[paso.TIPO], {}, ctx, **valores)    # lo que hace «Aceptar»
    assert editado.p == valores and editado.nombre == paso.nombre and editado.id == paso.id


def test_admitir_campos_se_puede_pedir_muchas_veces():
    """El plugin aislado lo pide en cada llamada al paso: no puede apilar envolturas."""
    class Paso(Operacion):
        PARAMS = {"nombre": "a"}

    for _ in range(2000):
        sdk.admitir_campos(Paso)
    assert Paso("op1", "Paso", False, nombre="b").p == {"nombre": "b"}
