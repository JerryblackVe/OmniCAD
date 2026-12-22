"""B-1781: en la banda reglada de Engrosar, la regla entre el borde original (grado 10) y el borde desfasado cúbico daba
paredes de 259 polos, y la revisión de cruces se las pagaba. Ahora el borde va aproximado a 1e-6; si así no cierra, el
exacto de siempre."""
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                BRepBuilderAPI_MakeWire)
from OCP.GeomAbs import GeomAbs_Plane
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt
from OCP.TopoDS import TopoDS

from omnicad.nucleo import engrosar_reglada as er
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import superficies as sf
from omnicad.nucleo.solidos_crear_solevacion import solevar


def _lamina_movida():
    """El lateral de la solevación círculo → rectángulo de B-1014, ya girado y corrido (Mover, un paso anterior)."""
    circulo = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(
        gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 28.7)).Edge()).Wire()
    rectangulo = BRepBuilderAPI_MakePolygon()
    for x, y in ((0, 0), (245, 0), (245, 65), (0, 65)):
        rectangulo.Add(gp_Pnt(x, y, 100))
    rectangulo.Close()
    cuerpo = solevar([BRepBuilderAPI_MakeFace(circulo).Face(), BRepBuilderAPI_MakeFace(rectangulo.Wire()).Face()])
    movido = geo.trasladar(geo.rotar(cuerpo, (0, 0, 0), (1, 1, 0), 30), (400, -20, 15))
    return sf._coser_caras([c for c in geo.caras(movido) if BRepAdaptor_Surface(c).GetType() != GeomAbs_Plane])


def _polos(solido):
    return max(BRepAdaptor_Surface(c).BSpline().NbUPoles() for c in geo.caras(solido))


def test_la_banda_de_una_lamina_movida_sale_liviana_y_con_el_mismo_volumen():
    solido = er.engrosar_banda(_lamina_movida(), 1.0)
    assert solido is not None and geo.es_valida(solido) and len(geo.solidos(solido)) == 1
    assert abs(geo.volumen_exacto(solido) - 47738.004) < 0.01
    assert _polos(solido) <= 200            # con los bordes exactos, 259


def _no_cierra(*_):
    suelta = geo.trasladar(BRepBuilderAPI_MakeEdge(gp_Pnt(0, 0, 0), gp_Pnt(1, 0, 0)).Edge(), (0, 0, 9000))
    return TopoDS.Edge(suelta)


def _revienta(*_):
    raise RuntimeError("StdFail_NotDone")


@pytest.mark.parametrize("falla", (_no_cierra, _revienta))
def test_si_el_borde_liviano_falla_se_usa_el_exacto(monkeypatch, falla):
    monkeypatch.setattr(er, "_arista_liviana", falla)
    solido = er.engrosar_banda(_lamina_movida(), 1.0)
    assert solido is not None and geo.es_valida(solido)
    assert abs(geo.volumen_exacto(solido) - 47738.004) < 0.01 and _polos(solido) == 259
