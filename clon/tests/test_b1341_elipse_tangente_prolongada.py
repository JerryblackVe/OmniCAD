"""B-1341 (gemelo de B-1050): una elipse que ya es tangente a la PROLONGACIÓN de dos lados de un cuadrado (y = 10 y
x = 10, con el contacto fuera de cada tramo) decía «Revisá las últimas restricciones» y movía todo 20 mm al resolver:
el contacto de la tangente línea–elipse se acota al tramo (B-669). Si la recta ya es tangente, vale esa tangencia."""
import math

import pytest

from omnicad import nativo
from omnicad.restricciones import Boceto, resolver
from omnicad.restricciones import solver as S
from omnicad.restricciones.boceto_crear import agregar_poligono


@pytest.mark.parametrize("con_rust", [True, False])
def test_b1341_elipse_tangente_a_los_lados_prolongados_se_resuelve_quieta(con_rust, monkeypatch):
    if con_rust and not hasattr(nativo.disponible(), "CintaBoceto"):
        pytest.skip("sin el módulo Rust")
    if not con_rust:
        monkeypatch.setenv("OMNICAD_SIN_RUST", "1")
    b = Boceto()
    ls, _ = agregar_poligono(b, (0, 0), 10, 4, math.pi / 4, circunscrito=True)
    e = b.agregar_elipse((22, 21), (34, 21), 11)          # a = 12, b = 11: toca y = 10 en (22, 10) y x = 10 en (10, 21)
    for ln in (ls[0], ls[3]):
        b.agregar_restriccion("tangente", [ln, e])
    assert (S._Sistema(b, {})._cinta is not None) == con_rust
    antes = {p: b.coords(p) for p in b.puntos}
    r = resolver(b, {})
    assert r.ok, r.mensaje
    for p, q in antes.items():
        assert b.coords(p) == pytest.approx(q, abs=1e-6)


def test_b1341_con_el_contacto_dentro_del_tramo_sigue_acotado_al_tramo():
    # B-669: elipse tangente a un lado con el contacto dentro del segmento: no cambia
    b = Boceto()
    ln = b.agregar_linea((-10, 0), (10, 0))
    e = b.agregar_elipse((0, 10), (12, 10), 10)
    b.agregar_restriccion("tangente", [ln, e])
    assert resolver(b, {}).ok
    assert b.curvas[e].radio_menor == pytest.approx(10, abs=1e-6)
