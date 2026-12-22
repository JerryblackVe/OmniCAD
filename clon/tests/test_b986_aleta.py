# -*- coding: utf-8 -*-
"""B-986: Cara de desfase dejaba una aleta de espesor cero. Una cadena tangente que llega a una pared fija casi a 90°
desfasada hacia adentro termina a ~5e-7 mm de esa pared, y la booleana sin tolerancia difusa la tomaba por otra cara."""
import itertools
import math

import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex,
                                BRepBuilderAPI_MakeWire)
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools
from OCP.GC import GC_MakeArcOfCircle
from OCP.gp import gp_Pnt, gp_Pnt2d, gp_Vec
from OCP.TopAbs import TopAbs_EDGE, TopAbs_IN

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def aletas(forma):
    """Pares (cara, otra) con un punto de adentro de la primera, lejos de su borde, apoyado sobre la segunda."""
    caras = geo.caras(forma)
    cajas = [np.asarray(geo.caja_envolvente(c), float) for c in caras]
    malas = set()
    for i, cara in enumerate(caras):
        borde = geo.compuesto(sm._unicos(cara, TopAbs_EDGE))
        superficie = BRep_Tool.Surface_s(cara)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        for a, b in itertools.product((0.2, 0.5, 0.8), repeat=2):
            uv = gp_Pnt2d(u0 + a * (u1 - u0), v0 + b * (v1 - v0))
            if BRepClass_FaceClassifier(cara, uv, 1e-7).State() != TopAbs_IN:
                continue
            punto = superficie.Value(uv.X(), uv.Y())
            p = np.array(punto.Coord())
            vertice = BRepBuilderAPI_MakeVertex(punto).Vertex()
            if BRepExtrema_DistShapeShape(vertice, borde).Value() < 1e-3:
                continue
            malas |= {(i, j) for j, (otra, (minimo, maximo)) in enumerate(zip(caras, cajas, strict=True))
                      if j != i and all(p >= minimo - 1e-4) and all(p <= maximo + 1e-4)
                      and BRepExtrema_DistShapeShape(vertice, otra).Value() < 1e-5}
    return sorted(malas)


def _placa(giro):
    """Placa de 3 mm cuyo lado derecho son dos arcos tangentes que llegan a la pared y = 0, en el origen, a 90° menos
    `giro` radianes."""
    def arco(centro, radio, a0, a1):
        p = [gp_Pnt(centro[0] + radio * math.cos(a), centro[1] + radio * math.sin(a), 0)
             for a in (a0, (a0 + a1) / 2, a1)]
        return BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(*p).Value()).Edge(), p[0], p[2]
    c1 = (-20 * math.cos(giro), 20 * math.sin(giro))
    a0 = -giro - 0.3
    arriba, _desde, punta = arco(c1, 20, a0, -giro)
    c2 = (c1[0] + 30 * math.cos(a0), c1[1] + 30 * math.sin(a0))
    abajo, _desde, pie = arco(c2, 10, a0 + math.pi + 0.4, a0 + math.pi)
    q1, q2 = gp_Pnt(-12, pie.Y(), 0), gp_Pnt(-12, 0, 0)
    alambre = BRepBuilderAPI_MakeWire()
    for arista in (abajo, arriba, *(BRepBuilderAPI_MakeEdge(a, b).Edge()
                                    for a, b in ((punta, q2), (q2, q1), (q1, _desde)))):
        alambre.Add(arista)
    return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(alambre.Wire(), True).Face(), gp_Vec(0, 0, 3)).Shape()


@pytest.mark.parametrize("giro", [-1.7e-6, -1e-5, 1.7e-6])
def test_b986_la_cadena_que_llega_casi_a_90_grados_no_deja_aleta(giro, monkeypatch):
    monkeypatch.setattr(sm, "_sin_booleana", lambda *a: None)      # la booleana: el atajo ya usaba tolerancia difusa
    forma = _placa(giro)
    curva = next(c for c in geo.caras(forma) if sm._plano_de_cara(c) is None)
    r = sm.desfasar_caras(forma, [curva], -0.3)
    assert geo.es_valida(r) and not aletas(r)
    assert len(geo.caras(r)) == len(geo.caras(forma)) == 7       # con la aleta eran 8 y 1,8 mm² de más
    recta = _placa(0)
    derecha = sm.desfasar_caras(recta, [next(c for c in geo.caras(recta) if sm._plano_de_cara(c) is None)], -0.3)
    assert geo.area(r) == pytest.approx(geo.area(derecha), abs=0.01)
