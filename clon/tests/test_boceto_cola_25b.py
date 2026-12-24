# -*- coding: utf-8 -*-
"""Boceto 25B: cuatro arreglos de pantalla (B-1911, B-1677, B-1678 y B-1974), probados como un usuario."""

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtTest import QTest

import test_boceto_rep_pantalla as base

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


def _medir(ventana, ancho, alto):
    antes = ventana.size()
    ventana.resize(ancho, alto)
    QTest.qWait(100)
    yield ventana
    ventana.resize(antes)
    QTest.qWait(100)


@pytest.fixture
def mediana(ventana):
    """La ventana de B-1911 (1200 de ancho): la tarjeta, junto a la Paleta, caía sobre el centro."""
    yield from _medir(ventana, 1200, 750)


@pytest.fixture
def ancha(ventana):
    yield from _medir(ventana, 1600, 900)


def _transformar(v, herramienta, elegir, lejos=1):
    """Una línea y un círculo; `elegir` dice qué curvas quedan elegidas antes de tomar la herramienta."""
    lz = base._boceto(v, "seleccionar", lambda b: (b.agregar_linea((-20, -10), (10, -20)), b.agregar_circulo((8, 8), 6)))
    curvas = [c for c in lz.b.curvas if c > 0]
    lz.seleccion = elegir(curvas)
    lz.encuadrar()
    if lejos != 1 and lz.visor is not None:
        lz.visor.distancia *= lejos                               # el dibujo, chico en el medio de la vista
        lz._camara()
    QTest.qWait(60)
    lz.set_herramienta(herramienta)
    QTest.qWait(100)
    panel = v.modo_boceto._paneles["transformar"]
    assert panel.isVisible()
    return lz, panel


def _en_area(lz, ids):
    """Las curvas `ids`, como rectángulo en px del área del visor."""
    pts = [lz.a_px(*q) + lz.pos().toPointF() for i in ids for poli in lz._polilineas(lz.b.curvas[i]) for q in poli]
    xs, ys = [p.x() for p in pts], [p.y() for p in pts]
    return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


@pytest.mark.parametrize("herramienta", ["mover", "escala"])
@pytest.mark.parametrize("elegir", [lambda c: c, lambda c: c[1:], lambda c: []], ids=["todo", "circulo", "nada"])
def test_b1911_la_tarjeta_nace_sin_tapar_lo_elegido_ni_sus_asas(mediana, herramienta, elegir):
    lz, panel = _transformar(mediana, herramienta, elegir)
    tarjeta = QRectF(panel.geometry())
    elegidas = lz.seleccion or [c for c in lz.b.curvas if c > 0]       # sin nada elegido, lo dibujado
    assert not tarjeta.intersects(_en_area(lz, elegidas))
    asas = lz._asas.posiciones_px() if lz._asas is not None else []
    assert not [a.ayuda for a, q in asas if tarjeta.contains(q + lz.pos().toPointF())]


def test_b1911_si_no_tapa_nada_queda_junto_a_la_paleta(ancha):
    _lz, panel = _transformar(ancha, "mover", lambda c: c, lejos=3)
    assert 0 < ancha.area.paleta.x() - panel.geometry().right() <= 12
