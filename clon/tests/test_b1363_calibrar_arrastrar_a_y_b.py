# -*- coding: utf-8 -*-
"""B-1363: en «Calibrar» los puntos A y B se arrastran con el mouse, el punto sigue al mouse y la imagen no se reescala
mientras se arrastra."""
import pytest
from test_p179_lienzo_calibrar_ui import _arrastrar, _clic, _marcar_calibrar, _puntos, lienzo, panel  # noqa: F401
from test_p23_navegador import ventana  # noqa: F401  (fixture)


@pytest.mark.parametrize("punto, destino", [("a", -15), ("b", 15)])
def test_arrastrar_a_o_b_mueve_el_punto_y_no_reescala(panel, punto, destino):  # noqa: F811
    _marcar_calibrar(panel)
    _clic(panel, -10, 0)
    _clic(panel, 10, 0)
    escala = panel.valores["escala"]
    antes = _puntos(panel)[punto]
    _arrastrar(panel, antes, (destino, antes[1]))
    assert _puntos(panel)[punto][0] == pytest.approx(destino, abs=0.2)
    assert panel.ultima_op is None or panel.ultima_op.p["escala"] == escala     # sin medida escrita no hay paso armado
    assert panel.valores["escala"] == escala
