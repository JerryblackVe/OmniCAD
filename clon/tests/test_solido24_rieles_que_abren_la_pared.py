"""SOLIDO-24: si los rieles angostan la pared por debajo del agujero, es un error; antes salía abierta a los costados."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.GC import GC_MakeArcOfCircle
from OCP.gp import gp_Pnt
from test_b1950_solevacion_agujeros import _anillo, _circulo, _placa

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc


def _arco(x, medio):
    arco = GC_MakeArcOfCircle(gp_Pnt(x, 0, 0), gp_Pnt(medio, 0, 20), gp_Pnt(x, 0, 40)).Value()
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(arco).Edge()).Wire()


@pytest.mark.parametrize("cintura", [4, 5.9])           # el agujero es de radio 6
def test_solido24_pared_mas_angosta_que_el_agujero(cintura):
    with pytest.raises(geo.ErrorGeometria, match="la pared por el agujero") as error:
        sc.solevar([_anillo(0), _anillo(40)], carriles=[_arco(10, cintura), _arco(-10, -cintura)])
    assert "\n" not in str(error.value)


def test_solido24_cintura_que_deja_pared():
    rieles = [_arco(10, 7), _arco(-10, -7)]
    macizo = sc.solevar([_circulo(10), _circulo(10, 40)], carriles=rieles)
    hueco = sc.solevar([_anillo(0), _anillo(40)], carriles=rieles)
    assert geo.es_valida(hueco)
    assert geo.volumen(hueco) == pytest.approx(geo.volumen(macizo) - math.pi * 36 * 40, rel=1e-4)


def test_solido24_dos_agujeros_con_rieles_que_no_la_abren():
    def riel(x, medio):
        arco = GC_MakeArcOfCircle(gp_Pnt(x, 0, 0), gp_Pnt(medio, 0, 15), gp_Pnt(x, 0, 30)).Value()
        return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(arco).Edge()).Wire()

    forma = sc.solevar([_placa(0, -10, 10), _placa(30, -10, 10)], carriles=[riel(30, 34), riel(-30, -34)])
    assert geo.es_valida(forma)
