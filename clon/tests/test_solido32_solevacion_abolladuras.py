"""SOLIDO-32 (B-2035): elipses que giran 30–45° por paso, 180° o más en total. El ajuste de compatibilidad del kernel
partía las elipses y la pared quedaba hundida hasta 47 %, «válida» y sin aviso."""
import math

import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Dir, gp_Elips, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import solidos_crear_solevacion as sl
from omnicad.nucleo import superficies as sf


def _elipses(total, paso):
    """Elipses 10 × 6 en 60 mm de alto, cada una girada `paso` grados respecto de la anterior."""
    m, salida = total // paso, []
    for i in range(m + 1):
        a = math.radians(paso * i)
        elipse = gp_Elips(gp_Ax2(gp_Pnt(0, 0, 60 * i / m), gp_Dir(0, 0, 1), gp_Dir(math.cos(a), math.sin(a), 0)), 10, 6)
        salida.append(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(elipse).Edge()).Wire())
    return salida


@pytest.mark.parametrize("total,paso", [(180, 30), (180, 45), (270, 45), (360, 30), (360, 45)])
def test_b2035_sin_abolladuras(total, paso):
    forma = sc.solevar(_elipses(total, paso), condicion_exacta=True)
    assert geo.es_valida(forma) and len(geo.caras(forma)) == 3
    assert sl._abolladura(forma) < 0.5
    assert geo.volumen_exacto(forma) == pytest.approx(math.pi * 60 * 60, rel=5e-3)


def test_b2035_la_superficie_tampoco():
    lamina = sf.solevar_superficie(_elipses(360, 45), condicion_exacta=True)
    assert len(geo.caras(lamina)) == 1 and sl._abolladura(lamina) < 0.5


def test_b2035_con_el_numero_anterior_conserva_su_forma():
    anterior = sc.solevar(_elipses(360, 45), condicion_exacta=True, version=2)
    assert geo.volumen_exacto(anterior) == pytest.approx(10916.7, rel=1e-4) and sl._abolladura(anterior) > 40


@pytest.mark.parametrize("total,paso", [(90, 30), (180, 60), (180, 90)])
def test_b2035_las_que_salian_bien_no_cambian(total, paso):
    nueva = sc.solevar(_elipses(total, paso), condicion_exacta=True)
    anterior = sc.solevar(_elipses(total, paso), condicion_exacta=True, version=2)
    assert geo.volumen_exacto(nueva) == pytest.approx(geo.volumen_exacto(anterior), rel=1e-9)


@pytest.mark.parametrize("total,paso,avisa", [(540, 90, True), (720, 90, True), (360, 90, False), (360, 30, False)])
def test_b2039_aviso_cuando_la_pared_se_angosta(total, paso, avisa):
    for crear in (sc.solevar, sf.solevar_superficie):
        notas = []
        crear(_elipses(total, paso), condicion_exacta=True, notas=notas)
        assert notas == ([sl.ANGOSTADA] if avisa else [])
