"""P-536: `sdk.geo.rotar` y `sdk.geo.transformar` (SDK 1.69): las del núcleo, sin acceso por OCP desde el plugin."""
import numpy as np
import pytest

from omnicad import sdk
from omnicad.nucleo import geometria as nucleo


def test_geo_publica_rotar_y_transformar_son_las_del_nucleo():
    assert (sdk.geo.rotar, sdk.geo.transformar) == (nucleo.rotar, nucleo.transformar)
    assert sdk.ofrece("geo_rotar_transformar")


def test_rotar_noventa_grados_gira_la_caja_y_conserva_el_volumen():
    caja = sdk.geo.caja(10, 20, 30)
    girada = sdk.geo.rotar(caja, (0, 0, 0), (0, 0, 1), 90)
    (x0, y0, z0), (x1, y1, z1) = sdk.geo.caja_envolvente(girada)
    assert (x0, y0, z0) == pytest.approx((-20, 0, 0)) and (x1, y1, z1) == pytest.approx((0, 10, 30))
    assert sdk.geo.es_valida(girada) and sdk.geo.volumen(girada) == pytest.approx(6000)


def test_transformar_con_matriz_rigida_y_con_escala():
    caja = sdk.geo.caja(10, 10, 10)
    m = np.eye(4)
    m[:3, 3] = (5, -2, 7)
    movida = sdk.geo.transformar(caja, m)
    assert sdk.geo.caja_envolvente(movida)[0] == pytest.approx((5, -2, 7))
    m2 = np.diag([2.0, 2.0, 2.0, 1.0])
    doble = sdk.geo.transformar(caja, m2)
    assert sdk.geo.volumen(doble) == pytest.approx(8000) and sdk.geo.es_valida(doble)


def test_entradas_malas_dan_un_error_claro_en_espanol():
    caja = sdk.geo.caja(1, 1, 1)
    with pytest.raises(nucleo.ErrorGeometria, match="eje de giro"):
        sdk.geo.rotar(caja, (0, 0, 0), (0, 0, 0), 30)
    with pytest.raises(nucleo.ErrorGeometria, match="4×4"):
        sdk.geo.transformar(caja, np.eye(3))
    esquivada = np.eye(4)
    esquivada[0, 1] = 5                                  # corte: deformaría la pieza
    with pytest.raises(nucleo.ErrorGeometria, match="sin deformar"):
        sdk.geo.transformar(caja, esquivada)
