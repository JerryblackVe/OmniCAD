# -*- coding: utf-8 -*-
"""B-870: un diálogo modal que una prueba deja abierto bloquea el mouse de las pruebas siguientes del mismo proceso."""
from conftest import cerrar_modales
from PySide6.QtWidgets import QApplication, QDialog


def test_cerrar_modales_deja_el_mouse_libre_para_la_prueba_siguiente():
    app = QApplication.instance() or QApplication([])
    d = QDialog()
    d.setModal(True)
    d.show()
    assert app.activeModalWidget() is d               # lo que dejaba test_b555_... al terminar
    cerrar_modales()
    assert app.activeModalWidget() is None
