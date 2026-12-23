"""B-1954: la línea central guía la solevación, no la alarga: termina en los perfiles; si no llega, error claro."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.GC import GC_MakeArcOfCircle
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf

CILINDRO = math.pi * 10**2 * 40               # 12566,4 mm³


def _circulo(z):
    eje = gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1))
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(eje, 10)).Edge()).Wire()


def _camino(*puntos):
    hacer = BRepBuilderAPI_MakeWire()
    for a, b in zip(puntos, puntos[1:], strict=False):
        hacer.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*a), gp_Pnt(*b)).Edge())
    return hacer.Wire()


@pytest.mark.parametrize("camino", [
    [(0, 0, 0), (0, 0, 60)],                                  # sobra arriba
    [(0, 0, -20), (0, 0, 40)],                                # sobra abajo
    [(0, 0, 60), (0, 0, -20)],                                # dibujada al revés
    [(0, 0, -20), (0, 0, 10), (0, 0, 25), (0, 0, 60)],        # varios tramos
])
def test_b1954_la_linea_larga_termina_en_los_perfiles(camino):
    linea = _camino(*camino)
    forma = sc.solevar([_circulo(0), _circulo(40)], linea_central=linea)
    assert geo.es_valida(forma)
    assert geo.volumen(forma) == pytest.approx(CILINDRO, rel=1e-4)
    lamina = sf.solevar_superficie([_circulo(0), _circulo(40)], linea_central=linea)
    assert geo.es_valida(lamina)
    assert geo.area(lamina) == pytest.approx(2 * math.pi * 10 * 40, rel=1e-4)


def test_b1954_linea_curva_que_sobra():
    arco = GC_MakeArcOfCircle(gp_Pnt(0, 0, -20), gp_Pnt(8, 0, 20), gp_Pnt(0, 0, 60)).Value()
    linea = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(arco).Edge()).Wire()
    forma = sc.solevar([_circulo(0), _circulo(40)], linea_central=linea)
    assert geo.es_valida(forma)
    bajo, alto = geo.caja_envolvente(forma)
    assert bajo[2] == pytest.approx(0, abs=0.05) and alto[2] == pytest.approx(40, abs=0.05)


@pytest.mark.parametrize("secciones", [[_circulo(0), _circulo(40)], [_circulo(0), (0, 0, 40)]])
def test_b1954_la_linea_corta_avisa(secciones):
    for construir in (sc.solevar, sf.solevar_superficie):
        with pytest.raises(geo.ErrorGeometria, match="no llega a los perfiles"):
            construir(secciones, linea_central=_camino((0, 0, 0), (0, 0, 30)))


def test_b1954_punta_con_linea_larga():
    forma = sc.solevar([_circulo(0), (0, 0, 30)], linea_central=_camino((0, 0, -10), (0, 0, 50)))
    assert geo.es_valida(forma)
    assert geo.volumen(forma) == pytest.approx(math.pi * 100 * 30 / 3, rel=1e-4)


@pytest.mark.parametrize("llega", [True, False])
def test_b1954_codo_en_u(llega):
    """Los dos perfiles están en el mismo plano: cada uno toma el cruce de su lado; si falta un tramo, avisa."""
    fin = gp_Pnt(40, 0, 0) if llega else gp_Pnt(20 + 20 * math.cos(math.radians(10)), 0, 20 * math.sin(math.radians(10)))
    arco = GC_MakeArcOfCircle(gp_Pnt(0, 0, 0), gp_Pnt(20, 0, 20), fin).Value()
    linea = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(arco).Edge()).Wire()
    otro = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(
        gp_Circ(gp_Ax2(gp_Pnt(40, 0, 0), gp_Dir(0, 0, 1)), 5)).Edge()).Wire()
    base = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(
        gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 5)).Edge()).Wire()
    if llega:
        forma = sc.solevar([base, otro], linea_central=linea)
        assert geo.es_valida(forma)
        assert geo.volumen(forma) == pytest.approx(math.pi * 25 * math.pi * 20, rel=1e-3)
    else:
        with pytest.raises(geo.ErrorGeometria, match="no llega a los perfiles"):
            sc.solevar([base, otro], linea_central=linea)
