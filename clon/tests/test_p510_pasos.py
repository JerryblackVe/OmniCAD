"""P-510 · SDK 1.52: tarjetas en pasos (extra «paso») y tarjetas encadenadas (`siguiente`), la herramienta
`describe_plugin_card` y los dos en el manifiesto de un plugin nativo. Ejemplo: plugins_prueba/pasos."""
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api, sdk, sdk_comandos_nativos  # noqa: E402
from omnicad.nucleo import geometria as geo  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui.comando import ContextoComando  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.comandos.plugins import crear_comando  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402
import test_sdk_ejemplos  # noqa: E402

activar = test_sdk_ejemplos.activar
CARPETA = str(Path(__file__).parent / "plugins_prueba" / "pasos")
CAJITA, TAPA = "plugin_pasos__cajita_v1", "plugin_pasos__tapa_v1"


def _campos(*cuentas):
    """Un campo «entero» por número, repartidos en pasos «P0», «P1»…: `cuentas` = cuántos lleva cada paso."""
    return tuple((f"c{i}_{n}", "Campo", "entero", {"paso": f"P{i}"}) for i, c in enumerate(cuentas) for n in range(c))


# ---------------------------------------------------------------- los topes
def test_hasta_cuatro_pasos_de_quince_campos_son_sesenta():
    sdk._validar_pasos("X", _campos(15, 15, 15, 15))             # 60 campos en 4 pasos: sube del tope de 15 a 60
    sdk._validar_pasos("X", [("a", "A", "entero")] * 15)         # sin pasos sigue el tope de 15
    assert [(n, len(c)) for n, c in sdk.pasos_de(_campos(15, 2))] == [("P0", 15), ("P1", 2)]


@pytest.mark.parametrize("campos,motivo", [
    ([("a", "A", "entero")] * 16, "entre 1 y 15"),                                   # sin pasos, 16
    (_campos(16, 1), "15 campos por paso"),                                          # un paso de 16
    (_campos(1, 1, 1, 1, 1), "hasta 4 pasos"),                                       # cinco pasos
    ((*_campos(2), ("z", "Z", "entero")), "todos los que se ven"),                   # uno sin paso
    ((("a", "A", "entero", {"paso": "Uno"}), ("b", "B", "entero", {"paso": " Uno "})), "nombres distintos"),
])
def test_topes_invalidos(campos, motivo):
    with pytest.raises(ValueError, match=motivo):
        sdk._validar_pasos("X", campos)


@pytest.mark.parametrize("paso", ["", "  ", 3, "x" * 31, "a\nb"])
def test_nombre_de_paso_invalido(paso):
    clase = type("Op", (), {})
    with pytest.raises(ValueError, match="paso"):
        sdk._validar_campo(clase, ("a", "A", "entero", {"paso": paso}))


def test_paso_no_vale_en_un_campo_oculto():
    with pytest.raises(ValueError, match="paso"):
        sdk._validar_campo(type("Op", (), {}), ("a", "A", "entero", {"paso": "Uno", "oculto": True}))


def test_siguiente_es_otro_comando_del_plugin_y_sin_ciclos():
    a, b = (type(n, (), {"TIPO": f"plugin_x__{n.lower()}"}) for n in "AB")
    plugin = sdk.Plugin(sdk.VERSION_API)
    plugin._comandos = {a: ((), "", ""), b: ((), "", "")}
    comandos = {a.TIPO: None, b.TIPO: None}
    plugin._siguientes = {a: "b"}                                  # por nombre corto
    assert sdk._validar_siguientes(plugin, "x", comandos) == {a.TIPO: b.TIPO}
    plugin._siguientes = {a: b}                                    # por clase
    assert sdk._validar_siguientes(plugin, "x", comandos) == {a.TIPO: b.TIPO}
    for malo in ({a: a}, {a: "zzz"}, {a: b, b: a}):
        plugin._siguientes = malo
        with pytest.raises(ValueError, match="siguiente"):
            sdk._validar_siguientes(plugin, "x", comandos)


