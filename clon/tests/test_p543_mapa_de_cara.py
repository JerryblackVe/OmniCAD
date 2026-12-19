"""P-543 (F0 de `docs/plan_boceto_caras_curvas.md`) · `sdk.geo.mapa_de_cara` (SDK 1.78): de una hoja plana a una cara cilíndrica o
cónica y de vuelta, sin deformar las medidas."""
import math

import numpy as np
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane

from omnicad import sdk
from omnicad.nucleo import geometria as nucleo, referencias


def _cara(forma, tipo):
    return next(c for c in referencias.subformas(forma, "cara") if BRepAdaptor_Surface(c).GetType() == tipo)


def _largo(puntos):
    return float(np.linalg.norm(np.diff(puntos, axis=0), axis=1).sum())


def _cono():
    return BRepPrimAPI_MakeCone(20.0, 8.0, 30.0).Shape()           # eje Z, de R=20 abajo a R=8 arriba


@pytest.mark.parametrize("radio", [10.0, 100.0, 1000.0])
def test_cilindro_conserva_los_largos_y_va_y_vuelve(radio):
    assert sdk.ofrece("geo_mapa_de_cara")
    cara = _cara(sdk.geo.cilindro(radio, 50, (0, 0, 0)), GeomAbs_Cylinder)
    ancla = (radio * math.cos(1.0), radio * math.sin(1.0), 20.0)
    mapa = sdk.geo.mapa_de_cara(cara, ancla)
    assert mapa.tipo == "cilindro" and mapa.a_cara((0, 0)) == pytest.approx(ancla, abs=1e-9)
    recta = np.linspace((0, 0), (25, 10), 5000)                    # recta de la hoja: 26,926 mm
    sobre = mapa.a_cara(recta)
    assert _largo(sobre) == pytest.approx(math.hypot(25, 10), abs=1e-3)
    assert np.allclose(np.linalg.norm(sobre[:, :2], axis=1), radio, atol=1e-9)        # todo queda en la cara
    p = np.array([[0, 0], [-7.5, 3], [12, -9], [0.9 * mapa.limite_x * 0.5, 4]])
    assert np.abs(mapa.a_hoja(mapa.a_cara(p)) - p).max() < 1e-9
    assert mapa.limite_x == pytest.approx(math.pi * radio)
    assert mapa.distorsion([(0, 0), (7, 3)]) == pytest.approx([1.0, 1.0], abs=1e-6)       # el cilindro no estira


def test_cono_conserva_los_largos_y_va_y_vuelve():
    cara = _cara(_cono(), GeomAbs_Cone)
    alfa = math.atan2(12, 30)
    z = 12.0
    r = 20 - 12 * z / 30
    ancla = (r * math.cos(0.4), r * math.sin(0.4), z)
    mapa = sdk.geo.mapa_de_cara(cara, ancla)
    assert mapa.tipo == "cono" and mapa.a_cara((0, 0)) == pytest.approx(ancla, abs=1e-9)
    sobre = mapa.a_cara(np.linspace((0, 0), (25, 8), 8000))
    assert _largo(sobre) == pytest.approx(math.hypot(25, 8), abs=1e-3)
    en_cono = np.hypot(sobre[:, 0], sobre[:, 1]) - (20 - 12 * sobre[:, 2] / 30)
    assert np.abs(en_cono).max() < 1e-9                              # los puntos caen sobre la superficie del cono
    p = np.array([[0, 0], [-6, 5], [10, -4], [3, 12]])
    assert np.abs(mapa.a_hoja(mapa.a_cara(p)) - p).max() < 1e-9
    assert mapa.limite_x == pytest.approx(math.pi * math.sin(alfa) * (50 - z) / math.cos(alfa))      # el vértice está en z = 50


def test_cara_que_no_es_cilindro_ni_cono_y_ancla_sobre_el_eje_dan_error_claro():
    plana = referencias.subformas(sdk.geo.caja(10, 10, 10), "cara")[0]
    with pytest.raises(nucleo.ErrorGeometria, match="curvas"):
        sdk.geo.mapa_de_cara(plana, (5, 5, 10))
    cilindro = _cara(sdk.geo.cilindro(10, 20), GeomAbs_Cylinder)
    with pytest.raises(nucleo.ErrorGeometria, match="sobre el eje"):
        sdk.geo.mapa_de_cara(cilindro, (0, 0, 5))
    with pytest.raises(nucleo.ErrorGeometria, match="vértice o sobre el eje"):
        sdk.geo.mapa_de_cara(_cara(_cono(), GeomAbs_Cone), (0, 0, 10))


# ---- F4: esfera y forma libre (no se desarrollan sin deformar) -------------------------------------------------------------

def _esfera(radio=20.0):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    return BRepPrimAPI_MakeSphere(radio).Shape()


def _toro():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeTorus
    return BRepPrimAPI_MakeTorus(30.0, 8.0).Shape()


