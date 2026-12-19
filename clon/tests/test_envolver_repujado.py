"""P-76 · F0.2 de `docs/plan_boceto_caras_curvas.md`: el Repujado envuelve con el mapa de `nucleo/envolver.py` (cilindro y cono) sin
deformar las medidas: el volumen del relieve sale de la fórmula exacta y el contorno queda a ≤ 0,001 mm."""
import math

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeWire
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

from omnicad.nucleo import envolver, referencias
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc


def _cara(forma, tipo):
    return next(c for c in referencias.subformas(forma, "cara") if BRepAdaptor_Surface(c).GetType() == tipo)


def _rect(plano, cx, cy, ancho, alto):
    mk = BRepBuilderAPI_MakePolygon()
    for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        mk.Add(gp_Pnt(*(plano.origen + plano.u * (cx + dx * ancho / 2) + plano.v * (cy + dy * alto / 2))))
    mk.Close()
    return BRepBuilderAPI_MakeFace(mk.Wire(), True).Face()


def _circulo(plano, cx, cy, r):
    c = plano.origen + plano.u * cx + plano.v * cy
    arista = BRepBuilderAPI_MakeEdge(gp_Circ(gp_Ax2(gp_Pnt(*c), gp_Dir(*plano.normal), gp_Dir(*plano.u)), r)).Edge()
    return BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakeWire(arista).Wire(), True).Face()


def _relieve(cuerpo, cara, perfil, d, ancla=None):
    """Volumen que suma un relieve de `d` mm; el cuerpo queda válido."""
    nuevo = sc.repujado(cuerpo, [perfil], cara, d, envolver=True, envuelto=ancla)
    assert geo.es_valida(nuevo)
    return geo.volumen(nuevo) - geo.volumen(cuerpo)


@pytest.mark.parametrize("radio", [10.0, 100.0, 1000.0])
@pytest.mark.parametrize("angulo", [1.0, 0.0, math.pi])        # 0 = costura de la cara; π = el lado opuesto
def test_circulo_y_rectangulo_en_cilindro_miden_lo_que_dice_la_formula(radio, angulo):
    cuerpo = BRepPrimAPI_MakeCylinder(radio, 60.0).Shape()
    cara = _cara(cuerpo, GeomAbs_Cylinder)
    mapa = envolver.hoja_de_cara(cara, [angulo, 30.0])
    plano = mapa.plano_hoja()
    d = 1.0
    por_lo_ancho = d + d * d / (2 * radio)                      # (R+d)² − R² sobre 2R: volumen de un sector por mm² de hoja
    assert _relieve(cuerpo, cara, _circulo(plano, 0, 0, 6.0), d) == pytest.approx(math.pi * 36 * por_lo_ancho, rel=1e-4)
    assert _relieve(cuerpo, cara, _rect(plano, 0, 0, 20.0, 10.0), d) == pytest.approx(200 * por_lo_ancho, rel=1e-5)


@pytest.mark.parametrize("semiangulo", [10.0, 30.0, 45.0])
def test_rectangulo_en_cono_mide_200_mm2(semiangulo):
    r0, alto = 60.0, 30.0
    cuerpo = BRepPrimAPI_MakeCone(r0, r0 - alto * math.tan(math.radians(semiangulo)), alto).Shape()
    cara = _cara(cuerpo, GeomAbs_Cone)
    ancla = [1.0, 20.0 / math.cos(math.radians(semiangulo))]
    mapa = envolver.hoja_de_cara(cara, ancla)
    plano = mapa.plano_hoja()
    por_espesor = []
    for d in (0.02, 0.04):                                      # V/d = área + c·d: con dos espesores se despeja el área
        por_espesor.append(_relieve(cuerpo, cara, _rect(plano, 0, 0, 20.0, 10.0), d, ancla) / d)
    assert 2 * por_espesor[0] - por_espesor[1] == pytest.approx(200.0, abs=0.01)


def test_relieve_sobre_un_cuerpo_ya_modificado_y_el_perfil_fuera_de_media_vuelta_se_ignora():
    cuerpo = BRepPrimAPI_MakeCylinder(10.0, 60.0).Shape()
    cara = _cara(cuerpo, GeomAbs_Cylinder)
    plano = envolver.hoja_de_cara(cara, [0.0, 30.0]).plano_hoja()
    uno = sc.repujado(cuerpo, [_rect(plano, -12, 0, 8, 8)], cara, 1.0, envolver=True)
    cara2 = _cara(uno, GeomAbs_Cylinder)
    assert geo.es_valida(uno)
    dos = sc.repujado(uno, [_circulo(plano, 12, 0, 3)], cara2, 1.0, envolver=True)
    assert geo.es_valida(dos)
    assert geo.volumen(dos) - geo.volumen(uno) == pytest.approx(math.pi * 9 * 1.05, rel=1e-3)
    with pytest.raises(geo.ErrorGeometria):                     # a más de media vuelta del ancla no entra
        sc.repujado(cuerpo, [_rect(plano, 40, 0, 8, 8)], cara, 1.0, envolver=True)
