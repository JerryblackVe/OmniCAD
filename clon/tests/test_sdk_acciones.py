"""P-400 · Acciones de plugin: un botón con tarjeta, sin paso propio, que usa las herramientas de la app. Lo que hace es
un solo paso de deshacer (desde la tarjeta y desde MCP/CLI) y, si algo falla, no queda nada."""
import json

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from omnicad import api, sdk
from omnicad.timeline.documento import CalculoDiferido, Documento
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

import test_sdk_ejemplos

activar = test_sdk_ejemplos.activar      # fixture: empaqueta, instala y carga el ejemplo

TIPO = "plugin_bisagra__armar"


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _receta(doc):
    return json.loads(json.dumps(doc.a_dict()))


def _armada(doc):
    """Boceto, sólido, dos componentes, la unión y el color: lo que deja el ejemplo."""
    tipos = [o.TIPO for o in doc.operaciones]
    assert tipos == ["boceto", "extrusion", "componente", "componente", "union"], tipos
    assert all(r.estado == "ok" for r in doc.resultados), [r.mensaje for r in doc.resultados]
    cuerpos = _llamar(api.Sesion(doc), "get_scene_info")["bodies"]
    assert [c["volume"] for c in cuerpos] == pytest.approx([4000.0, 4000.0])
    return cuerpos


# ---------------------------------------------------------------- MCP / CLI

def test_la_accion_es_una_herramienta_de_un_solo_deshacer(activar):
    activar("05_accion")
    sesion = api.Sesion()
    antes = _receta(sesion.doc)
    ficha = next(h for h in api.catalogo() if h["nombre"] == TIPO)
    assert ficha["modifica"] and "espesor (longitud, '5 mm')" in ficha["descripcion"]
    assert "color (opciones: #d9534f | #3b82f6 | #22c55e" in ficha["descripcion"]
    hecho = _llamar(sesion, TIPO, values={"espesor": "5 mm", "color": "#3b82f6"})
    assert len(hecho["result"]["bodies"]) == 2
    _armada(sesion.doc)
    assert len(sesion.doc._deshacer) == 1
    assert str(246 / 255) in json.dumps(sesion.doc.a_dict())          # el azul elegido quedó en el documento
    _llamar(sesion, "undo")
    assert _receta(sesion.doc) == antes
    plugin = next(p for p in _llamar(sesion, "list_plugins")["plugins"] if p["id"] == "bisagra")
    assert plugin["actions"] == [TIPO]


@pytest.mark.parametrize("values, mensaje", [
    ({"otro": 1}, "no tiene el campo «otro»"),
    ({"color": "#000000"}, "Color"),
    ({"espesor": "perro"}, "perro"),                       # falla en extrude, con el boceto ya dibujado
])
def test_si_algo_falla_no_queda_nada(activar, values, mensaje):
    activar("05_accion")
    sesion = api.Sesion()
    antes = _receta(sesion.doc)
    respuesta = api.llamar(sesion, TIPO, {"values": values})
    assert not respuesta["ok"] and mensaje in respuesta["mensaje"], respuesta
    assert _receta(sesion.doc) == antes and not sesion.doc._deshacer


@pytest.mark.parametrize("nombre", ["undo", "new_document", "open_document", "open_example"])
def test_lo_que_mueve_el_deshacer_no_entra_en_una_accion(nombre):
    sesion = api.Sesion()
    with sesion.transaccion(), pytest.raises(Exception, match="dentro de una acción"):
        sdk.llamar(sesion, nombre, {})


def test_un_calculo_pendiente_atrapado_por_el_plugin_igual_repite(monkeypatch):
    """La ventana calcula aparte lanzando CalculoDiferido: si el plugin lo traga, la acción no puede quedar a medias."""
    from omnicad.api import registro
    from omnicad.sdk_acciones import Accion, ejecutar

    def lanza(sesion, nombre, args=None):
        raise CalculoDiferido("tarea", {})

    monkeypatch.setattr(registro, "llamar", lanza)

    def traga(sesion, _valores):
        try:
            sdk.llamar(sesion, "extrude", {})
        except Exception:
            pass

    with pytest.raises(CalculoDiferido):
        ejecutar(Accion("A", traga, (), {}), api.Sesion(), {})


# ---------------------------------------------------------------- declaración

@pytest.mark.parametrize("campos, valores, mensaje", [
    ([("largo", "Largo", "longitud")], {}, "falta su valor en «valores»"),
    ([("largo", "Largo", "longitud")], {"largo": "1 mm", "otro": 2}, "un valor sin campo"),
    ([("largo", "Largo", "longitud", {"asa": sdk.Flecha((0, 0, 0), direccion=(1, 0, 0))})], {"largo": "1 mm"},
     "las asas necesitan"),
    ([("modo", "Modo", "opciones", {"opciones": {"a": "A"}})], {"modo": "z"}, "no coincide"),
])
def test_una_accion_mal_declarada_no_carga(campos, valores, mensaje):
    plugin = sdk.Plugin(2)
    plugin.accion("x", "X", campos, ayuda="Prueba.", valores=valores)(lambda s, v: None)
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_acciones(plugin, "prueba", set())


def test_una_accion_con_visible_si_como_funcion_se_describe_y_se_valida():
    """B-1255: SDK 1.61 dice que `visible_si` puede ser una función; la descripción de la herramienta no la trataba como tal."""
    from omnicad.sdk_acciones import descripcion, valores_de
    plugin = sdk.Plugin(2)
    plugin.accion("x", "X", [("a", "A", "casilla"), ("b", "B", "texto", {"visible_si": lambda v: bool(v.get("a"))})],
                  ayuda="Prueba.", valores={"a": False, "b": ""})(lambda s, v: None)
    accion = sdk._validar_acciones(plugin, "prueba", set())["plugin_prueba__x"][0]
    assert "solo si" in descripcion(accion, "Prueba.")
    assert valores_de(accion, {"a": True, "b": "hola"}, None)["b"] == "hola"
    with pytest.raises(Exception, match="no se usa con estos valores: va solo si .*plugin"):
        valores_de(accion, {"b": "hola"}, None)


