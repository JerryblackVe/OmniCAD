"""B-2267: la extrusión delgada de una curva abierta con la pared más gruesa que el radio de la curva fallaba («unir da un
imposible», «el kernel dio un sólido inválido»). Los volúmenes son los medidos en Fusion (50 mm de alto)."""
import pytest

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo

S = [[0, 0], [20, 30], [40, 0], [60, 30]]
GANCHO = [[0, 0], [50, 0], [60, 6], [54, 12]]
U = [[0, 0], [0, 40], [4, 46], [8, 40], [8, 0]]
GERARDO = [[-89.1164, 5.8629], [-49.014, 40.1024], [41.5095, 3.9868], [120.3072, 51.3592], [120.3072, 51.5937]]


def _ok(sesion, herramienta, **argumentos):
    r = llamar(sesion, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


def _extruir(sesion, lado, pared):
    curva = _ok(sesion, "get_sketch", sketch="B1")["entities"][0]["id"]     # la primera que se dibujó
    return llamar(sesion, "extrude", {"sketch": "B1", "open_curves": [curva], "distance": 50, "thin": True,
                                      "wall_thickness": pared, "wall_location": lado, "operation": "new_body"})


def _spline(puntos):
    sesion = Sesion()
    _ok(sesion, "create_sketch", plane="XY", name="B1")
    _ok(sesion, "draw_spline", points=puntos)
    return sesion


def _un_cuerpo_sano(sesion):
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma) and len(geo.solidos(cuerpo.forma)) == 1
    return geo.volumen(cuerpo.forma)


@pytest.mark.parametrize("puntos, lado, pared, fusion", [
    (S, "center", 10, 59421.03), (S, "side1", 10, 59080.41), (S, "side2", 10, 59080.41), (S, "center", 2, 11884.29),
    (GANCHO, "center", 10, 35668.33), (GANCHO, "side2", 10, 42892.18), (U, "center", 10, 47087.35),
    (U, "side1", 10, 56476.68), (U, "side2", 2, 9224.47),
    (U[::-1], "side1", 2, 9224.47),        # dibujada al revés: los lados se intercambian
])
def test_b2267_la_pared_sale_como_en_fusion(puntos, lado, pared, fusion):
    sesion = _spline(puntos)
    r = _extruir(sesion, lado, pared)
    assert r["ok"], r.get("mensaje")
    assert _un_cuerpo_sano(sesion) == pytest.approx(fusion, rel=2e-3)


@pytest.mark.parametrize("puntos, lado", [(GANCHO, "side1"), (U, "side2"), (GERARDO, "center"), (GERARDO, "side1")])
def test_b2267_lo_que_fusion_tampoco_hace_avisa_en_un_renglon(puntos, lado):
    sesion = _spline(puntos)
    r = _extruir(sesion, lado, 10)
    assert not r["ok"] and r["mensaje"].endswith("⚠ La curva es muy cerrada: bajá el espesor."), r
    assert "unir" not in r["mensaje"] and not sesion.doc.estado_final.cuerpos


@pytest.mark.parametrize("radio, pared, volumen", [(5, 12, 53505.0), (3, 10, 37027.0)])
def test_b2267_linea_y_arco_con_los_brazos_mas_juntos_que_la_pared(radio, pared, volumen):
    """Arco menor que media pared: el desfase pasa el centro y las rectas caen unas sobre otras (cerraba el programa o
    dejaba una astilla que invalidaba el prisma)."""
    sesion = Sesion()
    _ok(sesion, "create_sketch", plane="XY", name="B1")
    _ok(sesion, "draw_line", start_x=0, start_y=0, end_x=40, end_y=0)
    _ok(sesion, "draw_arc", start_x=40, start_y=0, center_x=40, center_y=radio, sweep_angle=180)
    _ok(sesion, "draw_line", start_x=40, start_y=2 * radio, end_x=0, end_y=2 * radio)
    r = _extruir(sesion, "center", pared)
    assert r["ok"], r.get("mensaje")
    assert _un_cuerpo_sano(sesion) == pytest.approx(volumen, rel=2e-3)
