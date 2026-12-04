"""B-992: acotar el lado de un polígono circunscrito recién hecho a un valor muy distinto (triángulo de radio 40, lado
138,6 → cota 30) daba «inconsistente». Las tangencias e iguales repetidos con el polígono regular no coincidían al
linealizar; desde B-994 salen del sistema y la cota deja el tamaño justo."""
import math

import pytest

from omnicad import nativo
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones import solver as S
from omnicad.restricciones.boceto_crear import agregar_poligono


@pytest.mark.parametrize("con_rust", [True, False])
@pytest.mark.parametrize("lados, cota", [(3, 30), (3, 10), (3, 5), (4, 1000), (6, 200), (8, 200)])
def test_b992_cota_de_lado_no_queda_inconsistente(lados, cota, con_rust, monkeypatch):
    if con_rust and not hasattr(nativo.disponible(), "CintaBoceto"):
        pytest.skip("sin el módulo Rust")
    if not con_rust:
        monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    b = Boceto()
    ls, cid = agregar_poligono(b, (0, 0), 40, lados, 0, circunscrito=True)
    assert (S._Sistema(b, {})._cinta is not None) == con_rust
    v = {b.agregar_cota("distancia", [ls[0]], str(cota)): cota}
    r = resolver(b, v)
    assert r.ok, r.estado                                                 # antes: «inconsistente»
    assert b.curvas[cid].radio == pytest.approx(cota / 2 / math.tan(math.pi / lados), abs=1e-6)  # 8,66 con cota 30
    for ln in ls:
        assert math.dist(*(b.coords(p) for p in b.curvas[ln].puntos())) == pytest.approx(cota, abs=1e-6)
