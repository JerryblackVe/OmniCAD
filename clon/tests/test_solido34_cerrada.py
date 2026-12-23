"""SOLIDO-34: la solevación cerrada que fallaba al azar."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear_solevacion as sl


def _circulo(x):
    eje = gp_Ax2(gp_Pnt(x, 0, 0), gp_Dir(0, -1, 0), gp_Dir(1, 0, 0))
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(eje, 3)).Edge()).Wire()


def test_la_cerrada_circulo_cuadrado_circulo_sale_siempre():
    """El ajuste de ThruSections falla al azar según el proceso: 20 seguidos no salían."""
    cuadrado = BRepBuilderAPI_MakePolygon()
    for x, z in ((-3, -3), (3, -3), (3, 3), (-3, 3)):
        cuadrado.Add(gp_Pnt(0, 30 + x, z))
    cuadrado.Close()
    alambres = [("alambre", _circulo(30)), ("alambre", cuadrado.Wire()), ("alambre", _circulo(-30))]
    volumenes = [geo.volumen_exacto(sl._loft_directo(alambres, True, False, True)) for _ in range(20)]
    assert volumenes == pytest.approx([volumenes[0]] * 20) and volumenes[0] > 1000
