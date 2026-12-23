"""B-915: con la letra al 150 % el navegador no corta «Configuración del documento»."""
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtTest import QTest
from test_manipuladores import app_qt  # noqa: F401  (fixture)

from omnicad.ejemplo import crear_documento_ejemplo
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal


def test_b915_el_navegador_crece_con_la_letra(app_qt, tmp_path):  # noqa: F811
    prefs = Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
    v = VentanaPrincipal(crear_documento_ejemplo(), prefs=prefs)
    v.resize(1366, 900)
    v.show()
    assert v.navegador.width() == 300                                 # al 100 %, como siempre
    for pct, ancho in ((150, 375), (100, 300), (150, 375)):
        prefs["interfaz/tamano_pct"] = pct
        v.aplicar_tema()
        QTest.qWait(100)
        assert v.navegador.width() == ancho
    arbol = v.navegador.arbol
    item = next(i for i in arbol.findItems("Configuración", Qt.MatchStartsWith | Qt.MatchRecursive))
    largo = QFontMetricsF(arbol.font()).horizontalAdvance(item.text(0))
    assert arbol.visualItemRect(item).x() + 20 + 22 + largo <= arbol.viewport().width()
    v.doc.modificado = False
    v.close()
