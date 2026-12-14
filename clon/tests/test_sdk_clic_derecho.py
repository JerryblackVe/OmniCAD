# -*- coding: utf-8 -*-
"""P-513 · SDK 1.58: una herramienta de plugin en el clic derecho del timeline, el navegador, el boceto y la vista vacía,
con el ejemplo 18_interfaz, por MCP/CLI y en la ventana."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

from omnicad import api, sdk, sdk_recarga  # noqa: E402
from omnicad.api import cinta_personal as cp  # noqa: E402
from omnicad.timeline.operaciones import OpPrimitiva  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.comandos.plugins import crear_comando  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402

from test_sdk_ejemplos import activar  # noqa: E402,F401

PIEZAS = "plugin_mirador__piezas"
COMANDOS = {"plugin_prueba__a": object(), "plugin_prueba__b": object()}


@pytest.fixture(autouse=True)
def aislados(monkeypatch):
    monkeypatch.setattr(sdk, "CLIC_DERECHO", {})


def _llamar(herramienta, **args):
    respuesta = api.llamar(api.Sesion(), herramienta, args)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


# ---------------------------------------------------------------- declarar y validar

def test_resuelve_nombres_locales_y_tipos_completos_sin_repetir_lugares():
    plugin = sdk.Plugin(2)
    plugin.clic_derecho("a", ["fondo", "paso", "fondo"])
    plugin.clic_derecho("plugin_prueba__b", ("boceto",))
    assert sdk._validar_clic_derecho(plugin, "prueba", COMANDOS) == {
        "plugin_prueba__a": ("fondo", "paso"), "plugin_prueba__b": ("boceto",)}


@pytest.mark.parametrize("args, mensaje", [
    (("a", []), "lista de"),
    (("a", "fondo"), "lista de"),
    (("a", ["cielo"]), "lista de"),
])
def test_declarar_mal_los_lugares_falla_al_escribirlo(args, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        sdk.Plugin(2).clic_derecho(*args)


def test_herramienta_repetida_y_herramienta_que_no_es_del_plugin_no_cargan():
    plugin = sdk.Plugin(2)
    plugin.clic_derecho("a", ["fondo"])
    with pytest.raises(ValueError, match="repetida"):
        plugin.clic_derecho("a", ["paso"])
    plugin = sdk.Plugin(2)
    plugin.clic_derecho("nada", ["fondo"])
    with pytest.raises(ValueError, match="no es un comando"):
        sdk._validar_clic_derecho(plugin, "prueba", COMANDOS)


# ---------------------------------------------------------------- catálogo, MCP y recarga

def test_el_catalogo_lista_los_lugares_y_ocultar_la_saca(activar, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    activar("18_interfaz")
    monkeypatch.setitem(cp.COMANDOS, PIEZAS, ("Mis piezas", ""))
    assert sdk.CLIC_DERECHO[PIEZAS] == ("paso", "navegador", "boceto", "fondo")
    fila = next(f for f in _llamar("list_tool_catalog")["tools"] if f["tool"] == PIEZAS)
    assert fila["right_click"] == ["paso", "navegador", "boceto", "fondo"]
    assert cp.clic_derecho("fondo", {}) == [PIEZAS]
    _llamar("set_tool_visibility", tools=[PIEZAS], visible=False)
    catalogo = cp.leer_catalogo(QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat).value("cinta/catalogo", ""))
    assert cp.clic_derecho("fondo", catalogo) == []
    sdk_recarga._quitar("mirador")
    assert sdk.CLIC_DERECHO == {}


def test_sdk_ofrece_la_capacidad():
    assert sdk._version(sdk.VERSION_SDK) >= (1, 58) and sdk.ofrece("clic_derecho_en_la_interfaz")


# ---------------------------------------------------------------- la ventana

@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(activar, qapp, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "p.ini"))
    activar("18_interfaz")
    monkeypatch.setitem(cp.COMANDOS, PIEZAS, ("Mis piezas", ""))
    for tipo, declaracion in sdk.COMANDOS_VISUALES.items():
        monkeypatch.setitem(CATALOGO, tipo, crear_comando(tipo, declaracion))
    sesion = api.Sesion()
    sesion.doc.agregar(OpPrimitiva(sesion.doc.nuevo_id(), forma="caja"))
    v = VentanaPrincipal(sesion.doc, prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1100, 750)
    v.show()
    qapp.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    qapp.processEvents()


def _titulos(filas):
    return [f[0] for f in filas if f]


def test_la_vista_vacia_ofrece_la_herramienta_y_una_cara_elegida_no(ventana):
    assert "Mis piezas" in _titulos(ventana._contexto_radial(fondo=True))
    assert "Mis piezas" not in _titulos(ventana._contexto_radial())
    assert _titulos(ventana._filas_plugins("fondo")) == ["Mis piezas"]


def test_el_dibujo_de_un_boceto_ofrece_la_herramienta(ventana, monkeypatch):
    assert "Mis piezas" not in _titulos(ventana._contexto_radial())
    with monkeypatch.context() as m:      # se deshace antes de cerrar la ventana, que consulta el boceto
        m.setattr(type(ventana.modo_boceto), "activo", property(lambda self: True))
        assert "Mis piezas" in _titulos(ventana._contexto_radial())


def test_el_menu_del_timeline_y_del_navegador_ofrecen_la_herramienta_y_la_lanzan(ventana, monkeypatch):
    menus = []

    class MenuSinAbrir(QMenu):                      # el menú real, sin abrirlo (exec bloquearía la prueba)
        def exec(self, *a):
            menus.append(self)
    monkeypatch.setattr("omnicad.ui.panel_timeline.QMenu", MenuSinAbrir)
    tl = ventana.timeline
    tl.lista.setCurrentRow(0)
    tl._menu(tl.lista.visualItemRect(tl.lista.item(0)).center())
    accion = next(a for a in menus[-1].actions() if a.text() == "Mis piezas")
    ventana.panel = None
    accion.trigger()
    assert ventana.panel is not None and ventana.panel.comando.CLAVE == PIEZAS
    ventana.panel.cancelar()
    menu = MenuSinAbrir()
    ventana.navegador._con_plugins(menu, "navegador")
    assert [a.text() for a in menu.actions() if a.text()] == ["Mis piezas"]
    _llamar("set_tool_visibility", tools=[PIEZAS], visible=False)
    ventana.prefs.q.sync()
    ventana.aplicar_preferencias()
    assert ventana._filas_plugins("paso") == [] and ventana._filas_plugins("navegador") == []
