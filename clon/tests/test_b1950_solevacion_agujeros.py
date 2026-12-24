"""B-1950 a B-1953: los agujeros se hacen siempre en la solevación sólida, también con riel, línea central y punta."""
import math

import pytest
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakePolygon,
    BRepBuilderAPI_MakeWire,
)
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
from OCP.TopAbs import TopAbs_WIRE
from OCP.TopoDS import TopoDS

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc

TUBO = math.pi * (10**2 - 6**2) * 30          # 6031,9 mm³
CONO_HUECO = TUBO / 3                         # 2010,6 mm³


def _circulo(r, z=0.0, x=0.0):
    eje = gp_Ax2(gp_Pnt(x, 0, z), gp_Dir(0, 0, 1))
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(eje, r)).Edge()).Wire()


def _cara(exterior, *huecos):
    hacer = BRepBuilderAPI_MakeFace(exterior, True)
    for h in huecos:
        hacer.Add(TopoDS.Wire(h.Reversed()))
    return hacer.Face()


def _anillo(z):
    return _cara(_circulo(10, z), _circulo(6, z))


def _linea(a, b):
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Pnt(*a), gp_Pnt(*b)).Edge()).Wire()


def _comprobar(forma, volumen):
    assert geo.es_valida(forma)
    assert geo.volumen(forma) == pytest.approx(volumen, rel=1e-3)


@pytest.mark.parametrize("guia", [
    {},
    {"linea_central": _linea((0, 0, 0), (0, 0, 30))},
    {"carriles": [_linea((10, 0, 0), (10, 0, 30))]},
])
def test_b1951_tubo_con_guias(guia):
    _comprobar(sc.solevar([_anillo(0), _anillo(30)], **guia), TUBO)


def test_b1951_el_agujero_acompana_un_riel_curvo():
    """El riel corre toda la sección hacia un costado: el agujero se corre igual y la pared queda entera."""
    from OCP.GC import GC_MakeArcOfCircle
    arco = GC_MakeArcOfCircle(gp_Pnt(10, 0, 0), gp_Pnt(18, 0, 20), gp_Pnt(10, 0, 40)).Value()
    riel = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(arco).Edge()).Wire()
    macizo = sc.solevar([_circulo(10), _circulo(10, 40)], carriles=[riel])
    hueco = sc.solevar([_anillo(0), _anillo(40)], carriles=[riel])
    _comprobar(hueco, geo.volumen(macizo) * (1 - 0.6**2))
    assert len(geo.caras(hueco)) == 4             # pared, agujero y las dos tapas anulares


def test_b1951_el_agujero_sigue_la_linea_central_curva():
    from OCP.GC import GC_MakeArcOfCircle
    arco = GC_MakeArcOfCircle(gp_Pnt(0, 0, 0), gp_Pnt(6, 0, 20), gp_Pnt(0, 0, 40)).Value()
    espina = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(arco).Edge()).Wire()
    macizo = sc.solevar([_circulo(10), _circulo(10, 40)], linea_central=espina)
    _comprobar(sc.solevar([_anillo(0), _anillo(40)], linea_central=espina), geo.volumen(macizo) * (1 - 0.6**2))


@pytest.mark.parametrize("orden", [1, -1])
@pytest.mark.parametrize("guia", [
    {},
    {"linea_central": _linea((0, 0, 0), (0, 0, 30))},
    {"carriles": [_linea((10, 0, 0), (0, 0, 30))]},
])
def test_b1950_anillo_a_punta(orden, guia):
    _comprobar(sc.solevar([_anillo(0), (0, 0, 30)][::orden], **guia), CONO_HUECO)


def _placa(z, *centros):
    p = BRepBuilderAPI_MakePolygon()
    for x, y in ((-30, -10), (30, -10), (30, 10), (-30, 10)):
        p.Add(gp_Pnt(x, y, z))
    p.Close()
    return _cara(p.Wire(), *[_circulo(4, z, x) for x in centros])


def test_b1953_cada_agujero_con_su_par():
    """Abajo en x −20 y 0, arriba en −2 y 22: el más cercano de los dos de arriba es el mismo, y ninguno queda sin hacer."""
    forma = sc.solevar([_placa(0, -20, 0), _placa(30, -2, 22)])
    _comprobar(forma, (1200 - 32 * math.pi) * 30)
    bocas = {}
    for cara in geo.caras(forma):
        caja = geo.caja_envolvente(cara)
        if caja[1][2] - caja[0][2] < 1e-6:
            bocas[round(float(caja[0][2]))] = len(list(geo._explorar(cara, TopAbs_WIRE))) - 1
    assert bocas == {0: 2, 30: 2}


@pytest.mark.parametrize("secciones", [
    [_anillo(0), _circulo(10, 30)],
    [_placa(0, -10, 10), _placa(30, 0)],
])
def test_b1952_distinta_cantidad_de_agujeros(secciones):
    with pytest.raises(geo.ErrorGeometria, match="distinta cantidad de agujeros"):
        sc.solevar(secciones)
    assert geo.es_valida(sc.solevar(secciones, solido=False))     # la superficie no mira los agujeros


def test_b1992_la_receta_vieja_con_dos_agujeros_al_mismo_avisa():
    """Antes los dos de abajo iban al mismo de arriba: la pieza cambió, y un paso guardado así lo dice."""
    avisos = []
    sc.solevar([_placa(0, -20, 0), _placa(30, -2, 22)], avisos=avisos, version=1)
    assert "Los agujeros se hacen distinto que en la versión anterior: la pieza cambió." in avisos
