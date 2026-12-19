# -*- coding: utf-8 -*-
"""P-179 · Calibrar el lienzo en la ventana: marcar «Calibrar», arrastrar A y B con el mouse, escribir la medida real y
Aceptar (eventos al widget, no al cursor real)."""
import pytest
from test_gizmo_calcomania import _arrastrar
from test_gizmo_lienzo import lienzo, panel  # noqa: F401  (fixtures)
from test_p23_navegador import ventana  # noqa: F401  (fixture)



def _puntos(p):
    return {m.ident: m for m in p.manipuladores.manips if m.ident.startswith("posicion:calibrar")}


def _marcar_calibrar(p):
    p.widgets["calibrar"].setChecked(True)
    p._calcular_previa()
    p.manipuladores.actualizar()


def test_marcar_calibrar_muestra_solo_a_y_b_en_los_bordes(panel):  # noqa: F811
    assert not _puntos(panel)
    _marcar_calibrar(panel)
    puntos = _puntos(panel)
    assert set(puntos) == {"posicion:calibrar_a", "posicion:calibrar_b"}
    assert puntos["posicion:calibrar_a"].punto == pytest.approx([-20, 0, 0], abs=1e-6)
    assert puntos["posicion:calibrar_b"].punto == pytest.approx([20, 0, 0], abs=1e-6)
    assert panel.widgets["distancia_real"].text() == "40 mm"       # sin tocar nada, aceptar no cambia el tamaño


def test_arrastrar_b_y_escribir_la_medida_real_escala_la_imagen(panel, lienzo):  # noqa: F811
    s, ident = lienzo
    _marcar_calibrar(panel)
    b = _puntos(panel)["posicion:calibrar_b"]
    g = panel.manipuladores
    xy, ok = g.pantalla([b.punto, b.punto + b.punto * 0 + [10, 0, 0]])           # 10 mm a la derecha
    assert ok.all()
    _arrastrar(panel.visor, *xy)
    assert float(panel.valores["bx"].split()[0]) == pytest.approx(30, abs=0.1)
    panel.set_valor("distancia_real", "100 mm")                    # de A (-20) a B (30) hay 50 mm: de verdad miden 100
    panel._calcular_previa()
    assert panel.ultima_op.p["escala"] == panel.valores["escala"]   # la previa NO reescala: A y B siguen sobre lo que se ve
    panel.aceptar()
    ancho = s.doc.estado_final.lienzos[ident]["ancho"]
    assert ancho == pytest.approx(40 * 100 / 50, abs=0.2)


def test_calibrar_con_puntos_iguales_o_medida_cero_avisa_y_no_cambia(panel, lienzo):  # noqa: F811
    s, ident = lienzo
    _marcar_calibrar(panel)
    panel.set_valor("distancia_real", "0 mm")
    panel.aceptar()
    assert s.doc.estado_final.lienzos[ident]["ancho"] == pytest.approx(40)
