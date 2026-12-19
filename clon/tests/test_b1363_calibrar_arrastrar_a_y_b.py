# -*- coding: utf-8 -*-
"""B-1363: en «Calibrar con dos puntos» los puntos A y B se arrastran con el mouse (A y B), el punto sigue al mouse y la
imagen no se reescala mientras se arrastra."""
import pytest
from test_gizmo_calcomania import _arrastrar
from test_gizmo_lienzo import lienzo, panel  # noqa: F401  (fixtures)
from test_p23_navegador import ventana  # noqa: F401  (fixture)
from test_p179_lienzo_calibrar_ui import _marcar_calibrar, _puntos


@pytest.mark.parametrize("punto, campo, destino", [("a", "ax", -30), ("b", "bx", 30)])
def test_arrastrar_a_o_b_mueve_el_punto_y_no_reescala(panel, lienzo, punto, campo, destino):  # noqa: F811
    _marcar_calibrar(panel)
    escala = panel.valores["escala"]
    m = _puntos(panel)[f"posicion:calibrar_{punto}"]
    g = panel.manipuladores
    antes = m.punto.copy()
    xy, ok = g.pantalla([antes, antes + [destino - antes[0], 0, 0]])
    assert ok.all()
    _arrastrar(panel.visor, *xy)
    assert float(panel.valores[campo].split()[0]) == pytest.approx(destino, abs=0.2)
    nuevo = _puntos(panel)[f"posicion:calibrar_{punto}"].punto            # el asa quedó donde se soltó
    assert nuevo[0] == pytest.approx(destino, abs=0.2)
    assert panel.ultima_op.p["escala"] == escala
