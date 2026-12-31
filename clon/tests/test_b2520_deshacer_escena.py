"""B-2520: en Render, Ctrl+Z después de cambiar la escena vuelve la escena y no toca la pieza."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def abierto(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_ASPECTOS", str(tmp_path / "aspectos.json"))
    app = QApplication.instance() or QApplication([])
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    principal = VentanaPrincipal(sesion.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    principal.show()
    render = principal.abrir_espacio("render")
    assert QTest.qWaitForWindowActive(render, 2000)
    render.mostrar_escena()
    yield principal, render, sesion.doc
    render.close()
    principal.doc.modificado = False
    principal.close()
    app.processEvents()


def ctrl_z(render, tecla=Qt.Key_Z):
    render.lienzo.setFocus()
    QTest.keyClick(render.lienzo, tecla, Qt.ControlModifier)
    QTest.qWait(30)


def test_deshacer_vuelve_la_escena_y_no_la_pieza(abierto):
    principal, render, doc = abierto
    antes = dict(render.lienzo.escena)
    pasos = len(doc._deshacer)
    render.panel_escena.suelo.click()
    assert render.lienzo.escena["suelo"] != antes["suelo"] and len(doc._deshacer) == pasos + 1
    ctrl_z(render)
    assert render.lienzo.escena == antes and len(doc.estado_final.cuerpos) == 1
    assert render.panel_escena.suelo.isChecked() == antes["suelo"]
    principal.acciones["rehacer"].trigger()
    assert render.lienzo.escena["suelo"] != antes["suelo"]


def test_arrastrar_un_deslizador_es_un_solo_paso_y_otro_campo_es_otro(abierto):
    _, render, doc = abierto
    panel, pasos = render.panel_escena, len(doc._deshacer)
    antes = dict(render.lienzo.escena)
    for v in (150, 170, 200):
        panel.exposicion.slider.setValue(v)
    assert len(doc._deshacer) == pasos + 1
    panel.suelo.click()
    assert len(doc._deshacer) == pasos + 2
    ctrl_z(render)
    assert render.lienzo.escena["suelo"] == antes["suelo"] and render.lienzo.escena["exposicion"] != antes["exposicion"]
    ctrl_z(render)
    assert render.lienzo.escena == antes and len(doc.estado_final.cuerpos) == 1


def test_en_un_archivo_recien_abierto_deshacer_se_prende(abierto):
    principal, render, doc = abierto
    doc._deshacer.clear()
    principal._actualizar_deshacer()
    assert not principal.acciones["deshacer"].isEnabled()
    antes = dict(render.lienzo.escena)
    render.panel_escena.suelo.click()
    assert principal.acciones["deshacer"].isEnabled()
    ctrl_z(render)
    assert render.lienzo.escena == antes and len(doc.estado_final.cuerpos) == 1


@pytest.mark.parametrize("campo, tecleado, valor", [("brillo", "1.5", 1.5), ("brillo", "0,25", 0.25),
                                                    ("exposicion", "2.5", 2.5), ("rugosidad", "0.35", 0.35)])
def test_b2522_se_teclean_decimales_y_es_un_solo_paso(abierto, campo, tecleado, valor):
    _, render, doc = abierto
    render.panel_escena._cambiar("suelo", True)
    render.panel_escena._cambiar("reflejos", True)
    caja, pasos = getattr(render.panel_escena, campo).caja, len(doc._deshacer)
    caja.setFocus()
    caja.selectAll()
    QTest.keyClicks(caja, tecleado)
    QTest.keyClick(caja, Qt.Key_Return)
    assert caja.value() == pytest.approx(valor)
    clave = "rugosidad_suelo" if campo == "rugosidad" else campo
    assert render.lienzo.escena[clave] == pytest.approx(valor) and len(doc._deshacer) == pasos + 1
