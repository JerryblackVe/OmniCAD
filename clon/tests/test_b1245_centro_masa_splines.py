"""B-1245: con splines de varios tramos, la integración de OpenCascade daba mal el volumen, el centro de masa y la
inercia aunque la forma estuviera bien (una solevación vaciada: 115 mm de error en el centro)."""
import math

import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location

from omnicad import api
from omnicad.nucleo import analisis as an
from omnicad.nucleo import curvas3d
from omnicad.nucleo import geometria as geo


def _contorno(n=24, escala=1.0):
    """Puntos de un perfil cerrado asimétrico (con estos el vaciado de la solevación sale)."""
    puntos = []
    for i in range(n):
        a = 2 * math.pi * i / n
        r = 100 * escala * (1 + 0.05 * math.sin(3 * a))
        puntos.append((r * math.cos(a) + 25 * escala * math.cos(2 * a), 0.5 * r * math.sin(a)))
    return puntos


def _por_tetraedros(forma, deflexion=0.01):
    """Volumen y centro sumando tetraedros con signo sobre una malla fina: no usa la integración de OpenCascade."""
    copia = BRepBuilderAPI_Copy(forma).Shape()
    BRepMesh_IncrementalMesh(copia, deflexion, False, 0.1, True)
    volumen, momento = 0.0, np.zeros(3)
    for cara in geo.caras(copia):
        lugar = TopLoc_Location()
        malla = BRep_Tool.Triangulation_s(cara, lugar)
        nodos = np.array([malla.Node(i).Transformed(lugar.Transformation()).Coord() for i in range(1, malla.NbNodes() + 1)])
        tris = np.array([malla.Triangle(i).Get() for i in range(1, malla.NbTriangles() + 1)]) - 1
        a, b, c = (nodos[tris[:, k]] for k in range(3))
        v = np.einsum("ij,ij->i", a, np.cross(b, c)) / 6 * (-1 if cara.Orientation() == TopAbs_REVERSED else 1)
        volumen += v.sum()
        momento += ((a + b + c) / 4 * v[:, None]).sum(0)
    return volumen, momento / volumen


def _ok(sesion, nombre, **args):
    r = api.llamar(sesion, nombre, args)
    assert r["ok"], r
    return r["result"]


def _cuerpo(sesion):
    return _ok(sesion, "get_physical_properties")["bodies"][0]


def test_b1245_solevacion_vaciada_centro_tras_mover_y_reabrir(tmp_path):
    s = api.Sesion()
    for i, (z, escala) in enumerate(((0, 1.0), (200, 0.7), (400, 1.0)), 1):
        plano = "XY"
        if z:
            plano = f"P{i}"
            _ok(s, "create_construction_plane", plane="XY", offset=z, name=plano)
        _ok(s, "create_sketch", plane=plano, name=f"S{i}")
        _ok(s, "draw_spline", points=_contorno(escala=escala), closed=True)
    _ok(s, "loft", sketches=["S1", "S2", "S3"])
    _ok(s, "shell", body="Cuerpo1", faces=[], thickness=7)
    volumen, centro = _por_tetraedros(s.cuerpo("Cuerpo1").forma)
    info = _cuerpo(s)
    assert info["center_of_mass"] == pytest.approx(centro, abs=0.1)
    assert info["volume"] == pytest.approx(volumen, rel=1e-3)

    _ok(s, "move_body", body="Cuerpo1", translate=[500, -300, 250])
    movido = _cuerpo(s)
    assert movido["center_of_mass"] == pytest.approx(centro + (500, -300, 250), abs=0.1)

    ruta = str(tmp_path / "b1245.omnicad")
    _ok(s, "save_document", path=ruta)
    otra = api.Sesion()
    _ok(otra, "open_document", path=ruta)
    assert _cuerpo(otra)["center_of_mass"] == pytest.approx(movido["center_of_mass"], abs=0.1)


@pytest.mark.parametrize("puntos", [8, 40])
def test_b1245_prisma_de_spline_contra_el_area_muestreada(puntos):
    """Sin caras «libres» (tapas planas y costado extruido): el control por malla del volumen ni se corría."""
    arista = curvas3d.arista_spline([(x, y, 0) for x, y in _contorno(puntos)], cerrada=True)
    cara = BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(arista).Wire(), True).Face()
    prisma = geo.extruir([cara], (0, 0, 1), 100)

    c = BRepAdaptor_Curve(arista)        # referencia: fórmula del polígono sobre 100 000 puntos de la curva
    p = np.array([c.Value(float(t)).Coord()[:2] for t in np.linspace(c.FirstParameter(), c.LastParameter(), 100001)])
    x, y, x1, y1 = p[:-1, 0], p[:-1, 1], p[1:, 0], p[1:, 1]
    cruz = x * y1 - x1 * y
    area = cruz.sum() / 2
    centro = np.array([((x + x1) * cruz).sum() / (6 * area), ((y + y1) * cruz).sum() / (6 * area), 50.0])
    polar = (((x * x + x * x1 + x1 * x1 + y * y + y * y1 + y1 * y1) * cruz).sum() / 12
             - area * (centro[:2] @ centro[:2]))
    volumen = abs(area) * 100

    assert geo.es_valida(prisma)
    assert geo.volumen(prisma) == pytest.approx(volumen, rel=1e-5)
    assert geo.centro_masa(prisma) == pytest.approx(centro, abs=0.01)
    assert an.centro_de_masa([prisma]) == pytest.approx(centro, abs=0.01)
    fisicas = an.propiedades_fisicas(prisma, 1.0)
    assert fisicas["centro_masa"] == pytest.approx(centro, abs=0.01)
    assert fisicas["inercia_centro"][2][2] == pytest.approx(abs(polar) * 100 * 1e-3, rel=1e-4)
