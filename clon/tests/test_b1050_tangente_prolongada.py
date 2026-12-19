"""B-1050: un círculo que ya es tangente a la PROLONGACIÓN de las líneas de un polígono (cuadrado de ±10 y círculo r10 en
(20, 0), tangente a y = ±10 y x = 10) decía «la geometría colapsa» al resolver: el contacto de la tangente línea–círculo
se acota al tramo (B-650) y su pie cae fuera. Si la recta ya es tangente, vale esa tangencia y nada se mueve."""
import math

import pytest

from omnicad import nativo
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones import solver as S
from omnicad.restricciones.boceto_crear import agregar_poligono


def _cuadrado_con_circulo():
    b = Boceto()
    ls, _ = agregar_poligono(b, (0, 0), 10, 4, math.pi / 4, circunscrito=True)
    c = b.agregar_circulo((20, 0), 10)
    for ln in (ls[0], ls[2], ls[3]):                  # y = 10, y = -10, x = 10
        b.agregar_restriccion("tangente", [ln, c])
    return b, ls, c


@pytest.mark.parametrize("con_rust", [True, False])
def test_b1050_circulo_tangente_a_los_lados_prolongados_se_resuelve_quieto(con_rust, monkeypatch):
    if con_rust and not hasattr(nativo.disponible(), "CintaBoceto"):
        pytest.skip("sin el módulo Rust")
    if not con_rust:
        monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    b, ls, c = _cuadrado_con_circulo()
    assert (S._Sistema(b, {})._cinta is not None) == con_rust
    antes = {p: b.coords(p) for p in b.puntos}
    r = resolver(b, {})
    assert r.ok, r.mensaje
    assert b.curvas[c].radio == pytest.approx(10, abs=1e-6)
    assert b.coords(b.curvas[c].centro) == pytest.approx((20, 0), abs=1e-6)
    for p, q in antes.items():
        assert b.coords(p) == pytest.approx(q, abs=1e-6)


def test_b1050_con_el_pie_dentro_del_tramo_sigue_acotado_al_tramo():
    # B-650: círculo tangente a un lado desde arriba, con el contacto dentro del segmento: no cambia
    b = Boceto()
    ln = b.agregar_linea((-10, 0), (10, 0))
    c = b.agregar_circulo((0, 10), 10)
    b.agregar_restriccion("tangente", [ln, c])
    assert resolver(b, {}).ok
    assert b.curvas[c].radio == pytest.approx(10, abs=1e-6)
