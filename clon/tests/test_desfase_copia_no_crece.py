# -*- coding: utf-8 -*-
"""Tirón grande de una spline con desfase y tangente en la copia: al soltar, la copia se rehacía sobre una madre plegada
(radio de curvatura menor que la distancia), pasaba de 48 a ~400 puntos y la resolución siguiente daba conflicto."""
import math
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad.nucleo import geometria as g  # noqa: E402
from omnicad.restricciones import Boceto  # noqa: E402
from omnicad.timeline.parametros import TablaParametros  # noqa: E402
from omnicad.ui.editor_boceto import Lienzo  # noqa: E402


@pytest.mark.parametrize("paso, eventos", [(-6, 9), (-1, 10)])     # el reportado (~400) y uno más corto (134)
def test_tiron_con_tangente_en_la_copia_al_soltar(paso, eventos):
    QApplication.instance() or QApplication([])
    b = Boceto()
    madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(40)])
    b.desfase(madre, 3)
    copia = next(i for i in b.curvas if i != madre)
    cima = max(b.coords(p)[1] for p in b.curvas[copia].pts[:20])
    b.agregar_restriccion("tangente", [b.agregar_linea((12.0, cima + 0.3), (30.0, cima + 0.2)), copia])
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    assert lz.resolver().ok
    antes = len(lz.b.curvas[copia].pts)
    pid = lz.b.curvas[madre].pts[8]
    x, y = lz.b.coords(pid)
    lz._empezar_arrastre(pid, QPointF(0, 0))
    for i in range(1, eventos + 1):
        lz._mover_punto(pid, (x, y + paso * i))
        lz._movio = True
    lz._terminar_arrastre()
    for _ in range(2):
        assert lz.resolver().ok
        assert len(lz.b.curvas[copia].pts) == antes
