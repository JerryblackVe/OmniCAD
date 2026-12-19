# -*- coding: utf-8 -*-
"""B-1299: el área de un perfil de spline de ajuste cerrada (`get_sketch › profiles`) y la curva misma. La spline de ajuste
es la quíntica de Fusion (B-463): pasa por TODOS sus puntos, y su área no es la del polígono de esos puntos (puede dar más
o menos según la forma); lo que se comprueba es que el área informada es la de la curva dibujada y que la curva toca cada punto."""
import math
import random

import pytest

from omnicad import api
from omnicad.restricciones import boceto as mod_boceto


def _shoelace(pts):
    return 0.5 * abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1], strict=True)))


def _contorno_ruidoso(n=70, radio=30.0, ruido=0.04, semilla=7):
    azar = random.Random(semilla)
    return [[radio * (1 + azar.uniform(-ruido, ruido)) * math.cos(2 * math.pi * i / n),
             radio * (1 + azar.uniform(-ruido, ruido)) * math.sin(2 * math.pi * i / n)] for i in range(n)]


def _boceto_con_spline(puntos):
    s = api.Sesion()
    assert api.llamar(s, "sketch_from_spec", {"plane": "XY", "entities": [
        {"type": "spline", "closed": True, "points": puntos}]})["ok"]
    op = s.doc.operaciones[-1].id
    return s, s.doc.estado_final.bocetos[op]


@pytest.mark.parametrize("puntos", [
    [[30 * math.cos(2 * math.pi * i / 12), 30 * math.sin(2 * math.pi * i / 12)] for i in range(12)],
    _contorno_ruidoso(),
], ids=["circulo_12_puntos", "contorno_ruidoso_70_puntos"])
def test_b1299_el_area_del_perfil_es_la_de_la_curva_y_la_curva_toca_sus_puntos(puntos):
    s, resuelto = _boceto_con_spline(puntos)
    perfiles = api.llamar(s, "get_sketch", {"sketch": "Boceto1"})["result"]["profiles"]
    assert len(perfiles) == 1
    prim = next(p for p in resuelto.boceto.geometria() if p[0] == "spline")
    curva = mod_boceto.puntos_primitiva(prim, pasos=4000)[:-1]
    assert perfiles[0]["area"] == pytest.approx(_shoelace(curva), rel=2e-4)
    for q in puntos:                                    # pasa por cada punto de ajuste
        assert min(math.dist(q, c) for c in curva) < 0.05


def test_b1299_circulo_de_puntos_da_el_area_del_circulo_no_la_del_poligono():
    puntos = [[30 * math.cos(2 * math.pi * i / 12), 30 * math.sin(2 * math.pi * i / 12)] for i in range(12)]
    s, _ = _boceto_con_spline(puntos)
    area = api.llamar(s, "get_sketch", {"sketch": "Boceto1"})["result"]["profiles"][0]["area"]
    assert area == pytest.approx(math.pi * 900, rel=1e-3)       # el polígono de 12 lados daría 2700 (4,5 % menos)


def test_b1340_area_y_centro_de_una_spline_de_300_puntos_son_los_de_la_curva():
    puntos = [[x + 12, y + 5] for x, y in _contorno_ruidoso(n=300, ruido=0.01)]
    s, resuelto = _boceto_con_spline(puntos)
    perfil = api.llamar(s, "get_sketch", {"sketch": "Boceto1"})["result"]["profiles"][0]
    prim = next(p for p in resuelto.boceto.geometria() if p[0] == "spline")
    curva = mod_boceto.puntos_primitiva(prim, pasos=20000)[:-1]
    pares = list(zip(curva, curva[1:] + curva[:1], strict=True))
    w = [a[0] * b[1] - b[0] * a[1] for a, b in pares]
    area = sum(w) / 2
    cx = sum((a[0] + b[0]) * k for (a, b), k in zip(pares, w, strict=True)) / (6 * area)
    cy = sum((a[1] + b[1]) * k for (a, b), k in zip(pares, w, strict=True)) / (6 * area)
    assert perfil["area"] == pytest.approx(abs(area), rel=2e-4)
    assert perfil["centroid"] == pytest.approx([cx, cy], abs=0.01)
