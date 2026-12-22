# -*- coding: utf-8 -*-
"""Reparación de Boceto, carril Cálculo (auditoría de diciembre de 2026).

Los números H son los de `docs/auditorias/reparacion_boceto_2026-12.md`."""
import math

import pytest

from omnicad import api
from omnicad.restricciones import Boceto


def _segmento(q, a, b):
    """Distancia de q al segmento a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(q, (a[0] + t * dx, a[1] + t * dy))


# ------------------------------------------------------------ H20: Limpiar geometría no se aparta del original
@pytest.mark.parametrize("tramos", [400, 1600])
def test_h20_limpiar_no_acumula_el_desvio(tramos):
    b = Boceto()
    original = [(100 * math.cos(math.pi / 2 * i / tramos), 100 * math.sin(math.pi / 2 * i / tramos))
                for i in range(tramos + 1)]
    ids = [b.agregar_punto(*q) for q in original]
    for i in range(tramos):
        b.agregar_linea(ids[i], ids[i + 1])
    informe = b.limpiar(0.01)
    lineas = [b._extremos_linea(k) for k in b.curvas]
    assert informe["colineales"] > 0 and len(lineas) < tramos / 4
    assert max(min(_segmento(q, a, e) for a, e in lineas) for q in original) <= 0.01 + 1e-9


def test_h20_limpiar_cuenta_el_hueco_que_cerro():
    """El extremo que se movió al cerrar el hueco también se mide contra la línea final."""
    b = Boceto()
    b.agregar_linea((0, 0), (10, 0))
    b.agregar_linea((10, 0.009), (20, 0.018))       # hueco de 0,009 y después sigue apenas inclinada
    original = [(0, 0), (10, 0), (10, 0.009), (20, 0.018)]
    b.limpiar(0.01)
    lineas = [b._extremos_linea(k) for k in b.curvas]
    assert max(min(_segmento(q, a, e) for a, e in lineas) for q in original) <= 0.01 + 1e-9


def test_h20_limpiar_por_la_api():
    s = api.Sesion()
    api.llamar(s, "create_sketch", {"name": "S", "plane": "XY"})
    puntos = [[100 * math.cos(math.pi / 2 * i / 400), 100 * math.sin(math.pi / 2 * i / 400)] for i in range(401)]
    for a, e in zip(puntos, puntos[1:], strict=False):
        r = api.llamar(s, "draw_line", {"sketch": "S", "start_x": a[0], "start_y": a[1], "end_x": e[0], "end_y": e[1]})
        assert r["ok"], r
    r = api.llamar(s, "clean_sketch", {"sketch": "S", "tolerance": 0.01})
    assert r["ok"], r
    b = next(op for op in s.doc.operaciones if op.nombre == "S").boceto
    lineas = [b._extremos_linea(k) for k in b.curvas]
    assert max(min(_segmento(q, a, e) for a, e in lineas) for q in puntos) <= 0.01 + 1e-9
