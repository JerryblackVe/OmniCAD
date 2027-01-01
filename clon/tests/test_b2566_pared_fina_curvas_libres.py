"""B-2566: extruir con pared fina un contorno de curvas libres (corazón de dos splines, elipses) fallaba con «La pared no
entra» o «el kernel dio un sólido inválido»."""
import math
import time

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.GeomAbs import GeomAbs_Line

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs

ALTO = 10
MITAD = [[0, 18], [8, 28], [22, 28], [32, 16], [28, 0], [14, -14], [0, -28]]


def _ok(sesion, herramienta, **argumentos):
    r = llamar(sesion, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


def _boceto(forma):
    sesion = Sesion()
    _ok(sesion, "create_sketch", plane="XY", name="B1")
    if forma == "corazon":
        _ok(sesion, "draw_spline", points=MITAD)
        _ok(sesion, "draw_spline", points=[[-x, y] for x, y in MITAD])
    elif forma == "elipse":
        _ok(sesion, "draw_ellipse", major_radius=35, minor_radius=20)
    else:
        puntos = [[35 * math.cos(k * math.pi / 8), 20 * math.sin(k * math.pi / 8)] for k in range(16)]
        _ok(sesion, "draw_spline", points=puntos, closed=True)
    return sesion


def _pared(sesion, pared, lado):
    return llamar(sesion, "extrude", {"sketch": "B1", "profile": "largest", "distance": ALTO, "thin": True,
                                      "wall_thickness": pared, "wall_location": lado, "operation": "new_body"})


def _comprobar_espesor(cuerpo, curvas, pared, lado):
    """Cada borde curvo de la tapa está sobre el contorno dibujado o a la distancia pedida."""
    corrido = pared / 2 if lado == "center" else pared
    tapa = max((c for c in geo.caras(cuerpo) if geo.caja_envolvente(c)[0][2] > ALTO - 1e-3), key=geo.area)
    for arista in refs.subformas(tapa, "arista"):
        curva = BRepAdaptor_Curve(arista)
        if curva.GetType() == GeomAbs_Line:             # las puntas en inglete
            continue
        for k in (0.13, 0.37, 0.61, 0.89):
            p = curva.Value(curva.FirstParameter() + k * (curva.LastParameter() - curva.FirstParameter()))
            p.SetZ(0)
            vertice = BRepBuilderAPI_MakeVertex(p).Vertex()
            d = min(BRepExtrema_DistShapeShape(vertice, c).Value() for c in curvas)
            assert min(d, abs(d - corrido)) < 0.01, d


# área de la pared, medida aparte contando puntos de una grilla a menos del espesor de la curva
@pytest.mark.parametrize("forma, pared, lado, area", [
    ("corazon", 1, "side1", 202.8), ("corazon", 1, "side2", 199.8), ("corazon", 1, "center", 201.1),
    ("corazon", 2, "side1", 410.1), ("corazon", 0.8, "center", 160.9),
    ("elipse", 2, "side1", 364.6),
    ("elipse_spline", 1, "side1", 179.2), ("elipse_spline", 1, "center", 176.0), ("elipse_spline", 2, "side1", 364.6),
])
def test_b2566_la_pared_sale_y_mide_lo_pedido(forma, pared, lado, area):
    sesion = _boceto(forma)
    curvas = [e for e in _aristas_del_boceto(sesion)]
    r = _pared(sesion, pared, lado)
    assert r["ok"], r.get("mensaje")
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma) and len(geo.solidos(cuerpo.forma)) == 1
    assert geo.volumen(cuerpo.forma) == pytest.approx(area * ALTO, rel=2e-3)
    _comprobar_espesor(cuerpo.forma, curvas, pared, lado)


def _aristas_del_boceto(sesion):
    """Las curvas dibujadas, tomadas de las caras del prisma macizo (queda deshecho después)."""
    _ok(sesion, "extrude", sketch="B1", profile="largest", distance=ALTO, operation="new_body")
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    base = [c for c in geo.caras(cuerpo.forma) if geo.caja_envolvente(c)[1][2] < 1e-3]
    aristas = [a for c in base for a in refs.subformas(c, "arista")]
    _ok(sesion, "undo")
    return aristas


@pytest.mark.parametrize("forma", ["corazon", "elipse", "elipse_spline"])
def test_b2566_lo_que_no_entra_avisa_rapido(forma):
    sesion = _boceto(forma)
    antes = time.perf_counter()
    r = _pared(sesion, 60, "side2")
    assert not r["ok"] and r["mensaje"].endswith("⚠ La pared no entra: menos espesor o afuera."), r
    assert time.perf_counter() - antes < 5 and not sesion.doc.estado_final.cuerpos


@pytest.mark.parametrize("lado", ["side1", "side2"])
def test_b2566_un_trazado_ondulado_da_la_pared_entera(lado):
    """Curva con muchas ondas chicas, como las de un trazado de imagen: el corte no puede perder pedazos."""
    sesion = Sesion()
    _ok(sesion, "create_sketch", plane="XY", name="B1")
    puntos = []
    for k in range(120):
        a, r = k * math.tau / 120, 1 + (0.004 if k % 2 else -0.004)
        puntos.append([35 * r * math.cos(a), 20 * r * math.sin(a)])
    _ok(sesion, "draw_spline", points=puntos, closed=True)
    r = _pared(sesion, 1, lado)
    assert r["ok"], r.get("mensaje")
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    assert geo.es_valida(cuerpo.forma) and len(geo.solidos(cuerpo.forma)) == 1
    tapa = max((c for c in geo.caras(cuerpo.forma) if geo.caja_envolvente(c)[0][2] > ALTO - 1e-3), key=_area_por_malla)
    largo = 176.0                       # perímetro de la elipse; las ondas lo alargan un poco
    assert 0.95 * largo < _area_por_malla(tapa) < 1.2 * largo


def _area_por_malla(cara):
    # la integral exacta de estas curvas erra hasta 20 %
    return geo._por_malla(cara, BRepGProp.SurfaceProperties_s, 0.01, False).Mass()
