"""B-1965 a B-1967: la solevación con rieles conserva las esquinas y los lados del perfil, y da el volumen de Fusion."""
import math

import numpy as np
import pytest
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Intersection
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm


def _polar(r, grados, z=0.0):
    return (r * math.cos(math.radians(grados)), r * math.sin(math.radians(grados)), z)


def _lados(puntos):
    return [{"type": "line", "start": list(a[:2]), "end": list(b[:2])}
            for a, b in zip(puntos, puntos[1:] + puntos[:1], strict=True)]


def _circulo(r):
    return [{"type": "circle", "center": [0, 0], "radius": r}]


class Pieza:
    def __init__(self):
        self.s, self.n = api.Sesion(), 0

    def L(self, nombre, **a):
        r = api.llamar(self.s, nombre, a)
        assert r["ok"], (nombre, r)
        return r["result"]

    def boceto(self, entidades, z=0, plano="XY"):
        self.n += 1
        if z:
            self.L("create_construction_plane", plane=plano, offset=z, name=f"P{self.n}")
            plano = f"P{self.n}"
        self.L("sketch_from_spec", plane=plano, name=f"S{self.n}", entities=entidades)
        return f"S{self.n}"

    def riel(self, *puntos):
        self.n += 1
        nombre = f"G{self.n}"
        self.L("create_sketch", plane="XY", name=nombre)
        self.L("draw_spline_3d", sketch=nombre, points=[list(map(float, p)) for p in puntos])
        return {"sketch": nombre, "curve": next(iter(self.s.doc.estado_final.bocetos[self.s.paso(nombre).id].boceto.geo3d["curvas"]))}

    def solevar(self, bocetos, rieles, **a):
        self.L("loft", sketches=bocetos, rails=rieles, **a)
        forma = list(self.s.doc.estado_final.cuerpos.values())[-1].forma
        assert geo.es_valida(forma)
        return forma


def _lejos(forma, puntos):
    return max(BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex(), forma).Value() for p in puntos)


ESTRELLA = [_polar(20 if i % 2 == 0 else 9, 36 * i) for i in range(10)]
CUADRADO = [(10, 10, 0), (-10, 10, 0), (-10, -10, 0), (10, -10, 0)]


def test_b1965_estrella_a_circulo_con_un_riel():
    """El círculo se parte donde la estrella tiene esquinas, como Fusion: 10 caras y 2 tapas, sin redondear nada."""
    d = Pieza()
    forma = d.solevar([d.boceto(_lados(ESTRELLA)), d.boceto(_circulo(12), 40)], [d.riel((20, 0, 0), (19, 0, 20), (12, 0, 40))])
    assert len(geo.caras(forma)) == 12
    assert geo.volumen(forma) == pytest.approx(20199.9, rel=0.01)
    medios = [tuple(np.add(a, np.subtract(b, a) * 0.5)) for a, b in zip(ESTRELLA, ESTRELLA[1:] + ESTRELLA[:1], strict=True)]
    assert _lejos(forma, ESTRELLA + medios) < 0.02


def test_b1965_las_dos_esquinas_de_un_casco():
    """Spline y recta: la esquina del medio se perdía porque la spline se medía corta."""
    d, bocetos = Pieza(), []
    for x, w in ((0, 12), (30, 16), (60, 10)):
        puntos = [[-w, 10], [-w * 0.7, 0], [0, -8], [w * 0.7, 0], [w, 10]]
        bocetos.append(d.boceto([{"type": "spline", "points": puntos}, {"type": "line", "start": [-w, 10], "end": [w, 10]}], x, "YZ"))
    forma = d.solevar(bocetos, [d.riel((0, 0, -8), (30, 0, -8), (60, 0, -8))])
    assert _lejos(forma, [(30, 16, 10), (30, -16, 10), (30, 0, -8)]) < 0.02


def test_b1966_b1967_cuadrado_a_circulo_con_4_rieles():
    d = Pieza()
    rieles = []
    for x, y, _z in CUADRADO:
        g, r0 = math.degrees(math.atan2(y, x)), math.hypot(x, y)
        rieles.append(d.riel(_polar(r0, g), _polar((r0 + 8) / 2 + 2, g, 20), _polar(8, g, 40)))
    forma = d.solevar([d.boceto(_lados(CUADRADO)), d.boceto(_circulo(8), 40)], rieles)
    assert geo.volumen(forma) == pytest.approx(15208.7, rel=0.01)


