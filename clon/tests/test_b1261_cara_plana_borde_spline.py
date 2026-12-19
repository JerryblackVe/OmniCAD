"""B-1261: una cara PLANA con borde spline de muchos tramos daba el área y el centro mal (la integración de OpenCascade
no partía las pcurvas de sus bordes)."""
import math

import numpy as np
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.gp import gp_Pnt, gp_Vec
from OCP.OCP.collections import HArray1_gp_Pnt

from omnicad.nucleo import geometria as geo


def _cara_spline(n, amplitud, ondas, cx=0.0, cy=0.0):
    """Cara plana cuyo borde es UNA spline cerrada de n puntos de ajuste; devuelve (cara, área real, centro real)."""
    ts = [2 * math.pi * i / n for i in range(n)]
    pts = HArray1_gp_Pnt(1, n)
    for i, t in enumerate(ts, 1):
        r = 50 + amplitud * math.sin(ondas * t)
        pts.SetValue(i, gp_Pnt(cx + r * math.cos(t), cy + r * math.sin(t), 0))
    interp = GeomAPI_Interpolate(pts, True, 1e-6)
    interp.Perform()
    curva = interp.Curve()
    cara = BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(curva).Edge()).Wire(), True).Face()
    u = np.linspace(curva.FirstParameter(), curva.LastParameter(), 200001)
    xy = np.array([[curva.Value(v).X(), curva.Value(v).Y()] for v in u])
    x, y, x1, y1 = xy[:, 0], xy[:, 1], np.roll(xy[:, 0], -1), np.roll(xy[:, 1], -1)
    cruz = x * y1 - x1 * y
    area = 0.5 * cruz.sum()
    centro = ((x + x1) * cruz).sum() / (6 * area), ((y + y1) * cruz).sum() / (6 * area)
    return cara, abs(area), centro


@pytest.mark.parametrize("n,amplitud,ondas", [(200, 10, 25), (400, 5, 60)])
def test_area_y_centro_de_una_cara_plana_con_borde_spline_de_muchos_tramos(n, amplitud, ondas):
    cara, area, centro = _cara_spline(n, amplitud, ondas, cx=30, cy=-20)
    assert geo.area(cara) == pytest.approx(area, rel=1e-5)          # antes: 8162,9 contra 8018,2 y 11145 contra 7896
    c = geo.centro_masa(cara, superficie=True)
    assert c[0] == pytest.approx(centro[0], abs=1e-3) and c[1] == pytest.approx(centro[1], abs=1e-3)


def test_el_prisma_de_esa_cara_mide_igual_y_una_caja_no_se_toca():
    cara, area, _ = _cara_spline(200, 10, 25)
    prisma = BRepPrimAPI_MakePrism(cara, gp_Vec(0, 0, 10)).Shape()
    assert geo.volumen(prisma) == pytest.approx(area * 10, rel=1e-5) and geo.es_valida(prisma)
    assert geo.area(geo.caja(10, 20, 30)) == pytest.approx(2 * (200 + 300 + 600))
