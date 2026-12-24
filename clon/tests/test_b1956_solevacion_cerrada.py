"""B-1956: la solevación cerrada es un anillo liso: sin quiebre en el primer perfil, pareja y sin retorcerse."""
import math

import numpy as np
import pytest
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeWire
from OCP.gp import gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Pln, gp_Pnt, gp_Vec

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo import superficies as sfc
from omnicad.timeline.documento import Documento
from test_solido33_solevacion import Sesion, _ok, _perfil

FUSION = 12880.53   # 4 círculos r5 a radio 30: exactamente 4100·π (Catmull-Rom entre secciones)
ANGULOS = [i * math.pi / 2 for i in range(4)]


def _circulo(a, r=5, fase=0.0):
    u, z = np.array([math.cos(a), math.sin(a), 0.0]), np.array([0.0, 0.0, 1.0])
    eje = gp_Ax2(gp_Pnt(*(30 * u)), gp_Dir(*np.cross(u, z)), gp_Dir(*(math.cos(fase) * u + math.sin(fase) * z)))
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Circ(eje, r)).Edge()).Wire()


def _cuadrado(a):
    u, hacer = np.array([math.cos(a), math.sin(a), 0.0]), BRepBuilderAPI_MakePolygon()
    for x, y in ((5, 5), (-5, 5), (-5, -5), (5, -5)):
        hacer.Add(gp_Pnt(*((30 + x) * u + np.array([0.0, 0.0, y]))))
    hacer.Close()
    return hacer.Wire()


def _anillo_parejo(forma, caras):
    assert geo.es_valida(forma)
    assert len(geo.caras(forma)) == caras
    assert np.allclose(geo.caja_envolvente(forma), [[-35, -35, -5], [35, 35, 5]], atol=0.05)


@pytest.mark.parametrize("fases", [(0, 0, 0, 0), (0, 2.0, -1.2, 3.0)])
def test_b1956_circulos_sin_quiebre(fases):
    """Con las costuras en cualquier lado sale el mismo anillo, y las dos orillas de la unión son tangentes."""
    forma = sc.solevar([_circulo(a, fase=f) for a, f in zip(ANGULOS, fases, strict=True)], cerrada=True)
    _anillo_parejo(forma, 1)
    assert geo.volumen(forma) == pytest.approx(FUSION, rel=1e-3)
    superficie = BRep_Tool.Surface_s(geo.caras(forma)[0])
    u0, u1, v0, v1 = superficie.Bounds()
    for u in np.linspace(u0, u1, 7):
        normales = []
        for v in (v0, v1):
            p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
            superficie.D1(u, v, p, du, dv)
            normales.append(du.Crossed(dv).Normalized())
        assert math.degrees(normales[0].Angle(normales[1])) < 1


def _seccion_en(forma, grados):
    """(ancho radial, alto, radio del centro) del corte de `forma` por el medio plano a `grados`."""
    a = math.radians(grados)
    u = np.array([math.cos(a), math.sin(a), 0.0])
    plano = gp_Pln(gp_Ax3(gp_Pnt(*(30 * u)), gp_Dir(-math.sin(a), math.cos(a), 0), gp_Dir(*u)))
    corte = BRepAlgoAPI_Section(forma, BRepBuilderAPI_MakeFace(plano, -12, 12, -12, 12).Face()).Shape()
    puntos = []
    for arista in geo._aristas_unicas(corte):
        curva = BRepAdaptor_Curve(arista)
        for t in np.linspace(curva.FirstParameter(), curva.LastParameter(), 721):
            p = curva.Value(t)
            puntos.append((p.X() * u[0] + p.Y() * u[1], p.Z()))
    (r0, z0), (r1, z1) = np.min(puntos, axis=0), np.max(puntos, axis=0)
    return r1 - r0, z1 - z0, (r0 + r1) / 2


@pytest.mark.parametrize(("grados", "ancho", "centro"), [(0, 10.0, 30.0), (22.5, 9.24, 27.72), (45, 8.84, 26.52)])
def test_b1956_secciones_como_fusion(grados, ancho, centro):
    medido = _seccion_en(sc.solevar([_circulo(a) for a in ANGULOS], cerrada=True), grados)
    assert medido == pytest.approx((ancho, 10.0, centro), abs=0.02)


def test_b1956_la_superficie_sigue_la_misma_ley():
    circulos = [_circulo(a) for a in ANGULOS]
    solido, superficie = sc.solevar(circulos, cerrada=True), sfc.solevar_superficie(circulos, cerrada=True)
    assert geo.area(superficie) == pytest.approx(geo.area(solido), rel=1e-6)
    assert _seccion_en(superficie, 45) == pytest.approx((8.84, 10.0, 26.52), abs=0.02)


@pytest.mark.parametrize(("version", "volumen", "area"), [(1, 15957.30, 6303.98), (2, 14372.85, 5794.29), (5, 14372.85, 5794.29)])
def test_b1956_receta_vieja_abre_igual(version, volumen, area):
    """Un diseño guardado antes de la versión 6 abre con el anillo de entonces, en sólido y en superficie."""
    for tipo, medir, esperado in (("solevacion", geo.volumen_exacto, volumen), ("sup_solevacion", geo.area, area)):
        sesion = Sesion()
        bocetos = [_ok(sesion, "sketch_from_spec", plane=plano, entities=[{"type": "circle", "center": [x, 0], "radius": 5}])
                   ["sketch"]["id"] for plano, x in (("XZ", 30), ("YZ", 30), ("XZ", -30), ("YZ", -30))]
        receta = sesion.doc.a_dict()
        receta["operaciones"].append({"tipo": tipo, "id": "anillo", "nombre": "Anillo", "params": {
            "secciones": [_perfil(sesion, b) for b in bocetos], "cerrada": True, "version_solevacion": version}})
        receta["marcador"] = len(receta["operaciones"])
        (cuerpo,) = Documento.desde_dict(receta).estado_final.cuerpos.values()
        assert medir(cuerpo.forma) == pytest.approx(esperado, rel=1e-4)


def test_b1956_cuadrados_conservan_las_esquinas():
    _anillo_parejo(sc.solevar([_cuadrado(a) for a in ANGULOS], cerrada=True), 4)


def test_b1956_los_agujeros_siguen_el_mismo_camino():
    def aro(a):
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCP.TopoDS import TopoDS
        cara = BRepBuilderAPI_MakeFace(_circulo(a), True)
        cara.Add(TopoDS.Wire(_circulo(a, 3).Reversed()))
        return cara.Face()

    forma = sc.solevar([aro(a) for a in ANGULOS], cerrada=True)
    _anillo_parejo(forma, 2)
    assert geo.volumen(forma) == pytest.approx(FUSION * (1 - 0.6**2), rel=2e-3)
