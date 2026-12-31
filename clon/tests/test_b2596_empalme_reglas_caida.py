"""B-2596: el empalme por regla sobre aristas curvas libres hacía caer el proceso de cálculo (violación de memoria del
kernel). Se prueba antes en un proceso aparte. La pieza que lo mostró es privada y no se pudo armar una sintética que
caiga: la caída se simula."""
import pytest

from omnicad.nucleo import aislado, geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _prisma_con_spline():
    """Prisma cuya tapa tiene aristas B-spline."""
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire)
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.gp import gp_Pnt
    from OCP.OCP.collections import Array1_gp_Pnt
    puntos = [(0, 0), (10, 4), (20, -2), (30, 0)]
    arr = Array1_gp_Pnt(1, len(puntos))
    for i, (x, y) in enumerate(puntos, 1):
        arr.SetValue(i, gp_Pnt(x, y, 0))
    spline = BRepBuilderAPI_MakeEdge(GeomAPI_PointsToBSpline(arr).Curve()).Edge()
    hilo = BRepBuilderAPI_MakeWire(spline)
    for a, b in (((30, 0), (30, 20)), ((30, 20), (0, 20)), ((0, 20), (0, 0))):
        hilo.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*a, 0), gp_Pnt(*b, 0)).Edge())
    return geo.extruir([BRepBuilderAPI_MakeFace(hilo.Wire()).Face()], (0, 0, 1), 10)


def _tapa(forma):
    return [c for c in geo.caras(forma) if geo.caja_envolvente(c)[0][2] > 9.999]


def test_con_curvas_libres_sale_igual_despues_de_la_prueba(monkeypatch):
    pedidos, correr = [], aislado.correr
    monkeypatch.setattr(aislado, "correr", lambda t, *a, **k: pedidos.append(t) or correr(t, *a, **k))
    forma = _prisma_con_spline()
    resultado = sm.empalme_reglas(forma, _tapa(forma), radio=1)
    assert "probar_empalme" in pedidos
    assert geo.es_valida(resultado)
    assert 0 < geo.volumen(resultado) < geo.volumen(forma)


def test_si_el_kernel_cae_es_un_error_normal(monkeypatch):
    def cae(*a, **k):
        raise aislado.CaidaNativa("el kernel cayó")
    monkeypatch.setattr(aislado, "correr", cae)
    forma = _prisma_con_spline()
    with pytest.raises(geo.ErrorGeometria, match="El radio no entra: achicalo."):
        sm.empalme_reglas(forma, _tapa(forma), radio=1)


def test_rectas_y_circulos_no_pagan_la_prueba(monkeypatch):
    def no(*a, **k):
        raise AssertionError("no hacía falta probar")
    monkeypatch.setattr(aislado, "correr", no)
    forma = geo.caja(30, 20, 10)
    assert geo.es_valida(sm.empalme_reglas(forma, _tapa(forma), radio=1))
