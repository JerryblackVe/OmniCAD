# -*- coding: utf-8 -*-
"""Auditoría de Mover M4: en una ventana chica, abrir «Más opciones» deja a la vista los campos nuevos."""
import pytest
from PySide6.QtCore import QPoint, QRect, QSettings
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
    v.resize(1366, 690)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    app.processEvents()


def test_abrir_mas_opciones_muestra_los_campos(ventana):
    p = ventana.ejecutar_comando(CATALOGO["mover_copiar"]())
    cid = next(iter(ventana.doc.estado_en(ventana.doc.marcador).cuerpos))
    p.set_valor("cuerpos", [{"ref": {"tipo": "cuerpo", "cuerpo": cid}}])
    QTest.qWait(400)
    p.seccion.boton.click()
    QTest.qWait(300)
    vista = p.desplazador.viewport()
    campo = p.widgets["dx"]
    assert vista.rect().contains(QRect(campo.mapTo(vista, QPoint(0, 0)), campo.size()))
