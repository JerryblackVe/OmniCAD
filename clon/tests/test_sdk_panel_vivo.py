"""P-505 + P-499 · SDK 1.42: el panel vivo (botones y filas que corren acciones del plugin, y se recalcula solo) y la
tarjeta abierta escrita desde un evento de puntero, con el plugin de prueba `plugins_prueba/panel_vivo`."""
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QTableWidget  # noqa: E402

from omnicad import api, sdk, sdk_interfaz  # noqa: E402
from omnicad.sdk_tarjeta import Tarjeta  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.comandos.plugins import crear_comando  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402
import test_sdk_ejemplos  # noqa: E402
from test_sdk_ejemplos import _llamar  # noqa: E402

activar = test_sdk_ejemplos.activar      # fixture: empaqueta, instala y carga el plugin

CARPETA = str(Path(__file__).parent / "plugins_prueba" / "panel_vivo")     # ruta absoluta: `activar` la respeta
PIEZAS, AGREGAR, QUITAR, LOSAS = (f"plugin_vivo__{n}" for n in ("piezas", "agregar", "quitar", "losas_v1"))
ABAJO = [0.0, 0.0, -1.0]


def _rayo(x, y):
    return [[x, y, 100.0], ABAJO]


def _receta(doc):
    """La receta sin el contador de ids (abrir y cancelar una tarjeta gasta uno sin dejar pasos)."""
    return json.loads(json.dumps({k: v for k, v in doc.a_dict().items() if k != "contador"}))


# ---------------------------------------------------------------- los datos, sin Qt

@pytest.mark.parametrize("crear", [
    lambda: sdk.Boton("", "agregar"), lambda: sdk.Boton("Ok", "con__doble"), lambda: sdk.Boton("Ok", "Mayus"),
    lambda: sdk.Boton("Ok", "agregar", {"x": object()}), lambda: sdk.Tabla(["a"], [], al_elegir="plugin_x__y")])
def test_un_boton_o_una_fila_mal_armados_se_rechazan(crear):
    with pytest.raises(ValueError):
        crear()


def test_los_bloques_con_accion_salen_con_el_nombre_de_su_herramienta():
    r = sdk_interfaz.resultado_de_panel(["hola", sdk.Tabla(["a"], [(1,)], al_elegir="quitar"),
                                         sdk.Boton("Agregar", "agregar", {"lado": "30 mm"})], "plugin_vivo__")
    assert r["blocks"][1]["on_select"] == "plugin_vivo__quitar"
    assert r["blocks"][2] == {"type": "button", "text": "Agregar", "tool": "plugin_vivo__agregar",
                              "values": {"lado": "30 mm"}}
    assert "on_select" not in sdk_interfaz.resultado_de_panel([sdk.Tabla(["a"], [])], "p__")["blocks"][0]


# ---------------------------------------------------------------- MCP / CLI

def test_el_panel_por_mcp_nombra_sus_acciones_y_cada_una_es_un_solo_deshacer(activar):
    activar(CARPETA)
    sesion = api.Sesion()
    bloques = _llamar(sesion, PIEZAS)["blocks"]
    assert bloques[1]["on_select"] == QUITAR and bloques[2]["tool"] == AGREGAR
    antes = _receta(sesion.doc)
    _llamar(sesion, bloques[2]["tool"], values=bloques[2]["values"])
    assert len(sesion.doc.estado_final.cuerpos) == 1 and len(sesion.doc._deshacer) == 1
    assert _llamar(sesion, PIEZAS)["blocks"][1]["rows"] == [["op1.c1"]]
    _llamar(sesion, QUITAR, values={"fila": 0})
    assert not sesion.doc.estado_final.cuerpos
    fallo = api.llamar(sesion, QUITAR, {"values": {"fila": 3}})          # no hay esa fila: nada a medias
    assert not fallo["ok"] and not sesion.doc.estado_final.cuerpos
    _llamar(sesion, "undo")
    _llamar(sesion, "undo")
    assert _receta(sesion.doc) == antes


def test_la_tarjeta_se_escribe_con_los_mismos_controles_que_el_mcp(activar):
    activar(CARPETA)
    sesion = api.Sesion()
    antes = _receta(sesion.doc)
    r = _llamar(sesion, "send_plugin_input", card={"command": LOSAS, "values": {"lado": "10 mm"}},
                events=[{"tipo": "presionar", "rayo": _rayo(30, 10)}, {"tipo": "soltar", "rayo": _rayo(30, 10)}])
    assert r["events"][0]["claimed"] and r["card"]["values"]["celdas"] == [[0, 0], [1, 0]]
    assert "accepted" not in r and _receta(sesion.doc) == antes          # sin accept no se toca el diseño
    r = _llamar(sesion, "send_plugin_input", card={"command": LOSAS, "values": {"lado": "20 mm"}, "accept": True},
                events=[{"tipo": "presionar", "rayo": _rayo(30, 10)}, {"tipo": "soltar", "rayo": _rayo(30, 10)}])
    assert r["accepted"] and len(sesion.doc._deshacer) == 1
    volumen = sum(c["volume"] for c in _llamar(sesion, "get_scene_info")["bodies"])
    assert volumen == pytest.approx(2 * 20 * 20 * 5)         # la celda de la tarjeta (0,0) más la del clic (1,0)
    _llamar(sesion, "undo")
    assert _receta(sesion.doc) == antes