@pytest.mark.parametrize(("n", "pared"), [(1, 3365.1), (4, 3678.6)])
def test_b1966_unido_con_rieles_se_vacia(n, pared):
    """Con 1 riel la pared entra de un lado de la unión y sale del otro: el kernel no puede y se vacía por partes."""
    d = Pieza()
    d.L("create_box", length=20, width=20, height=10)
    rieles = []
    for x, y, _z in CUADRADO[:n]:
        g, r0 = math.degrees(math.atan2(y, x)), math.hypot(x, y)
        rieles.append(d.riel(_polar(r0, g, 10), _polar((r0 + 8) / 2 + 2, g, 30), _polar(8, g, 50)))
    d.L("loft", sections=[">Z", {"sketch": d.boceto(_circulo(8), 50), "profile": 0}], operation="join", body="Cuerpo1", rails=rieles)
    maciza = list(d.s.doc.estado_final.cuerpos.values())[0].forma
    d.L("shell", body="Cuerpo1", faces="<Z", thickness=1)
    forma = list(d.s.doc.estado_final.cuerpos.values())[0].forma
    assert geo.es_valida(forma) and len(geo.solidos(forma)) == 1
    assert geo.volumen(forma) == pytest.approx(pared, rel=0.01)
    piel = geo.compuesto([c for c in geo.caras(maciza) if geo.caja_envolvente(c)[1][2] > 1e-3])      # sin la cara quitada
    huecas = [x for c in geo.caras(forma) if (x := BRepExtrema_DistShapeShape(c, piel).Value()) > 0.5]
    assert huecas and min(huecas) > 0.96


def _caja_con_prisma(corrido):
    """Caja con un prisma inclinado encima: en dos esquinas de la unión un lado entra y otro sale."""
    def cuadrado(dx, z):
        p = BRepBuilderAPI_MakePolygon()
        for x, y, _z in CUADRADO:
            p.Add(gp_Pnt(x + dx, y + dx, z))
        p.Close()
        return p.Wire()

    prisma = BRepOffsetAPI_ThruSections(True, True)
    prisma.AddWire(cuadrado(0, 10))
    prisma.AddWire(cuadrado(corrido, 50))
    prisma.Build()
    return geo.booleano(BRepPrimAPI_MakeBox(gp_Pnt(-10, -10, 0), 20, 20, 10).Shape(), prisma.Shape(), "unir")


def _por_partes(forma):
    abajo = min(geo.caras(forma), key=lambda c: geo.caja_envolvente(c)[1][2])
    return sm._cascara_por_partes(forma, [abajo], -1.0, GeomAbs_Intersection)


@pytest.mark.parametrize("corrido", [2, 20])
def test_b1966_por_partes_solo_con_union_suave(corrido):
    """Con la unión a 3° la pared queda de 1 mm; a 27° adelgazaría demasiado y no se hace."""
    forma = _caja_con_prisma(corrido)
    hueca = _por_partes(forma)
    if corrido == 20:
        assert hueca is None
        return
    assert geo.es_valida(hueca) and len(geo.solidos(hueca)) == 1
    ancho = 20 - 2 / math.cos(math.atan(corrido / 40))
    assert geo.volumen(forma) - geo.volumen(hueca) == pytest.approx(18 * 18 * 10 + ancho * ancho * 39, rel=0.001)


def test_b1966_por_partes_no_deja_la_pared_fina():
    """Un agujero que pasa 0,5 mm por debajo del corte: la parte de arriba no lo ve y la pared quedaba de 0,5 mm."""
    agujero = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-15, 0, 7.5), gp_Dir(1, 0, 0)), 2, 30).Shape()
    assert _por_partes(geo.booleano(_caja_con_prisma(2), agujero, "cortar")) is None


@pytest.mark.parametrize(("r1", "r2", "guias", "volumen"), [
    (10, 6, [[(10, 0, 0), (20, 0, 15), (6, 0, 40)], [(-10, 0, 0), (-7, 0, 25), (-6, 0, 40)]], 11886.7),
    (10, 10, [[_polar(10, 120 * i), _polar(m, 120 * i, 20), _polar(10, 120 * i, 40)] for i, m in enumerate((16, 8, 12))], 15229.5),
])
def test_b1967_rieles_desparejos_como_fusion(r1, r2, guias, volumen):
    d = Pieza()
    forma = d.solevar([d.boceto(_circulo(r1)), d.boceto(_circulo(r2), 40)], [d.riel(*g) for g in guias])
    assert geo.volumen(forma) == pytest.approx(volumen, rel=0.01)


def test_dos_rieles_iguales_no_rompen():
    d = Pieza()
    guia = [(10, 0, 0), (13, 0, 20), (10, 0, 40)]
    d.solevar([d.boceto(_circulo(10)), d.boceto(_circulo(10), 40)], [d.riel(*guia), d.riel(*guia)])
