"""B-991: acotar el lado de un polígono circunscrito recién hecho (centro libre) lo dejaba a metros del origen con
«OK». Como Fusion, la cota cambia el tamaño y el centro se queda donde se dibujó."""
import math

import pytest

from omnicad.restricciones import Boceto, grados_de_libertad, resolver
from omnicad.restricciones.boceto_crear import agregar_poligono


@pytest.mark.parametrize("lados", [4, 5, 6, 7, 8, 12])
def test_b991_cota_de_lado_no_mueve_el_centro(lados):
    b = Boceto()
    ls, cid = agregar_poligono(b, (10, -5), 40, lados, 0.3, circunscrito=True)
    v = {b.agregar_cota("distancia", [ls[0]], "30"): 30}
    r = resolver(b, v)
    assert r.ok
    c = b.curvas[cid]
    assert b.coords(c.centro) == pytest.approx((10, -5), abs=1e-3)       # antes: a 4–11 m
    assert c.radio == pytest.approx(15 / math.tan(math.pi / lados), abs=1e-6)     # apotema del lado 30
    for ln in ls:
        assert math.dist(*(b.coords(p) for p in b.curvas[ln].puntos())) == pytest.approx(30, abs=1e-6)
    assert grados_de_libertad(b, v) == 3                                          # traslación y giro
