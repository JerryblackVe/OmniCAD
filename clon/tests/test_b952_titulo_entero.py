# -*- coding: utf-8 -*-
"""B-952 (UX-17): con letra al 150 % el título de la tarjeta se ve entero (dos renglones si hace falta)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("pct", [100, 150])
def test_el_titulo_largo_entra_entero(qapp, tmp_path, pct):
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    prefs = Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
    prefs["interfaz/tamano_pct"] = pct
    v = VentanaPrincipal(prefs=prefs)
    try:
        v.resize(1024, 700)
        v.show()
        for clave in ("anclar_componente", "calibracion_holguras", "plano_desfase", "angulo_desmoldeo",
                      "asignar_regla_plastico"):
            panel = PanelComando(CATALOGO[clave](), ContextoComando(v.doc, v), v.visor, None, v.area)
            v.area.set_panel(panel)
            panel.show()
            for _ in range(5):
                qapp.processEvents()
            t = panel.titulo
            assert t.text() == t.toolTip(), clave                                  # sin «…»
            assert max(map(t.fontMetrics().horizontalAdvance, t.text().split())) <= t.width(), clave
            assert t.heightForWidth(t.width()) <= t.height(), clave
            assert t.heightForWidth(t.width()) <= t.minimumHeight(), clave          # cuenta en el alto de la tarjeta
            v.area.set_panel(None)
            panel.deleteLater()
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
