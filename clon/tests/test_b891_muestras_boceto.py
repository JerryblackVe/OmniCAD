# -*- coding: utf-8 -*-
"""B-891: al Terminar un boceto el estado trae un boceto resuelto nuevo y el visor volvía a muestrear todas sus curvas
(1360 splines de un SVG: 2 × 170 ms en el hilo de la ventana). Las muestras se guardan por primitiva."""
import pytest

from omnicad import api
from omnicad.restricciones import boceto as mod_boceto
from omnicad.ui import visor3d


@pytest.fixture
def sesion():
    s = api.Sesion()
    assert api.llamar(s, "create_sketch", {"plane": "XY"})["ok"]
    assert api.llamar(s, "draw_spline", {"points": [[0, 0], [10, 5], [20, -5], [30, 0]]})["ok"]
    return s


def test_b891_un_boceto_resuelto_nuevo_con_las_mismas_curvas_no_se_vuelve_a_muestrear(sesion, monkeypatch):
    visor3d._MUESTRAS.clear()
    cuenta, original = [], mod_boceto.puntos_primitiva
    monkeypatch.setattr(mod_boceto, "puntos_primitiva", lambda prim: cuenta.append(prim[0]) or original(prim))
    op = sesion.doc.operaciones[-1].id
    primera = visor3d.polilineas_boceto(sesion.doc.estado_final.bocetos[op])
    n = len(cuenta)
    assert n == 1 and len(primera) == 1
    assert api.llamar(sesion, "draw_line", {"start_x": 0, "start_y": 20, "end_x": 30, "end_y": 20})["ok"]   # recalcula: otro resuelto
    segunda = visor3d.polilineas_boceto(sesion.doc.estado_final.bocetos[op])
    assert len(segunda) == 2 and cuenta == ["spline", "linea"]      # solo la curva nueva


def test_b891_el_tope_vacia_las_muestras(monkeypatch):
    visor3d._MUESTRAS.clear()
    monkeypatch.setattr(visor3d, "MUESTRAS_TOPE", 2)
    for k in range(3):
        visor3d.muestrear_primitiva(("linea", k, (0.0, 0.0), (1.0, k)))
    assert len(visor3d._MUESTRAS) == 1
