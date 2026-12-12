# -*- coding: utf-8 -*-
"""P-461: Ctrl+Z dentro de la tarjeta Mover/copiar deshace el último arrastre; sin arrastres, el Ctrl+Z global sigue igual."""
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



def test_ctrl_z_deshace_el_ultimo_arrastre_y_no_otra_cosa(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    g = p.manipuladores
    for destino in ("5 mm", "9 mm"):                       # dos arrastres seguidos de la flecha X
        g._arrastre = {"m": g.manips[0], "sub": None, "estado": None, "claves": {"dx"}, "antes": dict(p.valores)}
        g.escribir({"dx": float(destino.split()[0])})
        g.soltar()
    assert p.valores["dx"] == "9 mm" and len(g._pila_arrastres) == 2
    assert p.eventFilter(ventana.visor, QKeyEvent(QEvent.KeyPress, Qt.Key_Z, Qt.ControlModifier)) is True
    assert p.valores["dx"] == "5 mm"
    p.eventFilter(ventana.visor, QKeyEvent(QEvent.KeyPress, Qt.Key_Z, Qt.ControlModifier))
    assert p.valores["dx"] == "0 mm" and not g._pila_arrastres
    # sin arrastres por deshacer, el evento no se consume: el deshacer global queda como estaba
    assert p.eventFilter(ventana.visor, QKeyEvent(QEvent.KeyPress, Qt.Key_Z, Qt.ControlModifier)) is False
