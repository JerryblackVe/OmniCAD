# -*- coding: utf-8 -*-
"""B-873: un menú desplegado o un botón del mouse apretado que una prueba deja se quedan con el mouse de las pruebas siguientes del mismo proceso."""
from conftest import cerrar_modales
from PySide6.QtWidgets import QApplication, QMenu


def test_cerrar_modales_cierra_tambien_el_menu_desplegado():
    app = QApplication.instance() or QApplication([])
    m = QMenu()
    m.addAction("x")
    m.popup(m.pos())
    assert app.activePopupWidget() is m                # lo que dejaba test_aspecto_panel (SelectorRapido)
    cerrar_modales()
    assert app.activePopupWidget() is None


def test_cerrar_modales_suelta_el_boton_del_mouse_que_dejo_apretado_otra_prueba():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget
    app = QApplication.instance() or QApplication([])
    w = QWidget()
    w.show()
    QTest.mousePress(w, Qt.LeftButton)                 # el doble clic de test_b410 deja el botón así
    assert app.mouseButtons() == Qt.LeftButton
    cerrar_modales()
    assert app.mouseButtons() == Qt.NoButton
    w.close()
