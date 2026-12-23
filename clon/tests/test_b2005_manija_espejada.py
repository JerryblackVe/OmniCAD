# -*- coding: utf-8 -*-
"""B-2005: con la spline espejada por Crear › Simetría, la manija hace lo mismo en las dos.

Como en el reporte: el comando de la ventana, Modificar › Manija de spline, Esc y arrastrar la punta con el mouse."""

import math

import pytest

import test_boceto_rep_pantalla as base

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


def _splines(b):
    return [c for c in b.curvas.values() if c.tipo == "spline"]


def _puntas(b):
    return [b.coords(m[1]) for c in _splines(b) for m in c.manijas]


def _ajuste(b):
    return [b.coords(p) for c in _splines(b) for p in c.pts]


def _espejo(q, y):
    return pytest.approx((q[0], 2 * y - q[1]), abs=1e-3)


def test_la_manija_de_la_espejada_se_arrastra_y_se_quita_en_las_dos(ventana):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    def preparar(b):
        b.agregar_spline([(0, 10), (15, 22), (30, 14)])
        b.agregar_linea((-10, 0), (40, 0))
    lz = base._boceto(ventana, preparar=preparar)
    y_eje = 0
    base._clic(lz, *lz.b.coords(_splines(lz.b)[0].pts[1]))           # la spline, elegida con un clic
    lz.seleccion = [_splines(lz.b)[0].id]
    ventana.modo_boceto.herramienta("simetria")
    base._clic(lz, 36, 0)                                            # la línea de simetría
    base._tecla(lz, Qt.Key_Return)
    assert len(_splines(lz.b)) == 2
    ventana.modo_boceto.herramienta("manija")
    base._clic(lz, 15, 22)
    base._tecla(lz, Qt.Key_Escape)
    assert lz.herramienta == "seleccionar" and [len(c.manijas) for c in _splines(lz.b)] == [1, 1]
    ajuste = _ajuste(lz.b)
    punta = _splines(lz.b)[0].manijas[0][1]
    y0 = lz.b.coords(punta)[1]
    p0 = base._px(lz, *lz.b.coords(punta))
    QTest.mousePress(lz, Qt.LeftButton, Qt.NoModifier, p0)
    for i in range(1, 6):
        QTest.mouseMove(lz, p0 + QPoint(4 * i, -6 * i))
    QTest.mouseRelease(lz, Qt.LeftButton, Qt.NoModifier, p0 + QPoint(20, -30))
    a, c = _puntas(lz.b)
    assert lz.resultado.ok and a[1] > y0 + 1 and c == _espejo(a, y_eje)
    assert _ajuste(lz.b) == [pytest.approx(q, abs=1e-6) for q in ajuste]     # las curvas no se deforman
    lz.deshacer()                                                    # un solo paso deshace el arrastre de las dos
    assert _puntas(lz.b)[0][1] == pytest.approx(y0) and _puntas(lz.b)[1] == _espejo(_puntas(lz.b)[0], y_eje)
    lz.deshacer()                                                    # y otro, la activación de las dos
    assert [len(x.manijas) for x in _splines(lz.b)] == [0, 0]
    lz.rehacer()
    linea = lz.b._lineas_auxiliares(_splines(lz.b)[1])[0]
    lz.seleccion = [linea]                                           # Supr sobre la manija de la espejada
    base._tecla(lz, Qt.Key_Delete)
    assert [len(x.manijas) for x in _splines(lz.b)] == [0, 0] and lz.resultado.ok
    assert math.isfinite(sum(x for q in _ajuste(lz.b) for x in q)) and not ventana.cuadros
