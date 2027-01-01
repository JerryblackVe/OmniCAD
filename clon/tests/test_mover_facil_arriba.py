# -*- coding: utf-8 -*-
# ruff: noqa: F811  (el fixture `abrir` llega importado)
"""«Mover fácil»: de frente y de costado arrastrar sube y baja; la cama sostiene y deja pasar; la flecha que apunta a la
cámara no se ofrece y la otra no se esconde bajo el punto. Con mouse simulado sobre el visor."""
import numpy as np
import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from test_mover_facil import PIEZA, _arrastrar, _iso, _toque, abrir  # noqa: F401


def test_las_dos_puntas_de_la_flecha_quedan_fuera_del_punto(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    _iso(v)
    _toque(v, v.visor.proyectar((85, 3, 15)))
    base, punta = c.asas["flecha"]
    u = punta - base
    u /= np.hypot(u.x(), u.y())
    cola = base - u * 13                                 # hasta donde llega la punta de atrás
    d = cola - c.asas["punto"]
    assert np.hypot(d.x(), d.y()) > 12


def test_con_algo_pendiente_el_menu_dice_por_que_esta_gris(abrir):
    v, _p, c = abrir()
    c.elegir(PIEZA)
    c.escribir(np.array([5.0, 0, 0, 0, 0, 0]))
    c.armar_menu_que()
    primera = c.menu_que.actions()[0]
    assert primera.text().startswith("No disponible: aceptá") and not primera.isEnabled()
