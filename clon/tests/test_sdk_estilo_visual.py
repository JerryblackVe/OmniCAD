# -*- coding: utf-8 -*-
"""P-514 · SDK 1.60: un plugin declara un estilo visual con nombre (`plugin.estilo_visual`) que sale en el menú Estilo
visual, se aplica con `set_visual_style(plugin_style=...)` (MCP/CLI) y se guarda con el archivo. Ejemplo 20_personalizar."""
import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api, sdk, sdk_recarga  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui import temas  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402

from test_sdk_ejemplos import activar  # noqa: E402,F401

ESTILO = "plugin_estilo__plano"


@pytest.fixture(autouse=True)
def aislados(monkeypatch):
    monkeypatch.setattr(temas, "PLUGINS", {})
    monkeypatch.setattr(sdk, "MENUS", {})
    monkeypatch.setattr(sdk, "ICONOS", {})


def _llamar(sesion, herramienta, **args):
    respuesta = api.llamar(sesion, herramienta, args)
    assert respuesta["ok"], respuesta
    return respuesta["result"]


# ---------------------------------------------------------------- declarar y validar

def test_se_valida_el_estilo_y_el_entorno_y_los_efectos():
    plugin = sdk.Plugin(2)
    plugin.estilo_visual("plano", {"style": "wireframe", "environment": "luz_suave", "shadows": False}, titulo="Plano")
    assert sdk._validar_estilos(plugin, "prueba") == {"plugin_prueba__plano": {
        "plugin": "prueba", "titulo": "Plano",
        "params": {"style": "wireframe", "environment": "luz_suave", "shadows": False}}}


@pytest.mark.parametrize("params, mensaje", [
    ({}, "al menos uno"),
    ({"color": "rojo"}, "al menos uno"),
    ({"style": "pintura"}, "style es"),
    ({"environment": "marte"}, "no existe"),
    ({"shadows": "si"}, "verdadero o falso"),
])
def test_un_estilo_mal_declarado_no_carga_y_dice_por_que(params, mensaje):
    plugin = sdk.Plugin(2)
    plugin.estilo_visual("malo", params)
    with pytest.raises(ValueError, match=mensaje):
        sdk._validar_estilos(plugin, "prueba")


def test_nombre_titulo_y_repetido_fallan_al_escribirlos():
    plugin = sdk.Plugin(2)
    plugin.estilo_visual("a", {"shadows": True})
    with pytest.raises(ValueError, match="repetido"):
        plugin.estilo_visual("a", {"shadows": False})
    with pytest.raises(ValueError, match="Nombre"):
        plugin.estilo_visual("Mal Nombre", {"shadows": True})
    with pytest.raises(ValueError, match="título"):
        plugin.estilo_visual("b", {"shadows": True}, titulo="x" * 41)
    with pytest.raises(ValueError, match="dict"):
        plugin.estilo_visual("c", ["shadows"])


# ---------------------------------------------------------------- MCP/CLI, archivo y recarga

def test_set_visual_style_aplica_el_estilo_lo_guarda_y_lo_pisa_a_mano(activar):  # noqa: F811
    activar("20_personalizar")
    assert sdk.ESTILOS_VISUALES[ESTILO]["titulo"] == "Plano sin sombras" and sdk.ofrece("estilo_visual_de_plugin")
    s = api.Sesion()
    consulta = _llamar(s, "set_visual_style")
    assert consulta["plugin_style"] is None and consulta["plugin_styles"] == {ESTILO: "Plano sin sombras"}
    r = _llamar(s, "set_visual_style", plugin_style=ESTILO)
    assert (r["style"], r["environment"], r["plugin_style"]) == ("shaded_visible_edges", "luz_suave", ESTILO)
    assert r["effects"]["shadows"] is False and r["effects"]["reflections"] is False and r["effects"]["ground_plane"] is None
    assert json.loads(json.dumps(s.doc.espacios["visor"]))["estilo"]["plugin"] == ESTILO     # viaja con el archivo
    r = _llamar(s, "set_visual_style", plugin_style=ESTILO, style="wireframe", shadows=True)  # lo manual pisa al estilo
    assert (r["style"], r["effects"]["shadows"], r["plugin_style"]) == ("wireframe", True, ESTILO)
    r = _llamar(s, "set_visual_style", style="shaded")                                          # a mano deja de ser el del plugin
    assert r["plugin_style"] is None and r["environment"] == "luz_suave"
    assert _llamar(s, "set_visual_style", clear=True)["plugin_style"] is None


