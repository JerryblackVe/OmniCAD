"""FL-10: normales de la malla de las B-spline en una sola llamada de OCC (sin recorrer los nodos con SLProps)."""
import numpy as np
import pytest
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.GC import GC_MakeCircle
from OCP.GeomAbs import GeomAbs_BSplineSurface
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

from omnicad.nucleo import analisis, geometria as geo


def _loft():
    ts = BRepOffsetAPI_ThruSections(True, False)
    for r, z in ((10, 0), (16, 15), (8, 30), (12, 45)):
        c = GC_MakeCircle(gp_Ax2(gp_Pnt(0, 0, z), gp_Dir(0, 0, 1)), r).Value()
        ts.AddWire(BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(c).Edge()).Wire())
    return ts.Shape()


def _cuerpos():
    giro = gp_Trsf()
    giro.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(1, 1, 0)), 0.7)
    giro.SetTranslationPart(gp_Vec(5, -3, 8))
    espejo = gp_Trsf()
    espejo.SetMirror(gp_Ax2(gp_Pnt(3, 0, 0), gp_Dir(1, 0, 0)))
    caja = BRepPrimAPI_MakeBox(gp_Pnt(-30, -30, 5), 60.0, 60.0, 35.0).Shape()
    return {
        "loft": _loft(),
        "loft_movido": _loft().Moved(TopLoc_Location(giro)),
        "loft_en_espejo": _loft().Moved(TopLoc_Location(espejo)),
        "caja_menos_loft": BRepAlgoAPI_Cut(caja, _loft()).Shape(),   # la B-spline queda invertida
    }


def _caras_bspline(forma):
    for cara, tri, loc in geo._triangulaciones(forma, 0.05, 0.3, True):
        if analisis.BRepAdaptor_Surface(cara).GetType() == GeomAbs_BSplineSurface:
            tris, idx = geo._malla_cara(cara, tri, loc)
            yield cara, tri, idx, tris


@pytest.mark.parametrize("nombre", list(_cuerpos()))
def test_normal_en_bloque_igual_a_la_exacta(nombre):
    forma = _cuerpos()[nombre]
    assert geo.es_valida(forma)
    peor, caras, invertidas = 0.0, 0, 0
    for cara, tri, idx, tris in _caras_bspline(forma):
        rapida = analisis._props_nodos(cara, tri, idx, tris, False)[0]
        exacta = analisis._props_nodos(cara, tri, idx, tris, True)[0]   # con curvatura: siempre SLProps
        usados = np.unique(idx)
        cos = np.clip((rapida[usados] * exacta[usados]).sum(1), -1.0, 1.0)
        peor = max(peor, float(np.degrees(np.arccos(cos)).max()))
        caras += 1
        invertidas += cara.Orientation() == TopAbs_REVERSED
        assert not tri.HasNormals()           # la triangulación de la cara queda intacta
    assert caras > 0
    assert peor < 0.1, f"{nombre}: {peor:.3f}°"
    if nombre == "caja_menos_loft":
        assert invertidas > 0


def test_bspline_no_recorre_los_nodos(monkeypatch):
    def prohibido(*_a, **_k):
        raise AssertionError("SLProps nodo por nodo en una B-spline")

    monkeypatch.setattr(analisis, "BRepLProp_SLProps", prohibido)
    caras = list(_caras_bspline(_loft()))
    assert caras
    for cara, tri, idx, tris in caras:
        analisis._props_nodos(cara, tri, idx, tris, False)
