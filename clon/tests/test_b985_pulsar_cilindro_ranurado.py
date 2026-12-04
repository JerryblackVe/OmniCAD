"""B-985: Pulsar/tirar de la cara cilíndrica de un perno con ranura (un cuerpo ya modificado por un corte) cambia el radio
y estira las paredes de la ranura, como Fusion (Offset Face). Antes: «No se pudo desfasar» en cualquier x."""
import math
import time

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _volumen(r):
    """Cilindro de radio r × 20 menos la ranura de 2 × 3 mm que lo cruza entero."""
    return math.pi * r * r * 20 - 3 * 2 * (math.sqrt(r * r - 1) + r * r * math.asin(1 / r))


def _perno(x):
    s = api.Sesion()
    for paso, a in (("create_cylinder", dict(height=20, diameter=10, x=x, name="Perno")),
                    ("create_box", dict(length=2, width=12, height=3, x=x, z=17, operation="cut", target="Perno"))):
        assert api.llamar(s, paso, a)["ok"]
    return s


@pytest.mark.parametrize("x, d", [(0, 0.2), (0, 1), (0, -0.2), (540, -2)])
def test_b985_pulsar_tirar_cilindro_ranurado(x, d):
    s = _perno(x)
    t = time.perf_counter()
    r = api.llamar(s, "offset_faces", dict(faces="Perno/F1", distance=d, body="Perno"))
    assert time.perf_counter() - t < 1.0
    assert r["ok"], r
    forma = s.cuerpo("Perno").forma
    assert geo.es_valida(forma)
    assert geo.volumen_exacto(forma) == pytest.approx(_volumen(5 + d), rel=1e-6)
    assert len(geo.caras(forma)) == 7          # el cilindro sigue siendo una sola cara
    # y se puede volver a tirar de la misma cara
    assert api.llamar(s, "offset_faces", dict(faces="Perno/F1", distance=0.5, body="Perno"))["ok"]
    assert geo.volumen_exacto(s.cuerpo("Perno").forma) == pytest.approx(_volumen(5.5 + d), rel=1e-6)
