"""R5: la geometría de splines con Rust (`bspline_evaluar`, `bspline_puntos`, `bspline_mas_cercano`) da lo mismo, bit a bit, que el Python
de `boceto_geometria.py`, y sin módulo (o con una spline que Rust rechaza) sigue el camino de Python."""
import random

import pytest

from omnicad import nativo
from omnicad.restricciones import boceto_geometria as g

pytestmark = pytest.mark.skipif(nativo.disponible() is None
                                or not hasattr(nativo.disponible(), "bspline_mas_cercano"),
                                reason="sin el módulo Rust")


def _splines(n):
    azar = random.Random(7)
    for caso in range(n):
        grado = azar.choice([2, 3, 5])
        k = azar.randint(grado + 1, 12)
        polos = [(azar.uniform(-50, 50), azar.uniform(-50, 50)) for _ in range(k)]
        nudos = [0.0] * (grado + 1) + sorted(azar.uniform(0, 1) for _ in range(k - grado - 1)) + [1.0] * (grado + 1)
        pesos = [azar.uniform(0.5, 2) for _ in range(k)] if caso % 3 == 0 else None
        yield ("spline", None, polos, nudos, grado, pesos), (azar.uniform(-60, 60), azar.uniform(-60, 60))


def _todo(prim, q):
    _, polos, nudos, grado, pesos = prim[1:]
    evaluadas = [g.evaluar_bspline(polos, nudos, grado, pesos, t, d) for t in (-0.1, 0.0, q[0] / 100 + 0.5, 1.0, 1.1)
                 for d in (0, 1, 2)]
    return g.mas_cercano(prim, q), g.puntos_primitiva(prim, 64), g._muestras(prim), g.intersecciones(
        prim, ("linea", None, (-60.0, q[1]), (60.0, q[1]))), g.pie_normal(prim, q), evaluadas


def test_igual_que_python_bit_a_bit(monkeypatch):
    for prim, q in _splines(200):
        con = _todo(prim, q)
        with monkeypatch.context() as m:
            m.setenv("OMNICAD_SIN_RUST", "1")
            assert _todo(prim, q) == con, prim


def test_spline_que_rust_rechaza_va_por_python():
    # Nudos de menos: Rust la rechaza y `_con_rust` devuelve None; Python evalúa lo que pueda, como antes.
    prim = ("spline", None, [(0.0, 0.0), (5.0, 5.0), (10.0, 0.0)], [0.0, 0.0, 1.0, 1.0], 1, None)
    assert g._con_rust(prim, "bspline_puntos", [0.5]) is None
    assert g.mas_cercano(prim, (5.0, 1.0))[1] >= 0.0
    # Menos polos que grado + 1 (2 polos, cúbica): Rust se pasaba de rango y el pánico tiraba la app; ahora va por Python.
    corta = ("spline", None, [(0.0, 0.0), (10.0, 0.0)], [0.0] * 3 + [1.0] * 3, 3, None)
    assert g._con_rust(corta, "bspline_mas_cercano", [0.0, 1.0], 5.0, 1.0) is None
    assert g.mas_cercano(corta, (5.0, 1.0))[1] == pytest.approx(1.0)
    assert g.evaluar_bspline(corta[2], corta[3], 3, None, 0.5)[0] == pytest.approx((5.0, 0.0))
