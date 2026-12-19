"""B-1178: con un dato obligatorio sin elegir o un valor que el paso rechaza (Ancho 0), Aceptar queda gris y vuelve
a habilitarse al corregirlo (Fusion)."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api
from omnicad.ui.comandos.modificar import Vaciado
from omnicad.ui.comandos.primitivas import Caja
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(tmp_path, app):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 20, "height": 20})["ok"]
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    app.processEvents()
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def test_sin_seleccion_obligatoria_aceptar_queda_gris(ventana):
    ventana.ejecutar_comando(Vaciado())
    QTest.qWait(300)
    assert not ventana.panel.boton_ok.isEnabled()


def test_ancho_cero_apaga_aceptar_y_al_corregir_vuelve(ventana):
    ventana.ejecutar_comando(Caja())
    QTest.qWait(300)
    p = ventana.panel
    p.widgets["ancho"].setText("0")
    QTest.qWait(400)
    assert not p.boton_ok.isEnabled()
    assert "mayor que cero" in p.mensaje.text()
    p.widgets["ancho"].setText("5")
    QTest.qWait(400)
    assert p.boton_ok.isEnabled()
