"""P-506 · SDK 1.43: trabajo largo de un plugin Python con avance y cancelar (`@plugin.trabajo`), sus herramientas
`get_plugin_job` y `cancel_plugin_job` y la barra de la ventana, con el plugin de prueba `plugins_prueba/trabajo_largo`."""
import os
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api, sdk, sdk_trabajos  # noqa: E402
from omnicad.timeline.documento import Documento  # noqa: E402
from omnicad.ui import trabajos_plugins  # noqa: E402
from omnicad.ui.comandos import CATALOGO  # noqa: E402
from omnicad.ui.comandos.plugins import crear_comando  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402
import test_sdk_ejemplos  # noqa: E402

activar = test_sdk_ejemplos.activar
CARPETA = str(Path(__file__).parent / "plugins_prueba" / "trabajo_largo")
CONTAR, APLICAR = "plugin_trabajo__contar", "plugin_trabajo__aplicar"


@pytest.fixture(autouse=True)
def sin_trabajos(monkeypatch):
    """Cada prueba arranca sin trabajos y deja cortados los que lanzó."""
    monkeypatch.setattr(sdk_trabajos, "_TRABAJOS", {})
    yield
    for t in sdk_trabajos.activos():
        sdk_trabajos.cancelar(t.id)
    sdk_trabajos.esperar_todos()


def _estado(sesion, job):
    return api.llamar(sesion, "get_plugin_job", {"job": job})["result"]


def _esperar(sesion, job, plazo=10.0):
    """El trabajo vive en el proceso del plugin: se le pregunta como lo hace un agente."""
    limite = time.monotonic() + plazo
    while (r := _estado(sesion, job))["state"] == "running" and time.monotonic() < limite:
        time.sleep(0.02)
    return r


def _hasta(condicion, plazo=8.0):
    """Deja correr la ventana hasta que se cumpla `condicion` (la barra pregunta a los plugins fuera de su hilo)."""
    limite = time.monotonic() + plazo
    while not condicion() and time.monotonic() < limite:
        QTest.qWait(50)
    return condicion()


def _lanzar(sesion, **valores):
    r = api.llamar(sesion, CONTAR, {"values": valores})
    assert r["ok"], r
    return r["result"]["result"]["job"]      # una acción devuelve {"result": lo que devolvió la función}


# ---------------------------------------------------------------- el motor, sin plugin ni Qt

def test_un_trabajo_avisa_su_avance_y_devuelve_su_resultado():
    def funcion(trabajo, v):
        trabajo.avance(0.5, "mitad")
        return {"doble": v["n"] * 2}

    t = sdk_trabajos.iniciar("p", "x", "Doble", funcion, {"n": 21})
    assert t.esperar(5)
    d = t.a_dict()
    assert (d["state"], d["progress"], d["result"]) == ("done", 1.0, {"doble": 42})


def test_cancelar_corta_en_el_proximo_avance_aunque_el_plugin_atrape_excepciones():
    en_marcha, cortado = threading.Event(), threading.Event()

    def funcion(trabajo, v):
        en_marcha.set()
        try:
            while True:
                trabajo.avance(0.1)
                cortado.wait(0.005)
        except Exception:        # un `except Exception` del plugin no traga la cancelación
            return {"mal": True}

    t = sdk_trabajos.iniciar("p", "x", "Largo", funcion, {})
    assert en_marcha.wait(5)
    sdk_trabajos.cancelar(t.id)
    assert t.esperar(5) and t.a_dict()["state"] == "cancelled" and "result" not in t.a_dict()


def test_un_error_del_plugin_queda_en_el_trabajo_y_no_tira_nada():
    def falla(trabajo, v):
        raise RuntimeError("no hay datos")

    t = sdk_trabajos.iniciar("p", "x", "Falla", falla, {})
    assert t.esperar(5)
    assert t.a_dict()["state"] == "failed" and t.a_dict()["error"] == "no hay datos"


@pytest.mark.parametrize("devuelve", [[1, 2], "texto", {"x": "y" * (1 << 20)}])
def test_el_resultado_es_un_dict_de_hasta_1_mib(devuelve):
    t = sdk_trabajos.iniciar("p", "x", "Mal", lambda trabajo, v: devuelve, {})
    assert t.esperar(5) and t.a_dict()["state"] == "failed" and "1 MiB" in t.a_dict()["error"]


def test_hay_un_tope_de_trabajos_a_la_vez():
    parar = threading.Event()
    for _ in range(sdk_trabajos.TOPE_ACTIVOS):
        sdk_trabajos.iniciar("p", "x", "Espera", lambda trabajo, v: parar.wait(5) and {}, {})
    with pytest.raises(api.errores.ErrorAPI, match="corriendo"):
        sdk_trabajos.iniciar("p", "x", "Uno más", lambda trabajo, v: {}, {})
    parar.set()
    sdk_trabajos.esperar_todos()


def test_se_recuerdan_solo_los_ultimos_terminados():
    for _ in range(sdk_trabajos.TOPE_GUARDADOS + 5):
        sdk_trabajos.iniciar("p", "x", "Rápido", lambda trabajo, v: {}, {}).esperar(5)
    sdk_trabajos.iniciar("p", "x", "Rápido", lambda trabajo, v: {}, {}).esperar(5)
    assert len(sdk_trabajos.trabajos()) == sdk_trabajos.TOPE_GUARDADOS + 1


