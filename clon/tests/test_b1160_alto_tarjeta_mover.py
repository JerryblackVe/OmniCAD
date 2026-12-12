# -*- coding: utf-8 -*-
"""B-1160: la tarjeta Mover/copiar no salta de alto entre Girar y Punto a punto (las etiquetas de Origen y Destino
bajaban de renglón y sumaban 8 px)."""
import pytest
from PySide6.QtCore import QSettings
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


def test_alto_igual_con_igual_cantidad_de_filas(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    altos = {}
    for t in ("rotacion", "punto_a_posicion"):
        p.valores["tipo"] = t
        p._actualizar_visibles()
        p.ajustar_alto(900)
        QApplication.processEvents()
        altos[t] = p.height()
    assert altos["rotacion"] == altos["punto_a_posicion"], altos
