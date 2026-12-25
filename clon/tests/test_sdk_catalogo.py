"""P-394 · Catálogo único de herramientas: ID estable, ocultar sin desregistrar, ubicar en la cinta y en las sugerencias
por contexto, y volver a fábrica; en la ventana, en Preferencias › Cinta y por MCP/CLI."""
import json

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton

from omnicad import api, sdk
from omnicad.api import cinta_personal as cp
from omnicad.restricciones import Boceto
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import OpBoceto, Operacion
from omnicad.ui.comandos import CATALOGO, POR_TIPO, registrar
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.preferencias import DialogoPreferencias, Preferencias
from omnicad.ui.ventana import VentanaPrincipal

from test_sdk_ejemplos import EXTRUSION, _boceto, _extruir, _solido, activar  # noqa: F401


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ajustes(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNICAD_AJUSTES_INI", str(tmp_path / "a.ini"))
    return QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)


@pytest.fixture
def extrusion(activar, monkeypatch):  # noqa: F811
    """El ejemplo 04 cargado y publicado como al arrancar la app."""
    activar("04_extrusion")
    monkeypatch.setitem(cp.COMANDOS, EXTRUSION, ("Extruir perfiles", ""))
    comando = crear_comando(EXTRUSION, sdk.COMANDOS_VISUALES[EXTRUSION])
    monkeypatch.setitem(CATALOGO, EXTRUSION, comando)
    monkeypatch.setitem(POR_TIPO, EXTRUSION, comando)
    registrar(comando)


def _llamar(herramienta, **args):
    r = api.llamar(api.Sesion(), herramienta, args)
    assert r["ok"], r
    return r["result"]


def _fila(clave):
    return next(f for f in _llamar("list_tool_catalog", query=clave)["tools"] if f["tool"] == clave)


# ---------------------------------------------------------------- declaración (sin Qt)

class _Op(Operacion):
    TIPO = "plugin_prueba__catalogo_v1"
    ETIQUETA = "Prueba"
    PARAMS = {"caras": [], "extra": None}


def _plugin(**ubicacion):
    plugin = sdk.Plugin(2)
    plugin.operacion(_Op)
    plugin.comando(_Op, [("caras", "Caras", "caras"), ("extra", "Plano", "plano", {"opcional": True})],
                   icono="caja", ayuda="x", **ubicacion)
    return plugin


def test_el_contexto_sale_del_primer_campo_obligatorio_o_de_lo_declarado():
    assert sdk._validar_ubicaciones(_plugin()) == {_Op.TIPO: (None, ("cara",))}
    declarado = _plugin(pestana="SÓLIDO", grupo="MODIFICAR", contexto=("cuerpo",))
    assert sdk._validar_ubicaciones(declarado) == {_Op.TIPO: ("SÓLIDO/MODIFICAR", ("cuerpo",))}
    assert sdk._validar_ubicaciones(_plugin(contexto=())) == {_Op.TIPO: (None, ())}


@pytest.mark.parametrize("ubicacion", [
    {"pestana": "SÓLIDO"}, {"pestana": "SÓLIDO", "grupo": "NADA"}, {"pestana": "SÓLIDO", "grupo": "FAVORITAS"},
    {"pestana": "BOCETO", "grupo": "CREAR"}, {"contexto": "perfil"}, {"contexto": ("vertice",)},
])
def test_una_ubicacion_que_no_existe_no_carga(ubicacion):
    with pytest.raises(ValueError, match="sección|contexto"):
        sdk._validar_ubicaciones(_plugin(**ubicacion))


def test_lo_roto_en_la_preferencia_se_ignora():
    roto = {"extruir": {"visible": False, "contextos": ["perfil", "nada"]}, "no_existe": {"visible": False},
            "sk_terminar": {"visible": False}, "medir": 3}
    assert cp.leer_catalogo(json.dumps(roto)) == {"extruir": {"visible": False, "contextos": ["perfil"]}}
    assert cp.leer_catalogo("{") == {} == cp.leer_catalogo("[1]")


