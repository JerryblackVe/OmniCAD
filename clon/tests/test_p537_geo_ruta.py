"""P-537: `sdk.geo.largo_ruta` y `sdk.geo.punto_en_ruta` (SDK 1.70): punto y tangente por largo de curva, no por cuerdas."""
import math

import pytest

from omnicad import sdk
from omnicad.nucleo import geometria as nucleo, referencias


def _circulo(radio=10.0):
    cil = sdk.geo.cilindro(radio, 5)
    return next(a for a in referencias.subformas(cil, "arista") if sdk.geo.longitud(a) == pytest.approx(2 * math.pi * radio))


def test_geo_publica_la_ruta_del_nucleo_y_se_anuncia():
    assert sdk.ofrece("geo_ruta") and sdk.geo.largo_ruta.__module__.endswith("construccion")


def test_circulo_largo_exacto_y_punto_con_tangente():
    c = _circulo(10)
    assert sdk.geo.largo_ruta(c) == pytest.approx(2 * math.pi * 10, rel=1e-9)     # una suma de cuerdas daría ~0,2 % menos
    punto, tangente = sdk.geo.punto_en_ruta(c, 0.125)                         # un octavo de vuelta
    assert math.hypot(punto[0], punto[1]) == pytest.approx(10) and punto[2] == pytest.approx(sdk.geo.caja_envolvente(c)[0][2])
    assert math.atan2(punto[1], punto[0]) % (2 * math.pi) == pytest.approx(math.pi / 4, abs=1e-6) or \
        math.atan2(punto[1], punto[0]) % (2 * math.pi) == pytest.approx(7 * math.pi / 4, abs=1e-6)
    assert math.hypot(*tangente) == pytest.approx(1) and abs(punto[0] * tangente[0] + punto[1] * tangente[1]) < 1e-9
    absoluta, _ = sdk.geo.punto_en_ruta(c, 2 * math.pi * 10 * 0.125, absoluta=True)
    assert absoluta == pytest.approx(punto)


def test_cadena_de_aristas_es_una_sola_ruta_y_se_pasa_de_los_extremos():
    caja = sdk.geo.caja(10, 20, 5)
    base = [a for a in referencias.subformas(caja, "arista") if sdk.geo.caja_envolvente(a)[1][2] == pytest.approx(0)]
    assert len(base) == 4 and sdk.geo.largo_ruta(base) == pytest.approx(60)
    inicio, _ = sdk.geo.punto_en_ruta(base, 0)
    fin, _ = sdk.geo.punto_en_ruta(base, 1)
    assert fin == pytest.approx(inicio)                                          # el perímetro cierra
    recta = referencias.subformas(sdk.geo.caja(10, 20, 5), "arista")[0]
    largo = sdk.geo.largo_ruta(recta)
    antes, t = sdk.geo.punto_en_ruta(recta, -0.5)
    assert math.dist(antes, sdk.geo.punto_en_ruta(recta, 0)[0]) == pytest.approx(0.5 * largo)
    assert math.hypot(*t) == pytest.approx(1)


def test_ruta_vacia_o_no_arista_da_un_error_claro():
    with pytest.raises(nucleo.ErrorGeometria, match="al menos una arista"):
        sdk.geo.punto_en_ruta([], 0.5)
    with pytest.raises(nucleo.ErrorGeometria, match="arista"):
        sdk.geo.largo_ruta(sdk.geo.caja(1, 1, 1))
