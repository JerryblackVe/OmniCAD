"""SOLIDO-27 (B-1961): perfiles lisos que suman más de 90° de giro: el ajuste de compatibilidad del kernel no terminaba y
salía «Perfiles muy finos o juntos». Volúmenes medidos en Fusion (auditoría de Solevación 2026-12-22)."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Dir, gp_Elips, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_crear_solevacion as sl
from omnicad.nucleo import superficies as sf


def _elipse(z, grados, a=10, b=6):
    g = math.radians(grados)
    eje = gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1), gp_Dir(math.cos(g), math.sin(g), 0))
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Elips(eje, a, b)).Edge()).Wire()


def _giradas(n, giro, **medidas):
    return [_elipse(10 * i, giro * i, **medidas) for i in range(n)]


@pytest.mark.parametrize("n,giro,volumen", [(11, 10, 18848.7), (7, 20, 11309.3)])
def test_b1961_elipses_que_giran_mas_de_90(n, giro, volumen):
    forma = sc.solevar(_giradas(n, giro))
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 3
    assert geo.volumen(forma) == pytest.approx(volumen, rel=2e-4)


def test_b1961_superficie():
    forma = sf.solevar_superficie(_giradas(7, 20))
    solido = sc.solevar(_giradas(7, 20))
    assert len(geo.caras(forma)) == 1
    assert geo.area(forma) == pytest.approx(max(geo.area(c) for c in geo.caras(solido)), rel=1e-4)


def test_b1961_sin_ajuste_solo_con_las_costuras_seguidas():
    """Una elipse girada 180° es la misma curva con la costura al otro lado: sin el ajuste la pared se retorcería."""
    seguidas = [("alambre", w) for w in _giradas(7, 20)]
    invertidas = [("alambre", _elipse(10 * i, 20 * i + 180 * (i % 2))) for i in range(7)]
    assert sl._costuras_seguidas(seguidas) and not sl._costuras_seguidas(invertidas)
    assert not sl._costuras_seguidas([("alambre", _elipse(0, 0)), ("alambre", _elipse(10, 100))])   # 100° de golpe
