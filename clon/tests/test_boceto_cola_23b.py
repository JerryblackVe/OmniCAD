# -*- coding: utf-8 -*-
"""Boceto 23B: cuatro arreglos de pantalla (B-1929, B-1741, P-591 y P-592), probados como un usuario."""

import math

import numpy as np
import pytest

import test_boceto_rep_pantalla as base
from omnicad.restricciones import objetos, resolver

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


# ------------------------------------------------------------ B-1929: cotas de un objeto vectorial movido

def _trazos_mm(lz, cid):
    """Las puntas de las rayas de la cota `cid` que están dibujadas, en mm del boceto."""
    lz.grab()
    return np.array([lz.a_mm(q) for raya in lz._trazos_cotas[cid] for q in raya])


def _cotas_en_objeto(v):
    """Un rectángulo de 20 × 10 y un círculo acotados (distancia, horizontal, radio y ángulo) en un objeto."""
    ids = {}

    def preparar(b):
        lineas = b.agregar_rectangulo((0, 0), (20, 10))
        circulo = b.agregar_circulo((8, 5), 3)
        ids["cotas"] = [b.agregar_cota("distancia", [lineas[0]], "20"),
                        b.agregar_cota("distancia_v", [lineas[1]], "10"),
                        b.agregar_cota("radio", [circulo], "3"),
                        b.agregar_cota("angulo", [lineas[0], lineas[1]], "90")]
        ids["objeto"] = objetos.crear(b, [*lineas, circulo])

    lz = base._boceto(v, preparar=preparar)
    return lz, ids["cotas"], ids["objeto"]


def _mover_objeto(lz, oid, m):
    objetos.transformar(lz.b, [oid], m)
    lz.resultado = resolver(lz.b)


@pytest.mark.parametrize("cambio", [{"dx": 30, "dy": 15}, {"angulo": 90}, {"sx": -1, "dy": 20}],
                         ids=["movido", "girado", "espejado"])
def test_b1929_las_cotas_siguen_al_objeto(ventana, cambio):
    lz, cotas, oid = _cotas_en_objeto(ventana)
    antes = {c: _trazos_mm(lz, c) for c in cotas}
    m = objetos.afin(**cambio)
    _mover_objeto(lz, oid, m)
    for c in cotas:
        esperado = antes[c] @ m[:2, :2].T + m[:2, 2]
        ahora = _trazos_mm(lz, c)
        if c == cotas[2]:                       # el radio sin ubicar tiene una cola fija en píxeles
            esperado, ahora = esperado[:2], ahora[:2]
        assert ahora == pytest.approx(esperado, abs=1e-3), lz.b.cotas[c].tipo


def test_b1929_con_el_objeto_escalado_no_se_dibuja_una_medida_falsa(ventana):
    lz, cotas, oid = _cotas_en_objeto(ventana)
    _mover_objeto(lz, oid, objetos.afin(sx=2, sy=2))
    lz.grab()
    assert not set(cotas) & set(lz._trazos_cotas) and not set(cotas) & set(lz._zonas_cotas)


def test_b1929_arrastrar_la_cota_de_un_objeto_girado_la_lleva_al_cursor(ventana):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    lz, cotas, oid = _cotas_en_objeto(ventana)
    _mover_objeto(lz, oid, objetos.afin(angulo=90))
    lz.grab()
    qa, qb = lz._trazos_cotas[cotas[0]][0]          # la línea de cota (después van las auxiliares)
    agarre = qa + (qb - qa) * 0.25
    destino = agarre + QPointF(40, 0)               # girada 90°, la línea es vertical: se corre en X
    base._raton(lz, QMouseEvent.MouseButtonPress, agarre, Qt.LeftButton)
    base._raton(lz, QMouseEvent.MouseMove, destino, Qt.LeftButton)
    base._raton(lz, QMouseEvent.MouseButtonRelease, destino, Qt.NoButton)
    lz.grab()
    qa, qb = lz._trazos_cotas[cotas[0]][0]
    assert math.isclose(qa.x(), destino.x(), abs_tol=1.5) and math.isclose(qb.x(), destino.x(), abs_tol=1.5)


def test_b1929_punto_y_spline_miden_igual_despues_de_mover():
    from omnicad.restricciones import Boceto

    b = Boceto()
    s = b.agregar_spline([(0, 0), (10, 8), (20, 0)])
    linea = b.agregar_linea((10, 20), (15, 22))
    cid = b.agregar_cota("distancia", [b.curvas[linea].p1, s], "12")
    oid = objetos.crear(b, [s, linea])
    antes, tramo = b.medir(b.cotas[cid]), b.segmento_cota(b.cotas[cid])
    objetos.transformar(b, [oid], objetos.afin(dy=50))
    assert b.medir(b.cotas[cid]) == pytest.approx(antes, abs=1e-6)
    assert np.array(b.segmento_cota(b.cotas[cid])) == pytest.approx(np.array(tramo), abs=1e-6)
