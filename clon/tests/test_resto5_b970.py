# -*- coding: utf-8 -*-
"""RESTO-5 · B-970: abrir un diseño con bocetos de objetos vectoriales no arma sus paneles (uno por boceto trababa la
ventana ~800 ms en Windows); el panel se arma al elegir el primer objeto y se ve como siempre."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api  # noqa: E402
from omnicad.restricciones import objetos as ob  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def test_los_paneles_se_arman_al_elegir_no_al_abrir(tmp_path):
    QApplication.instance() or QApplication([])
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    s = api.Sesion()
    for nombre in ("A", "B", "C"):
        api.llamar(s, "create_sketch", {"name": nombre, "plane": "XY"})
        api.llamar(s, "add_text", {"sketch": nombre, "text": nombre, "x": 0, "y": 0, "height": 12})
    v = VentanaPrincipal(s.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1400, 900)
    v.show()
    QTest.qWait(300)
    try:
        capas = list(v.vectores.capas.values())
        assert len(capas) == 3 and all(lz.objetos.panel is None for lz in capas)      # nada armado al abrir
        lz = capas[0]
        v.vectores._activar(lz)
        v.vectores.seleccionar(lz.op_id, ob.raices(lz.b)[:1])
        QTest.qWait(50)
        assert lz.objetos.panel is not None and lz.objetos.panel.isVisible()          # al elegir, aparece
        assert v.area.panel_objetos is lz.objetos.panel
        assert all(c.objetos.panel is None for c in capas[1:])                        # los demás siguen sin armar
        v.vectores._activar(capas[1])                                                 # cambiar de boceto no rompe sin panel
        assert v.area.panel_objetos is None
    finally:
        v.doc.modificado = False
        v.close()
