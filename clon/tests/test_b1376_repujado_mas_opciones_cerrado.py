# -*- coding: utf-8 -*-
"""B-1376: «Repujado» abre con «Más opciones» CERRADO (sus 5 campos de abajo valen su valor por defecto)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("modo", ["simple", "experto"])
def test_repujado_abre_con_mas_opciones_cerrado(qapp, tmp_path, modo):
    from omnicad.ui import comando
    from omnicad.ui.comando import ContextoComando, PanelComando
    from omnicad.ui.comandos import CATALOGO
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    comando._SECCIONES_ABIERTAS.clear()
    prefs = Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
    prefs["interfaz/modo"] = modo
    v = VentanaPrincipal(prefs=prefs)
    try:
        panel = PanelComando(CATALOGO["repujado"](), ContextoComando(v.doc, v), v.visor, None, v.area)
        assert panel._resumen_avanzados() == ""
        assert not panel.seccion.boton.isChecked()
        panel.deleteLater()
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
