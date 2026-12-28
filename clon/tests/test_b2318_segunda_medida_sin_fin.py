"""B-2318: la segunda medida de B-2305 (Gauss-Kronrod) no terminaba (5 min o más) si una cara plana pasaba por el punto de
referencia, el promedio de los vértices: le pedía error relativo a un aporte cero. Y si no llega, no puede aprobar nada."""
import os
import subprocess
import sys

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from test_b2305_booleana_volumen_gk import _piezas

from omnicad.nucleo import geometria as geo


def _escalera():
    """Dos peldaños de 5, girados: la huella del medio pasa por el promedio de los vértices y su cero sale con ruido."""
    perfil = BRepBuilderAPI_MakePolygon()
    for x, z in ((0, 0), (20, 0), (20, 5), (10, 5), (10, 10), (0, 10)):
        perfil.Add(gp_Pnt(x, 0, z))
    perfil.Close()
    prisma = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(perfil.Wire(), True).Face(), gp_Vec(0, 7, 0)).Shape()
    giro = gp_Trsf()
    giro.SetRotation(gp_Ax1(gp_Pnt(3, 1, 2), gp_Dir(.3, .5, .8)), 0.7)
    return BRepBuilderAPI_Transform(prisma, giro, True).Shape()


def test_la_segunda_medida_termina_con_una_cara_por_el_punto_de_referencia():
    # en un proceso aparte: sin el arreglo el kernel no devuelve el control y no hay cómo cortarlo desde adentro
    codigo = ("import test_b2318_segunda_medida_sin_fin as t; from omnicad.nucleo import geometria as g; "
              "print(g._volumen_gk(t._escalera()))")
    salida = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, timeout=60, check=True,
                            env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    assert float(salida.stdout.split()[-1]) == pytest.approx(20 * 5 * 7 + 10 * 5 * 7)


def test_si_gauss_kronrod_agota_sus_subdivisiones_rige_la_primera_medida(monkeypatch):
    toro, bocado = _piezas()
    real = geo.BRepGProp_VinertGK

    class SinLlegar:
        def __init__(self):
            self.gk = real()
            self.SetLocation, self.Mass = self.gk.SetLocation, self.gk.Mass

        def Perform(self, *a):
            self.gk.Perform(*a)
            return abs(self.gk.Mass())      # 100 % de error: lo que queda cuando se acaban las subdivisiones

    monkeypatch.setattr(geo, "BRepGProp_VinertGK", SinLlegar)
    geo._INTEGRALES.clear()
    with pytest.raises(geo.ErrorGeometria, match="da un imposible"):
        geo.booleano(toro, bocado, "cortar")


def test_si_la_segunda_medida_no_puede_con_el_resultado_no_lo_aprueba(monkeypatch):
    toro, bocado = _piezas()
    real = geo._volumen_gk

    def solo_las_entradas(f):
        if f.IsSame(toro) or f.IsSame(bocado):
            return real(f)
        raise ValueError("no llegó")

    monkeypatch.setattr(geo, "_volumen_gk", solo_las_entradas)
    with pytest.raises(geo.ErrorGeometria, match="da un imposible"):
        geo.booleano(toro, bocado, "cortar")
