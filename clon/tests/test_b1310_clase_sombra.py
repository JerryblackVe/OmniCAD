"""B-1310 (S1, 2.ª revisión de Fable): la clase sombra aceptaba sin filtro los `metodos` y `datos` del hijo, así que un plugin normal
redefinía `_exigir_cuerpos_del_plugin` o `calcular` y dejaba cuerpos rotos. Ahora de lo que trae la base solo se cambia una lista cerrada;
además se exige `Malla` para «malla» y una superficie válida."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.gp import gp_Pnt
from OCP.TopoDS import TopoDS_Shape

from omnicad.nucleo import geometria as geo
from omnicad.nucleo.malla import Malla
from omnicad.sdk_proceso import Anfitrion, ErrorPlugin, construir_plugin
from omnicad.timeline.operaciones import Contexto, ErrorOperacion, EstadoModelo, Operacion


def _plugin(tmp_path, base="Operacion", metodos=(), datos=None, nombre="OpX"):
    modulo = {"Operacion": "omnicad.timeline.operaciones", "Compuesta": "omnicad.sdk_compuesto"}[base]
    a = Anfitrion("x", tmp_path, ())
    a.manifiesto = {"version_api": 2, "sdk_minimo": "1.0", "descripcion": "", "vistas": {}, "rapidas": [], "estado": {}, "herr": {},
                    "firmas": {}, "clases": [{"base": [modulo, base], "nombre": nombre, "doc": "",
                                              "metodos": list(metodos), "datos": datos or {}}]}
    return a


@pytest.mark.parametrize("metodos", [["_exigir_cuerpos_del_plugin"], ["calcular"], ["a_dict"], ["__getattribute__"], ["copia"],
                                     ["ejecutar", "revisar_parametros"]])
def test_un_plugin_no_redefine_lo_del_anfitrion(tmp_path, metodos):
    with pytest.raises(ErrorPlugin, match="no puede redefinir"):
        construir_plugin(_plugin(tmp_path, metodos=metodos))


def test_ni_con_datos_ni_con_nombres_raros(tmp_path):
    with pytest.raises(ErrorPlugin, match="no puede redefinir"):
        construir_plugin(_plugin(tmp_path, datos={"a_dict": 1}))
    with pytest.raises(ErrorPlugin, match="no puede redefinir"):
        construir_plugin(_plugin(tmp_path, metodos=[7]))


def test_lo_que_un_plugin_si_puede_declarar_pasa(tmp_path):
    plugin = construir_plugin(_plugin(tmp_path, metodos=["ejecutar", "dependencias", "_ayudante"],
                                      datos={"PARAMS": {}, "ETIQUETA": "X", "_constante": 3}))
    assert plugin._operaciones[0].__name__ == "OpX" and hasattr(plugin._operaciones[0], "_ayudante")
    construir_plugin(_plugin(tmp_path, base="Compuesta", metodos=["pasos"]))


@pytest.mark.parametrize("cambio", [{"nombre": 5}, {"base": ["a", "b", "c"]}, {"datos": 7}])
def test_un_manifiesto_mal_formado_es_error_del_plugin_no_una_excepcion_cruda(tmp_path, cambio):
    a = _plugin(tmp_path)
    a.manifiesto["clases"][0].update(cambio)
    with pytest.raises(ErrorPlugin):
        construir_plugin(a)


def _calcular(cuerpo):
    class OpPlugin(Operacion):
        TIPO, ETIQUETA, ICONO, PARAMS = "plugin_prueba__x", "X", "x", {}

        def ejecutar(self, estado, ctx):
            cuerpo(self, estado)
    OpPlugin("op2").calcular(EstadoModelo(), Contexto({}))


def _bowtie():
    m = BRepBuilderAPI_MakePolygon()
    for x, y in [(0, 0), (10, 10), (10, 0), (0, 10)]:
        m.Add(gp_Pnt(x, y, 0))
    m.Close()
    return BRepBuilderAPI_MakeFace(m.Wire()).Face()


def test_una_malla_tiene_que_ser_una_malla():
    with pytest.raises(ErrorOperacion, match="«prueba».*malla"):
        _calcular(lambda op, e: e.nuevo_cuerpo(op.id, "hola", "malla"))


def test_una_superficie_invalida_o_una_forma_nula_falla_el_paso():
    with pytest.raises(ErrorOperacion, match="«prueba».*superficie inválida"):
        _calcular(lambda op, e: e.nuevo_cuerpo(op.id, _bowtie(), "superficie"))
    with pytest.raises(ErrorOperacion, match="«prueba».*no es una forma"):
        _calcular(lambda op, e: e.nuevo_cuerpo(op.id, TopoDS_Shape()))


def test_una_superficie_y_una_malla_buenas_pasan():
    _calcular(lambda op, e: e.nuevo_cuerpo(op.id, geo.cara_de_plano(geo.Plano("XY")), "superficie"))
    import numpy as np
    malla = Malla(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.0]]), np.array([[0, 1, 2]]))
    _calcular(lambda op, e: e.nuevo_cuerpo(op.id, malla, "malla"))
