# -*- coding: utf-8 -*-
"""P-455: flechas del teclado mueven en la tarjeta Mover/copiar (Mayús ×10, Alt ÷10, Ctrl gira)."""
import pytest
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QKeyEvent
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


def _tecla(p, tecla, mod=Qt.NoModifier):
    return p.eventFilter(p.visor, QKeyEvent(QEvent.KeyPress, tecla, mod))


def test_flechas_mueven_con_modificadores(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    p.valores["tipo"] = "libre"
    p._actualizar_visibles()
    assert _tecla(p, Qt.Key_Right)
    assert p.valores["dx"] == "1 mm"
    _tecla(p, Qt.Key_Right, Qt.ShiftModifier)
    assert p.valores["dx"] == "11 mm"
    _tecla(p, Qt.Key_Left, Qt.AltModifier)
    assert p.valores["dx"] == "10.9 mm"
    _tecla(p, Qt.Key_Up)
    _tecla(p, Qt.Key_PageDown)
    assert (p.valores["dy"], p.valores["dz"]) == ("1 mm", "-1 mm")
    _tecla(p, Qt.Key_Right, Qt.ControlModifier)
    assert p.valores["rx"] == "1 deg"
    p.valores["tipo"] = "rotacion"
    assert not _tecla(p, Qt.Key_Right)          # solo libre/traslación
