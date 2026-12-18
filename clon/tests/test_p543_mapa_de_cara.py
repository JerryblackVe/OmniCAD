"""P-543 (F0 de `docs/plan_boceto_caras_curvas.md`) · `sdk.geo.mapa_de_cara` (SDK 1.78): de una hoja plana a una cara cilíndrica o
cónica y de vuelta, sin deformar las medidas."""
import math

import numpy as np
import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder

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
    with pytest.raises(nucleo.ErrorGeometria, match="cilíndricas o cónicas"):
        sdk.geo.mapa_de_cara(plana, (5, 5, 10))
    cilindro = _cara(sdk.geo.cilindro(10, 20), GeomAbs_Cylinder)
    with pytest.raises(nucleo.ErrorGeometria, match="sobre el eje"):
        sdk.geo.mapa_de_cara(cilindro, (0, 0, 5))
    with pytest.raises(nucleo.ErrorGeometria, match="vértice o sobre el eje"):
        sdk.geo.mapa_de_cara(_cara(_cono(), GeomAbs_Cone), (0, 0, 10))