# ---------------------------------------------------------------- el ejemplo, por API
def test_el_ejemplo_carga_y_describe_sus_pasos(activar):
    plugin = activar(CARPETA)
    assert plugin.sdk_minimo == "1.52" and sdk.VERSION_SDK == "1.52" and sdk.ofrece("pasos_de_tarjeta")
    assert sdk.SIGUIENTES == {CAJITA: TAPA}
    r = api.llamar(api.Sesion(), "describe_plugin_card", {"command": CAJITA})
    assert r["ok"], r
    tarjeta = r["result"]
    assert tarjeta["visible_per_step"] == 5 and tarjeta["next"] == TAPA and tarjeta["title"] == "Cajita"
    assert [(p["name"], len(p["fields"])) for p in tarjeta["steps"]] == [("Medidas", 7), ("Tapa", 3)]
    assert {f["step"] for f in tarjeta["fields"]} == {"Medidas", "Tapa"}
    sin_pasos = api.llamar(api.Sesion(), "describe_plugin_card", {"command": TAPA})["result"]
    assert sin_pasos["steps"] == [] and sin_pasos["next"] is None
    assert not api.llamar(api.Sesion(), "describe_plugin_card", {"command": "plugin_pasos__nada"})["ok"]


def test_por_mcp_la_tarjeta_va_con_todos_los_campos_juntos(activar):
    activar(CARPETA)
    sesion = api.Sesion()
    r = api.llamar(sesion, "send_plugin_input", {"events": [{"tecla": "A"}], "card": {
        "command": CAJITA, "values": {"con_tapa": True, "agujero": "6 mm"}, "accept": True}})
    assert r["ok"], r
    assert r["result"]["card"]["next"] == TAPA and r["result"]["card"]["values"]["agujero"] == "6 mm"
    cuerpos = list(sesion.doc.estado_final.cuerpos.values())
    assert len(cuerpos) == 2                                         # la caja y su tapa, con campos de los dos pasos
    caja = 60 * 40 * 20 - 56 * 36 * 18 - 3.14159265 * 9 * 2
    assert geo.volumen(cuerpos[0].forma) == pytest.approx(caja, rel=1e-3)
    assert geo.volumen(cuerpos[1].forma) == pytest.approx(59.6 * 39.6 * 4, rel=1e-3)


# ---------------------------------------------------------------- la tarjeta
def test_la_tarjeta_muestra_cinco_campos_a_la_vista_por_paso(activar):
    activar(CARPETA)
    comando = crear_comando(CAJITA, sdk.COMANDOS_VISUALES[CAJITA])()
    campos = comando.campos(ContextoComando(Documento()))
    assert [c.clave for c in campos][:2] == ["_paso", "ancho"] and campos[0].opciones == {"Medidas": "1. Medidas",
                                                                                          "Tapa": "2. Tapa"}
    assert [c.avanzado for c in campos[1:8]] == [False] * 5 + [True] * 2     # «Medidas»: 5 a la vista y 2 en «Más opciones»
    assert [c.avanzado for c in campos[8:]] == [False] * 3                   # «Tapa» cuenta aparte
    por_paso = {}
    for paso in ("Medidas", "Tapa"):
        for tapa in (False, True):
            v = {"_paso": paso, "con_tapa": tapa}
            por_paso[paso, tapa] = [c.clave for c in campos if c.visible_si is None or c.visible_si(v)]
    assert por_paso["Medidas", False] == ["_paso", "ancho", "largo", "alto", "pared", "fondo", "agujero", "agujero_x"]
    assert por_paso["Tapa", False] == ["_paso", "con_tapa"]
    assert por_paso["Tapa", True] == ["_paso", "con_tapa", "tapa_alto", "holgura"]
    assert [c.clave for c in comando.campos(ContextoComando(Documento()))
            if c.visible_si is None or c.visible_si({"con_tapa": False})][:2] == ["_paso", "ancho"]   # sin `_paso`: el primero


# ---------------------------------------------------------------- la ventana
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
    v.resize(1100, 750)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()


def test_cambiar_de_paso_muestra_solo_los_campos_de_ese_paso(ventana):
    panel = ventana.ejecutar_comando(CATALOGO[CAJITA]())
    QApplication.processEvents()
    visibles = lambda: [c.clave for c in panel.campos if c.clave in panel.widgets and panel._visible(c)]  # noqa: E731
    assert visibles()[0] == "_paso" and "ancho" in visibles() and "con_tapa" not in visibles()
    combo = panel.widgets["_paso"]
    combo.setCurrentIndex(1)
    QApplication.processEvents()
    assert panel.valores["_paso"] == "Tapa" and visibles() == ["_paso", "con_tapa"]
    panel.cancelar()


