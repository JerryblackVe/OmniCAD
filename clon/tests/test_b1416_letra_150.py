"""B-1416: con la letra al 150 % y la ventana a 1000-1024 px, Malla y Plástico no caen en «▾» solo."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    prefs = Preferencias(QSettings(str(tmp_path / "preferencias.ini"), QSettings.IniFormat))
    prefs["interfaz/tamano_pct"] = 150
    v = VentanaPrincipal(crear_documento_ejemplo(), prefs=prefs)
    v.show()
    app.processEvents()
    yield v
    prefs["interfaz/tamano_pct"] = 100      # la letra es de toda la aplicación: se devuelve para las otras pruebas
    v.aplicar_tema()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


@pytest.mark.parametrize("pestana, ancho", [("MALLA", 1024), ("MALLA", 1000), ("PLÁSTICO", 1000)])
def test_b1416_al_150_todos_los_grupos_dicen_su_nombre(ventana, pestana, ancho):
    ventana.resize(ancho, 700)
    next(b for b in ventana.cinta.pestanas if b.toolTip() == pestana).click()
    QTest.qWait(50)
    titulos = [t for t in ventana.cinta.pila.currentWidget().findChildren(QToolButton, "titulo_grupo")
               if t.isVisible() and t.property("titulo_completo")]
    assert titulos and all(t.text() != "▾" for t in titulos), [t.text() for t in titulos]
    for t in titulos:                       # y ese nombre entra entero en su botón, sin encimarse con el vecino
        assert t.width() >= t.fontMetrics().horizontalAdvance(t.text()) + 4, (t.text(), t.width())      # +4: borde y relleno (sin «LIM…R»)
    cajas = sorted((t.mapTo(ventana, t.rect().topLeft()).x(), t.width()) for t in titulos)
    assert all(x + w <= sig for (x, w), (sig, _) in zip(cajas, cajas[1:], strict=False)), cajas
