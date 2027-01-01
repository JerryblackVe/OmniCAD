"""P-703: Tab entra a la tarjeta desde la vista y adentro llega a «Aceptar»."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_tab_entra_desde_la_vista_y_de_cancelar_va_a_aceptar(tmp_path):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal

    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.show()
        v.activateWindow()
        v.acciones["caja"].trigger() if "caja" in v.acciones else pytest.fail(sorted(v.acciones)[:40])
        QTest.qWait(300)
        panel = v.panel
        v.visor.setFocus()
        QTest.keyClick(v.visor, Qt.Key_Tab)
        app.processEvents()
        assert panel.isAncestorOf(QApplication.focusWidget())
        panel.boton_cancelar.setFocus()
        QTest.keyClick(panel.boton_cancelar, Qt.Key_Tab)
        assert QApplication.focusWidget() is panel.boton_ok
    finally:
        v.doc.modificado = False
        v.close()