# ---------------------------------------------------------------- la tarjeta, en la ventana

@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def _abrir(v, monkeypatch, tipo):
    clase = crear_comando(tipo, sdk.COMANDOS_VISUALES[tipo])
    monkeypatch.setitem(CATALOGO, tipo, clase)    # se quita al terminar: si no, queda en las claves de comandos
    panel = v.ejecutar_comando(clase())
    QApplication.processEvents()
    return panel


def test_la_tarjeta_arma_todo_y_un_deshacer_lo_quita(activar, ventana, monkeypatch):
    activar("05_accion")
    antes = _receta(ventana.doc)
    panel = _abrir(ventana, monkeypatch, TIPO)
    assert ventana.doc.a_dict() == antes and panel.boton_ok.isEnabled()      # abrir no hace nada
    assert "no disponible" in panel.widgets["sin_previa"].text()
    panel.set_valor("color", "#22c55e")
    QApplication.processEvents()
    assert _receta(ventana.doc) == antes                                     # ni cambiar un campo
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None
    _armada(ventana.doc)
    assert len(ventana.doc._deshacer) == 1 and str(197 / 255) in json.dumps(ventana.doc.a_dict())     # el verde
    ventana._deshacer()          # Ctrl+Z
    QApplication.processEvents()
    assert _receta(ventana.doc) == antes


def test_la_tarjeta_que_falla_lo_dice_y_no_deja_nada(activar, ventana, monkeypatch):
    plugin = activar("05_accion")
    antes = _receta(ventana.doc)
    accion = sdk.COMANDOS_VISUALES[TIPO][0]
    original = accion.funcion

    def falla(sesion, valores):
        original(sesion, valores)
        raise KeyError("algo que el plugin no previó, con un texto muy largo que no entra en un renglón")

    monkeypatch.setattr(accion, "funcion", falla)
    assert plugin is not None
    panel = _abrir(ventana, monkeypatch, TIPO)
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is panel and _receta(ventana.doc) == antes and not ventana.doc._deshacer
    assert len(panel.mensaje.text()) <= 60 and not panel.mensaje.text().startswith("⚠")     # el ícono ya está al lado
    panel.cancelar()


def test_el_error_de_un_paso_dice_el_motivo_sin_flotante(activar, ventana, monkeypatch):
    activar("05_accion")
    panel = _abrir(ventana, monkeypatch, TIPO)
    panel.set_valor("espesor", "0 mm")
    panel.aceptar()
    QApplication.processEvents()
    assert "distancia" in panel.mensaje.text() and "deshizo" not in panel.mensaje.text()
    assert not panel.mensaje.text().startswith("⚠") and ventana.area.toast.isHidden()
    panel.cancelar()


def test_desde_la_tarjeta_tampoco_se_cambia_de_documento(activar, ventana, monkeypatch):
    activar("05_accion")
    doc, antes = ventana.doc, _receta(ventana.doc)
    accion = sdk.COMANDOS_VISUALES[TIPO][0]
    monkeypatch.setattr(accion, "funcion", lambda sesion, _v: sdk.llamar(sesion, "new_document", {}))
    panel = _abrir(ventana, monkeypatch, TIPO)
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.doc is doc and ventana.panel is panel and _receta(doc) == antes
    assert "new_document" in panel.mensaje.text()
    panel.cancelar()


def test_la_tarjeta_pide_la_seleccion_que_falta(ventana, monkeypatch):
    elegidos = []
    plugin = sdk.Plugin(2)
    plugin.accion("pintar", "Pintar", [("cuerpo", "Cuerpo", "cuerpo")], ayuda="Prueba.")(
        lambda sesion, v: elegidos.append(v["cuerpo"]))
    tipo = "plugin_prueba__pintar"
    monkeypatch.setitem(sdk.COMANDOS_VISUALES, tipo, sdk._validar_acciones(plugin, "prueba", set())[tipo])
    panel = _abrir(ventana, monkeypatch, tipo)
    assert not panel.boton_ok.isEnabled()                    # UX-7: falta elegir, Aceptar gris
    panel.aceptar()
    assert not elegidos
    panel.cancelar()


def test_el_error_de_la_previa_de_un_plugin_es_un_renglon_con_el_texto_entero_aparte(activar, ventana, monkeypatch):
    activar("05_accion")
    panel = _abrir(ventana, monkeypatch, TIPO)
    panel.set_valor("espesor", "0 mm")
    panel.aceptar()
    QApplication.processEvents()
    texto = panel.mensaje.text()
    assert 0 < len(texto) <= 60 and "\n" not in texto                  # P-410 / UX-9
    ancho = panel.mensaje.maximumWidth()
    assert "distancia" in texto and panel.mensaje.fontMetrics().horizontalAdvance(texto) <= ancho
    assert texto.endswith("…") and "recibió 0 mm" in panel.mensaje.toolTip()     # lo que no entra, en el tooltip
    panel.cancelar()


def test_una_accion_que_dibuja_no_dice_sin_previa(activar, ventana, monkeypatch):
    activar("05_accion")
    monkeypatch.setitem(sdk.VISTAS, TIPO, lambda _valores, _estado: ())
    assert "sin_previa" not in _abrir(ventana, monkeypatch, TIPO).widgets
