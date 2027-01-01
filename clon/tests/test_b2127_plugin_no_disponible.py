"""B-2104, B-2127: en una tarjeta de acción, Aceptar queda gris cuando el plugin avisa que así no se puede aplicar (un «⚠»
en un campo calculado, o una vista que solo dice «No disponible» o un error). Un aviso que no lo impide lo deja verde."""
import pytest
from PySide6.QtTest import QTest
from test_sdk_campos import _abrir, _poner, ventana  # noqa: F401 (ventana es el fixture)

from omnicad import sdk

_CASOS = {"nada": ((), ""), "calculado": ((), "⚠ Elegí 1 pieza."),
          "vista": ((sdk.Rotulo((0, 0, 0), "No disponible: formato no admitido"),), ""),
          "vista_error": ((sdk.Rotulo((0, 0, 0), "No entra", color="error"),), ""),
          "aviso": ((sdk.Polilinea(((0, 0, 0), (1, 0, 0))), sdk.Rotulo((0, 0, 0), "No disponible: x", color="error")), ""),
          "aceptar_igual": ((sdk.Rotulo((0, 0, 0), "No disponible: imagen grande; tocá Aceptar"),), "")}


@pytest.mark.parametrize("caso", list(_CASOS))
def test_aceptar_segun_lo_que_dice_el_plugin(ventana, monkeypatch, caso):  # noqa: F811
    plugin = sdk.Plugin(2)
    plugin.accion("medir", "Medir", [("modo", "Modo", "entero", {"minimo": 0, "maximo": 9}),
                                     ("r", "Resultado", "calculado", {"calcular": lambda v, _e: _CASOS[caso][1] if v["modo"] else "Listo"})],
                  valores={"modo": 1}, vista=lambda v, _e: _CASOS[caso][0] if v["modo"] else (), icono="caja",
                  ayuda="Prueba.")(lambda _s, v: None)
    for clave, comando in sdk._validar_acciones(plugin, "b2127", set()).items():
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, clave, comando)
    for clave, vista in sdk._validar_vistas(plugin, "b2127").items():
        monkeypatch.setitem(sdk.VISTAS, clave, vista)
    panel = _abrir(ventana, monkeypatch, "plugin_b2127__medir")
    bloquea = caso in ("calculado", "vista", "vista_error")
    assert panel.boton_ok.isEnabled() != bloquea, panel.mensaje.text()
    if bloquea:
        motivo = {"calculado": "Elegí 1 pieza.", "vista": "No disponible: formato no admitido", "vista_error": "No entra"}[caso]
        assert motivo in (panel.mensaje.toolTip() or panel.mensaje.text())
        _poner(panel, "modo", 0)
        assert panel.boton_ok.isEnabled(), panel.mensaje.text()


def test_b2579_el_impedimento_sale_como_error_y_el_resultado_no_miente(ventana, monkeypatch):  # noqa: F811
    plugin = sdk.Plugin("b2579")
    plugin.accion("medir", "Medir", [("n", "Copias", "entero", {"minimo": 1, "maximo": 150}),
                                     ("r", "Resultado", "calculado", {"calcular": lambda v, _e: f"⚠ No entra {v['n']}."
                                                                      if v["n"] > 5 else f"{v['n']} piezas"})],
                  valores={"n": 1}, icono="caja", ayuda="Prueba.")(lambda _s, v: None)
    for clave, comando in sdk._validar_acciones(plugin, "b2579", set()).items():
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, clave, comando)
    panel = _abrir(ventana, monkeypatch, "plugin_b2579__medir")
    _poner(panel, "n", 9)
    assert not panel.boton_ok.isEnabled()
    assert panel.icono_mensaje.text() == "✖", panel.icono_mensaje.text()      # no es una instrucción en verde
    _poner(panel, "n", 3)
    entero = panel.widgets["n"]
    entero.selectAll()
    QTest.keyClicks(entero.lineEdit(), "9999")
    QTest.qWait(600)
    assert "n" in panel.invalidos
    assert panel.widgets["r"].text() == "—", panel.widgets["r"].text()
