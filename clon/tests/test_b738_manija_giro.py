"""B-738: compara el largo de la manija automática al girar splines medidas en Fusion."""
import math

import numpy as np
import pytest

from omnicad.restricciones import boceto_geometria as g

_Q4 = [(0, 0), (20, 10), (40, -5), (60, 5)]
_Q5 = _Q4 + [(80, 0)]
_Q6 = [(0, 0), (15, 12), (30, -3), (45, 10), (60, -6), (75, 4)]
_C6 = [(40, 0), (10, 8), (0, 30), (10, 52), (40, 60), (70, 52)]
# Fusion (E11, 20/11): largo total de la manija automática en el punto 0, por giro en grados
_FUSION = {"4p": (_Q4, {0: 19.890, 15: 19.68177, 30: 21.396, 45: 22.35416, 60: 22.403, 90: 19.890}),
           "5p": (_Q5, {0: 28.48022, 30: 31.806, 60: 32.38243, 90: 28.48022})}


def _largo(Q, giro):
    c, s = math.cos(math.radians(giro)), math.sin(math.radians(giro))
    Q = [(c * x - s * y, s * x + c * y) for x, y in Q]
    pol, nud, p = g._quintica_fusion(Q, False, None)
    d = g.evaluar_primitiva(("spline", None, pol, nud, p, None), 0.0, 1)[1]
    return 2 * math.hypot(*d) / g.escala_manija(Q, 0, np.array(d) / math.hypot(*d), 5)


@pytest.mark.parametrize("forma,tol", [("4p", 0.012), ("5p", 0.025)])
def test_el_largo_de_la_manija_sigue_a_fusion_en_cada_giro(forma, tol):
    Q, medidas = _FUSION[forma]
    for giro, fusion in medidas.items():
        assert _largo(Q, giro) == pytest.approx(fusion, rel=tol), (forma, giro)


_PARCIAL = pytest.mark.xfail(strict=True, raises=AssertionError, reason="B-738: excede el 2,5 % con la escala actual")


# Fusion (E11, 29/11): fusion_b738_6p_y_c6_giros.json, largo total en el punto 0, en mm.
@pytest.mark.parametrize("puntos,giro,fusion", [
    pytest.param(_Q6, 0, 36.32859, id="6p-0"),
    pytest.param(_Q6, 30, 38.87171, id="6p-30"),
    pytest.param(_Q6, 45, 40.75243, id="6p-45", marks=_PARCIAL),
    pytest.param(_Q6, 60, 40.92870, id="6p-60", marks=_PARCIAL),
    pytest.param(_C6, 0, 32.51616, id="C-0", marks=_PARCIAL),
    pytest.param(_C6, 30, 26.86501, id="C-30", marks=_PARCIAL),
    pytest.param(_C6, 45, 25.05278, id="C-45", marks=_PARCIAL),
    pytest.param(_C6, 60, 29.57742, id="C-60", marks=_PARCIAL),
])
def test_largo_de_manija_con_seis_puntos(puntos, giro, fusion):
    largo = _largo(puntos, giro)
    assert largo == pytest.approx(fusion, rel=0.025)


def test_la_manija_tiene_periodo_90_grados():
    assert _largo(_Q4, 90) == pytest.approx(_largo(_Q4, 0), rel=1e-9)
