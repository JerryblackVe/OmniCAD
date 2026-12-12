# -*- coding: utf-8 -*-
"""B-1117: en Mover/copiar › Libre cada anillo se dibuja sobre el eje en que su ángulo gira de verdad."""
import numpy as np

from omnicad.timeline.ops_modificar import _matriz_rotacion
from omnicad.ui.comandos.modificar import _giro_anillo

E = np.identity(3)


def _rot(eje, grados):
    return _matriz_rotacion(np.zeros(3), eje, grados)[:3, :3]


def test_anillo_x_gira_sobre_el_eje_compuesto():
    ry, rz, rx = 90.0, 30.0, 40.0
    receta = _rot(E[2], rz) @ _rot(E[1], ry) @ _rot(E[0], rx)      # como compone OpMoverCopiar.matriz
    eje_x = _giro_anillo(0, E, ry, rz) @ E[0]
    assert np.allclose(_giro_anillo(0, E, 90.0, 0.0) @ E[0], -E[2], atol=1e-9)    # con Y=90° el anillo X gira sobre Z
    assert np.allclose(receta, _rot(eje_x, rx) @ _rot(E[2], rz) @ _rot(E[1], ry))


def test_anillo_y_y_z():
    ry, rz = 20.0, 70.0
    eje_y = _giro_anillo(1, E, ry, rz) @ E[1]
    assert np.allclose(_rot(E[2], rz) @ _rot(E[1], ry), _rot(eje_y, ry) @ _rot(E[2], rz))
    assert np.allclose(_giro_anillo(2, E, ry, rz) @ E[2], E[2])
