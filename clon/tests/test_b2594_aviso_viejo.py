# -*- coding: utf-8 -*-
"""B-2594: el aviso flotante de la operación anterior se va al abrir la siguiente herramienta."""
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_abrir_otra_herramienta_saca_el_aviso(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.show()
        v.aviso_flotante("B no toca a A: no le cortó nada.")
        assert v.area.toast.isVisible()
        v.ejecutar_comando(CATALOGO["vaciado"]())
        assert not v.area.toast.isVisible()
    finally:
        v.doc.modificado = False
        v.close()
        app.processEvents()
