# -*- coding: utf-8 -*-
"""P-556 (recorte para impresión 3D, R1): el menú de espacios de trabajo no tiene los espacios vacíos."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.ui.cinta_datos import ESPACIOS  # noqa: E402

QUITADOS = ("DISEÑO GENERATIVO", "FABRICACIÓN", "ELECTRÓNICA")


def test_el_menu_de_espacios_no_tiene_huecos(tmp_path):
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    QApplication.instance() or QApplication([])
    assert ESPACIOS == ["DISEÑO", "RENDERIZAR", "ANIMACIÓN", "SIMULACIÓN", "DIBUJO"]
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        textos = [a.text() for a in v.cinta.espacio.menu().actions()]
        assert textos == ESPACIOS and not [t for t in textos if t in QUITADOS]
        assert not v.cinta.acciones_espacio["SIMULACIÓN"].isEnabled()           # sigue en gris hasta que Gerardo decida
        assert all(v.cinta.acciones_espacio[n].isEnabled() for n in ("DISEÑO", "RENDERIZAR", "ANIMACIÓN", "DIBUJO"))
    finally:
        v.close()
