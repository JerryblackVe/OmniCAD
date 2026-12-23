"""B-971 y B-1910: con la letra al 150 % el combo de la tarjeta y el título del aviso entran enteros."""
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QStyle, QStyleOptionComboBox

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    prefs = Preferencias(QSettings(str(tmp_path / "preferencias.ini"), QSettings.IniFormat))
    prefs["interfaz/tamano_pct"] = 150
    v = VentanaPrincipal(crear_documento_ejemplo(), prefs=prefs)
    v.resize(1366, 728)
    v.show()
    app.processEvents()
    yield v
    prefs["interfaz/tamano_pct"] = 100      # la letra es de toda la aplicación: se devuelve para las otras pruebas
    v.aplicar_tema()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def test_b971_la_opcion_del_desplegable_entra_entera(ventana):
    ventana.acciones["asignar_regla_plastico"].trigger()
    QTest.qWait(100)
    combos = [c for c in ventana.findChildren(QComboBox) if c.isVisible()]
    assert combos
    for c in combos:
        opcion = QStyleOptionComboBox()
        c.initStyleOption(opcion)
        campo = c.style().subControlRect(QStyle.CC_ComboBox, opcion, QStyle.SC_ComboBoxEditField, c)
        assert campo.width() >= c.fontMetrics().horizontalAdvance(c.currentText()), c.currentText()


def test_b1910_el_titulo_del_aviso_entra_entero(ventana):
    ventana.area.toast.mostrar("Las restricciones o las cotas se han eliminado durante la operación.")
    QTest.qWait(50)
    titulo = ventana.area.toast.titulo
    assert titulo.width() >= titulo.sizeHint().width()
