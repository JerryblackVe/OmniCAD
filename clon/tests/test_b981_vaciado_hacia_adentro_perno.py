"""B-981: Vaciado hacia adentro de un perno Ø10 con ranura de 2 mm en la cabeza: el kernel (unión redondeada) daba un
sólido inválido y el vaciado fallaba; se repite con `Intersection`."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _vaciar(x, espesor, caras):
    s = api.Sesion()
    for paso, a in (("create_cylinder", dict(height=20, diameter=10, x=x, name="Perno")),
                    ("create_box", dict(length=2, width=12, height=3, x=x, z=17, operation="cut", target="Perno"))):
        assert api.llamar(s, paso, a)["ok"]
    entero = geo.volumen_exacto(s.cuerpo("Perno").forma)
    r = api.llamar(s, "shell", dict(body="Perno", thickness=espesor, direction="inside", faces=caras))
    assert r["ok"], r
    cuerpo = (r["result"]["bodies_created"] or r["result"]["bodies_modified"])[0]
    assert geo.es_valida(s.cuerpo(cuerpo["id"]).forma)
    return entero, cuerpo["volume"]


@pytest.mark.parametrize("x", [0, 440])
@pytest.mark.parametrize("espesor", [0.075, 0.2, 1.0])
def test_b981_hueco_cerrado_hacia_adentro(x, espesor):
    entero, volumen = _vaciar(x, espesor, [])
    # la pared (superficie ≈ 850 mm² × espesor) es el volumen que se llevó la cavidad, con las esquinas redondeadas
    assert 0.8 * 850 * espesor < volumen < 1.05 * 850 * espesor and volumen < entero


@pytest.mark.parametrize("x", [0, 440])
@pytest.mark.parametrize("espesor", [0.075, 0.2, 1.0])
def test_b981_sin_la_base_hacia_adentro(x, espesor):
    entero, volumen = _vaciar(x, espesor, "<Z")
    assert 0.7 * 780 * espesor < volumen < 1.05 * 780 * espesor and volumen < entero
