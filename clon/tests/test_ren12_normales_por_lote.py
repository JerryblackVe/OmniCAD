"""REN-12: normales de la malla por fórmula en cilindro, cono, esfera y toro (sin recorrer los nodos con SLProps)."""
import numpy as np
import pytest
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder,
                             BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus)
from OCP.TopAbs import TopAbs_EDGE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.TopLoc import TopLoc_Location
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

from omnicad.nucleo import analisis, geometria as geo


def _empalmar_todo(forma, radio):
    f = BRepFilletAPI_MakeFillet(forma)
    ex = TopExp_Explorer(forma, TopAbs_EDGE)
    while ex.More():
        f.Add(radio, TopoDS.Edge(ex.Current()))
        ex.Next()
    return f.Shape()


def _espejo(forma):
    t = gp_Trsf()
    t.SetMirror(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)))
    return BRepBuilderAPI_Transform(forma, t, True).Shape()


def _cuerpos():
    caja = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape()
    agujero = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20, 15, -1), gp_Dir(0, 0, 1)), 6.0, 22.0).Shape()
    return {
        "cilindro": BRepPrimAPI_MakeCylinder(10.0, 30.0).Shape(),
        "cono_con_vertice": BRepPrimAPI_MakeCone(10.0, 0.0, 20.0).Shape(),
        "cono_truncado": BRepPrimAPI_MakeCone(12.0, 4.0, 15.0).Shape(),
        "esfera": BRepPrimAPI_MakeSphere(20.0).Shape(),
        "toro": BRepPrimAPI_MakeTorus(20.0, 5.0).Shape(),
        # Ya modificados: caras invertidas (agujero), empalmes (cilindros y toros) y ejes indirectos (simetría).
        "caja_con_agujero": BRepAlgoAPI_Cut(caja, agujero).Shape(),
        "cilindro_empalmado": _empalmar_todo(BRepPrimAPI_MakeCylinder(10.0, 30.0).Shape(), 2.0),
        "cono_en_espejo": _espejo(BRepPrimAPI_MakeCone(12.0, 4.0, 15.0).Shape()),
        "toro_en_espejo": _espejo(BRepPrimAPI_MakeTorus(20.0, 5.0).Shape()),
        "agujero_movido": BRepAlgoAPI_Cut(caja, agujero).Shape().Moved(TopLoc_Location(_giro())),
    }


def _giro():
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 1, 0)), 0.7)
    t.SetTranslationPart(gp_Vec(5, -3, 8))
    return t


def _caras(forma):
    for cara, tri, loc in geo._triangulaciones(forma, 0.05, 0.3, True):
        tris, idx = geo._malla_cara(cara, tri, loc)
        yield cara, tri, idx, tris


@pytest.mark.parametrize("nombre", list(_cuerpos()))
def test_normal_por_formula_igual_a_la_exacta(nombre):
    forma = _cuerpos()[nombre]
    assert geo.es_valida(forma)
    peor, invertidas = 0.0, 0
    for cara, tri, idx, tris in _caras(forma):
        rapida = analisis._props_nodos(cara, tri, idx, tris, False)[0]
        exacta = analisis._props_nodos(cara, tri, idx, tris, True)[0]   # con curvatura: siempre SLProps
        usados = np.unique(idx)
        cos = np.clip((rapida[usados] * exacta[usados]).sum(1), -1.0, 1.0)
        peor = max(peor, float(np.degrees(np.arccos(cos)).max()))
        invertidas += cara.Orientation() == TopAbs_REVERSED
    assert peor < 0.5, f"{nombre}: {peor:.3f}°"
    if nombre in ("caja_con_agujero", "agujero_movido"):
        assert invertidas > 0


def test_superficies_analiticas_no_recorren_los_nodos(monkeypatch):
    def prohibido(*_a, **_k):
        raise AssertionError("SLProps nodo por nodo en una superficie con fórmula")

    monkeypatch.setattr(analisis, "BRepLProp_SLProps", prohibido)
    for nombre in ("cilindro", "esfera", "toro", "cono_truncado", "cilindro_empalmado"):
        for cara, tri, idx, tris in _caras(_cuerpos()[nombre]):
            analisis._props_nodos(cara, tri, idx, tris, False)
