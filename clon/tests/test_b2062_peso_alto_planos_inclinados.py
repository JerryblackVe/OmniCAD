"""B-2062: con el perfil de llegada inclinado 30° y peso alto, la pared se pasaba de su plano y volvía, sin aviso."""
import math

import numpy as np
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sf

NORMAL = (math.sin(math.radians(30)), 0.0, math.cos(math.radians(30)))
CONDICIONES = {
    "suave": {"tipo": "suave", "cara": max(geo.caras(BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0, 0, -20), gp_Dir(0, 0, 1)), 10, 20).Shape()), key=geo.area)},
    "tangente": {"tipo": "tangente", "cara": max(geo.caras(BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0, 0, -20), gp_Dir(0, 0, 1)), 10, 20).Shape()), key=geo.area)},
    "direccion": {"tipo": "direccion", "angulo": 0},
}


def _secciones():
    return [BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(*n)), r)).Edge()).Wire()
            for r, z, n in ((10, 0, (0, 0, 1)), (5, 30, NORMAL))]


def _pasa(forma):
    """Cuánto asoma la pared (las caras que no son planas) del plano del perfil de llegada."""
    peor = 0.0
    for cara in geo.caras(forma):
        s = BRepAdaptor_Surface(cara)
        if s.GetType().name != "GeomAbs_Plane":
            for u in np.linspace(s.FirstUParameter(), s.LastUParameter(), 41):
                for v in np.linspace(s.FirstVParameter(), s.LastVParameter(), 81):
                    p = s.Value(u, v)
                    peor = max(peor, float(np.dot((p.X(), p.Y(), p.Z() - 30), NORMAL)))
    return peor


@pytest.mark.parametrize("tipo", CONDICIONES)
@pytest.mark.parametrize("solevar", [sc.solevar, sf.solevar_superficie], ids=["solido", "superficie"])
def test_b2062_la_pared_no_se_pasa_y_avisa(tipo, solevar):
    notas = []
    condicion = {**CONDICIONES[tipo], "peso": 5}
    forma = solevar(_secciones(), condicion_inicio=condicion, condicion_exacta=True, notas=notas)
    assert geo.es_valida(forma) and _pasa(forma) < 0.011
    assert len(notas) == 1 and "hacía volver la pared" in notas[0]
    anterior = []
    vieja = solevar(_secciones(), condicion_inicio=condicion, condicion_exacta=True, notas=anterior, version=5)
    assert _pasa(vieja) > 1 and not anterior         # lo guardado con la versión 5 abre igual


def test_b2062_sin_pasarse_no_cambia_nada():
    notas = []
    condicion = {**CONDICIONES["direccion"], "peso": 2}
    nueva = sc.solevar(_secciones(), condicion_inicio=condicion, condicion_exacta=True, notas=notas)
    vieja = sc.solevar(_secciones(), condicion_inicio=condicion, condicion_exacta=True, version=5)
    assert geo.volumen(nueva) == pytest.approx(geo.volumen(vieja), rel=1e-9) and not notas
