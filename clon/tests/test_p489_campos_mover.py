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
