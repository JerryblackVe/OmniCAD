# -*- coding: utf-8 -*-
"""P-489: el clic en un campo de la tarjeta lo deja seleccionado (B-1202) y Enter con el foco en el visor acepta Mover (guarda de B-1203, aún sin reproducir)."""
import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def _mover(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    return p


def test_b1202_el_clic_selecciona_el_campo(ventana):
    p = _mover(ventana)
    p.set_valor("dx", "30 mm")
    campo = p.widgets["dx"]
    campo.clearFocus()
    QTest.mouseClick(campo, Qt.LeftButton, Qt.NoModifier, QPoint(5, campo.height() // 2))
    assert campo.selectedText() == campo.text() and campo.text()


def test_b1203_enter_en_el_visor_acepta(ventana):
    p = _mover(ventana)
    p.set_valor("dx", "5 mm")
    ventana.visor.setFocus()
    QTest.keyClick(ventana.visor, Qt.Key_Return)
    assert not p.isVisible() or len(ventana.doc.operaciones) == 1


def test_b1203_tras_soltar_la_flecha_enter_acepta(ventana):
    """El foco queda en la caja (no en el visor) al soltar la flecha, y Enter ahí acepta (antes se perdía)."""
    import numpy as np
    from PySide6.QtCore import QPointF
    from omnicad.ui.manipuladores import CajaValor
    p = _mover(ventana)
    g = p.manipuladores
    t = g.manips[0]
    puntos, _ = g.pantalla([np.array(t.centro, float) + t._dir(g, 0) * 1.0])
    ventana.visor.setFocus()
    assert g.empezar_arrastre(QPointF(*puntos[0]))
    g.arrastrar(QPointF(puntos[0][0] + 30, puntos[0][1] + 15))
    g.soltar()
    caja = ventana.focusWidget()              # el widget con foco de la ventana (offscreen no está activa)
    assert isinstance(caja, CajaValor)
    llamadas = []
    g.aceptar_comando = lambda: llamadas.append(1)
    QTest.keyClick(caja, Qt.Key_Return)
    assert llamadas == [1]
