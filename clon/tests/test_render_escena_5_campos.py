# -*- coding: utf-8 -*-
"""P-661: la Configuración de escena deja 5 controles a la vista y el resto en «Más opciones» (UX-5)."""
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QCheckBox, QComboBox

from omnicad.ui import render as ur


def _a_la_vista(panel):
    return {w for clase in (QComboBox, QCheckBox, QAbstractSpinBox) for w in panel.findChildren(clase)
            if w.isVisibleTo(panel)}


def test_cinco_controles_a_la_vista_y_el_resto_plegado():
    QApplication.instance() or QApplication([])
    p = ur.PanelEscena()
    p.set_escena(None)
    assert _a_la_vista(p) == {p.preset, p.brillo.caja, p.rotacion.caja, p.fondo, p.suelo}
    assert not p.mas.resumen.text()
    p.mas.boton.setChecked(True)
    assert {p.reflejos, p.rugosidad.caja, p.sombras, p.camara, p.focal.caja, p.exposicion.caja,
            p.oclusion} <= _a_la_vista(p)
    p.mas.boton.setChecked(False)
    p.set_escena({"sombras": False, "exposicion": 1.0})
    assert p.mas.resumen.text() == "Cambiado: sombras, exposición"
