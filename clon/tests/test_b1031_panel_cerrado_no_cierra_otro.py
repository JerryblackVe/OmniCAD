# -*- coding: utf-8 -*-
"""B-1031: un panel ya cerrado que recibe otro Cancelar o Aceptar (un aviso tardío, una prueba, un atajo) no hace nada.
Antes volvía a avisar a la ventana, que cerraba y borraba el panel NUEVO: su `set_valor` caía con «QAction already
deleted» en `campo_expresion.py` tras muchos comandos seguidos."""
import pytest
from PySide6.QtCore import QEvent, QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(api.Sesion().doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.show()
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    for p in v._pestanas:
        p.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


@pytest.mark.parametrize("tarde", ["cancelar", "aceptar"])
def test_un_panel_cerrado_no_cierra_el_que_esta_abierto(ventana, tarde):
    viejo = ventana.ejecutar_comando(CATALOGO["caja"]())
    viejo.set_valor("ancho", "10 mm")
    for _ in range(50):                                           # con algo para aplicar: Aceptar sumaría un paso
        QApplication.processEvents()
    assert viejo.ultima_op is not None
    nuevo = ventana.ejecutar_comando(CATALOGO["caja"]())        # abrir otro cierra el viejo, como Fusion
    assert viejo.cerrando and ventana.panel is nuevo
    pasos = len(ventana.doc.operaciones)
    getattr(viejo, tarde)()                                       # el aviso tardío del panel ya cerrado
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    QApplication.processEvents()
    assert ventana.panel is nuevo and len(ventana.doc.operaciones) == pasos
    nuevo.set_valor("ancho", "20 mm")                              # antes: RuntimeError, QAction already deleted
    assert nuevo.widgets["ancho"].text() == "20 mm"
