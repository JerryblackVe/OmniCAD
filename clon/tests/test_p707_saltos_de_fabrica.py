# -*- coding: utf-8 -*-
"""P-707: en Mover/copiar las flechas saltan de fábrica (1 mm y 15°) y con Ctrl se mueve fino; el resto no cambia."""
from types import SimpleNamespace
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from omnicad.ui.comandos.modificar import MoverCopiar
from omnicad.ui.manipuladores import ANGULO, LONGITUD, GestorManipuladores
from omnicad.ui.preferencias import DEFECTOS


def _soltado(monkeypatch, comando, teclas=Qt.NoModifier, general=None):
    monkeypatch.setattr(QApplication, "keyboardModifiers", staticmethod(lambda: teclas))
    cfg = SimpleNamespace(incremental=general is not None, incrementos=general or (5.0, 5.0))
    yo = SimpleNamespace(visor=SimpleNamespace(config=cfg), comando=comando, campo=lambda k: None,
                         tipo=lambda k: {"dx": LONGITUD, "rz": ANGULO}[k])
    yo._saltos_vigentes = lambda: GestorManipuladores._saltos_vigentes(yo)
    nuevos = {"dx": 29.8, "rz": 88.0}
    GestorManipuladores._a_incrementos(yo, None, nuevos)
    return nuevos


def test_mover_salta_de_fabrica_y_ctrl_mueve_fino(monkeypatch):
    assert _soltado(monkeypatch, MoverCopiar()) == {"dx": 30.0, "rz": 90.0}
    assert _soltado(monkeypatch, MoverCopiar(), Qt.ControlModifier) == {"dx": 29.8, "rz": 88.0}


def test_el_ajuste_general_prendido_se_respeta(monkeypatch):
    assert _soltado(monkeypatch, MoverCopiar(), general=(2.0, 45.0)) == {"dx": 30.0, "rz": 90.0}
    assert _soltado(monkeypatch, object(), general=(7.0, 5.0)) == {"dx": 28.0, "rz": 90.0}


def test_los_demas_comandos_no_saltan(monkeypatch):
    assert DEFECTOS["vista/incremental"] is False
    assert _soltado(monkeypatch, object()) == {"dx": 29.8, "rz": 88.0}