def test_cancelar_de_un_plugin_corta_solo_sus_trabajos():
    parar = threading.Event()

    def girar(trabajo, v):
        while not parar.wait(0.005):
            trabajo.avance(0.1)

    mio = sdk_trabajos.iniciar("uno", "x", "Mío", girar, {})
    otro = sdk_trabajos.iniciar("dos", "x", "Otro", lambda t, v: parar.wait(5) and {}, {})
    sdk_trabajos.cancelar_de("uno")
    assert mio.esperar(5) and mio.estado == "cancelled" and otro.estado == "running"
    assert mio.id.startswith("uno:") and sdk_trabajos.consultar("estado", mio.id)["state"] == "cancelled"
    with pytest.raises(KeyError):
        sdk_trabajos.consultar("estado", "uno:999")
    parar.set()


def test_un_trabajo_no_puede_pedir_cuerpos_porque_corre_fuera_del_diseno():
    plugin = sdk.Plugin(sdk.VERSION_API)
    with pytest.raises(ValueError, match="selección"):
        plugin.trabajo("t", "T", [("c", "Cuerpo", "cuerpo")], ayuda="x")


# ---------------------------------------------------------------- con el plugin, por MCP y CLI

def test_lanzar_consultar_y_aplicar_por_la_api(activar):
    activar(CARPETA)
    sesion = api.Sesion()
    antes = len(sesion.doc.operaciones)
    job = _lanzar(sesion, tope=200, pausa=0)
    assert len(sesion.doc.operaciones) == antes and not sesion.doc._deshacer      # lanzarlo no toca el diseño
    r = _esperar(sesion, job)
    assert job.startswith("trabajo:") and (r["state"], r["progress"], r["task"], r["result"]) == ("done", 1.0, "contar", {"primos": 46})
    lista = api.llamar(sesion, "get_plugin_job", {})["result"]["jobs"]
    assert [j["job"] for j in lista] == [job] and "result" not in lista[0]       # el proceso del plugin los lista
    assert api.llamar(sesion, APLICAR, {"values": {"job": job}})["ok"]
    assert len(sesion.doc.estado_final.cuerpos) == 1 and len(sesion.doc._deshacer) == 1
    mal = api.llamar(sesion, APLICAR, {"values": {"job": "job999"}})        # un id que no existe: error claro
    assert not mal["ok"] and mal["error_kind"] == "NOT_FOUND"


def test_cancelar_por_la_api_y_aplicar_uno_que_no_termino(activar):
    activar(CARPETA)
    sesion = api.Sesion()
    job = _lanzar(sesion, tope=100000, pausa=20)
    QTest.qWait(100)
    assert _estado(sesion, job)["state"] == "running"
    no_listo = api.llamar(sesion, APLICAR, {"values": {"job": job}})
    assert not no_listo["ok"] and "no terminó" in no_listo["mensaje"] and not sesion.doc._deshacer
    r = api.llamar(sesion, "cancel_plugin_job", {"job": job})["result"]
    assert r["state"] == "cancelled" and 0 < r["progress"] < 1 and "primos hasta" in r["text"]
    assert api.llamar(sesion, "cancel_plugin_job", {"job": "nada"})["error_kind"] == "NOT_FOUND"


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
    v.resize(1300, 900)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def test_la_barra_muestra_el_avance_se_cancela_con_el_boton_y_avisa(ventana, monkeypatch):
    monkeypatch.setattr(trabajos_plugins, "_PAUSA", 1)
    v = ventana
    barra = v.trabajos_plugins
    assert barra.isHidden()
    job = _lanzar(api.Sesion(v.doc), tope=100000, pausa=20)
    _hasta(lambda: "primos hasta" in barra.toolTip())  # el reloj de la barra la prende solo, sin trabarse en el plugin
    assert not barra.isHidden() and "Contar primos" in barra.texto.text() and barra.barra.value() >= 0
    assert "primos hasta" in barra.toolTip()
    assert barra.cancelar.isVisible()
    QTest.mouseClick(barra.cancelar, Qt.LeftButton)
    _hasta(barra.isHidden)
    assert barra.isHidden() and _estado(api.Sesion(v.doc), job)["state"] == "cancelled"
    assert "se canceló" in v.timeline.estado.toolTip()


def test_la_barra_avisa_de_un_trabajo_que_fallo(ventana, monkeypatch):
    monkeypatch.setattr(trabajos_plugins, "_PAUSA", 1)
    v = ventana
    roto = sdk_trabajos.iniciar("p", "x", "Roto", lambda t, valores: 1 / 0, {})
    roto.esperar(5)
    v.trabajos_plugins._vistos[roto.id] = "Roto"       # lo vio corriendo: ahora lo ve terminado
    _hasta(lambda: "falló" in v.timeline.estado.toolTip())
    assert "falló" in v.timeline.estado.toolTip() and "division by zero" in v.timeline.estado.toolTip()
