"""B-2476: un texto con marco acotado con parámetros quedaba al revés al cambiarlos, y sus letras crecían dos veces."""
import pytest

from omnicad import api
from omnicad.restricciones.boceto_primitivas import primitivas_entidad


def _llamar(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], (herramienta, r["mensaje"])
    return r["result"]


def _reloj():
    """Un «12» con marco, ubicado y medido desde el origen con el parámetro `h` (como la pieza del reporte)."""
    s = api.Sesion()
    _llamar(s, "create_parameter", name="h", expression="12 mm")
    _llamar(s, "create_sketch", plane="XZ", name="M")
    _llamar(s, "add_text", sketch="M", text="12", x=49, y=88, height="h", frame=True)
    texto = next(e for e in _llamar(s, "get_sketch", sketch="M")["entities"] if e["type"] == "text")
    ancla, lineas = texto["points"][0], texto["frame"]["lines"]
    _llamar(s, "add_constraint", sketch="M", type="horizontal", entities=[lineas[0]])
    for tipo, entidades, valor in (("horizontal", [0, ancla], "h * 4"), ("vertical", [0, ancla], "h * 7.3"),
                                   ("distance", [lineas[0]], "h * 1.086"), ("distance", [lineas[1]], "h * 1.01")):
        _llamar(s, "add_dimension", sketch="M", type=tipo, entities=entidades, value=valor)
    return s


def _medidas(s):
    """(lado de abajo, lado izquierdo del marco, alto de las letras)."""
    b = next(iter(s.doc.estado_final.bocetos.values())).boceto
    t = next(c for c in b.curvas.values() if c.tipo == "texto")
    (ax, ay), (bx, by), (cx, cy) = (b.coords(p) for p in (t.punto, *t.marco))
    ys = [q[1] for p in primitivas_entidad(t, b.coords, curvas=b.curvas) for q in (p[2:4] if p[0] == "linea" else p[2])]
    return (bx - ax, by - ay), (cx - ax, cy - ay), max(ys) - min(ys)


@pytest.mark.parametrize("h", [13.68, 30, 4])
def test_el_marco_sigue_derecho_y_las_letras_miden_lo_del_parametro(h):
    s = _reloj()
    _, _, antes = _medidas(s)
    _llamar(s, "set_parameter", name="h", expression=h)
    abajo, izquierda, alto = _medidas(s)
    assert abajo == pytest.approx((h * 1.086, 0), abs=1e-6)
    assert izquierda == pytest.approx((0, h * 1.01), abs=1e-6)
    assert alto == pytest.approx(antes * h / 12, rel=1e-3)
    _llamar(s, "set_parameter", name="h", expression=12)
    assert _medidas(s)[2] == pytest.approx(antes, rel=1e-6)