def test_la_tira_deja_lugar_a_lo_agregado_sin_pasar_del_maximo():
    from omnicad.ui.sugerencias import MAXIMO, comandos_sugeridos
    catalogo = {c: {"contextos": ["cara"]} for c in ("seccion", "boceto", "combinar")}
    claves = comandos_sugeridos({"cara", "cara_plana"}, cp.COMANDOS, catalogo=catalogo)
    assert len(claves) == MAXIMO and claves[0] == "extruir_cara"
    assert claves[-cp.EXTRAS:] == ["seccion", "boceto"]
    assert "combinar" in comandos_sugeridos({"cara"}, cp.COMANDOS, maximo=None, catalogo=catalogo)


# ---------------------------------------------------------------- MCP/CLI

def test_api_lista_oculta_sugiere_y_vuelve_a_fabrica(extrusion, ajustes):
    fila = _fila(EXTRUSION)
    assert fila == {"tool": EXTRUSION, "title": "Extruir perfiles", "source": "extrusion", "visible": True,
                    "ribbon": [], "menu": "SÓLIDO/CREAR", "submenu": None, "contexts": ["perfil"], "right_click": [], "disabled": None}
    assert _fila("extruir")["source"] == "omnicad" and "SÓLIDO/CREAR" in _fila("extruir")["ribbon"]

    _llamar("set_tool_visibility", tools=[EXTRUSION, "extruir"], visible=False)
    _llamar("set_tool_suggestions", tool=EXTRUSION, contexts=["cuerpo", "cara"])
    _llamar("set_ribbon_section", section="SÓLIDO/CREAR", tools=[EXTRUSION])
    assert _fila(EXTRUSION)["contexts"] == ["cara", "cuerpo"] and _fila(EXTRUSION)["ribbon"] == ["SÓLIDO/CREAR"]
    assert {f["tool"] for f in _llamar("list_tool_catalog", hidden=True)["tools"]} == {EXTRUSION, "extruir"}
    sesion, _ = _boceto((0, 0, 20, 30))     # ocultar no desregistra: el agente la sigue usando
    _extruir(sesion)
    assert _solido(sesion) == pytest.approx(6000)

    _llamar("set_tool_suggestions", tool=EXTRUSION)
    assert _fila(EXTRUSION)["contexts"] == ["perfil"] and not _fila(EXTRUSION)["visible"]
    _llamar("reset_ribbon")
    assert _fila(EXTRUSION) == fila and _llamar("list_tool_catalog", hidden=True)["tools"] == []


@pytest.mark.parametrize("herramienta, args", [
    ("set_tool_visibility", {"tools": ["no_existe"], "visible": False}),
    ("set_tool_visibility", {"tools": ["extruir", "sk_terminar"], "visible": False}),
    ("set_tool_suggestions", {"tool": "extruir", "contexts": ["vertice"]}),
])
def test_api_rechaza_lo_que_no_existe_sin_guardar_nada(ajustes, herramienta, args):
    r = api.llamar(api.Sesion(), herramienta, args)
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r
    assert _llamar("list_tool_catalog", hidden=True)["tools"] == []


# ---------------------------------------------------------------- en la ventana

@pytest.fixture
def ventana(qapp, extrusion, ajustes, tmp_path):
    doc = Documento()
    boceto = Boceto()
    boceto.agregar_rectangulo((0, 0), (20, 30))
    doc.agregar(OpBoceto(doc.nuevo_id(), "Boceto1", boceto=boceto))
    v = VentanaPrincipal(doc, prefs=Preferencias(QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)))
    v.resize(1500, 900)
    v.show()
    qapp.processEvents()
    v.visor.vista("arriba")
    QTest.qWait(10)
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    qapp.processEvents()


def _menu(v, seccion):
    """Las claves del menú «CREAR ▾» de la sección."""
    boton = next(b for b in v.cinta.pila.widget(0).findChildren(QToolButton) if b.property("seccion_cinta") == seccion)
    return [a.property("clave") for a in boton.menu().actions() if a.property("clave")]


def _botones(v):
    """Las claves de los botones grandes de la pestaña SÓLIDO."""
    return {b.defaultAction().property("clave")
            for b in v.cinta.pila.widget(0).findChildren(QToolButton, "boton_cinta")} - {"menu_plugins"}   # no se oculta


