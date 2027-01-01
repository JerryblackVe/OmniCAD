# -*- coding: utf-8 -*-
"""Auditoría de Mover X1: otro clic sobre un cuerpo ya elegido no lo pone a renombrar (apretar M escribía «m»);
F2 y el doble clic siguen renombrando."""
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from omnicad import api
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_clic_repetido_no_renombra_un_cuerpo(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    pausa = QApplication.doubleClickInterval() + 150
    try:
        v.resize(1280, 800)
        v.show()
        v.activateWindow()
        assert QTest.qWaitForWindowActive(v)
        cid = next(iter(v.doc.estado_final.cuerpos))
        arbol = v.navegador.arbol

        def clic():
            fila = v.navegador.item(cid)
            arbol.scrollToItem(fila)
            rect = arbol.visualItemRect(fila)
            QTest.mouseClick(arbol.viewport(), Qt.LeftButton, pos=QPoint(rect.left() + 75, rect.center().y()))
            QTest.qWait(pausa)

        def caja_abierta():
            return any(e.isVisible() for e in arbol.findChildren(QLineEdit))

        clic()
        clic()
        assert not caja_abierta()
        assert v.navegador.renombrar_en_linea(v.navegador.item(cid))      # F2, doble clic y «Cambiar nombre»
        app.processEvents()
        assert caja_abierta()
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
