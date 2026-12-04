"""B-1000: acotar el lado de un polígono recién hecho achica el polígono alrededor de su centro, como Fusion. Antes, en
el inscrito el centro se corría (10 mm con un triángulo y cota 30, 179 mm con un cuadrado y cota 1000) y en el
circunscrito con una cota extrema (octógono de radio 40, lado 1) se corría 32 mm. B-1008: el triángulo inscrito de
radio 40 con lado 0,1 o 0,01 daba «inconsistente»."""
import math

import pytest

from omnicad import nativo
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones import solver as S
from omnicad.restricciones.boceto_crear import agregar_poligono

CENTRO = (10, -5)


@pytest.mark.parametrize("con_rust", [True, False])
@pytest.mark.parametrize("circunscrito, lados, cota", [
    (False, 3, 30), (False, 3, 1), (False, 3, 0.1), (False, 3, 0.01), (False, 4, 1000), (False, 6, 200), (False, 8, 200), (False, 8, 1000),
    (True, 3, 1), (True, 6, 1), (True, 8, 1), (True, 8, 1000)])
def test_b1000_acotar_el_lado_deja_el_centro_quieto(circunscrito, lados, cota, con_rust, monkeypatch):
    if con_rust and not hasattr(nativo.disponible(), "CintaBoceto"):
        pytest.skip("sin el módulo Rust")
    if not con_rust:
        monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    b = Boceto()
    ls, cid = agregar_poligono(b, CENTRO, 40, lados, 0.3, circunscrito=circunscrito)
    assert (S._Sistema(b, {})._cinta is not None) == con_rust
    r = resolver(b, {b.agregar_cota("distancia", [ls[0]], str(cota)): cota})
    assert r.ok, r.estado
    assert math.dist(b.coords(b.curvas[cid].centro), CENTRO) < 1e-3        # antes: hasta 196 mm
    for ln in ls:
        assert math.dist(*(b.coords(p) for p in b.curvas[ln].puntos())) == pytest.approx(cota, abs=1e-6)
