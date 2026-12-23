"""VENT-14: buscador de Preferencias (B-964, B-965) y página de Atajos (B-955, B-1297)."""
import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from omnicad.ui.preferencias import DialogoPreferencias, Preferencias


@pytest.fixture
def dialogo(tmp_path):
    app = QApplication.instance() or QApplication([])
    d = DialogoPreferencias(Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)), inicial="atajos")
    d.show()
    QTest.qWait(50)
    yield d
    d.close()
    d.deleteLater()
    app.processEvents()


def test_b964_b965_busca_sin_tildes_halla_temas_y_marca_la_fila(dialogo):
    d = dialogo
    for texto in ("direccion", "diseno", "configuracion", "oscuro"):
        d.buscar.setText(texto)
        assert d.coincidencias.itemData(0), texto
    assert d.coincidencias.itemText(0).startswith("Tema · ")
    d.buscar.setText("autoguardado")
    fila = d._resaltada
    assert fila is not None and fila.property("rol") == "hallado"
    d.buscar.setText("trazo del simbolo")                    # una página de Apariencia también marca su fila
    assert d._resaltada is not None and d._resaltada.property("rol") == "hallado"
    fila = d._resaltada
    d.buscar.setText("")
    assert d._resaltada is None and fila.property("rol") == ""


def test_b955_b1297_el_clic_en_la_fila_deja_listo_para_pulsar_la_tecla(dialogo):
    pagina = dialogo.controles["atajos/teclas"]
    campo = pagina.editor.findChild(QLineEdit)
    assert campo.placeholderText() == "Pulsá la tecla"
    item = pagina.items["extruir"]
    pagina.arbol.scrollToItem(item)
    QTest.mouseClick(pagina.arbol.viewport(), Qt.LeftButton, pos=pagina.arbol.visualItemRect(item).center())
    foco = QApplication.focusWidget()
    assert foco in (pagina.editor, campo)
    assert campo.placeholderText() == "Pulsá la tecla"
    antes = pagina.value()
    for tecla in (Qt.Key_Escape, Qt.Key_Return):             # salen del campo sin tocar el atajo ni cerrar la ventana
        pagina.editor.setFocus()
        QTest.keyClick(QApplication.focusWidget(), tecla)
        assert QApplication.focusWidget() is pagina.arbol and pagina.value() == antes and dialogo.isVisible()
    pagina.editor.setFocus()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_J, Qt.ControlModifier)
    assert pagina._efectivo["extruir"] == "Ctrl+J"
    pagina.b_quitar.click()
    assert campo.placeholderText() == "Pulsá la tecla"
