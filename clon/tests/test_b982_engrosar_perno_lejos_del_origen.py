"""B-982: Engrosar redondeado de todas las caras de un perno con ranura no depende de DÓNDE está el cuerpo: lejos del
origen el kernel devolvía el cuerpo tal cual más un sólido de volumen ~0 (o fallaba); ahora repite centrado."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _engrosar(x, espesor):
    s = api.Sesion()
    for paso, a in (("create_cylinder", dict(height=20, diameter=10, x=x, name="Perno")),
                    ("create_box", dict(length=2, width=12, height=3, x=x, z=17, operation="cut", target="Perno"))):
        assert api.llamar(s, paso, a)["ok"]
    r = api.llamar(s, "thicken", dict(faces=[f"Perno/F{i}" for i in range(1, 8)], thickness=espesor,
                                      thicken_type="rounded"))
    assert r["ok"], r
    cuerpos = r["result"]["bodies_created"] or r["result"]["bodies_modified"]
    assert len(cuerpos) == 1, cuerpos                       # antes: el perno tal cual y otro de volumen 0
    assert geo.es_valida(s.cuerpo(cuerpos[0]["id"]).forma)
    return cuerpos[0]["volume"]


@pytest.mark.parametrize("espesor,volumen", [(0.075, 63.07), (0.2, 171.14)])
@pytest.mark.parametrize("x", [0, 440, 480])
def test_b982_engrosar_redondeado_igual_en_cualquier_x(x, espesor, volumen):
    assert _engrosar(x, espesor) == pytest.approx(volumen, rel=1e-3)     # ≈ área (832 mm²) × espesor
