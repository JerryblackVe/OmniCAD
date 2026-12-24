"""B-2094: una expresión mal escrita en la tarjeta de un plugin da el mensaje claro de los comandos propios, no el error
del código del plugin (que salía como «Error inesperado»): en un campo, en una fila «repetible» y en una acción."""
import pytest
from test_sdk_campos import _abrir, _poner, ventana  # noqa: F401 (ventana es el fixture)

from omnicad import sdk
from omnicad.timeline.operaciones import TIPOS_OPERACION

_SUB = [("x", "Ancho", "longitud", {"defecto": "3 mm"})]
_CAMPOS = [("d", "Largo", "longitud"), ("filas", "Filas", "repetible", {"campos": _SUB})]


class _Barra(sdk.Operacion):
    TIPO = "plugin_b2094__barra_v1"
    ETIQUETA = "Barra"
    PARAMS = {"d": "10 mm", "filas": [{"x": "3 mm"}]}
    EXPRESIONES = ("d",)

    def ejecutar(self, estado, ctx):     # como un plugin real: da por hecho que las expresiones valen
        ancho = sdk.repetible_evaluado(self.p["filas"], {"campos": _SUB}, lambda v, _t: ctx.evaluar(v))[0]["x"]
        estado.nuevo_cuerpo(self.id, sdk.geo.caja(float(self.p["d"].split()[0]), ancho * 2, 10))


@pytest.fixture
def barra(monkeypatch):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Barra)
    plugin.comando(_Barra, list(_CAMPOS), icono="caja", ayuda="Prueba.")
    plugin.accion("medir", "Medir", list(_CAMPOS), valores={"d": "10 mm", "filas": [{"x": "3 mm"}]}, icono="caja",
                  ayuda="Prueba.")(lambda _s, v: float(v["d"].split()[0]))
    monkeypatch.setitem(TIPOS_OPERACION, _Barra.TIPO, _Barra)
    for clave, comando in {**sdk._validar_comandos(plugin), **sdk._validar_acciones(plugin, "b2094", set())}.items():
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, clave, comando)


@pytest.mark.parametrize("tipo", [_Barra.TIPO, "plugin_b2094__medir"])
@pytest.mark.parametrize("clave,valor,mensaje", [("d", "abc +", "Sintaxis inválida: 'abc +'."),
                                                 ("filas", [{"x": "3 +"}], "Fila 1, Ancho: Sintaxis inválida: '3 +'.")])
def test_expresion_mal_escrita(ventana, monkeypatch, barra, tipo, clave, valor, mensaje):  # noqa: F811
    panel = _abrir(ventana, monkeypatch, tipo)
    _poner(panel, clave, valor)
    assert mensaje in panel.mensaje.text(), panel.mensaje.text()
    assert not panel.boton_ok.isEnabled()
    panel.aceptar()
    assert ventana.panel is panel and not ventana.doc.operaciones
    _poner(panel, clave, "12 mm" if clave == "d" else [{"x": "4 mm"}])
    assert panel.boton_ok.isEnabled(), panel.mensaje.text()


def test_un_campo_en_gris_no_bloquea_aceptar(ventana, monkeypatch):  # noqa: F811
    class _Gris(sdk.Operacion):
        TIPO = "plugin_b2094__gris_v1"
        ETIQUETA = "Gris"
        PARAMS = {"con": True, "d": "10 mm"}
        EXPRESIONES = ("d",)

        def ejecutar(self, estado, ctx):
            estado.nuevo_cuerpo(self.id, sdk.geo.caja(10, 10, 10))

    plugin = sdk.Plugin(2)
    plugin.operacion(_Gris)
    plugin.comando(_Gris, [("con", "Con largo", "casilla"),
                           ("d", "Largo", "longitud", {"habilitado_si": {"con": True}, "motivo": "activá «Con largo»"})],
                   icono="caja", ayuda="Prueba.")
    monkeypatch.setitem(TIPOS_OPERACION, _Gris.TIPO, _Gris)
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, _Gris.TIPO, sdk._validar_comandos(plugin)[_Gris.TIPO])
    panel = _abrir(ventana, monkeypatch, _Gris.TIPO)
    _poner(panel, "d", "abc +")
    assert not panel.boton_ok.isEnabled()
    _poner(panel, "con", False)
    assert panel.boton_ok.isEnabled(), panel.mensaje.text()
    assert panel.widgets["d"].toolTip() == "No disponible: activá «Con largo»"