@pytest.mark.parametrize("tarjeta", [
    {"command": "plugin_vivo__no_existe"}, {"command": LOSAS, "values": {"nada": 1}},
    {"command": LOSAS, "values": {"celdas": [[9, 9]]}}, {"command": LOSAS, "accept": "false"}])
def test_una_tarjeta_mal_pedida_se_rechaza_sin_tocar_el_diseno(activar, tarjeta):
    activar(CARPETA)
    sesion = api.Sesion()
    antes = _receta(sesion.doc)
    r = api.llamar(sesion, "send_plugin_input", {"card": tarjeta, "events": [{"tipo": "mover", "xy": [0, 0]}]})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS" and _receta(sesion.doc) == antes


def test_escribir_valida_y_no_cambia_nada_si_falla(activar):
    activar(CARPETA)
    campos, params = sdk.COMANDOS_VISUALES[LOSAS][1], sdk.COMANDOS_VISUALES[LOSAS][0].PARAMS
    escritos = []
    doc = Documento()
    tarjeta = Tarjeta(LOSAS, campos, params, {"celdas": [[0, 0]], "lado": "20 mm", "alto": "5 mm"}, doc, escritos.append)
    for malo in ({"nada": 1}, {"celdas": [[9, 9]]}, {"celdas": "x"}):
        with pytest.raises(ValueError):
            tarjeta.escribir(**malo)
    assert escritos == [] and tarjeta.valores["celdas"] == [[0, 0]]
    tarjeta.escribir(celdas=[[1, 1]], alto="8 mm")
    assert escritos == [{"celdas": [[1, 1]], "alto": "8 mm"}] and tarjeta.valores["alto"] == "8 mm"
    tarjeta.valores["lado"] = "otro"                       # `valores` es una copia
    assert tarjeta.valores["lado"] == "20 mm"


# ---------------------------------------------------------------- en la ventana

@pytest.fixture
def ventana(activar, monkeypatch, tmp_path):
    activar(CARPETA)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "p.ini"))
    for tipo, declaracion in sdk.COMANDOS_VISUALES.items():
        monkeypatch.setitem(CATALOGO, tipo, crear_comando(tipo, declaracion))
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1300, 900)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def _boton(panel, texto):
    return next(b for b in panel.findChildren(QPushButton) if b.text() == texto)


def test_el_panel_vivo_el_boton_y_la_fila_corren_acciones_y_se_recalcula(ventana):
    v = ventana
    oyentes = len(v.doc._oyentes)
    panel = v.ejecutar_comando(CATALOGO[PIEZAS]())
    QApplication.processEvents()
    assert panel.findChild(QTableWidget).rowCount() == 0 and len(v.doc._oyentes) == oyentes + 1
    _boton(panel, "Agregar una losa").click()
    QApplication.processEvents()
    tabla = panel.findChild(QTableWidget)
    assert tabla.rowCount() == 1 and len(v.doc.estado_final.cuerpos) == 1 and len(v.doc._deshacer) == 1
    v.doc.deshacer()                       # un cambio de fuera (deshacer) también lo recalcula
    QApplication.processEvents()
    assert panel.findChild(QTableWidget).rowCount() == 0
    _boton(panel, "Agregar una losa").click()
    _boton(panel, "Agregar una losa").click()
    QApplication.processEvents()
    tabla = panel.findChild(QTableWidget)
    assert tabla.rowCount() == 2
    QTest.qWait(150)                       # la tarjeta crece con las filas: la tabla no queda cortada
    assert tabla.parentWidget().height() >= tabla.geometry().bottom()
    tabla.cellClicked.emit(0, 0)           # tocar la fila 0 corre `quitar` con {"fila": 0}
    QApplication.processEvents()
    assert panel.findChild(QTableWidget).rowCount() == 1 and len(v.doc.estado_final.cuerpos) == 1
    assert panel.boton_ok.text() == "Cerrar" and panel.boton_cancelar.isHidden()
    panel.cancelar()
    QApplication.processEvents()
    assert len(v.doc._oyentes) == oyentes               # cerrada la tarjeta, deja de escuchar al documento


