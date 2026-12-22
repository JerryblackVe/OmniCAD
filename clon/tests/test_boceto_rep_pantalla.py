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


# ------------------------------------------------------------ H22: el clic en vacío mueve la cota y conserva lo escrito
def _linea(p1, p2):
    return lambda b: b.agregar_linea(p1, p2)


def test_h22_el_clic_en_vacio_mueve_la_cota_y_conserva_lo_escrito(ventana):
    lz = _boceto(ventana, "cota", _linea((-20, 0), (20, 0)))
    _clic(lz, 8, 0)                                            # (0, 0) es el origen: la línea se elige al costado
    _clic(lz, 0, 10)
    antes = lz.entrada.pos()
    _escribir(lz, "50")
    for y in (-15, 18):                                        # dos veces: lo escrito no se pierde a la segunda
        _clic(lz, 5, y)
        assert lz.entrada.campos[0].text() == "50" and not lz.b.cotas
    assert lz.entrada.pos() != antes
    n = len(lz.historial)
    _enter(lz)
    (cota,) = lz.b.cotas.values()
    assert cota.tipo == "distancia" and lz.b.medir(cota) == pytest.approx(50, abs=1e-6)
    assert len(lz.historial) == n + 1


def test_h22_sin_escribir_el_clic_sigue_eligiendo_la_orientacion(ventana):
    lz = _boceto(ventana, "cota", _linea((-20, -10), (20, 10)))
    _clic(lz, 8, 4)
    _clic(lz, -5, 12)                                          # frente a la línea: alineada
    assert lz._cota_previa.tipo == "distancia"
    _clic(lz, 45, 2)                                           # más allá de la punta, al costado: vertical
    assert lz._cota_previa.tipo == "distancia_v"
    assert float(lz.entrada.campos[0].text()) == pytest.approx(20, abs=1e-6)


@pytest.mark.parametrize("escrito", ["", "25"])
def test_h22_la_cota_entre_punto_y_linea_no_cambia_de_elementos(ventana, escrito):
    def preparar(b):
        b.agregar_linea((-20, 0), (20, 0))
        b.agregar_punto(0, 15)
    lz = _boceto(ventana, "cota", preparar)
    _clic(lz, 10, 0)
    _clic(lz, 0, 15)
    original = lz.entrada.campos[0].text()
    if escrito:
        _escribir(lz, escrito)
    _clic(lz, 30, 8)
    assert lz.entrada.campos[0].text() == (escrito or original)
    _enter(lz)
    (cota,) = lz.b.cotas.values()
    assert len(cota.entidades) == 2 and lz.b.medir(cota) == pytest.approx(float(escrito or original), abs=1e-6)


# ------------------------------------------------------------ la caja abierta frente a Ctrl+Z y a editar una cota
def test_ctrl_z_con_la_caja_abierta_la_cierra(ventana, monkeypatch):
    from PySide6.QtCore import Qt
    import sys
    errores = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errores.append(a))
    lz = _boceto(ventana, "linea")
    _clic(lz, -20, 10)
    _clic(lz, 20, 10)
    lz.set_herramienta("cota")
    _clic(lz, 8, 10)
    _clic(lz, 0, 20)
    assert lz.entrada is not None
    lz.setFocus()
    _tecla(lz, Qt.Key_Z, Qt.ControlModifier)
    assert lz.entrada is None and not lz.b.curvas
    _clic(lz, 0, -20)
    assert not errores and lz.entrada is None