def test_esfera_conserva_lo_medido_desde_el_ancla_y_va_y_vuelve():
    cara = next(iter(referencias.subformas(_esfera(), "cara")))
    ancla = 20 * np.array([math.cos(0.5) * math.cos(0.3), math.cos(0.5) * math.sin(0.3), math.sin(0.5)])
    assert sdk.ofrece("geo_mapa_de_cara_curva")
    mapa = sdk.geo.mapa_de_cara(cara, ancla * 1.7)                   # un punto cualquiera sobre la misma semirrecta: la esfera lo corrige
    assert mapa.tipo == "esfera" and mapa.a_cara((0, 0)) == pytest.approx(ancla, abs=1e-9)
    assert mapa.limite_x == pytest.approx(math.pi * 20)
    for angulo in (0.0, 1.0, 2.5, -2.0):                             # rectas por el origen de la hoja: largo exacto (círculo máximo)
        fin = 40 * np.array([math.cos(angulo), math.sin(angulo)])
        sobre = mapa.a_cara(np.linspace((0, 0), fin, 4000))
        assert _largo(sobre) == pytest.approx(40, abs=1e-3)
        assert np.allclose(np.linalg.norm(sobre, axis=1), 20, atol=1e-9)            # todo queda en la esfera
    p = np.array([[0, 0], [-7.5, 3], [12, -9], [30, 25], [0, 58]])
    assert np.abs(mapa.a_hoja(mapa.a_cara(p)) - p).max() < 1e-9
    assert np.isnan(mapa.a_cara((55, 40))).all()                      # pasa del polo opuesto (π·R = 62,8)
    d = mapa.distorsion([(0, 0), (10, 0), (30, 0)])
    assert d[0] == pytest.approx(1.0, abs=1e-6) and 1.0 < d[1] < d[2]      # sin estirar en el ancla; más lejos, más


def test_esfera_cuadrado_chico_casi_no_se_estira_y_ancla_en_el_centro_da_error():
    cara = next(iter(referencias.subformas(_esfera(), "cara")))
    mapa = sdk.geo.mapa_de_cara(cara, (0, 0, 20))
    lado = mapa.a_cara([(-5, -5), (5, -5), (5, 5), (-5, 5)])         # un cuadrado de 10 × 10 sobre R = 20
    arista = np.linalg.norm(lado[1] - lado[0])
    assert arista == pytest.approx(10, rel=0.05) and arista < 10      # los lados que no pasan por el ancla se acortan un poco
    assert mapa.distorsion((5, 5)) < 1.06
    with pytest.raises(nucleo.ErrorGeometria, match="centro de la esfera"):
        sdk.geo.mapa_de_cara(cara, (0, 0, 0))


def test_forma_libre_proyecta_por_la_normal_y_va_y_vuelve():
    toro = _toro()
    cara = next(iter(referencias.subformas(toro, "cara")))
    ancla = (38.0, 0.0, 0.0)                                          # el borde exterior del toro (R mayor 30 + r 8)
    mapa = sdk.geo.mapa_de_cara(cara, ancla)
    assert mapa.tipo == "forma" and mapa.a_cara((0, 0)) == pytest.approx(ancla, abs=1e-6)
    assert np.allclose(mapa.normal, (1, 0, 0), atol=1e-6)
    p = np.array([[0, 0], [3, 4], [-6, 2], [5, -5]])
    sobre = mapa.a_cara(p)
    assert np.isfinite(sobre).all()
    dist_tubo = np.hypot(np.hypot(sobre[:, 0], sobre[:, 1]) - 30, sobre[:, 2])
    assert np.allclose(dist_tubo, 8, atol=1e-6)                       # todos caen sobre el toro
    assert np.abs(mapa.a_hoja(sobre) - p).max() < 1e-6                # la proyección ortogonal los trae de vuelta
    assert mapa.distorsion((0, 0)) == pytest.approx(1.0, abs=1e-3)
    assert mapa.distorsion((6, 0)) > 1.0                              # la cara se inclina: la hoja la acorta
    assert np.isnan(mapa.a_cara((40, 0))).all()                       # más allá del borde del tubo la recta no toca la cara


def test_forma_libre_respeta_el_borde_de_la_cara_y_la_plana_sigue_dando_error():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    casquete = BRepPrimAPI_MakeSphere(20.0, 0.0, math.radians(50)).Shape()      # esfera de 0 a 50° de latitud norte
    cara = next(c for c in referencias.subformas(casquete, "cara") if BRepAdaptor_Surface(c).GetType() != GeomAbs_Plane)
    assert sdk.geo.mapa_de_cara(cara, (0, 0, 20)).tipo == "esfera"
    with pytest.raises(nucleo.ErrorGeometria, match="plana"):
        sdk.geo.mapa_de_cara(referencias.subformas(sdk.geo.caja(10, 10, 10), "cara")[0], (5, 5, 10))


def test_forma_libre_con_el_ancla_sobre_la_parte_que_el_recorte_saco_y_anclas_hostiles():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeTorus
    cuarto = BRepPrimAPI_MakeTorus(30.0, 8.0, math.pi / 2).Shape()         # solo el cuarto de vuelta de x, y > 0
    cara = next(c for c in referencias.subformas(cuarto, "cara") if BRepAdaptor_Surface(c).GetType() != GeomAbs_Plane)
    mapa = sdk.geo.mapa_de_cara(cara, (-38.0, 0.0, 0.0))                 # el ancla cae donde no hay toro: se corre al borde de la cara
    assert np.isfinite(mapa.a_cara((0, 0))).all()
    cilindro = _cara(sdk.geo.cilindro(10, 20), GeomAbs_Cylinder)
    for malo in ((float("nan"), 0, 5), (1e300, 0, 5), (10, 0), "xyz"):
        with pytest.raises(nucleo.ErrorGeometria, match="3 números"):
            sdk.geo.mapa_de_cara(cilindro, malo)
