"""P-603 · La tarjeta «viva» de una acción de plugin: queda abierta, cada cambio y cada botón se aplica al momento como su
propio paso, «Deshacer» deshace solo lo hecho desde que se abrió y abajo hay un solo «Cerrar»."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from test_sdk_campos import _abrir, _poner, ventana  # noqa: F401 (ventana es el fixture)

from omnicad import api, sdk, sdk_acciones

TIPO = "plugin_p603__anotar"
BOTONES = (("deshacer", "Deshacer"), ("borrar", "Borrar"))


def _trazos(doc):
    return doc.datos_de_plugin("p603").get("trazos", [])


@pytest.fixture
def anotar(monkeypatch):
    """Cada llamada: «Borrar» borra; un color nuevo pinta el último trazo. Devuelve la lista de llamadas."""
    llamadas = []
    plugin = sdk.Plugin(2)

    def funcion(sesion, v):
        llamadas.append((v["color"], v["boton"]))
        datos = sesion.doc.datos_de_plugin("p603")
        if v["boton"] == "borrar":
            datos = {**datos, "trazos": []}
        elif v["color"] == "mal":
            raise ValueError("Ese color no existe.")
        elif v["color"] and datos.get("trazos"):
            datos = {**datos, "trazos": [*datos["trazos"][:-1], v["color"]]}
        sesion.doc.fijar_datos_de_plugin("p603", datos)

    plugin.accion("anotar", "Anotar", [("color", "Color", "texto")], valores={"color": ""}, icono="caja",
                  ayuda="Prueba.", viva=True, botones=BOTONES)(funcion)
    for clave, comando in sdk._validar_acciones(plugin, "p603", set()).items():
        monkeypatch.setitem(sdk.COMANDOS_VISUALES, clave, comando)
    return llamadas


def _esperar(ms=60):
    QTest.qWait(ms)


def _trazo(doc, color="negro"):
    doc.fijar_datos_de_plugin("p603", {"trazos": [*_trazos(doc), color]})       # como el soltar de un trazo
    QApplication.processEvents()


def test_la_tarjeta_viva_como_una_persona(ventana, monkeypatch, anotar):  # noqa: F811
    doc = ventana.doc
    _trazo(doc, "de antes")
    panel = _abrir(ventana, monkeypatch, TIPO)
    _esperar()
    assert anotar == [("", "")] and len(doc._deshacer) == 1          # al abrir corre; sin cambios no deja paso
    deshacer, borrar = (panel.findChild(QPushButton, f"boton_viva_{c}") for c, _ in BOTONES)
    assert panel.boton_ok.text() == "Cerrar" and panel.boton_cancelar.isHidden() and not deshacer.isEnabled()
    for _ in range(3):
        _trazo(doc)
    assert deshacer.isEnabled()
    _poner(panel, "color", "rojo")
    _esperar(600)
    assert _trazos(doc)[-1] == "rojo" and ventana.panel is panel
    ventana.acciones["deshacer"].trigger()                  # Ctrl+Z con la tarjeta abierta: deshace y no la cierra
    _esperar()
    assert ventana.panel is panel and _trazos(doc)[-1] == "negro"
    borrar.click()
    _esperar()
    assert _trazos(doc) == [] and anotar[-1][1] == "borrar"
    deshacer.click()                                        # trae de vuelta todo lo borrado
    _esperar()
    assert _trazos(doc) == ["de antes", "negro", "negro", "negro"]
    for _ in range(5):
        deshacer.click()
        _esperar()
    assert _trazos(doc) == ["de antes"] and not deshacer.isEnabled()     # nunca lo de antes de abrir
    antes = len(anotar)
    _poner(panel, "color", "mal")                           # Enter confirma lo tecleado y no cierra
    QTest.keyClick(panel.widgets["color"], Qt.Key_Return)
    _esperar()
    assert ventana.panel is panel and len(anotar) == antes + 1
    assert "Ese color no existe." in (panel.mensaje.toolTip() or panel.mensaje.text()) and panel.boton_ok.isEnabled()
    panel.boton_ok.click()
    _esperar()
    assert ventana.panel is None and len(anotar) == antes + 1 and _trazos(doc) == ["de antes"]   # «Cerrar» no vuelve a correr


def test_cerrar_con_el_calculo_aparte_no_pierde_lo_tecleado(ventana, monkeypatch, anotar):  # noqa: F811
    doc, pendientes = ventana.doc, []
    panel = _abrir(ventana, monkeypatch, TIPO)
    _esperar()
    _trazo(doc)
    with monkeypatch.context() as m:
        m.setattr(ventana, "_cambio_aparte", lambda _funcion, al_terminar=None: pendientes.append(al_terminar))
        _poner(panel, "color", "rojo")
        panel.boton_ok.click()                              # antes de que corra solo: el cálculo va aparte
        assert ventana.panel is panel and len(pendientes) == 1
    pendientes[0]()                                         # termina: aplica y recién ahí cierra
    _esperar()
    assert ventana.panel is None and _trazos(doc) == ["rojo"]


@pytest.mark.parametrize("salida", ["esc", "otro_diseno"])
def test_salir_no_revierte(ventana, monkeypatch, anotar, salida):  # noqa: F811
    doc, avisos = ventana.doc, []
    monkeypatch.setattr(sdk, "emitir", lambda evento, *_a: avisos.append(evento))
    panel = _abrir(ventana, monkeypatch, TIPO)
    _esperar()
    _trazo(doc)
    if salida == "esc":
        QTest.keyClick(panel, Qt.Key_Escape)
    else:
        ventana.nuevo()
    _esperar()
    assert ventana.panel is None and _trazos(doc) == ["negro"]
    assert ("tarjeta_cancelada" if salida == "esc" else "tarjeta_aceptada") in avisos
    for pestana in ventana._pestanas:
        pestana.doc.modificado = False      # al cerrar la ventana del test no pregunta si descarta


def test_por_mcp_y_cli(anotar):
    accion = sdk.COMANDOS_VISUALES[TIPO][0]
    sesion = api.Sesion()
    _trazo(sesion.doc)
    herramienta = sdk_acciones.herramienta_de_accion(accion)
    herramienta(sesion, {"color": "azul"})
    assert _trazos(sesion.doc) == ["azul"]
    herramienta(sesion, {"boton": "borrar"})
    assert _trazos(sesion.doc) == []
    for mal in ("deshacer", "otro"):
        with pytest.raises(Exception, match="Botón desconocido"):
            herramienta(sesion, {"boton": mal})
    assert "boton (borrar" in sdk_acciones.descripcion(accion, "Ayuda")


@pytest.mark.parametrize("extras", [{"botones": BOTONES}, {"viva": True, "botones": (("a b", "A"),)},
                                    {"viva": True, "botones": (("a", "A"), ("a", "B"))}])
def test_declaracion_invalida(extras):
    with pytest.raises(ValueError):
        sdk.Plugin(2).accion("x", "X", ayuda="x", **extras)
