"""B-2478: un empalme que termina contra una pared donde dos caras casi coplanares dejan una astilla (milésimas de mm²)
daba «el radio no entra» con cualquier radio. El kernel lo hace bien: los únicos «cruces» son contactos entre aristas y
vértices dentro de su tolerancia."""
import math

import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_VERTEX
from OCP.TopoDS import TopoDS

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import revision
from omnicad.nucleo import solidos_modificar as sm

ALTO, AF0, AF1 = 40.0, 50.0, 80.0
CORTE = -(AF0 / 2 + 3)          # hasta donde llega el pico: ahí queda la astilla


def _poligono(puntos):
    contorno = BRepBuilderAPI_MakePolygon()
    for p in puntos:
        contorno.Add(gp_Pnt(*p))
    contorno.Close()
    return contorno.Wire()


def _solevar(a, b):
    loft = BRepOffsetAPI_ThruSections(True, True)
    loft.AddWire(_poligono(a))
    loft.AddWire(_poligono(b))
    loft.Build()
    return loft.Shape()


def _prisma(puntos, direccion):
    return geo.extruir([BRepBuilderAPI_MakeFace(_poligono(puntos)).Face()], direccion,
                       math.sqrt(sum(v * v for v in direccion)))


def _octogono(entre_caras, z):
    r = entre_caras / 2 / math.cos(math.radians(22.5))
    return [(r * math.cos(math.radians(22.5 + 45 * i)), r * math.sin(math.radians(22.5 + 45 * i)), z) for i in range(8)]


def _con_pico(entre_caras, z):
    v = _octogono(entre_caras, z)
    # 0.70711 y no 1/√2: las caras del pico quedan a décimas de micrón de las del octógono
    return [v[0], v[1], v[2], (-0.70711 * entre_caras, 0, z), v[5], v[6], v[7]]


def _jarra():
    cuerpo = _solevar(_octogono(AF0, 0), _octogono(AF1, ALTO))
    pico = _solevar(_con_pico(AF0, 0), _con_pico(AF1, ALTO))
    zb, xt = 21.0, -0.70711 * AF1
    xb = -(AF0 + (AF1 - AF0) * zb / ALTO) / 2
    pendiente = (ALTO - 2 - zb) / (xt - xb)
    lejos, cerca = -(AF1 + 18), -(AF0 / 2 - 1)
    bajo = _prisma([(lejos, -100, zb + pendiente * (lejos - xb)), (cerca, -100, zb + pendiente * (cerca - xb)),
                    (cerca, -100, -20), (lejos, -100, -20)], (0, 200, 0))
    pico = BRepAlgoAPI_Cut(pico, bajo).Shape()
    hasta = _prisma([(-AF1, -AF1, -10), (CORTE, -AF1, -10), (CORTE, AF1, -10), (-AF1, AF1, -10)], (0, 0, ALTO + 11))
    union = BRepAlgoAPI_Fuse(cuerpo, BRepAlgoAPI_Common(pico, hasta).Shape())
    union.SimplifyResult()
    return union.Shape()


def _filo_de_abajo(forma):
    """La arista recta de abajo del pico (lado y > 0): de la punta a la pared."""
    for e in sm._aristas(forma):
        p = [BRep_Tool.Pnt_s(TopoDS.Vertex(v)) for v in sm._unicos(e, TopAbs_VERTEX)]
        if len(p) != 2:
            continue
        punta, pared = sorted(p, key=lambda q: q.X())
        if abs(pared.X() - CORTE) < 1e-3 and pared.Y() > 1 and abs(punta.Y()) < 1e-3 and punta.Z() < ALTO - 1:
            return TopoDS.Edge(e)
    raise AssertionError("no está el filo")


def test_la_astilla_esta_y_la_entrada_esta_sana():
    jarra = _jarra()
    assert min(geo.area(c) for c in geo.caras(jarra)) < 0.01
    assert geo.es_valida(jarra) and revision._autointersecciones(jarra, 1)[0] == 0


@pytest.mark.parametrize("radio", [0.5, 3.0])
def test_el_filo_que_termina_en_la_astilla_se_redondea(radio):
    jarra = _jarra()
    filo = _filo_de_abajo(jarra)
    r = sm.empalme(jarra, [{"aristas": [filo], "radio": radio}])
    assert geo.es_valida(r) and len(geo.solidos(r)) == 1 and geo._aristas_defectuosas(r)[0] == 0
    assert revision._autointersecciones(r, 1)[0] > 0, "el kernel ya no deja contactos: el caso no prueba nada"
    quitado = geo.volumen(jarra) - geo.volumen(r)
    # sección de un empalme: r²·(tan(φ/2) − φ/2), con φ el ángulo entre las normales
    phi = sm._angulo_entre_caras(jarra, filo, sm._ancestros(jarra, sm.TopAbs_EDGE, sm.TopAbs_FACE))
    assert quitado == pytest.approx(radio ** 2 * (math.tan(phi / 2) - phi / 2) * geo.longitud(filo), rel=0.35)


def test_un_cruce_de_verdad_no_es_un_roce():
    cruzadas = geo.compuesto([geo.caja(20, 20, 20), geo.caja(20, 20, 20, origen=(10, 7, 5))])
    n = revision._autointersecciones(cruzadas, 50)[0]
    assert n > 0 and not sm._solo_roces(cruzadas, n)
