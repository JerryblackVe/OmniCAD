# -*- coding: utf-8 -*-
"""B-1108: al abrir «Más opciones» la tarjeta de Mover/copiar no sube sobre el ViewCube si hay lugar abajo."""
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QWidget

from omnicad import api
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_mas_opciones_no_tapa_el_viewcube(tmp_path):
    app = QApplication.instance() or QApplication([])
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 30, "width": 20, "height": 15})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.resize(1920, 1080)
        v.show()
        cid = next(iter(v.doc.estado_final.cuerpos))
        p = v.ejecutar_comando(CATALOGO["mover_copiar"]())
        p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
        QTest.qWait(400)
        cubo = next(w for w in v.findChildren(QWidget)
                    if type(w).__name__ == "ViewCube")
        QTest.mouseClick(next(b for b in p.findChildren(QAbstractButton) if "Más opciones" in b.text()), Qt.LeftButton)
        QTest.qWait(400)
        assert not p.geometry().intersects(cubo.geometry()), (p.geometry(), cubo.geometry())
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        app.processEvents()
