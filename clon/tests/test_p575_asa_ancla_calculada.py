"""P-575 · SDK 1.87: el `ancla` de un asa también puede ser una función de los valores de la tarjeta (un hueco entre copias, el
borde de una cara…), no solo un campo de selección o un punto fijo."""
import json

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from omnicad import sdk
from omnicad.timeline.documento import Documento
from omnicad.ui.comandos.plugins import _ancla, _ancla_calculada, _AsaPropia
from test_sdk_asas import _Pieza, abrir  # noqa: F401  (fixture)


def _validar(asa):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Pieza)
    plugin.comando(_Pieza, (("zonas", "Perfil", "perfiles"), ("medida", "Alto", "longitud", {"asa": asa})), icono="caja", ayuda="P.")
    return sdk._validar_comandos(plugin)


def test_se_declara_con_una_funcion_y_una_direccion_que_no_pida_lo_elegido():
    donde = lambda v: (v["medida"], 0, 0)                                                   # noqa: E731
    _validar(sdk.AsaPropia(donde, direccion=(0, 0, 1)))                                     # no tira
    _validar(sdk.Flecha(donde, direccion=(0, 0, 1)))
    assert sdk.ofrece("asa_ancla_calculada")
    assert json.loads(json.dumps(sdk.AsaPropia(donde, direccion=(0, 0, 1)).a_dict()))["ancla"] == "calculada"
    for asa, falta in ((sdk.AsaPropia(donde), "«direccion»"),                                # «normal» necesita algo elegido
                       (sdk.Flecha(donde, direccion=(0, 0, 1), sobre_resultado=True), "«sobre_resultado»"),
                       (sdk.AsaPropia(5), "«ancla» es un campo de selección")):
        with pytest.raises(ValueError, match=falta):
            _validar(asa)


def test_el_punto_calculado_y_una_funcion_que_falla_no_da_asa():
    asa = lambda f: sdk.AsaPropia(f, direccion=(0, 0, 1))                                   # noqa: E731
    assert _ancla_calculada(asa(lambda v: (1, 2, 3)), {}) == (1.0, 2.0, 3.0)
    for mala in (lambda v: (1, 2), lambda v: None, lambda v: (float("nan"), 0, 0), lambda v: 1 / 0, lambda v: "abc"):
        assert _ancla_calculada(asa(mala), {}) is None
    estado = Documento().estado_final
    punto, direccion = _ancla(asa(lambda v: None), estado, {}, None, (1.0, 2.0, 3.0))
    assert punto == pytest.approx((1, 2, 3)) and direccion == pytest.approx((0, 0, 1))
    assert _ancla(asa(lambda v: None), estado, {}) is None                                  # sin el punto, no hay asa


def test_en_la_tarjeta_el_asa_sale_donde_dice_el_plugin_y_sigue_a_la_tarjeta(abrir):  # noqa: F811
    def donde(valores):                                                     # sin perfil elegido o con medida larga, no sale
        return None if not valores["zonas"] or valores["medida"] > 25 else (valores["medida"], 0, 0)
    _v, panel = abrir(sdk.AsaPropia(donde, guia="recta", direccion=(0, 0, 1)), _Pieza)
    propias = lambda: [m for m in panel.manipuladores.manips if isinstance(m, _AsaPropia)]  # noqa: E731
    np.testing.assert_allclose(propias()[0].ancla, (10, 0, 0), atol=1e-6)
    panel.set_valor("medida", "20 mm")
    QApplication.processEvents()
    np.testing.assert_allclose(propias()[0].ancla, (20, 0, 0), atol=1e-6)
    panel.set_valor("medida", "30 mm")
    QApplication.processEvents()
    assert not propias()                                                                    # la función no da punto: el asa no sale
