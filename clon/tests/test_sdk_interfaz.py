"""P-430 · SDK 1.23: lo que un plugin suma a la interfaz además de la tarjeta (clic derecho por selección, barras de
botones y paneles con tablas, gráficos e imágenes) y lo mismo por MCP/CLI."""
import json
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QLabel, QTableWidget, QToolButton

from omnicad import api, sdk, sdk_interfaz
from omnicad.api import cinta_personal
from omnicad.timeline.operaciones import OpPrimitiva
from omnicad.ui.comandos import CATALOGO
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.panel_plugins import contenido
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.puente import PuenteAgentes
from omnicad.ui.ventana import VentanaPrincipal

import test_sdk_ejemplos

activar = test_sdk_ejemplos.activar      # fixture: empaqueta, instala y carga el ejemplo

PINTAR, PIEZAS, BARRA = (f"plugin_mirador__{n}" for n in ("pintar", "piezas", "herramientas"))
PNG = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\x0dIHDR" + (3).to_bytes(4, "big") + (2).to_bytes(4, "big") + b"\0" * 9


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _llamar(sesion, nombre, **argumentos):
    respuesta = api.llamar(sesion, nombre, argumentos)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


def _caja():
    sesion = api.Sesion()
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), forma="caja"))
    return sesion


# ---------------------------------------------------------------- los datos

def test_un_panel_de_texto_sigue_igual_y_los_bloques_viajan_como_datos():
    assert sdk_interfaz.resultado_de_panel("hola") == {"text": "hola"}
    tabla = sdk.Tabla(["a", "b"], [(1, None)])
    grafico = sdk.Grafico(["x", "y"], [1, 2], tipo="lineas", titulo="t")
    r = sdk_interfaz.resultado_de_panel(["uno", tabla, grafico, sdk.Imagen(PNG, "dibujo")])
    assert r["text"] == "uno"
    assert [b["type"] for b in r["blocks"]] == ["text", "table", "chart", "image"]
    assert r["blocks"][1] == {"type": "table", "columns": ["a", "b"], "rows": [["1", ""]]}
    assert r["blocks"][2] == {"type": "chart", "kind": "line", "title": "t", "labels": ["x", "y"], "values": [1.0, 2.0]}
    assert r["blocks"][3] == {"type": "image", "text": "dibujo", "width": 3, "height": 2}
    assert r["image"].png == PNG


@pytest.mark.parametrize("crear", [
    lambda: sdk.Tabla([], []),
    lambda: sdk.Tabla(["a"] * 17, []),
    lambda: sdk.Tabla(["a"], [(1, 2)]),
    lambda: sdk.Tabla(["a"], ["x"]),
    lambda: sdk.Tabla(["a"], [(1,)] * 1001),
    lambda: sdk.Tabla(["a"], [({},)]),
    lambda: sdk.Grafico([], []),
    lambda: sdk.Grafico(["x"], [1, 2]),
    lambda: sdk.Grafico(["x"], [float("nan")]),
    lambda: sdk.Grafico(["x"], [True]),
    lambda: sdk.Grafico(["x"], [1], tipo="torta"),
    lambda: sdk.Imagen(b"GIF89a" + b"\0" * 30),
    lambda: sdk.Imagen(PNG[:16] + (5000).to_bytes(4, "big") * 2 + b"\0" * 9),
    lambda: sdk.Imagen(PNG + b"\0" * (1 << 20)),
    lambda: sdk_interfaz.bloques([1]),
    lambda: sdk_interfaz.bloques(["x"] * 21),
])
def test_datos_fuera_de_tope_se_rechazan(crear):
    with pytest.raises(ValueError):
        crear()


def test_la_altura_de_las_barras_arranca_en_cero():
    assert sdk_interfaz.altura_barra([5.0, 10.0]) == [0.5, 1.0]
    assert sdk_interfaz.altura_barra([-5.0, 5.0]) == [0.0, 1.0]
    assert sdk_interfaz.altura_barra([0.0, 0.0]) == [0.0, 0.0]


def test_una_preferencia_rota_no_oculta_nada(tmp_path):
    ajustes = QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)
    ajustes.setValue(sdk_interfaz.CLAVE_OCULTAS, "{roto")
    assert sdk_interfaz.barras_ocultas(ajustes) == set()
    assert sdk_interfaz.ver_barra(ajustes, "b", False) and sdk_interfaz.barras_ocultas(ajustes) == {"b"}
    assert sdk_interfaz.ver_barra(ajustes, "b", True) and sdk_interfaz.barras_ocultas(ajustes) == set()


@pytest.mark.parametrize("botones, mensaje", [
    (["no_existe"], "no existe el botón"), ([], "de 1 a 12"), (["extruir"] * 13, "de 1 a 12"), ("extruir", "de 1 a 12"),
])
def test_una_barra_mal_declarada_no_carga(botones, mensaje):
    plugin = sdk.Plugin(2)
    plugin.barra("b", "B", botones, ayuda="Prueba.")
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_barras(plugin, "prueba", set(), {})


def test_un_contexto_que_no_existe_no_carga():
    plugin = sdk.Plugin(2)
    plugin.panel("p", "P", ayuda="Prueba.", contexto=("vertice",))(lambda s: "")
    with pytest.raises(ValueError, match="contexto"):
        sdk._contextos("Panel «p»", plugin._contextos["p"], ())


# ---------------------------------------------------------------- el ejemplo, por MCP/CLI

