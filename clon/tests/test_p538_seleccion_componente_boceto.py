"""P-538: campos de selección «componente(s)» y «boceto(s)» enteros (SDK 1.73), en la declaración, en `resolver_seleccion` y
en la tarjeta de la ventana (tocar el paso del boceto en el timeline)."""
import pytest
from PySide6.QtWidgets import QApplication

from omnicad import api, sdk
from omnicad.timeline.operaciones import ErrorOperacion, TIPOS_OPERACION
from test_sdk_campos import _abrir, ventana  # noqa: F401  (fixture)


class _Apoyo(sdk.Operacion):
    TIPO = "plugin_p538__apoyo_v1"
    ETIQUETA = "Apoyo"
    PARAMS = {"boceto": None, "pieza": None}

    def ejecutar(self, estado, ctx):
        pass


_CAMPOS = [("boceto", "Boceto", "boceto"), ("pieza", "Pieza", "componente")]


def _llamar(sesion, nombre, **argumentos):
    r = api.llamar(sesion, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def test_los_tipos_se_declaran_y_se_anuncian():
    assert sdk.tipos_seleccion("boceto") == (("boceto",), False) and sdk.tipos_seleccion("bocetos") == (("boceto",), True)
    assert sdk.tipos_seleccion("componentes") == (("componente",), True)
    assert sdk.ofrece("componentes_y_bocetos_en_seleccion")
    plugin = sdk.Plugin(2)
    plugin.operacion(_Apoyo)
    plugin.comando(_Apoyo, _CAMPOS, icono="caja", ayuda="Prueba.")
    sdk._validar_comandos(plugin)                                      # no tira


def test_resolver_seleccion_de_boceto_y_componente_enteros():
    sesion = api.Sesion()
    _llamar(sesion, "create_sketch", plane="XY")
    boceto = sesion.doc.operaciones[-1].id
    _llamar(sesion, "create_box", length=10, width=10, height=10, name="Taco")
    _llamar(sesion, "create_component", name="Pieza", bodies=["Taco"])
    estado = sesion.doc.estado_final
    componente = next(iter(estado.componentes))
    ent = sdk.resolver_seleccion({"tipo": "boceto", "boceto": boceto}, estado, "boceto")[0]
    assert ent.tipo == "boceto" and ent.plano is not None and ent.boceto is not None
    comp = sdk.resolver_seleccion([{"tipo": "componente", "componente": componente}], estado, "componentes")
    assert comp[0].tipo == "componente"
    with pytest.raises(ErrorOperacion, match="Se esperaba un boceto entero"):
        sdk.resolver_seleccion({"tipo": "componente", "componente": componente}, estado, "boceto")
    with pytest.raises(ErrorOperacion, match="Elegí un componente"):
        sdk.resolver_seleccion(None, estado, "componente")


def test_tocar_el_paso_del_boceto_lo_elige_entero(ventana, monkeypatch):  # noqa: F811
    plugin = sdk.Plugin(2)
    plugin.operacion(_Apoyo)
    plugin.comando(_Apoyo, [("boceto", "Boceto", "boceto"), ("pieza", "Pieza", "componente", {"opcional": True})],
                   icono="caja", ayuda="Prueba.")
    monkeypatch.setitem(TIPOS_OPERACION, _Apoyo.TIPO, _Apoyo)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Apoyo.TIPO, sdk._validar_comandos(plugin)[_Apoyo.TIPO])
    sesion = api.Sesion()
    sesion.doc = ventana.doc
    _llamar(sesion, "create_sketch", plane="XY")
    boceto = ventana.doc.operaciones[-1].id
    QApplication.processEvents()
    panel = _abrir(ventana, monkeypatch, _Apoyo.TIPO)
    assert panel.activa.clave == "boceto" and panel.elegir_boceto(boceto) is True
    assert panel.valores["boceto"][0]["ref"] == {"tipo": "boceto", "boceto": boceto}
