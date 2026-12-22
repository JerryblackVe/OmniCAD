# -*- coding: utf-8 -*-
"""Reparación de Boceto, carril Pantalla (H21, H22, H26, H27, H43 y H126): el editor no se traba ni pierde lo escrito.

Todo se prueba como un usuario, con eventos simulados de mouse y teclado sobre el lienzo de la ventana."""

import pytest

import test_boceto_reparacion as base
from omnicad.restricciones import resolver

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures
_dibujando = base._dibujando


def _boceto(v, herramienta="seleccionar", preparar=None):
    """Boceto nuevo en la ventana, con `preparar(b)` ya dibujado y la herramienta puesta."""
    lz = _dibujando(v, "seleccionar", 0)
    if preparar is not None:
        preparar(lz.b)
        resolver(lz.b)
    lz.set_herramienta(herramienta)
    lz.encuadrar()
    return lz


def _px(lz, x, y):
    return lz.a_px(x, y).toPoint()


def _clic(lz, x, y):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(lz, Qt.LeftButton, Qt.NoModifier, _px(lz, x, y))


def _tecla(widget, tecla, mods=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(widget, tecla, mods if mods is not None else Qt.NoModifier)


def _escribir(lz, texto, campo=0):
    """Reemplaza lo que hay en una caja, tecleando."""
    from PySide6.QtTest import QTest
    c = lz.entrada.campos[campo]
    c.selectAll()
    QTest.keyClicks(c, texto)


def _enter(lz):
    from PySide6.QtCore import Qt
    _tecla(lz.entrada.campos[0], Qt.Key_Return)


# ------------------------------------------------------------ H21: cerrar la caja del último paso no traba la herramienta
_CAJA_AL_FINAL = {"espiral": ((0, 0), (10, 0)), "conica": ((-20, 0), (20, 0), (0, 15))}


@pytest.mark.parametrize("herramienta", sorted(_CAJA_AL_FINAL))
def test_h21_esc_en_la_caja_vuelve_a_empezar_la_figura(ventana, herramienta):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, herramienta)
    for p in _CAJA_AL_FINAL[herramienta]:
        _clic(lz, *p)
    _tecla(lz.entrada.campos[0], Qt.Key_Escape)
    assert lz.entrada is None and lz.clics == [] and lz.herramienta == herramienta and not lz.b.curvas
    for p in _CAJA_AL_FINAL[herramienta]:
        _clic(lz, *p)
    assert lz.entrada is not None
    _enter(lz)
    assert lz.b.curvas and lz.clics == []
    lz.deshacer()
    assert not lz.b.curvas                                     # un solo paso


def test_h21_un_clic_afuera_de_la_espiral_sin_escribir_empieza_otra(ventana):
    lz = _boceto(ventana, "espiral")
    _clic(lz, 0, 0)
    _clic(lz, 10, 0)
    _clic(lz, 30, 20)
    assert lz.entrada is None and len(lz.clics) == 1 and not lz.b.curvas
    _clic(lz, 40, 20)
    assert lz.entrada is not None


def test_h21_en_cota_esc_suelta_el_circulo_y_se_puede_volver_a_acotar(ventana):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, "cota", lambda b: b.agregar_circulo((0, 0), 10))
    _clic(lz, 10, 0)
    _tecla(lz.entrada.campos[0], Qt.Key_Escape)
    assert lz.entrada is None and lz.picks == []
    _clic(lz, 10, 0)
    assert lz.entrada is not None and not lz.b.cotas
