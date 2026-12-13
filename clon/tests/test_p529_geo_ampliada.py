"""P-529 paso 1: `sdk.geo.caja_envolvente` y `sdk.geo.booleano` (SDK 1.47), directo y desde un plugin empaquetado."""
import pytest

from omnicad import api, sdk
from omnicad.nucleo import geometria as nucleo
from test_sdk_ejemplos import activar  # noqa: F401  (fixture)


def test_geo_publica_caja_envolvente_y_booleano_son_las_del_nucleo():
    assert sdk.geo.caja_envolvente is nucleo.caja_envolvente and sdk.geo.booleano is nucleo.booleano
    assert sdk._version(sdk.VERSION_SDK) >= sdk._version("1.47")


def test_caja_envolvente_y_booleanas():
    a, b = sdk.geo.caja(20, 20, 20), sdk.geo.caja(20, 20, 20, (10, 0, 0))
    assert sdk.geo.caja_envolvente(a) == ((0, 0, 0), (20, 20, 20))
    for operacion, volumen in (("unir", 12000), ("cortar", 4000), ("intersecar", 4000)):
        r = sdk.geo.booleano(a, b, operacion)
        assert sdk.geo.es_valida(r) and sdk.geo.volumen(r) == pytest.approx(volumen)
    caja = sdk.geo.caja_envolvente(sdk.geo.booleano(a, b, "unir"))
    assert caja[1][0] == pytest.approx(30) and caja[0][0] == pytest.approx(0)
    with pytest.raises(nucleo.ErrorGeometria, match="desconocida"):
        sdk.geo.booleano(a, b, "mezclar")


def test_ejemplo_empaquetado(activar):  # noqa: F811
    activar("geo_ampliada")
    sesion = api.Sesion()
    r = api.llamar(sesion, "plugin_geoamp__combinar", {"operacion": "unir", "desplazamiento": 10})
    assert r["ok"], r
    assert r["result"]["volume_mm3"] == pytest.approx(12000) and r["result"]["max"][0] == pytest.approx(30)
    r = api.llamar(sesion, "plugin_geoamp__combinar", {"operacion": "intersecar", "desplazamiento": 15})
    assert r["result"]["volume_mm3"] == pytest.approx(2000) and r["result"]["min"][0] == pytest.approx(15)
