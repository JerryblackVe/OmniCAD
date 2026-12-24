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
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.timeline.operaciones import OpBoceto  # noqa: E402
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


@pytest.mark.parametrize("pasos", [5, 8])
def test_copia_plegada_y_atada_que_no_se_rehace_avisa_cuanto_se_aleja(pasos):
    """Nunca «ok» callado: si la copia queda lejos de la desfasada, lo dicen la ventana y el estado (la API)."""
    QApplication.instance() or QApplication([])
    b = Boceto()
    madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(40)])
    b.desfase(madre, 3)
    copia = next(i for i in b.curvas if i != madre)
    cima = max(b.coords(p)[1] for p in b.curvas[copia].pts[:20])
    b.agregar_restriccion("tangente", [b.agregar_linea((12.0, cima + 0.3), (30.0, cima + 0.2)), copia])
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    assert lz.resolver().ok and not mensajes      # recién creado es exacto: sin aviso
    pid = lz.b.curvas[madre].pts[8]
    x, y = lz.b.coords(pid)
    lz._empezar_arrastre(pid, QPointF(0, 0))
    for i in range(1, pasos + 1):
        lz._mover_punto(pid, (x + i, y))
        lz._movio = True
    lz._terminar_arrastre()
    r = lz.resolver()
    assert r.ok
    assert "Desfase aproximado" in r.descripcion() and any("Desfase aproximado" in m for m in mensajes)
    assert "mm mm" not in r.aviso and " mm " in r.aviso


def test_el_aviso_no_se_repite_y_sale_al_recalcular_el_timeline():
    """La ventana lo dice cuando aparece o cambia, no en cada resolución; el paso del timeline lo lleva como aviso."""
    QApplication.instance() or QApplication([])
    b = Boceto()
    madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(40)])
    b.desfase(madre, 3)
    copia = next(i for i in b.curvas if i != madre)
    cima = max(b.coords(p)[1] for p in b.curvas[copia].pts[:20])
    b.agregar_restriccion("tangente", [b.agregar_linea((12.0, cima + 0.3), (30.0, cima + 0.2)), copia])
    lz = Lienzo(b, TablaParametros().evaluar, plano=g.Plano("XY"))
    lz.resolver()
    mensajes = []
    lz.mensaje.connect(mensajes.append)
    pid = lz.b.curvas[madre].pts[8]
    x, y = lz.b.coords(pid)
    lz._empezar_arrastre(pid, QPointF(0, 0))
    for i in range(1, 6):
        lz._mover_punto(pid, (x + i, y))
        lz._movio = True
    lz._terminar_arrastre()
    lz.resolver()
    lz.resolver()
    assert len([m for m in mensajes if "Desfase aproximado" in m]) == 1
    doc = Documento()
    doc.agregar(OpBoceto(doc.nuevo_id(), boceto=lz.b))
    doc.recalcular()
    assert any("Desfase aproximado" in r.mensaje for r in doc.resultados if r.estado == "aviso")
