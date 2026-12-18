"""B-1310: lo que devuelve un plugin no se validaba: un `ejecutar` dejaba el paso en «ok» con un cuerpo inválido o con algo que no
es una forma, y podía crear cuerpos con el `op_id` de OTRO paso. Ahora el paso falla con el nombre del plugin."""
import pytest

from omnicad.nucleo import geometria as geo
from omnicad.timeline.operaciones import Contexto, ErrorOperacion, EstadoModelo, Operacion


def _op(cuerpo):
    class OpPlugin(Operacion):
        TIPO, ETIQUETA, ICONO, PARAMS = "plugin_prueba__x", "X", "x", {}

        def ejecutar(self, estado, ctx):
            cuerpo(self, estado)
    return OpPlugin("op2")


def _calcular(cuerpo, estado=None):
    estado = estado or EstadoModelo()
    _op(cuerpo).calcular(estado, Contexto({}))
    return estado


def test_un_cuerpo_valido_pasa():
    estado = _calcular(lambda op, e: e.nuevo_cuerpo(op.id, geo.caja(10, 10, 10)))
    assert list(estado.cuerpos) == ["op2.c1"]


def test_un_dato_que_no_es_forma_falla_con_el_nombre_del_plugin():
    with pytest.raises(ErrorOperacion, match="«prueba».*no es una forma"):
        _calcular(lambda op, e: e.nuevo_cuerpo(op.id, "hola"))


def test_un_cuerpo_con_el_op_id_de_otro_paso_falla():
    with pytest.raises(ErrorOperacion, match="«prueba».*op3"):
        _calcular(lambda op, e: e.nuevo_cuerpo("op3", geo.caja(10, 10, 10)))


def test_un_cuerpo_sin_volumen_falla():
    plano = geo.cara_de_plano(geo.Plano("XY"))
    with pytest.raises(ErrorOperacion, match="«prueba».*sin volumen o inválido"):
        _calcular(lambda op, e: e.nuevo_cuerpo(op.id, plano))


def test_un_cuerpo_anterior_sin_tocar_no_se_vuelve_a_revisar():
    estado = EstadoModelo()
    estado.nuevo_cuerpo("op1", "basura de un paso anterior")      # no es de este paso: no se lo cobra
    _calcular(lambda op, e: e.nuevo_cuerpo(op.id, geo.caja(5, 5, 5)), estado)
    assert "op2.c1" in estado.cuerpos
