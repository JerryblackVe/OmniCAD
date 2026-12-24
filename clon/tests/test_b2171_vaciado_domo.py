"""B-2171: Vaciado hacia afuera quitando solo una cara curva (la media esfera de un cilindro) daba error. Volumen de Fusion:
disco del fondo más anillo hasta el borde de la cúpula."""

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ok(s, herramienta, **args):
    r = api.llamar(s, herramienta, args)
    assert r["ok"], r
    return r


@pytest.mark.parametrize("direccion,volumen", [("outside", 1322.61), ("both", 2540.70)])
def test_b2171_quitar_solo_la_cupula(direccion, volumen):
    s = api.Sesion()
    _ok(s, "create_cylinder", radius=8, height=20)
    _ok(s, "create_sphere", radius=8, z=20, operation="join")
    caras = _ok(s, "find_faces", body="Cuerpo1", selector="%SPHERE")["result"]["faces"]
    _ok(s, "shell", body="Cuerpo1", faces=[caras[0]["id"]], thickness=1, direction=direccion, tangent_chain=False)
    assert geo.volumen_exacto(s.cuerpo("Cuerpo1").forma) == pytest.approx(volumen, rel=1e-4)
