"""B-2622: el volumen, el área y el centro de lo hecho con splines de muchos tramos (un contorno trazado desde una
imagen) salían hasta 23 % mal: OpenCascade no corta la integral en los nudos de las splines de grado 5.

La referencia es independiente: el contorno muestreado muy denso y medido como polígono."""
import math

import numpy as np
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeTorus
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.gp import gp_Pnt, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.OCP.collections import HArray1_gp_Pnt
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS

from omnicad.api import llamar
from omnicad.api.sesion import Sesion
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import medida_tramos

ALTO = 10
# elipse de 35 × 20 con 120 puntos que entran y salen un 2 %: 600 tramos
ONDAS = [[35 * (1 + (0.02 if k % 2 else -0.02)) * math.cos(k * math.tau / 120),
          20 * (1 + (0.02 if k % 2 else -0.02)) * math.sin(k * math.tau / 120)] for k in range(120)]


def _ok(sesion, herramienta, **argumentos):
    r = llamar(sesion, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


def _cuerpo(sesion):
    (cuerpo,) = sesion.doc.estado_final.cuerpos.values()
    return cuerpo.forma


def _boceto(dx=0.0):
    sesion = Sesion()
    _ok(sesion, "create_sketch", plane="XY", name="B1")
    _ok(sesion, "draw_spline", points=[[x + dx, y] for x, y in ONDAS], closed=True)
    return sesion


def _poligono(forma):
    """(área, largo, centro x, centro y) del contorno de la tapa z = 0, muestreado en 200 000 tramos."""
    (tapa,) = [c for c in geo.caras(forma) if geo.caja_envolvente(c)[1][2] < 1e-3]
    (arista,) = [TopoDS.Edge(e) for e in geo._explorar(tapa, TopAbs_EDGE)]
    curva = BRepAdaptor_Curve(arista)
    puntos = np.array([curva.Value(float(t)).Coord()[:2]
                       for t in np.linspace(curva.FirstParameter(), curva.LastParameter(), 200_001)])
    x, y = puntos.T
    cruz = x[:-1] * y[1:] - x[1:] * y[:-1]
    area = cruz.sum() / 2
    centro = [((v[:-1] + v[1:]) * cruz).sum() / (6 * area) for v in (x, y)]
    return abs(area), np.linalg.norm(np.diff(puntos, axis=0), axis=1).sum(), *centro


def test_b2622_extruir_un_trazado_mide_bien():
    sesion = _boceto()
    perfil = _ok(sesion, "get_sketch", sketch="B1")["profiles"][0]
    _ok(sesion, "extrude", sketch="B1", profile="largest", distance=ALTO, operation="new_body")
    forma = _cuerpo(sesion)
    area, largo, cx, cy = _poligono(forma)
    assert perfil["area"] == pytest.approx(area, rel=1e-3)
    assert geo.volumen(forma) == pytest.approx(area * ALTO, rel=1e-3)
    assert geo.volumen_exacto(forma) == pytest.approx(area * ALTO, rel=1e-3)
    assert geo.volumen_exacto(forma.Reversed()) == pytest.approx(-area * ALTO, rel=1e-3)     # al revés: negativo
    assert geo.area(forma) == pytest.approx(2 * area + largo * ALTO, rel=1e-3)
    assert geo.centro_masa(forma) == pytest.approx((cx, cy, ALTO / 2), abs=1e-3)
    assert geo.centro_masa(forma, superficie=True) == pytest.approx((0, 0, ALTO / 2), abs=0.01)
    tapa = max(geo.caras(forma), key=lambda c: -geo.caja_envolvente(c)[1][2])
    assert geo.area(tapa) == pytest.approx(area, rel=1e-3)


def test_b2622_revolucion_de_un_trazado():
    """Pappus: volumen = área del perfil × recorrido de su centro."""
    sesion = _boceto(dx=60)
    _ok(sesion, "extrude", sketch="B1", profile="largest", distance=ALTO, operation="new_body")
    area, _, cx, _ = _poligono(_cuerpo(sesion))
    _ok(sesion, "undo")
    _ok(sesion, "revolve", sketch="B1", profile="largest", axis="Y", angle=100, operation="new_body")
    assert geo.volumen(_cuerpo(sesion)) == pytest.approx(area * cx * math.radians(100), rel=1e-3)


def _tensor(p):
    return np.array([[p.MatrixOfInertia().Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)])


def test_b2622_la_integral_por_tramos_coincide_donde_opencascade_es_exacto():
    """Masa, centro e inercia de volumen y de área, contra OpenCascade, en una caja con empalmes y un toro. Y esas
    piezas siguen por OpenCascade: no tienen splines."""
    caja = BRepPrimAPI_MakeBox(20, 30, 10).Shape()
    empalmes = BRepFilletAPI_MakeFillet(caja)
    for arista in geo._explorar(caja, TopAbs_EDGE):
        empalmes.Add(2, TopoDS.Edge(arista))
    for forma in (caja, empalmes.Shape(), BRepPrimAPI_MakeTorus(10, 3).Shape()):
        assert not medida_tramos.hace_falta(forma)
        for mia, funcion in zip(medida_tramos.medir(forma),
                                (BRepGProp.VolumeProperties_s, BRepGProp.SurfaceProperties_s), strict=True):
            occ = GProp_GProps()
            funcion(forma, occ)
            assert mia.Mass() == pytest.approx(occ.Mass(), rel=1e-6)
            assert mia.CentreOfMass().Coord() == pytest.approx(occ.CentreOfMass().Coord(), abs=1e-6)
            assert np.allclose(_tensor(mia), _tensor(occ), rtol=1e-6, atol=1e-6 * abs(_tensor(occ)).max())


@pytest.mark.parametrize("radio, onda, ondas, puntos", [(50, 3, 40, 800), (50, 5, 60, 1800), (50, 3, 40, 160)])
def test_b2622_spline_de_grado_3_con_mas_tramos_de_los_que_se_parten(radio, onda, ondas, puntos):
    """Una importada trae los nudos a la vista, pero pasado el tope no se partía: 800 tramos daban 43 % menos."""
    lugares = HArray1_gp_Pnt(1, puntos)
    for k in range(puntos):
        a = k * math.tau / puntos
        r = radio + onda * math.cos(ondas * a)
        lugares.SetValue(k + 1, gp_Pnt(r * math.cos(a), r * math.sin(a), 0))
    curva = GeomAPI_Interpolate(lugares, True, 1e-7)
    curva.Perform()
    cara = BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(curva.Curve()).Edge()).Wire()).Face()
    forma = BRepPrimAPI_MakePrism(cara, gp_Vec(0, 0, ALTO)).Shape()
    exacto = math.pi * (radio ** 2 + onda ** 2 / 2) * ALTO
    assert geo.volumen(forma) == pytest.approx(exacto, rel=1e-3)
    assert geo.centro_masa(forma) == pytest.approx((0, 0, ALTO / 2), abs=1e-3)
