"""B-1530: cambiar la cota del desfase de una spline larga (150 puntos) tardaba 5,8 s: en cada columna del jacobiano se armaba
dos veces la clave de caché de la spline (todas sus coordenadas) y los polos movidos pasaban a tuplas y de vuelta a arrays."""
import math

import numpy as np

from omnicad.restricciones import solver as S
from omnicad.restricciones.boceto import Boceto
from omnicad.restricciones.solver import resolver


def _boceto(n=60, deformada=False):
    b = Boceto()
    madre = b.agregar_spline([(i * 2.0, 10 * math.sin(i * 0.15)) for i in range(n)])
    b.desfase(madre, 3)
    cota = next(k for k, c in b.cotas.items() if c.tipo == "desfase")
    if deformada:           # la madre ya modificada por un paso anterior (la vía rápida parte de otro x)
        b.agregar_restriccion("fijo", [madre])
        b.puntos[b.curvas[madre].pts[5]].y += 4
    return b, madre, cota


def _coords(b):
    return {p: b.coords(p) for p in b.puntos}


def test_la_via_rapida_da_lo_mismo_que_reinterpolar(monkeypatch):
    for deformada in (False, True):
        b1, _m, c1 = _boceto(deformada=deformada)
        assert resolver(b1, {c1: 4.0}).ok
        monkeypatch.setattr(S, "SENSIBILIDAD_SPLINES", False)
        b2, _m, c2 = _boceto(deformada=deformada)
        assert resolver(b2, {c2: 4.0}).ok
        monkeypatch.setattr(S, "SENSIBILIDAD_SPLINES", True)
        a, c = _coords(b1), _coords(b2)
        assert a.keys() == c.keys()
        assert max(abs(np.subtract(a[p], c[p])).max() for p in a) < 1e-3     # distinto jacobiano (exacto o por diferencias): la solución cambia dentro de la tolerancia del solver


def test_la_clave_de_la_spline_no_se_arma_por_columna(monkeypatch):
    """Antes: dos claves por evaluación de columna (~10 000 con 150 puntos); ahora solo las de las evaluaciones enteras."""
    llamadas = []
    original = S._Sistema._clave_spline
    monkeypatch.setattr(S._Sistema, "_clave_spline", lambda self, x, c: llamadas.append(1) or original(self, x, c))
    b, _m, cota = _boceto(n=150)
    assert resolver(b, {cota: 4.0}).ok
    assert len(llamadas) < 400, len(llamadas)


def test_el_jacobiano_sigue_a_un_x_cambiado_en_el_lugar():
    """La derivada de la spline se guarda por el x de partida: si el mismo array cambia de valores entre dos jacobianos
    (MINPACK puede reusar su buffer), el segundo no puede usar la derivada del primero."""
    b, madre, cota = _boceto(n=30)
    sis = S._Sistema(b, {cota: 5.0}, S._grupos(b)[0], fusionar=True)
    nuevo = S._Sistema(b, {cota: 5.0}, S._grupos(b)[0], fusionar=True)
    sis._cinta = nuevo._cinta = None
    x = sis.x0.copy()
    S._jacobiano(sis, x)
    x[sis.idx_p[b.curvas[madre].pts[10]][1]] += 3.0          # mueve un punto de la madre, en el mismo array
    assert np.array_equal(S._jacobiano(sis, x), S._jacobiano(nuevo, x.copy()))
