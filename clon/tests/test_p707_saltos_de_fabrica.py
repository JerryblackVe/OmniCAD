# -*- coding: utf-8 -*-
"""P-707: las flechas saltan de fábrica (1 mm y 15°) y con Ctrl se mueve fino."""
from types import SimpleNamespace
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from omnicad.ui.manipuladores import ANGULO, LONGITUD, GestorManipuladores
from omnicad.ui.preferencias import DEFECTOS


def _soltado(monkeypatch, teclas):
    monkeypatch.setattr(QApplication, "keyboardModifiers", staticmethod(lambda: teclas))
    cfg = SimpleNamespace(incremental=DEFECTOS["vista/incremental"],
                          incrementos=(DEFECTOS["vista/incremento_lineal"], DEFECTOS["vista/incremento_angular"]))
    yo = SimpleNamespace(visor=SimpleNamespace(config=cfg), campo=lambda k: None,
                         tipo=lambda k: {"dx": LONGITUD, "rz": ANGULO}[k])
    nuevos = {"dx": 29.8, "rz": 88.0}
    GestorManipuladores._a_incrementos(yo, None, nuevos)
    return nuevos


def test_saltos_prendidos_de_fabrica_y_ctrl_fino(monkeypatch):
    assert _soltado(monkeypatch, Qt.NoModifier) == {"dx": 30.0, "rz": 90.0}
    assert _soltado(monkeypatch, Qt.ControlModifier) == {"dx": 29.8, "rz": 88.0}
