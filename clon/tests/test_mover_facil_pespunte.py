# -*- coding: utf-8 -*-
"""Mover fácil: las líneas naranjas de medida (la L) van punteadas, con los extremos enteros."""
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from omnicad.ui import temas
from omnicad.ui.mover_facil import _Dibujo


def test_la_medida_va_punteada():
    QApplication.instance() or QApplication([])
    img = QImage(240, 160, QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    _Dibujo._medida(None, p, [QPointF(20, 30), QPointF(200, 30), QPointF(200, 140)])
    p.end()
    naranja = temas.color("aviso").lower()
    for tramo in ([img.pixelColor(x, 30) for x in range(35, 185)], [img.pixelColor(200, y) for y in range(45, 125)]):
        pintados = sum(c.alpha() > 200 and c.name() == naranja for c in tramo) / len(tramo)
        huecos = sum(c.alpha() == 0 for c in tramo) / len(tramo)
        assert pintados == pytest.approx(0.6, abs=0.15) and huecos > 0.25
    assert img.pixelColor(200, 140).name() == naranja      # el punto de llegada, lleno
    assert img.pixelColor(20, 40).alpha() > 0              # la rayita de donde se agarró
