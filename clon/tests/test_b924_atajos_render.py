import json

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton

from omnicad import api
from omnicad.timeline.documento import Documento
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_b924_renderizar_deshace_y_rehace_aspecto_con_el_foco(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_ASPECTOS", str(tmp_path / "aspectos.json"))
    app = QApplication.instance() or QApplication([])
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    doc = sesion.doc
    cid, = doc.estado_final.cuerpos
    prefs = Preferencias(QSettings(str(tmp_path / "preferencias.ini"), QSettings.IniFormat))
    principal = VentanaPrincipal(doc, prefs=prefs)
    principal.show()
    render = principal.abrir_espacio("render")
    try:
        assert QTest.qWaitForWindowActive(render, 2000)
        render.lienzo.encuadrar()
        centro = render.lienzo.proyectar(render.lienzo.triangulos_cuerpo(cid).mean(axis=0)).toPoint()
        QTest.mouseClick(render.lienzo, Qt.LeftButton, pos=centro)
        assert render.seleccion == [cid]
        boton = next(b for b in render.cinta.findChildren(QToolButton) if b.defaultAction() is render.acciones["aspecto"])
        QTest.mouseClick(boton, Qt.LeftButton)
        panel = render.panel_aspecto
        hex_color = panel.widgets["aspecto"].hex
        QTest.mouseClick(hex_color, Qt.LeftButton)
        QTest.keyClick(hex_color, Qt.Key_A, Qt.ControlModifier)
        QTest.keyClicks(hex_color, "#00FF00")
        QTest.qWait(10)
        QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
        assert render.panel_aspecto is None
        assert doc.propiedades[cid]["apariencia"] == [0, 1, 0]

        render.lienzo.setFocus()
        assert app.activeWindow() is render and app.focusWidget() is render.lienzo
        deshacer = principal.acciones["deshacer"].shortcut()
        rehacer = principal.acciones["rehacer"].shortcut()
        QTest.keySequence(render.lienzo, deshacer)
        assert cid in doc.estado_final.cuerpos and cid not in doc.propiedades
        QTest.keySequence(render.lienzo, rehacer)
        assert doc.propiedades[cid]["apariencia"] == [0, 1, 0]

        prefs["atajos/teclas"] = json.dumps({"deshacer": "Ctrl+Alt+8", "rehacer": "Ctrl+Alt+9"})
        principal.aplicar_teclas()
        QTest.keySequence(render.lienzo, deshacer)
        assert doc.propiedades[cid]["apariencia"] == [0, 1, 0]
        QTest.keySequence(render.lienzo, QKeySequence("Ctrl+Alt+8"))
        assert cid in doc.estado_final.cuerpos and cid not in doc.propiedades
        QTest.keySequence(render.lienzo, QKeySequence("Ctrl+Alt+9"))
        assert doc.propiedades[cid]["apariencia"] == [0, 1, 0]

        otro = api.Sesion(Documento())
        assert api.llamar(otro, "create_box", {"length": 10, "width": 10, "height": 10})["ok"]
        principal.set_documento(otro.doc)
        assert app.activeWindow() is render
        QTest.keySequence(render.lienzo, QKeySequence("Ctrl+Alt+8"))
        assert otro.doc.estado_final.cuerpos and doc.propiedades[cid]["apariencia"] == [0, 1, 0]
    finally:
        render.close()
        principal.doc.modificado = False
        principal.close()
        principal.deleteLater()
        QTest.qWait(1)