def test_estilo_inexistente_falla_con_pista_y_deshacer_lo_saca(activar):  # noqa: F811
    activar("20_personalizar")
    s = api.Sesion()
    r = api.llamar(s, "set_visual_style", {"plugin_style": "plugin_nada__x"})
    assert not r["ok"] and ESTILO in " ".join(r.get("pistas", []))
    _llamar(s, "set_visual_style", plugin_style=ESTILO)
    _llamar(s, "undo")
    assert _llamar(s, "set_visual_style")["plugin_style"] is None


def test_sacar_el_plugin_quita_el_estilo_pero_el_archivo_conserva_lo_aplicado(activar):  # noqa: F811
    activar("20_personalizar")
    s = api.Sesion()
    _llamar(s, "set_visual_style", plugin_style=ESTILO)
    sdk_recarga._quitar("estilo")
    assert sdk.ESTILOS_VISUALES == {}
    r = _llamar(s, "set_visual_style")
    assert (r["style"], r["environment"]) == ("shaded_visible_edges", "luz_suave") and r["plugin_styles"] == {}


# ---------------------------------------------------------------- la ventana

@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ventana(qapp, activar, tmp_path):  # noqa: F811
    activar("20_personalizar")
    v = VentanaPrincipal(Documento(), prefs=Preferencias(QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)))
    v.resize(1500, 900)
    v.show()
    qapp.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    qapp.processEvents()


def test_el_menu_estilo_visual_lista_el_estilo_del_plugin_y_elegirlo_cambia_el_visor(ventana):
    barra = ventana.barra_nav
    menu = barra._sub_estilos
    menu.aboutToShow.emit()
    accion = next(a for a in menu.actions() if a.text() == "Plano sin sombras")
    assert not accion.isChecked()
    accion.trigger()
    assert ventana.visor.config.estilo_visual == "sombreado_aristas" and ventana.visor.config.entorno == "luz_suave"
    assert ventana.visor.config.efectos["sombra_suelo"] is False
    assert ventana.doc.espacios["visor"]["estilo"]["plugin"] == ESTILO
    menu.aboutToShow.emit()
    assert next(a for a in menu.actions() if a.text() == "Plano sin sombras").isChecked()
    ventana.cambiar_vista("estilo_visual", "alambrico")          # a mano después: el del plugin ya no figura en uso
    menu.aboutToShow.emit()
    assert not next(a for a in menu.actions() if a.text() == "Plano sin sombras").isChecked()
    sdk_recarga._quitar("estilo")
    menu.aboutToShow.emit()
    assert all(a.text() != "Plano sin sombras" for a in menu.actions())


def test_b1232_elegir_a_mano_despues_del_estilo_del_plugin_lo_guarda_el_archivo(ventana):
    """El documento guarda lo que se eligió a último momento y no el marcador del plugin: al reabrir no vuelve el del plugin."""
    ventana.estilo_de_plugin(ESTILO)
    ventana.cambiar_vista("estilo_visual", "alambrico")
    estilo = ventana.doc.espacios["visor"]["estilo"]
    assert "plugin" not in estilo and estilo["estilo"] == "wireframe" and estilo["entorno"] == "luz_suave"
    ventana.estilo_de_plugin(ESTILO)
    ventana.cambiar_vista("entorno", "luz_calida")
    estilo = ventana.doc.espacios["visor"]["estilo"]
    assert "plugin" not in estilo and estilo["entorno"] == "luz_calida" and estilo["estilo"] == "shaded_visible_edges"
    ventana.estilo_de_plugin(ESTILO)
    ventana.cambiar_vista("efecto:sombra_suelo", True)
    estilo = ventana.doc.espacios["visor"]["estilo"]
    assert "plugin" not in estilo and estilo["efectos"]["sombras"] is True and estilo["efectos"]["reflejos"] is False
    ventana.aplicar_estado_visor()                       # reabrir: la vista queda como se eligió, no como el plugin
    assert ventana.visor.config.efectos["sombra_suelo"] is True and ventana.visor.config.entorno == "luz_suave"

def test_b1234_el_estilo_del_plugin_tras_elegir_a_mano_cambia_tambien_la_vista(ventana):
    """Plugin, luego un entorno a mano y de nuevo el plugin: la vista toma el entorno del plugin y no se queda con el de la mano."""
    ventana.estilo_de_plugin(ESTILO)
    ventana.cambiar_vista("entorno", "luz_calida")
    assert ventana.visor.config.entorno == "luz_calida"
    ventana.estilo_de_plugin(ESTILO)
    assert ventana.doc.espacios["visor"]["estilo"]["entorno"] == "luz_suave"
    assert ventana.visor.config.entorno == "luz_suave"
