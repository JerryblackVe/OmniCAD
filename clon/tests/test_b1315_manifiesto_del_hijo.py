"""B-1315: el manifiesto del hijo se usaba sin lista blanca: un plugin podía hacer que OmniCAD importara cualquier módulo `omnicad.*`
(en una sesión MCP sin ventana, cargaba Qt) y `setattr` aceptaba cualquier atributo. Ahora las bases de operación y los atributos
del `Plugin` son listas cerradas."""
import pytest

from omnicad import sdk_anfitrion, sdk_proceso
from omnicad.sdk_proceso import Anfitrion, ErrorPlugin, construir_plugin


def _anfitrion(tmp_path, estado=None, clases=()):
    a = Anfitrion("x", tmp_path, ())
    a.manifiesto = {"version_api": 2, "sdk_minimo": "1.0", "descripcion": "", "clases": list(clases), "vistas": {}, "rapidas": [],
                    "estado": estado or {}, "herr": {}, "firmas": {}}
    return a


def _clase(base):
    return {"base": base, "nombre": "OpX", "doc": "", "metodos": [], "datos": {}}


@pytest.mark.parametrize("base", [["omnicad.ui.ventana", "Ventana"], ["omnicad.nucleo.geometria", "caja"],
                                  ["omnicad.timeline.operaciones", "EstadoModelo"], ["omnicad.timeline.ops_extruir", "OpExtruir"]])
def test_una_base_que_no_es_de_operacion_no_se_importa(tmp_path, base):
    with pytest.raises(ErrorPlugin, match="Base de operación no permitida"):
        construir_plugin(_anfitrion(tmp_path, clases=[_clase(base)]))


@pytest.mark.parametrize("base", [["omnicad.timeline.operaciones", "Operacion"], ["omnicad.sdk_compuesto", "Compuesta"]])
def test_las_bases_de_operacion_se_aceptan(tmp_path, base):
    plugin = construir_plugin(_anfitrion(tmp_path, clases=[_clase(base)]))
    assert len(plugin._operaciones) == 1


def test_la_base_de_motor_se_acepta(tmp_path):
    with pytest.raises(ErrorPlugin, match="MOTOR"):          # la base pasa la lista blanca; su propia regla pide el motor
        construir_plugin(_anfitrion(tmp_path, clases=[_clase(["omnicad.sdk_motor", "OperacionMotor"])]))


def test_un_atributo_que_no_es_del_plugin_no_se_pone(tmp_path):
    with pytest.raises(ErrorPlugin, match="atributo"):
        construir_plugin(_anfitrion(tmp_path, estado={"_hack": 1}))


def test_los_atributos_permitidos_son_los_que_declara_el_hijo(tmp_path):
    assert set(sdk_proceso.ATRIBUTOS_PLUGIN) == set(sdk_anfitrion._ATRIBUTOS)
    plugin = construir_plugin(_anfitrion(tmp_path, estado={"_requiere": {"otro": [[], None]}}))
    assert "otro" in plugin._requiere