def test_aceptar_abre_el_comando_siguiente_con_los_valores_que_coinciden(ventana):
    panel = ventana.ejecutar_comando(CATALOGO[CAJITA](), None, {"ancho": "50 mm", "largo": "30 mm"})
    QApplication.processEvents()
    panel.aceptar()
    QApplication.processEvents()
    assert len(ventana.doc.estado_final.cuerpos) == 1
    siguiente = ventana.panel
    assert siguiente is not None and siguiente.comando.CLAVE == TAPA
    assert (siguiente.valores["ancho"], siguiente.valores["largo"]) == ("50 mm", "30 mm")      # los que se llaman igual
    assert siguiente.valores["tapa_alto"] == "4 mm"                                            # alto de la tapa: el suyo
    siguiente.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None and len(ventana.doc.estado_final.cuerpos) == 2             # la cadena termina
    assert geo.volumen(list(ventana.doc.estado_final.cuerpos.values())[1].forma) == pytest.approx(50 * 30 * 4)


def test_editar_un_paso_ya_creado_no_abre_el_siguiente(ventana):
    ventana.ejecutar_comando(CATALOGO[CAJITA]()).aceptar()
    QApplication.processEvents()
    ventana.panel.cancelar()
    QApplication.processEvents()
    panel = ventana.ejecutar_comando(CATALOGO[CAJITA](), op=ventana.doc.operaciones[0])
    QApplication.processEvents()
    panel.aceptar()
    QApplication.processEvents()
    assert ventana.panel is None


def test_el_paso_elegido_no_se_guarda_en_los_preajustes(ventana):
    from omnicad.ui import preajustes_ui
    panel = ventana.ejecutar_comando(CATALOGO[CAJITA]())
    panel.widgets["_paso"].setCurrentIndex(1)
    QApplication.processEvents()
    assert "_paso" in panel.valores and "_paso" not in preajustes_ui.valores_guardables(panel)
    panel.cancelar()


def test_cancelar_corta_el_encadenado(ventana):
    panel = ventana.ejecutar_comando(CATALOGO[CAJITA]())
    QApplication.processEvents()
    panel.cancelar()
    QApplication.processEvents()
    assert ventana.panel is None and not ventana.doc.estado_final.cuerpos


# ---------------------------------------------------------------- el manifiesto de un plugin nativo
def _datos_nativos(**extra):
    campo = lambda k, paso=None: {"key": k, "label": k.upper(), "type": "longitud", "default": "1 mm",  # noqa: E731
                                  **({"step": paso} if paso else {})}
    comando = lambda **k: {"title": "Uno", "task": "t", "help": "ayuda", **k}  # noqa: E731
    return {"id": "motor", "permissions": ["aplicar_resultados"], "commands": {
        "a": comando(fields=[campo("x", "Uno"), campo("y", "Dos")], **extra),
        "b": comando(title="Dos", fields=[campo("x")])}}


_TAREAS = {"t": {"inputs": {"pedido": {"format": "json", "source": "file"}}, "outputs": {"resultado": {"format": "brep"}}}}


def test_manifiesto_nativo_con_step_y_next():
    datos = _datos_nativos(next="b")
    sdk_comandos_nativos.validar(datos, _TAREAS, sdk._id_valido)
    plugin = sdk_comandos_nativos.plugin_de("motor", datos)
    primero = next(iter(plugin._comandos))
    assert [(n, k) for n, k in sdk.pasos_de(plugin._comandos[primero][0])] == [("Uno", ["x"]), ("Dos", ["y"])]
    assert list(plugin._siguientes.values()) == ["b"]
    for malo in ({"next": "zzz"}, {"next": 3}):
        with pytest.raises(ValueError):
            sdk_comandos_nativos.validar(_datos_nativos(**malo), _TAREAS, sdk._id_valido)
    mezclado = _datos_nativos()
    mezclado["commands"]["a"]["fields"][1].pop("step")
    with pytest.raises(ValueError, match="todos los que se ven"):
        sdk_comandos_nativos.validar(mezclado, _TAREAS, sdk._id_valido)
