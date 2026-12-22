"""B-1801: un perfil que un polígono nuevo parte se rearma entero desde sus curvas; con ahusado, sigue siendo vecino
del perfil que comparte su borde (el círculo) y la extrusión no cambia."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(sesion, herramienta, **argumentos):
    respuesta = api.llamar(sesion, herramienta, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _volumenes(sesion):
    return sorted(round(geo.volumen_exacto(c.forma), 3) for c in sesion.doc.estado_final.cuerpos.values())


def test_b1801_poligono_que_cruza_no_cambia_la_extrusion_ahusada_ni_parte_el_cuerpo():
    sesion = api.Sesion()
    _ok(sesion, "create_sketch")
    _ok(sesion, "draw_rectangle", x1=0, y1=0, x2=60, y2=40)
    _ok(sesion, "draw_circle", center_x=30, center_y=20, radius=8)
    _ok(sesion, "extrude", sketch="Boceto1", profile="all", distance=20, taper_angle=-5)
    antes = _volumenes(sesion)
    assert antes == pytest.approx([4021.239, 40560.860], abs=1e-3)
    _ok(sesion, "boolean_operation", target="op2.c1", tools=["op2.c2"])
    _ok(sesion, "create_polygon", sketch="op1", radius=20.0)
    cuerpos = sesion.doc.estado_final.cuerpos
    assert len(cuerpos) == 1
    forma = next(iter(cuerpos.values())).forma
    assert len(geo.solidos(forma)) == 1 and geo.es_valida(forma)
    assert geo.volumen_exacto(forma) == pytest.approx(sum(antes), rel=1e-6)
    revision = _ok(sesion, "check_geometry")["bodies"][0]
    assert revision["non_manifold_edges"] == 0 and revision["solids"] == 1
    assert all(p["status"] == "ok" for p in _ok(sesion, "get_timeline")["steps"])
