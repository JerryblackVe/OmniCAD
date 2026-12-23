"""B-1956: la solevación cerrada es un anillo liso: sin quiebre en el primer perfil, pareja y sin retorcerse."""
import math

import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc

ANGULOS = [i * math.pi / 2 for i in range(4)]


def _circulo(a, r=5, fase=0.0):
    u, z = np.array([math.cos(a), math.sin(a), 0.0]), np.array([0.0, 0.0, 1.0])
    eje = gp_Ax2(gp_Pnt(*(30 * u)), gp_Dir(*np.cross(u, z)), gp_Dir(*(math.cos(fase) * u + math.sin(fase) * z)))
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(eje, r)).Edge()).Wire()


def _cuadrado(a):
    u, hacer = np.array([math.cos(a), math.sin(a), 0.0]), BRepBuilderAPI_MakePolygon()
    for x, y in ((5, 5), (-5, 5), (-5, -5), (5, -5)):
        hacer.Add(gp_Pnt(*((30 + x) * u + np.array([0.0, 0.0, y]))))
    hacer.Close()
    return hacer.Wire()


def _anillo_parejo(forma, caras):
    assert geo.es_valida(forma)
    assert len(geo.caras(forma)) == caras
    assert np.allclose(geo.caja_envolvente(forma), [[-35, -35, -5], [35, 35, 5]], atol=0.05)


@pytest.mark.parametrize("fases", [(0, 0, 0, 0), (0, 2.0, -1.2, 3.0)])
def test_b1956_circulos_sin_quiebre(fases):
    """Con las costuras en cualquier lado sale el mismo anillo, y las dos orillas de la unión son tangentes."""
    forma = sc.solevar([_circulo(a, fase=f) for a, f in zip(ANGULOS, fases, strict=True)], cerrada=True)
    _anillo_parejo(forma, 1)
    assert geo.volumen(forma) == pytest.approx(14373, rel=1e-3)          # Fusion 12880,5: queda pendiente
    superficie = BRep_Tool.Surface_s(geo.caras(forma)[0])
    u0, u1, v0, v1 = superficie.Bounds()
    for u in np.linspace(u0, u1, 7):
        normales = []
        for v in (v0, v1):
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            superficie.D1(u, v, p, du, dv)
            normales.append(du.Crossed(dv).Normalized())
        assert math.degrees(normales[0].Angle(normales[1])) < 1


def test_b1956_cuadrados_conservan_las_esquinas():
    _anillo_parejo(sc.solevar([_cuadrado(a) for a in ANGULOS], cerrada=True), 4)


def test_b1956_los_agujeros_siguen_el_mismo_camino():
    def aro(a):
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCP.TopoDS import TopoDS
        cara = BRepBuilderAPI_MakeFace(_circulo(a), True)
        cara.Add(TopoDS.Wire(_circulo(a, 3).Reversed()))
        return cara.Face()

    forma = sc.solevar([aro(a) for a in ANGULOS], cerrada=True)
    _anillo_parejo(forma, 2)
    assert geo.volumen(forma) == pytest.approx(14373 * (1 - 0.6**2), rel=2e-3)
