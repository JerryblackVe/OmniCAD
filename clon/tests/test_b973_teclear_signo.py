# -*- coding: utf-8 -*-
"""B-973: al teclear «-» (o «.», «-.») para empezar un número, el campo no se pone rojo ni sale «Sintaxis inválida»;
la previa de antes se queda hasta que llega el número. Si el campo pierde el foco así, sí es un error."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.api import selectores as sl
from omnicad.nucleo import geometria as geo
from omnicad.ui import comando as ui_comando, temas
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.manipuladores import qss_caja
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def _teclear(campo, texto):
    campo.window().activateWindow()
    assert QTest.qWaitForWindowActive(campo.window())     # B-1005: en X11 la ventana se activa después del show
    campo.setFocus()
    QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(campo, texto)
    assert campo.text() == texto and campo.hasFocus()


def _esperar(condicion):
    for _ in range(100):
        if condicion():
            return
        QTest.qWait(20)


def test_signo_solo_no_es_error_mientras_se_escribe(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setattr(ui_comando, "PREVIA_APARTE", False)
    app = QApplication.instance() or QApplication([])
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    ventana = VentanaPrincipal(sesion.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        ventana.resize(1280, 800)
        ventana.show()
        panel = ventana.ejecutar_comando(CATALOGO["desfase_cara"]())
        cuerpo, cara = sl.elegir(sesion, ">Z", "cara")[0]
        panel.set_valor("caras", [hit_desde_ref(sl.referencia(cuerpo, cara), panel.ctx.estado)])
        app.processEvents()
        campo = panel.widgets["distancia"]
        _teclear(campo, "2")
        _esperar(lambda: panel.ultima_op is not None)
        previa = panel.ultima_op
        assert previa is not None
        for texto in ("-", ".", "-.", "+"):
            _teclear(campo, texto)
            QTest.qWait(150)
            assert "Sintaxis" not in panel.mensaje.text(), texto
            assert temas.color("campo_error") not in campo.styleSheet(), texto
            assert panel.manipuladores.cajas["distancia"].styleSheet() == qss_caja(), texto     # ni la del visor
            assert panel.ultima_op is previa, texto            # la previa de antes sigue
            assert not panel.boton_ok.isEnabled(), texto       # pero sin número no se acepta
        _teclear(campo, "-2")
        _esperar(lambda: panel.ultima_op is not previa)
        assert panel.boton_ok.isEnabled() and not campo.styleSheet()
        _teclear(campo, "-")
        campo.clearFocus()                                     # se va del campo con «-»: ahora sí es un error
        panel._validar_expresiones()
        assert temas.color("campo_error") in campo.styleSheet()
        _teclear(campo, "-2")
        QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
        assert ventana.panel is None
        forma = next(iter(sesion.doc.estado_final.cuerpos.values())).forma
        assert geo.es_valida(forma) and geo.volumen(forma) == pytest.approx(20 * 20 * 18)
    finally:
        if ventana.panel is not None:
            ventana.panel.cancelar()
        ventana.doc.modificado = False
        ventana.close()
        ventana.deleteLater()
        app.processEvents()
