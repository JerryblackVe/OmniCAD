"""B-2474: chaflán de las dos tapas de un perfil extruido con 2 splines, 1 arco y 1 línea no tangentes. El kernel no lo
termina (ni 0,8 mm) aunque la distancia entra; el respaldo pasa las caras planas a B-spline y las repone después."""
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
from OCP.GC import GC_MakeArcOfCircle
from OCP.GeomAPI import GeomAPI_Interpolate
from OCP.gp import gp_Pnt
from OCP.OCP.collections import HArray1_gp_Pnt
from OCP.TopoDS import TopoDS

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm

ANCHO = 16.0


def _p(x, z):
    return gp_Pnt(x, 0, z)


def _spline(*puntos):
    lista = HArray1_gp_Pnt(1, len(puntos))
    for i, p in enumerate(puntos, 1):
        lista.SetValue(i, _p(*p))
    curva = GeomAPI_Interpolate(lista, False, 1e-6)
    curva.Perform()
    return BRepBuilderAPI_MakeEdge(curva.Curve()).Edge()


def _asa():
    contorno = BRepBuilderAPI_MakeWire()
    for arista in (_spline((1, 3), (5, 14), (12, 36), (12, 50), (-9, 58)),
                   BRepBuilderAPI_MakeEdge(_p(-9, 58), _p(-9, 74)).Edge(),
                   _spline((-9, 74), (8, 72), (20, 61), (27, 38), (17, 14), (14, 1)),
                   BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(_p(14, 1), _p(6, -5.6), _p(1, 3)).Value()).Edge()):
        contorno.Add(arista)
    return geo.extruir([BRepBuilderAPI_MakeFace(contorno.Wire(), True).Face()], (0, 1, 0), ANCHO)


def _de_las_tapas(forma):
    aristas = []
    for e in sm._aristas(forma):
        curva = BRepAdaptor_Curve(TopoDS.Edge(e))
        y = curva.Value((curva.FirstParameter() + curva.LastParameter()) / 2).Y()
        if min(abs(y), abs(y - ANCHO)) < 1e-6:
            aristas.append(TopoDS.Edge(e))
    return aristas


def _planas(forma):
    return sum(geo.plano_de_cara(TopoDS.Face(c)) is not None for c in geo.caras(forma))


def test_el_camino_normal_no_alcanza():
    asa = _asa()
    mc = BRepFilletAPI_MakeChamfer(asa)
    for e in _de_las_tapas(asa):
        if not mc.Contour(e):
            mc.Add(0.8, e)
    mc.Build()
    assert not mc.IsDone(), "el kernel ya lo hace: el respaldo de B-2474 puede sobrar"


@pytest.mark.parametrize("d", [0.8, 2.0])
def test_chaflan_de_las_dos_tapas(d):
    asa = _asa()
    aristas = _de_las_tapas(asa)
    r = sm.chaflan(asa, [{"aristas": aristas, "distancia": d}])
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1 and geo._aristas_defectuosas(r)[0] == 0
    seccion = sum(geo.longitud(e) for e in aristas) * d * d / 2
    assert geo.volumen(asa) - geo.volumen(r) == pytest.approx(seccion, rel=0.08)
    # las planas siguen siendo planas: las que había y los dos chaflanes de la línea
    assert _planas(r) == _planas(asa) + 2


def test_distancia_que_no_entra_sigue_avisando():
    asa = _asa()
    with pytest.raises(geo.ErrorGeometria, match="muy grande"):
        sm.chaflan(asa, [{"aristas": _de_las_tapas(asa), "distancia": 12.0}])


@pytest.mark.parametrize("extra", [{"tipo": "dos_distancias", "distancia2": 1.2},
                                   {"tipo": "distancia_angulo", "angulo": 40.0}])
def test_los_otros_tipos_tambien_pasan_por_el_respaldo(extra):
    asa = _asa()
    r = sm.chaflan(asa, [{"aristas": _de_las_tapas(asa), "distancia": 0.8, **extra}])
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1 and geo._aristas_defectuosas(r)[0] == 0
    assert 0 < geo.volumen(asa) - geo.volumen(r) < 400
