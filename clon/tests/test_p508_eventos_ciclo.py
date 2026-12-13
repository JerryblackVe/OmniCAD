"""P-508 · SDK 1.47: eventos `arranque`, `antes_de_guardar`, `exportado`, `recalculo_terminado` y
`@plugin.temporizador(segundos)`. Ejemplo: plugins_prueba/ciclo_de_vida."""
import logging
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from omnicad import api, sdk  # noqa: E402
from omnicad.ui.preferencias import Preferencias  # noqa: E402
from omnicad.ui.ventana import VentanaPrincipal  # noqa: E402
from test_sdk_ejemplos import _llamar, activar  # noqa: E402, F401

NUEVOS = ("arranque", "antes_de_guardar", "exportado", "recalculo_terminado")


def _hechos(sesion):
    return _llamar(sesion, "plugin_ciclo__ultimos")["events"]


def _de(sesion, evento):
    return [h["detail"] for h in _hechos(sesion) if h["event"] == evento]


# ---------------------------------------------------------------- la declaración
def test_los_eventos_nuevos_existen_y_la_version_sube():
    assert set(NUEVOS) <= set(sdk.EVENTOS)
    assert sdk._version(sdk.VERSION_SDK) >= sdk._version("1.47")


@pytest.mark.parametrize("segundos", [0, 0.5, 86401, -3, "5", None, True])
def test_temporizador_con_segundos_invalidos(segundos):
    plugin = sdk.Plugin(sdk.VERSION_API)
    with pytest.raises(ValueError, match="segundos"):
        plugin.temporizador(segundos)


def test_temporizador_y_evento_a_mano():
    plugin = sdk.Plugin(sdk.VERSION_API)
    with pytest.raises(ValueError, match="Evento desconocido"):
        plugin.evento("temporizador:5")          # el intervalo solo entra por `temporizador`
    with pytest.raises(ValueError, match="función"):
        plugin.temporizador(5)("no es una función")
    plugin.temporizador(1.5)(lambda doc, _n: None)
    plugin.temporizador(86400)(lambda doc, _n: None)
    assert [e for e, _f in plugin._eventos] == ["temporizador:1.5", "temporizador:86400"]


# ---------------------------------------------------------------- por la API (MCP y CLI)
def test_arranque_al_cargar_el_plugin(activar):  # noqa: F811
    activar("ciclo_de_vida")
    assert _de(api.Sesion(), "arranque") == ["El plugin arrancó"]


def test_recalculo_terminado_cuenta_pasos_y_errores(activar):  # noqa: F811
    activar("ciclo_de_vida")
    sesion = api.Sesion()
    _llamar(sesion, "create_box", length=10, width=10, height=10)
    assert _de(sesion, "recalculo_terminado")[-1] == "1 paso(s), 0 con error"
    sesion.doc.recalcular()                                        # recalcular de nuevo avisa de nuevo
    assert len(_de(sesion, "recalculo_terminado")) >= 2
    sesion.doc.operaciones[0].p["largo"] = "1 /"                   # expresión rota: el paso falla
    sesion.doc.recalcular()
    assert _de(sesion, "recalculo_terminado")[-1].endswith("1 con error")


def test_antes_de_guardar_y_exportado_avisan(activar, tmp_path):  # noqa: F811
    activar("ciclo_de_vida")
    sesion = api.Sesion()
    _llamar(sesion, "create_box", length=10, width=10, height=10)
    ruta = tmp_path / "pieza.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    assert _de(sesion, "antes_de_guardar") == [str(ruta)]
    _llamar(sesion, "save_document", path=str(ruta))                 # cada guardado avisa de nuevo
    assert _de(sesion, "antes_de_guardar") == [str(ruta), str(ruta)]
    assert ruta.exists()

    _llamar(sesion, "export", path=str(tmp_path / "pieza.stl"))
    _llamar(sesion, "export", path=str(tmp_path / "pieza.step"))
    assert _de(sesion, "exportado") == ["stl: 1 cuerpo(s)", "step: 1 cuerpo(s)"]


def test_el_autoguardado_no_avisa_antes_de_guardar(activar, tmp_path):  # noqa: F811
    from omnicad.io_archivos import proyecto
    activar("ciclo_de_vida")
    sesion = api.Sesion()
    _llamar(sesion, "create_box", length=10, width=10, height=10)
    proyecto.guardar(sesion.doc, tmp_path / "auto.omnicad", avisar=False)
    assert _de(sesion, "antes_de_guardar") == []


# ---------------------------------------------------------------- el temporizador
def test_latido_respeta_el_intervalo(activar):  # noqa: F811
    activar("ciclo_de_vida")
    sesion = api.Sesion()
    assert sdk.latido(sesion.doc, ahora=1000.0) == 0         # el primer latido solo arranca el reloj
    assert sdk.latido(sesion.doc, ahora=1029.9) == 0
    assert sdk.latido(sesion.doc, ahora=1030.0) == 1
    assert sdk.latido(sesion.doc, ahora=1059.0) == 0         # cuenta desde la última vez
    assert sdk.latido(sesion.doc, ahora=1060.0) == 1
    assert _de(sesion, "temporizador") == ["30 s", "30 s"]


def test_herramienta_fire_plugin_timers(activar):  # noqa: F811
    activar("ciclo_de_vida")
    sesion = api.Sesion()
    assert _llamar(sesion, "fire_plugin_timers")["fired"] == 0
    assert _llamar(sesion, "fire_plugin_timers", force=True)["fired"] == 1
    assert _de(sesion, "temporizador") == ["30 s"]
    lista = _llamar(sesion, "list_plugins")
    assert "temporizador:30" in next(p for p in lista["plugins"] if p["id"] == "ciclo")["events"]


def test_un_temporizador_que_falla_no_corta_a_los_otros(monkeypatch, caplog):
    llamados = []

    def roto(doc, _nada):
        raise RuntimeError("falló a propósito")

    monkeypatch.setattr(sdk, "_MANEJADORES", {"temporizador:5": [("roto", roto), ("sano", lambda d, n: llamados.append(1))]})
    monkeypatch.setattr(sdk, "_ULTIMO_TEMPORIZADOR", {})
    with caplog.at_level(logging.ERROR):
        assert sdk.latido(None, forzar=True) == 2
    assert llamados == [1] and "falló en el temporizador de 5 s" in caplog.text


# ---------------------------------------------------------------- la ventana
@pytest.fixture
def ventana(tmp_path):
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    app.processEvents()
    yield v
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()


def test_la_ventana_da_un_latido_por_segundo(ventana, monkeypatch):
    vistos = []
    monkeypatch.setattr(sdk, "latido", lambda doc, **kw: vistos.append(doc))
    assert ventana._t_plugins.isActive() and ventana._t_plugins.interval() == 1000
    ventana._t_plugins.timeout.emit()
    assert vistos == [ventana.doc]


def test_la_ventana_avisa_exportado(ventana, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog
    destino = tmp_path / "caja.stl"
    _llamar(api.Sesion(ventana.doc), "create_box", length=10, width=10, height=10)
    vistos = []
    monkeypatch.setattr(sdk, "_MANEJADORES", {**sdk._MANEJADORES, "exportado": [("t", lambda d, x: vistos.append(x))]})
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(destino), "")))
    ventana.exportar(["stl"])
    assert len(vistos) == 1 and vistos[0]["formato"] == "stl" and len(vistos[0]["cuerpos"]) == 1
    assert vistos[0]["ruta"] == str(destino.resolve()) and destino.exists()
