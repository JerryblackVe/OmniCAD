"""P-574 · SDK 1.88: `sdk.geo.muestrear_cara` (punto, normal y derivadas de una cara libre, y si el punto cae dentro) y
`sdk.geo.compuesto` (las herramientas de UNA sola booleana)."""
import math

import numpy as np
import pytest

from omnicad import sdk
from omnicad.nucleo import geometria as g


def _cara(forma, tipo):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    return next(c for c in g.caras(forma) if BRepAdaptor_Surface(c).GetType() == tipo)


def _tipo(nombre):
    from OCP import GeomAbs
    return getattr(GeomAbs, nombre)


def test_una_cara_curva_da_punto_normal_y_derivadas():
    m = sdk.geo.muestrear_cara(_cara(g.esfera(10), _tipo("GeomAbs_Sphere")), (20, 0, 0))
    assert m["punto"] == pytest.approx((10, 0, 0), abs=1e-6) and m["normal"] == pytest.approx((1, 0, 0), abs=1e-6)
    assert m["distancia"] == pytest.approx(10) and m["dentro"] is True
    assert abs(np.dot(m["normal"], m["du"])) < 1e-6 and abs(np.dot(m["normal"], m["dv"])) < 1e-6      # tangentes
    assert sorted(m) == ["dentro", "distancia", "du", "dv", "normal", "punto", "u", "v"]


def test_dentro_dice_si_la_proyeccion_cae_en_la_cara_recortada():
    cara = _cara(g.cilindro(5, 10), _tipo("GeomAbs_Cylinder"))                 # de z = 0 a z = 10
    dentro, fuera = sdk.geo.muestrear_cara(cara, (20, 0, 5)), sdk.geo.muestrear_cara(cara, (20, 0, 50))
    assert dentro["dentro"] is True and dentro["punto"] == pytest.approx((5, 0, 5), abs=1e-6)
    assert fuera["dentro"] is False and fuera["punto"][2] == pytest.approx(50)    # sigue la superficie entera, no la cara


def test_la_normal_sale_del_material_tambien_en_una_cara_dada_vuelta():
    placa = g.booleano(g.caja(40, 40, 10, (-20, -20, 0)), g.cilindro(5, 10), "cortar")
    cara = _cara(placa, _tipo("GeomAbs_Cylinder"))                              # la pared del agujero
    m = sdk.geo.muestrear_cara(cara, (1, 0, 5))                                  # desde el aire del agujero: el material está afuera
    assert m["punto"][2] == pytest.approx(5) and math.hypot(*m["punto"][:2]) == pytest.approx(5)
    assert np.dot(m["normal"], m["punto"]) < 0 and m["dentro"] is True           # apunta al eje, hacia el aire


def test_una_cara_plana_tambien_se_muestrea():
    cara = next(c for c in g.caras(g.caja(10, 10, 10)) if abs(g.centro_masa(c, superficie=True)[2] - 10) < 1e-6)
    m = sdk.geo.muestrear_cara(cara, (5, 5, 30))
    assert m["normal"] == pytest.approx((0, 0, 1), abs=1e-6) and m["punto"] == pytest.approx((5, 5, 10), abs=1e-6)


@pytest.mark.parametrize("punto, falta", [((float("nan"), 0, 0), "3 números"), ((1, 2), "3 números"), ("abc", "3 números"),
                                           ((1e9, 0, 0), "3 números"), ((0, 0, 10), "polo")])
def test_un_punto_o_una_cara_que_no_sirve_dice_que_corregir(punto, falta):
    esfera = _cara(g.esfera(10), _tipo("GeomAbs_Sphere"))
    with pytest.raises(g.ErrorGeometria, match=falta):
        sdk.geo.muestrear_cara(esfera, punto)


def test_un_punto_sobre_el_eje_no_tiene_cara_mas_cercana_y_lo_dice():
    cara = _cara(g.cilindro(5, 10), _tipo("GeomAbs_Cylinder"))
    with pytest.raises(g.ErrorGeometria, match="eje"):
        sdk.geo.muestrear_cara(cara, (0, 0, 5))


def test_el_compuesto_de_herramientas_hace_una_sola_booleana():
    base = g.caja(30, 10, 10)
    tornillos = [g.cilindro(2, 10, (5, 5, 0)), g.cilindro(2, 10, (15, 5, 0)), g.cilindro(2, 10, (25, 5, 0))]
    una_vez = g.booleano(base, sdk.geo.compuesto(tornillos), "cortar")
    assert g.es_valida(una_vez) and g.volumen(una_vez) == pytest.approx(3000 - 3 * math.pi * 4 * 10, rel=1e-6)
    assert len(g.caras(una_vez)) == len(g.caras(base)) + 3
