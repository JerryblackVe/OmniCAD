# -*- coding: utf-8 -*-
"""B-973: Cara de desfase de un agujero o un perno (cilindro entre dos tapas planas) va por la vía directa: cambia el
radio del cilindro y de sus dos círculos (~20 ms en una placa de 41 cuerpos, antes 17 s y fallaba). Si otra forma del
cuerpo queda en la franja que barre el radio, sigue el camino de siempre (regla de B-453)."""
import math

import pytest
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder

from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_modificar as sm

ALTO = 8


def _placa_con_agujeros(*centros, r=2.5):
    forma = geo.caja(40, 40, ALTO, (-20, -20, 0))
    for x, y in centros:
        forma = geo.booleano(forma, geo.cilindro(r, ALTO, (x, y, ALTO), (0, 0, -1)), "cortar")     # taladrado desde arriba
    return forma


def _cilindricas(forma, x, y):
    return [c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder
            and math.dist(geo.centro_masa(c, True)[:2], (x, y)) < 2]


@pytest.mark.parametrize("d, r2", [(-0.05, 2.55), (0.3, 2.2), (-1, 3.5)])
def test_agujero_de_un_cuerpo_ya_desfasado(d, r2):
    forma = _placa_con_agujeros((5, 5))
    arriba = [c for c in geo.caras(forma) if geo.centro_masa(c, True)[2] > ALTO - 1e-6]
    forma = sm.desfasar_caras(forma, arriba, 2)            # paso anterior: la placa sube 2 y el agujero la sigue
    alto = ALTO + 2
    v0 = geo.volumen_exacto(forma)
    assert v0 == pytest.approx(40 * 40 * alto - math.pi * 2.5 ** 2 * alto, rel=1e-6)
    caras = _cilindricas(forma, 5, 5)
    assert sm._cilindro_directo(forma, caras, d) is not None            # la vía directa, no el kernel
    r = sm.desfasar_caras(forma, caras, d)
    assert geo.es_valida(r)
    assert geo.volumen_exacto(r) - v0 == pytest.approx(-math.pi * (r2 ** 2 - 2.5 ** 2) * alto, rel=1e-6)
    assert geo.volumen_exacto(forma) == pytest.approx(v0, rel=1e-9)        # la forma de entrada no cambia


def test_perno_crece_y_se_achica():
    placa = geo.caja(40, 40, 4, (-20, -20, 0))
    forma = geo.booleano(placa, geo.cilindro(3, 10, (0, 0, 4)), "unir")
    v0 = geo.volumen_exacto(forma)
    caras = _cilindricas(forma, 0, 0)
    for d, r2 in ((0.5, 3.5), (-1, 2)):
        assert sm._cilindro_directo(forma, caras, d) is not None
        r = sm.desfasar_caras(forma, caras, d)
        assert geo.es_valida(r)
        assert geo.volumen_exacto(r) - v0 == pytest.approx(math.pi * (r2 ** 2 - 9) * 10, rel=1e-6)


def test_agujero_que_llega_a_otro_sigue_el_camino_de_siempre():
    forma = _placa_con_agujeros((0, 0), (6, 0))             # 1 mm de pared entre los dos
    v0 = geo.volumen_exacto(forma)
    caras = _cilindricas(forma, 0, 0)
    assert sm._cilindro_directo(forma, caras, -1) is None             # el radio nuevo (3,5) corta el otro agujero
    r = sm.desfasar_caras(forma, caras, -1)
    anillo = math.pi * (3.5 ** 2 - 2.5 ** 2) * ALTO
    assert geo.es_valida(r) and v0 - anillo < geo.volumen_exacto(r) < v0


def test_contorno_de_un_agujero_redondo_no_sale_al_reves():
    """El círculo de una sola arista no cambia al invertir su alambre: el tercer intento usa la distancia contraria."""
    forma = _placa_con_agujeros((5, 5))
    r = sm._desfase_por_contorno(forma, _cilindricas(forma, 5, 5), -0.05)
    assert r is not None and geo.es_valida(r)
    assert geo.volumen_exacto(r) - geo.volumen_exacto(forma) == pytest.approx(
        -math.pi * (2.55 ** 2 - 2.5 ** 2) * ALTO, rel=1e-6)