def _elegir_perfil(v):
    v._seleccionar([])
    QTest.mouseClick(v.visor, Qt.LeftButton, Qt.NoModifier, v.visor.proyectar((10, 15, 0)).toPoint())
    QApplication.processEvents()


def test_el_plugin_sale_junto_a_extruir_y_se_abre_con_el_perfil_puesto(ventana):
    v = ventana
    assert EXTRUSION in _menu(v, "SÓLIDO/CREAR")
    _elegir_perfil(v)
    assert v.tira.claves == ["extruir", "revolucion", EXTRUSION]
    boton = next(b for b in v.tira.findChildren(QToolButton) if b.text() == "Extruir perfiles")
    QTest.mouseClick(boton, Qt.LeftButton)
    QApplication.processEvents()
    assert v.panel is not None and len(v.panel.valores["perfiles"]) == 1


def test_ocultar_saca_de_cinta_y_sugerencias_sin_desregistrar(ventana):
    v = ventana
    antes = _menu(v, "SÓLIDO/CREAR")
    _llamar("set_tool_visibility", tools=["extruir", EXTRUSION], visible=False)
    v.prefs.q.sync()
    v.aplicar_preferencias()
    assert not {"extruir", EXTRUSION} & set(_menu(v, "SÓLIDO/CREAR")) and "extruir" not in _botones(v)
    _elegir_perfil(v)
    assert v.tira.claves == ["revolucion"]
    assert v.acciones["extruir"].isEnabled() and v.acciones[EXTRUSION].isEnabled()     # atajo y buscador siguen
    _llamar("reset_ribbon")
    v.prefs.q.sync()
    v.aplicar_preferencias()
    assert _menu(v, "SÓLIDO/CREAR") == antes and v.tira.claves == ["extruir", "revolucion", EXTRUSION]
    v.cinta.personalizar({}, ocultas=set(cp.COMANDOS))          # todo oculto: grupos vacíos, sin romper la cinta
    assert not _botones(v) - {"asistente"} and not _menu(v, "SÓLIDO/CREAR")


def test_mostrar_con_una_clave_mala_no_guarda_nada(ajustes):
    _llamar("set_tool_visibility", tools=["extruir"], visible=False)
    r = api.llamar(api.Sesion(), "set_tool_visibility", {"tools": ["extruir", "no_existe"], "visible": True})
    assert not r["ok"] and [f["tool"] for f in _llamar("list_tool_catalog", hidden=True)["tools"]] == ["extruir"]


# ---------------------------------------------------------------- Preferencias › Cinta

def test_la_pagina_oculta_con_la_casilla_sugiere_con_clic_derecho_y_restaura(qapp, extrusion, tmp_path):
    prefs = Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat))
    dlg = DialogoPreferencias(prefs, inicial="cinta")
    dlg.show()
    pagina = dlg.controles["cinta/personal"]
    item = next(pagina.lista.item(i) for i in range(pagina.lista.count())
                if pagina.lista.item(i).data(Qt.UserRole) == "extruir")
    assert item.checkState() == Qt.Checked
    pagina.lista.scrollToItem(item)
    zona = pagina.lista.visualItemRect(item)
    QTest.mouseClick(pagina.lista.viewport(), Qt.LeftButton, Qt.NoModifier,      # la casilla, a la izquierda del ícono
                     QPoint(zona.left() + 10, zona.center().y()))
    assert item.checkState() == Qt.Unchecked
    menu = pagina.menu_de("extruir")
    marcadas = {a.text(): a for a in menu.actions() if a.isCheckable()}
    assert marcadas["Un perfil"].isChecked() and not marcadas["Un cuerpo"].isChecked()
    marcadas["Un cuerpo"].trigger()
    dlg._aplicar()
    assert cp.leer_catalogo(prefs["cinta/catalogo"]) == {"extruir": {"visible": False,
                                                                     "contextos": ["perfil", "cuerpo"]}}
    pagina.b_restaurar.click()
    dlg._aplicar()
    assert prefs["cinta/catalogo"] == "{}" and item.checkState() == Qt.Checked
    dlg.close()
