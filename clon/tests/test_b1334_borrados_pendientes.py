# -*- coding: utf-8 -*-
"""B-1334: una prueba que deja un `deleteLater()` pendiente no se lo pasa a la siguiente (fixture de `conftest.py`)."""
from shiboken6 import isValid
from PySide6.QtWidgets import QApplication, QWidget

_pendiente = []


def test_a_deja_un_borrado_pendiente():
    app = QApplication.instance() or QApplication([])
    w = QWidget()
    _pendiente.append(w)
    w.deleteLater()
    app.processEvents()          # no entrega DeferredDelete fuera de un bucle de eventos propio


def test_b_el_borrado_ya_se_entrego():
    assert _pendiente and not isValid(_pendiente[0])
