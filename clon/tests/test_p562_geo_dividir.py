"""P-562: `sdk.geo.dividir_cuerpo` (SDK 1.71): partir un sólido con una cara de `geo.cara_plana`."""
import pytest

from omnicad import sdk
from omnicad.nucleo import geometria as nucleo


def _cara_en_z(z, lado=4.0):
    return sdk.geo.cara_plana([(0, 0), (lado, 0), (lado, lado), (0, lado)], "XY", z)


def test_publica_la_del_nucleo_y_se_anuncia():
    assert sdk.ofrece("geo_dividir_cuerpo") and sdk.geo.dividir_cuerpo.__name__ == "dividir_cuerpo"


def test_una_cara_extendida_parte_la_caja_en_dos_piezas_validas():
    caja = sdk.geo.caja(20, 20, 20)
    piezas = sdk.geo.dividir_cuerpo(caja, _cara_en_z(5))                        # la cara chica se extiende a todo el plano
    assert len(piezas) == 2 and all(sdk.geo.es_valida(p) for p in piezas)
    assert [sdk.geo.volumen(p) for p in piezas] == pytest.approx([2000, 6000])      # ordenadas por el centro: la de abajo primero


def test_sin_extender_una_cara_chica_no_divide_y_lo_dice():
    with pytest.raises(nucleo.ErrorGeometria, match="no divide"):
        sdk.geo.dividir_cuerpo(sdk.geo.caja(20, 20, 20), _cara_en_z(5), extender=False)


def test_un_cuerpo_como_herramienta_y_una_cara_que_no_toca_nada():
    caja = sdk.geo.caja(20, 20, 20)
    piezas = sdk.geo.dividir_cuerpo(caja, sdk.geo.caja(40, 40, 4, (-10, -10, 8)))
    assert [round(sdk.geo.volumen(p)) for p in piezas] == [3200, 1600, 3200]      # abajo, la franja de en medio y arriba
    with pytest.raises(nucleo.ErrorGeometria):
        sdk.geo.dividir_cuerpo(caja, _cara_en_z(50), extender=False)