def test_la_fila_de_la_tabla_se_activa_con_enter_y_espacio_y_entra_en_el_orden_de_tab(ventana):
    v = ventana
    panel = v.ejecutar_comando(CATALOGO[PIEZAS]())
    for _ in range(4):
        _boton(panel, "Agregar una losa").click()
    QApplication.processEvents()
    tabla = panel.findChild(QTableWidget)
    assert tabla.rowCount() == 4 and len(v.doc.estado_final.cuerpos) == 4
    # Tab: la tabla va antes del botón, como en el panel, y al llegar con Tab ya hay una fila marcada
    cadena, w = [], tabla.nextInFocusChain()
    while w is not tabla and len(cadena) < 60:             # tras la tabla (y sus partes internas) viene el botón
        cadena.append(w)
        w = w.nextInFocusChain()
    con_tab = [w for w in cadena if w.focusPolicy() & Qt.TabFocus and w.isVisible() and w.isEnabled()]
    assert con_tab[0] is _boton(panel, "Agregar una losa")
    tabla.setFocus(Qt.TabFocusReason)
    QApplication.processEvents()
    assert tabla.currentRow() == 0
    QTest.keyClick(tabla, Qt.Key_Down)                     # la fila 1
    QTest.keyClick(tabla, Qt.Key_Return)                   # Enter corre `quitar` con {"fila": 1}
    QApplication.processEvents()
    tabla = panel.findChild(QTableWidget)
    assert tabla.rowCount() == 3 and len(v.doc.estado_final.cuerpos) == 3
    tabla.setFocus(Qt.TabFocusReason)
    QApplication.processEvents()
    assert tabla.currentRow() == 0
    QTest.keyClick(tabla, Qt.Key_Space)                    # Espacio sobre la fila marcada (la 0)
    QApplication.processEvents()
    assert panel.findChild(QTableWidget).rowCount() == 2 and len(v.doc.estado_final.cuerpos) == 2
    panel.cancelar()
    QApplication.processEvents()


def test_una_tabla_sin_accion_no_reacciona_al_teclado(ventana):
    from omnicad.ui import panel_plugins
    simple = panel_plugins._tabla(sdk.Tabla(["a"], [("1",), ("2",)]))
    assert not hasattr(simple, "fila_activada")
    QTest.keyClick(simple, Qt.Key_Return)                  # no hace nada ni falla


def test_la_accion_que_falla_se_ve_en_un_renglon_y_no_cambia_el_diseno(ventana, monkeypatch):
    v = ventana
    panel = v.ejecutar_comando(CATALOGO[PIEZAS]())
    antes = _receta(v.doc)
    vivo = panel.findChild(type(panel.widgets["contenido"]))
    vivo._accion("quitar", {"fila": 4})
    QApplication.processEvents()
    assert _receta(v.doc) == antes and "No hay un cuerpo" in " ".join(
        w.text() for w in panel.findChildren(type(panel.mensaje)) if hasattr(w, "text"))
    panel.cancelar()


def _clic(widget, punto):
    p = QPointF(punto)
    for tipo, apretados in ((QMouseEvent.MouseButtonPress, Qt.LeftButton), (QMouseEvent.MouseButtonRelease, Qt.NoButton)):
        QApplication.sendEvent(widget, QMouseEvent(tipo, p, widget.mapToGlobal(p), Qt.LeftButton, apretados,
                                                   Qt.NoModifier))


def test_un_clic_en_la_vista_escribe_la_tarjeta_y_aceptar_es_un_deshacer(ventana):
    v, visor = ventana, ventana.visor
    panel = v.ejecutar_comando(CATALOGO[LOSAS]())
    QApplication.processEvents()
    antes, camara = _receta(v.doc), visor.matriz_mvp().copy()
    assert panel.valores["celdas"] == [[0, 0]]
    _clic(visor, visor.proyectar([30, 10, 0]).toPoint())           # el centro de la celda [1, 0]
    assert panel.valores["celdas"] == [[0, 0], [1, 0]] and _receta(v.doc) == antes      # solo la tarjeta
    _clic(visor, visor.proyectar([10, 10, 0]).toPoint())           # la celda [0, 0] ya estaba: se apaga
    assert panel.valores["celdas"] == [[1, 0]]
    _clic(visor, visor.proyectar([500, 500, 0]).toPoint())         # fuera de la rejilla: de nadie
    assert panel.valores["celdas"] == [[1, 0]] and v.entrada_plugins.entrada.duenio is None
    assert (visor.matriz_mvp() == camara).all()
    panel.cancelar()                                               # Esc/Cancelar: el diseño sigue como estaba
    QApplication.processEvents()
    assert _receta(v.doc) == antes

    panel = v.ejecutar_comando(CATALOGO[LOSAS]())
    _clic(visor, visor.proyectar([30, 10, 0]).toPoint())
    panel.aceptar()
    QApplication.processEvents()
    assert len(v.doc._deshacer) == 1 and len(v.doc.estado_final.cuerpos) == 2
    v.doc.deshacer()
    assert _receta(v.doc) == antes
