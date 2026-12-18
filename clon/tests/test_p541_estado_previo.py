"""P-541 · SDK 1.76: `tarjeta.estado_previo`, el modelo antes del paso que abre la tarjeta (al editar un paso, `estado_final`
ya trae su resultado y todo lo que viene después)."""
from PySide6.QtWidgets import QApplication

from omnicad import api, sdk
from omnicad import sdk_proceso
from omnicad.sdk_tarjeta import Tarjeta
from omnicad.ui.comandos import CATALOGO, POR_TIPO
from test_sdk_campos import _abrir, _Marca, marca, ventana  # noqa: F401  (fixtures)


def test_un_plugin_aislado_puede_leer_el_estado_previo_de_la_tarjeta():
    assert sdk_proceso.LECTURAS["Tarjeta"]["estado_previo"] == "lee"
    assert sdk.ofrece("estado_previo_en_evento")


def test_estado_previo_de_un_paso_nuevo_y_de_uno_que_se_edita(ventana, monkeypatch, marca):  # noqa: F811
    sesion = api.Sesion()
    sesion.doc = ventana.doc
    panel = _abrir(ventana, monkeypatch, _Marca.TIPO)
    monkeypatch.setitem(POR_TIPO, _Marca.TIPO, CATALOGO[_Marca.TIPO])    # editar un paso busca el comando por su tipo
    nueva = ventana.entrada_plugins._tarjeta()
    assert isinstance(nueva, Tarjeta) and nueva.estado_previo.cuerpos == {}           # paso nuevo: lo que hay hasta el marcador
    panel.aceptar()
    QApplication.processEvents()
    assert api.llamar(sesion, "create_box", {"length": 5, "width": 5, "height": 5})["ok"]
    marca_op = ventana.doc.operaciones[0].id
    assert len(ventana.doc.estado_final.cuerpos) == 2
    ventana.editar_operacion(marca_op)
    QApplication.processEvents()
    editada = ventana.entrada_plugins._tarjeta()
    assert editada is not None and len(ventana.doc.estado_final.cuerpos) == 2          # estado_final: el paso y el que le sigue
    assert editada.estado_previo.cuerpos == {}                                         # estado_previo: nada antes del paso
    assert ventana.doc.estado_final.cuerpos.keys() >= {f"{marca_op}.c1"} and f"{marca_op}.c1" not in editada.estado_previo.cuerpos
