"""B-1364: la spline de ajuste (quíntica) armaba su matriz de energía y la de condiciones DENSAS: con 2000 puntos pedía ~1,6 GB
(crecía con el cuadrado de los puntos) y un plugin o un agente podía colgar la sesión. Ahora se arman por entradas (son de banda)."""
import math
import tracemalloc

import pytest

from omnicad.restricciones import boceto_geometria as g

TOPE_MB = 150          # medido con 2000 puntos: 15 a 30 MB; antes ~1 300 MB


def _puntos(n):
    return [(i * 0.5, 10 * math.sin(i * 0.1)) for i in range(n)]


@pytest.mark.parametrize("cerrada", [False, True])
def test_una_spline_de_2000_puntos_no_pide_cientos_de_mb(cerrada):
    g._energia_quintica.cache_clear()            # la matriz se guarda por cantidad de puntos: acá se mide el armado
    tracemalloc.start()
    try:
        polos, _nudos, _grado = g.interpolar_spline(_puntos(2000), 5, cerrada)
        pico = tracemalloc.get_traced_memory()[1] / 2**20
    finally:
        tracemalloc.stop()
    assert len(polos) == (10005 if cerrada else 10000)
    assert pico < TOPE_MB, f"{pico:.0f} MB"


def test_la_spline_larga_pasa_por_sus_puntos():
    """La matriz por entradas es la misma de antes: la curva sigue pasando EXACTO por los puntos de ajuste."""
    from scipy.interpolate import BSpline
    import numpy as np
    pts = _puntos(300)
    polos, nudos, p = g.interpolar_spline(pts, 5, False)
    curva = BSpline(np.array(nudos), np.array(polos), p)
    cuerda = np.hypot(*np.diff(np.array(pts), axis=0).T)
    ub = g.parametros_cuerda([tuple(q) for q in pts], 5)
    assert np.abs(curva(np.array(ub)) - np.array(pts)).max() < 1e-6
    assert cuerda.min() > 0