def test_el_ejemplo_sale_en_el_clic_derecho_y_corre_por_api(activar, monkeypatch, tmp_path):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    activar("18_interfaz")
    for tipo in (PINTAR, PIEZAS, BARRA):        # como `sdk._publicar_comandos` al arrancar la app o la CLI
        monkeypatch.setitem(cinta_personal.COMANDOS, tipo, (sdk.COMANDOS_VISUALES[tipo][0].ETIQUETA, ""))
    filas = {f["tool"]: f for f in _llamar(api.Sesion(), "list_tool_catalog")["tools"]}
    assert filas[PINTAR]["contexts"] == ["cara"] and filas[PIEZAS]["contexts"] == ["cuerpo"]
    assert PINTAR in cinta_personal.sugeridos({"cara"}, {})[1]
    assert PIEZAS in cinta_personal.sugeridos({"cuerpo"}, {})[1] and PIEZAS not in cinta_personal.sugeridos({"cara"}, {})[1]

    sesion = _caja()
    cara = _llamar(sesion, "find_faces", selector=">Z")["faces"][0]["id"]
    antes = json.dumps(sesion.doc.a_dict(), sort_keys=True, default=str)     # texto: a_dict comparte dicts con el documento
    assert _llamar(sesion, PINTAR, values={"cara": cara})["result"] == {"body": "op1.c1"}
    assert json.dumps(sesion.doc.a_dict(), sort_keys=True, default=str) != antes
    _llamar(sesion, "undo")                                                  # se deshace de un solo paso
    assert json.dumps(sesion.doc.a_dict(), sort_keys=True, default=str) == antes
    arista = _llamar(sesion, "find_edges", selector=">Z")["edges"][0]["id"]
    assert not api.llamar(sesion, PINTAR, {"values": {"cara": arista}})["ok"]

    r = _llamar(sesion, PIEZAS)
    assert r["text"] == "Hay 1 pieza(s)."
    tabla, grafico = r["blocks"][1], r["blocks"][2]
    assert tabla["rows"] == [["Cuerpo1", "8000.0"]] and grafico["values"] == [8000.0]
    assert r["blocks"][3]["width"] == 200

    barra = _llamar(api.Sesion(), BARRA)
    assert barra == {"toolbar": BARRA, "title": "Mirador", "tools": [PINTAR, PIEZAS, "extruir"], "visible": True}
    assert _llamar(api.Sesion(), BARRA, visible=False)["visible"] is False
    assert _llamar(api.Sesion(), BARRA)["visible"] is False


# ---------------------------------------------------------------- en la ventana

def _ventana(qapp, tmp_path, monkeypatch, doc):
    for tipo, declaracion in sdk.COMANDOS_VISUALES.items():
        monkeypatch.setitem(CATALOGO, tipo, crear_comando(tipo, declaracion))     # se quitan al terminar
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    qapp.processEvents()
    return v


def test_barra_clic_derecho_y_panel_en_la_ventana(activar, qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "p.ini"))     # la API y la ventana, el mismo archivo
    activar("18_interfaz")
    sesion = _caja()
    v = _ventana(qapp, tmp_path, monkeypatch, sesion.doc)
    try:
        assert v.barras.isVisible()
        assert [(b.objectName(), b.text()) for b in v.barras.botones] == [
            (PINTAR, "Pintar esta pieza"), (PIEZAS, "Mis piezas"), ("extruir", "Extruir")]
        assert v.barras.geometry().right() <= v.area.width() and v.barras.geometry().bottom() <= v.area.height()
        assert v.barras.geometry().top() > v.area.height() / 2     # abajo, no tapada por el navegador desde el arranque

        cuerpo = next(iter(v.doc.estado_final.cuerpos))
        v._seleccionar(v._hits_cuerpos([cuerpo]))
        assert PIEZAS in [CATALOGO[c].CLAVE for c in v.tira.claves]
        assert "Mis piezas" in [f[0] for f in v._contexto_radial() if f]

        panel = v.ejecutar_comando(CATALOGO[PIEZAS]())
        qapp.processEvents()
        assert panel.findChild(QTableWidget).rowCount() == 1
        assert panel.boton_ok.text() == "Cerrar" and panel.boton_cancelar.isHidden()     # B-1116: un solo botón, no dos iguales
        assert not v.barras.isVisible()                  # con una tarjeta abierta no estorba
        assert v.ejecutar_comando(CATALOGO[BARRA]()) is None and v.panel is panel     # abrirla no cierra la tarjeta
        panel.cancelar()
        qapp.processEvents()
        assert not v.barras.isVisible()                  # el botón la cerró (estaba abierta)
        v.ejecutar_comando(CATALOGO[BARRA]())
        qapp.processEvents()
        assert v.barras.isVisible()
        v.barras.findChild(QToolButton, f"cerrar_{BARRA}").click()
        qapp.processEvents()
        assert not v.barras.isVisible() and sdk_interfaz.barras_ocultas(v.prefs.q) == {BARRA}

        assert PuenteAgentes(v).ejecutar(BARRA, {"visible": True})["ok"]      # un agente en vivo la abre y se ve
        assert v.barras.isVisible()
    finally:
        v.doc.modificado = False
        v.close()
        v.deleteLater()
        qapp.processEvents()


def test_el_contenido_muestra_texto_tabla_grafico_e_imagen_rota(qapp):
    w = contenido(["<b>no es html</b>", sdk.Tabla(["a"], [("1",)]), sdk.Grafico(["x"], [1]), sdk.Imagen(PNG)])
    w.show()
    textos = [e.text() for e in w.findChildren(QLabel)]
    assert "<b>no es html</b>" in textos and "⚠ No disponible: la imagen está rota" in textos
    assert w.findChild(QTableWidget).item(0, 0).text() == "1"
    assert not w.grab().isNull()
    w.close()
