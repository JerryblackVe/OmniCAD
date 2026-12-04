"""B-738: compara el largo de la manija automática al girar splines medidas en Fusion (E11, 3/12, giros cada 15°)."""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from omnicad.restricciones import boceto_geometria as g

# Fusion por MCP: 5 formas (la C dos veces, con el punto 0 en el origen) × giros 0..120°; manija automática en el punto 0
_MEDIDAS = json.loads((Path(__file__).parent / "datos" / "b738_fusion_giros.json").read_text(encoding="utf-8"))
# Giros que hoy pasan el 2,5 % (el resto, xfail estricto hasta cerrar B-738): 4 puntos todos; 5 y 6 puntos, estos
_PASAN = {"p4": {0, 15, 30, 45, 60, 75, 90, 105, 120}, "p5": {0, 30, 45, 60, 90, 120}, "p6": {0, 15, 30, 90, 105, 120},
          "c6": set(), "c6o": set()}


def _largo(Q):
    pol, nud, p = g._quintica_fusion(Q, False, None)
    d = g.evaluar_primitiva(("spline", None, pol, nud, p, None), 0.0, 1)[1]
    return 2 * math.hypot(*d) / g.escala_manija(Q, 0, np.array(d) / math.hypot(*d), 5)


@pytest.mark.parametrize("m", [
    pytest.param(m, id=f"{m['forma']}-{m['giro_grados']}", marks=() if m["giro_grados"] in _PASAN[m["forma"]] else
                 pytest.mark.xfail(strict=True, raises=AssertionError, reason="B-738: excede el 2,5 %"))
    for m in _MEDIDAS])
def test_el_largo_de_la_manija_sigue_a_fusion_en_cada_giro(m):
    Q = [tuple(q) for q in m["fitpts_mm"]]
    assert _largo(Q) == pytest.approx(m["manija"]["length_mm"], rel=0.025)


def test_la_manija_tiene_periodo_90_grados():
    for m in _MEDIDAS:
        if m["giro_grados"] >= 90:
            par = next(x for x in _MEDIDAS if x["forma"] == m["forma"] and x["giro_grados"] == m["giro_grados"] - 90)
            assert _largo([tuple(q) for q in m["fitpts_mm"]]) == pytest.approx(_largo([tuple(q) for q in par["fitpts_mm"]]), rel=1e-9)
