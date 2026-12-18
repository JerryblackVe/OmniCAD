"""P-548 · SDK 1.75: la `direccion` de un `sdk.AsaPropia` puede ser una función de los valores de la tarjeta."""
import json

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from omnicad import sdk
from omnicad.timeline.documento import Documento
from omnicad.ui.comandos.plugins import _ancla, _AsaPropia, _direccion_calculada
from test_sdk_asas import _Pieza, abrir, CENTRO  # noqa: F401  (fixture)

TIPO = "plugin_prueba__asas_v1"


def _validar(asa):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Pieza)
    plugin.comando(_Pieza, (("zonas", "Perfil", "perfiles"), ("medida", "Alto", "longitud", {"asa": asa})), icono="caja", ayuda="P.")
    return sdk._validar_comandos(plugin)


def test_se_declara_solo_en_un_asa_propia_y_sin_direccion_de():
    hacia = lambda v: (0, 0, 1)                                     # noqa: E731
    _validar(sdk.AsaPropia("zonas", direccion=hacia))              # no tira
    assert sdk.ofrece("asa_direccion_calculada")
    assert json.loads(json.dumps(sdk.AsaPropia("zonas", direccion=hacia).a_dict()))["direccion"] == "calculada"
    for asa, falta in ((sdk.AsaPropia("zonas", direccion=hacia, direccion_de="zonas"), "solo va en un sdk.AsaPropia y sin"),
                       (sdk.Flecha("zonas", direccion=hacia), "solo va en un sdk.AsaPropia")):
        with pytest.raises(ValueError, match=falta):
            _validar(asa)


def test_la_direccion_calculada_sale_unitaria_y_una_funcion_que_falla_no_da_asa():
    asa = lambda f: sdk.AsaPropia("zonas", direccion=f)            # noqa: E731
    assert _direccion_calculada(asa(lambda v: (0, 3, 4)), {}) == pytest.approx((0, 0.6, 0.8))
    for mala in (lambda v: (0, 0, 0), lambda v: (1, 2), lambda v: None, lambda v: (float("nan"), 0, 1), lambda v: 1 / 0):
        assert _direccion_calculada(asa(mala), {}) is None
    estado = Documento().estado_final
    punto, direccion = _ancla(sdk.AsaPropia((1, 2, 3), direccion=lambda v: (0, 0, 1)), estado, {}, (0.0, 0.6, 0.8))
    assert punto == pytest.approx((1, 2, 3)) and direccion == pytest.approx((0, 0.6, 0.8))
    assert _ancla(sdk.AsaPropia((1, 2, 3), direccion=lambda v: (0, 0, 1)), estado, {}) is None


def test_en_la_tarjeta_el_asa_sigue_la_direccion_que_calcula_el_plugin(abrir):  # noqa: F811
    def sale(valores):                                              # la 2.ª fila de un patrón: perpendicular a la 1.ª
        if valores["medida"] > 25:
            return None
        return (1, 0, 0) if valores["medida"] > 15 else (0, 0, 1)
    asa = sdk.AsaPropia("zonas", guia="recta", direccion=sale)
    _v, panel = abrir(asa, _Pieza)
    propias = lambda: [m for m in panel.manipuladores.manips if isinstance(m, _AsaPropia)]   # noqa: E731
    assert propias()[0].direccion == pytest.approx((0, 0, 1))
    panel.set_valor("medida", "20 mm")
    QApplication.processEvents()
    assert propias()[0].direccion == pytest.approx((1, 0, 0))
    np.testing.assert_allclose(propias()[0].ancla, CENTRO, atol=1e-6)
    panel.set_valor("medida", "30 mm")
    QApplication.processEvents()
    assert not propias()                                          # la función no da vector (> 25): el asa no sale
