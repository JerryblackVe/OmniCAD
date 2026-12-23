# -*- coding: utf-8 -*-
"""B-1697: la reglada que se cruza sola se aceptaba sin decir nada cuando el análisis no llegaba a tiempo (el tope de 2 s
contaba el arranque del proceso aparte). El resultado del análisis se simula: así no depende de la velocidad."""
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
from OCP.BRepFill import BRepFill
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import aislado, revision, superficies


def _reglada():
    a, b = (BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1)), r)).Edge() for z, r in ((0, 8), (9, 5)))
    return BRepFill.Face_s(a, b)


@pytest.mark.parametrize("salida,aviso", [((None, [], False), True), ((0, [], True), False)])
def test_sin_conteo_queda_un_aviso_y_la_chica_espera_el_arranque(monkeypatch, salida, aviso):
    plazos = []
    monkeypatch.setattr(revision, "_autointersecciones_seguras", lambda f, n, plazo: plazos.append(plazo) or salida)
    avisos = []
    superficies._exigir_sin_cruces(_reglada(), 2.0, "cruza", avisos)
    assert avisos == ([superficies.SIN_REVISAR_CRUCES] if aviso else [])
    assert plazos == [superficies._PLAZO_REGLADA_CHICA]


def test_la_vista_previa_no_avisa_porque_no_analiza(monkeypatch):
    monkeypatch.setattr(aislado, "EN_PREVIA", True)
    avisos = []
    superficies._exigir_sin_cruces(_reglada(), 2.0, "cruza", avisos)
    assert avisos == []


def test_con_conteo_se_rechaza(monkeypatch):
    monkeypatch.setattr(revision, "_autointersecciones_seguras", lambda *a: (1, [], True))
    with pytest.raises(geo.ErrorGeometria, match="cruza"):
        superficies._exigir_sin_cruces(_reglada(), 2.0, "cruza", [])
