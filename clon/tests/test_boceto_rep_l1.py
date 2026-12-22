# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso L1 (el lienzo): escribir medidas (H65, H66, H68, H71, H72, H83, H84, H85) y dibujar y
arrastrar (H80, H86 a H90, H92, H115, H116, H124 y H128).

Todo se prueba como un usuario, con eventos simulados de mouse y teclado sobre el lienzo de la ventana."""


import pytest

import test_boceto_rep_pantalla as rep

app_qt, ventana_del_modulo, ventana = rep.app_qt, rep.ventana_del_modulo, rep.ventana      # las mismas fixtures
_boceto, _clic, _tecla, _enter = rep._boceto, rep._clic, rep._tecla, rep._enter


def _teclear(lz, texto):
    """Como el usuario: la primera letra va al lienzo (abre la caja) y el resto, a la caja."""
    from PySide6.QtTest import QTest
    if lz.entrada is None:
        QTest.keyClicks(lz, texto[0])
        texto = texto[1:]
    if texto:
        QTest.keyClicks(lz.entrada.campos[0], texto)


def _tab(lz):
    from PySide6.QtCore import Qt
    _tecla(lz.entrada.campos[0], Qt.Key_Tab)


def _mensajes(lz):
    dichos = []
    lz.mensaje.connect(dichos.append)
    lz.aviso.connect(dichos.append)
    return dichos


def _rojas(lz):
    return [i for i, c in enumerate(lz.entrada.campos) if c.styleSheet()]


def _cotas(lz, tipo):
    return [c for c in lz.b.cotas.values() if c.tipo == tipo]


def _curvas(lz, tipo):
    return [c for c in lz.b.curvas.values() if c.tipo == tipo]


# ------------------------------------------------------------ H65 y H66: la caja que está mal se pone roja
@pytest.mark.parametrize("herramienta,caja,texto", [
    ("chaflan", 0, "0"), ("chaflan", 0, "-5"), ("chaflan", 0, "1e9"), ("chaflan_dos_dist", 1, "0"),
    ("chaflan_dos_dist", 1, "-5"), ("chaflan_dist_angulo", 0, "-5"), ("chaflan_dist_angulo", 1, "0"),
    ("chaflan_dist_angulo", 1, "-5"), ("chaflan_dist_angulo", 1, "100"), ("empalme", 0, "0.00001"),
    ("empalme", 0, "1000")])
def test_h65_un_valor_rechazado_pone_roja_su_caja(ventana, herramienta, caja, texto):
    lz = _boceto(ventana, herramienta, rep._rectangulo)
    dichos = _mensajes(lz)
    _clic(lz, -30, -20)
    rep._escribir(lz, texto, caja)
    from PySide6.QtCore import Qt
    _tecla(lz.entrada.campos[caja], Qt.Key_Return)
    assert lz.entrada is not None and _rojas(lz) == [caja] and dichos


@pytest.mark.parametrize("caja,texto", [(0, "abc"), (1, "abc"), (1, "1e9")])
def test_h66_la_espiral_pinta_la_caja_equivocada_de_verdad(ventana, caja, texto):
    lz = _boceto(ventana, "espiral")
    _clic(lz, 0, 0)
    _clic(lz, 10, 0)
    rep._escribir(lz, texto, caja)
    from PySide6.QtCore import Qt
    _tecla(lz.entrada.campos[caja], Qt.Key_Return)
    assert lz.entrada is not None and _rojas(lz) == [caja] and not lz.b.curvas


# ------------------------------------------------------------ H68: Enter con la caja vacía no crea
@pytest.mark.parametrize("herramienta", ["circulo", "rectangulo", "linea", "poligono_inscrito"])
def test_h68_enter_con_la_caja_vacia_no_crea_con_el_valor_del_mouse(ventana, herramienta):
    from PySide6.QtCore import Qt
    lz = _boceto(ventana, herramienta)
    dichos = _mensajes(lz)
    _clic(lz, 0, 0)
    lz.cursor = (12, 7)
    _teclear(lz, "5")
    _tecla(lz.entrada.campos[0], Qt.Key_Backspace)
    _enter(lz)
    assert not lz.b.curvas and lz.entrada is not None and _rojas(lz) == [0] and "Expresión vacía." in dichos
