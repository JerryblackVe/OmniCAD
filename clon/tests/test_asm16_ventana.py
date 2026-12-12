# -*- coding: utf-8 -*-
"""ASM-16 en la ventana: Ctrl+arrastrar gira un componente libre, arrastrar uno de varios elegidos los lleva a todos y
Ctrl+arrastrar un componente con unión avisa en vez de empezar. Eventos simulados al visor, nunca el cursor real."""
import os
import numpy as np
import pytest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from omnicad import api  # noqa: E402
from omnicad.timeline.posicion import pendiente_de  # noqa: E402
from test_posicion_ventana import PUNTO, ventana as ventana  # noqa: E402,F401  (la fixture)


def _evento(v, tipo, q, boton, botones, mod):
    QApplication.sendEvent(v.visor, QMouseEvent(tipo, q, v.visor.mapToGlobal(q), boton, botones, mod))


def _arrastrar(v, delta, mod=Qt.NoModifier):
    a = v.visor.proyectar(PUNTO)
    _evento(v, QEvent.MouseButtonPress, a, Qt.LeftButton, Qt.LeftButton, mod)
    for i in range(1, 6):
        _evento(v, QEvent.MouseMove, a + delta * (i / 5), Qt.NoButton, Qt.LeftButton, mod)
    _evento(v, QEvent.MouseButtonRelease, a + delta, Qt.LeftButton, Qt.NoButton, mod)


def test_ctrl_arrastrar_gira_el_componente_libre_en_vez_de_trasladarlo(ventana):
    v = ventana
    agarrado = v.visor.cuerpo_bajo_cursor(v.visor.proyectar(PUNTO))[1]            # donde cae realmente el clic
    _arrastrar(v, QPointF(60, 0), Qt.ControlModifier)
    pendiente = pendiente_de(v.doc)
    assert pendiente is not None and v.arrastre.actual is None
    t = v.visor.transformaciones[v.cuerpo]
    assert not np.allclose(t[:3, :3], np.identity(3), atol=1e-3)                  # giró
    assert np.linalg.det(t[:3, :3]) == pytest.approx(1.0, abs=1e-6)               # y sigue siendo un giro rígido
    assert (t @ np.r_[agarrado, 1.0])[:3] == pytest.approx(agarrado, abs=0.5)        # el punto agarrado se queda donde estaba (el clic redondea el píxel: < 0,5 mm)
    v.arrastre.capturar()                                                          # se captura como Posición inicial
    assert pendiente_de(v.doc) is None and any(o.TIPO == "posicion_inicial" for o in v.doc.operaciones)


def test_arrastrar_sin_ctrl_sigue_trasladando_sin_girar(ventana):
    v = ventana
    _arrastrar(v, QPointF(60, 0))
    t = v.visor.transformaciones[v.cuerpo]
    assert np.allclose(t[:3, :3], np.identity(3), atol=1e-9) and np.linalg.norm(t[:3, 3]) > 1


def test_arrastrar_uno_de_varios_elegidos_los_lleva_a_todos(ventana):
    v = ventana
    ids = list(v.doc.estado_final.cuerpos)
    v.seleccion = [{"ref": {"cuerpo": c}} for c in ids]
    _arrastrar(v, QPointF(60, 20))
    t = v.visor.transformaciones
    assert set(t) == set(ids)
    assert t[ids[0]][:3, 3] == pytest.approx(t[ids[1]][:3, 3], abs=1e-6) and np.linalg.norm(t[ids[0]][:3, 3]) > 1


def test_arrastrar_sin_elegir_el_otro_mueve_solo_el_agarrado(ventana):
    v = ventana
    ids = list(v.doc.estado_final.cuerpos)
    v.seleccion = [{"ref": {"cuerpo": ids[1]}}]                                    # solo el otro está elegido
    _arrastrar(v, QPointF(60, 20))
    assert set(v.visor.transformaciones) == {ids[0]} or np.allclose(v.visor.transformaciones[ids[1]], np.identity(4))


def test_ctrl_arrastrar_un_componente_con_union_avisa_y_no_empieza(ventana):
    v = ventana
    a, b = v.doc.estado_final.cuerpos
    r = api.llamar(api.Sesion(v.doc), "create_joint", {"origin1": ">Z", "body1": a, "origin2": "<Z", "body2": b,
                                                       "joint_type": "revolute", "name": "Giro"})
    assert r["ok"], r
    _arrastrar(v, QPointF(60, 0), Qt.ControlModifier)
    assert pendiente_de(v.doc) is None and v.arrastre.actual is None
