"""B-2471: cambiar un ángulo del primer boceto avisaba «puede haber tomado otra» en un boceto sobre cara y en empalmes
que no se movían: un giro y una cota de ángulo cambian las normales, y se tomaba lo segundo por lo primero."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _llamar(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], (herramienta, r["mensaje"])
    return r["result"]


def _pieza(angulo):
    """Trapecio con un lado a `angulo`, extruido; taladro desde un boceto en la cara de arriba y dos empalmes."""
    s = api.Sesion()
    _llamar(s, "create_sketch", plane="XY", name="P")
    x = 60 - 40 / math.tan(math.radians(angulo))
    puntos = [(0, 0), (60, 0), (x, 40), (0, 40)]
    for i, a in enumerate(puntos):
        b = puntos[(i + 1) % 4]
        _llamar(s, "draw_line", start_x=a[0], start_y=a[1], end_x=b[0], end_y=b[1], sketch="P")
    lineas = [e["id"] for e in _llamar(s, "get_sketch", sketch="P")["entities"] if e["type"] == "line"]
    for linea, tipo in ((lineas[0], "horizontal"), (lineas[2], "horizontal"), (lineas[3], "vertical")):
        _llamar(s, "add_constraint", sketch="P", type=tipo, entities=[linea])
    _llamar(s, "add_dimension", sketch="P", type="distance", entities=[lineas[0]], value=60)
    _llamar(s, "add_dimension", sketch="P", type="distance", entities=[lineas[3]], value=40)
    _llamar(s, "add_dimension", sketch="P", type="angle", entities=lineas[:2], value=angulo, name="ang", near=[50, 8])
    _llamar(s, "extrude", sketch="P", distance=30)
    _llamar(s, "create_sketch", plane="+Z", name="T")
    _llamar(s, "draw_circle", sketch="T", radius=6, center_x=15, center_y=20)
    _llamar(s, "extrude", sketch="T", distance=8, operation="cut")
    _llamar(s, "fillet", edges="|Z", radius=3, tangent_chain=False)
    _llamar(s, "fillet", edges=">Z and %LINE", radius=2)
    return s


def _dudas(s):
    return [o.nombre for o, r in zip(s.doc.operaciones, s.doc.resultados, strict=True) if "puede haber tomado" in r.mensaje]


def _volumen(s):
    return sum(geo.volumen_exacto(c.forma) for c in s.doc.estado_final.cuerpos.values())


def test_el_angulo_de_65_a_75_no_avisa_y_la_pieza_es_la_de_75():
    s = _pieza(65)
    _llamar(s, "set_parameter", name="ang", expression=75)
    assert not _dudas(s)
    assert _volumen(s) == pytest.approx(_volumen(_pieza(75)), rel=1e-6)


def test_un_salto_grande_del_angulo_sigue_avisando():
    """La arista del lado inclinado queda lejos de donde estaba: ahí no se da nada por seguro."""
    s = _pieza(65)
    _llamar(s, "set_parameter", name="ang", expression=135)
    assert _dudas(s)
