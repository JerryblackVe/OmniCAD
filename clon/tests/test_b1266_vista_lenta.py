"""B-1266: una vista de plugin aislado que pasa `TOPE_VISTA` no mata su proceso; el dibujo que llega tarde se usa y se
repinta. Con un plugin instalado de verdad, sin ventana y con la tarjeta abierta."""
import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from omnicad import api, sdk, sdk_proceso  # noqa: E402
from omnicad.api import catalogo_atajos, catalogo_cinta, registro  # noqa: E402
from omnicad.timeline import operaciones  # noqa: E402
from omnicad.ui import comandos as ui_comandos  # noqa: E402

NOMBRE, DIBUJA = "lenta", "plugin_lenta__dibuja"
CODIGO = '''import time

from omnicad import sdk
from omnicad.sdk import Plugin

plugin = Plugin(2, descripcion="Dibuja despacio.")


def vista(valores, estado):
    time.sleep(valores["pausa"])
    n = len(estado.cuerpos)          # le pide algo a OmniCAD cuando ya venció el tope
    return [sdk.Polilinea([(0, 0, 0), (10 + n, 0, 0)])]


@plugin.accion("dibuja", "Dibuja", [("pausa", "Pausa", "escalar")], valores={"pausa": "0.6"}, vista=vista,
               ayuda="Dibuja.")
def dibuja(sesion, valores):
    return {"ok": True}


@plugin.herramienta("hola", "Contesta.")
def hola(sesion):
    return {"hola": 1}
'''


@pytest.fixture
def instalar(monkeypatch, tmp_path):
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("UBICACIONES", {}), ("VISTAS", {}), ("CARGADOS", {}),
                          ("ERRORES_CARGA", {}), ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        for modulo in [m for m in list(sys.modules.values()) if getattr(m, nombre, None) is getattr(sdk, nombre)
                       and m is not sdk]:
            monkeypatch.setattr(modulo, nombre, valor)
        monkeypatch.setattr(sdk, nombre, valor)
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    secciones = {k: list(v) for k, v in catalogo_cinta.SECCIONES.items()}
    carpeta = tmp_path / "fuente"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(
        '[project]\nname = "omnicad-plugin-lenta"\nversion = "1.0.0"\n\n[project.entry-points."omnicad.plugins"]\n'
        'lenta = "omnicad_plugin_lenta:plugin"\n\n[build-system]\nrequires = ["setuptools>=61"]\n'
        'build-backend = "setuptools.build_meta"\n', encoding="utf-8")
    (carpeta / "omnicad_plugin_lenta.py").write_text(CODIGO, encoding="utf-8")

    def poner(activar=True):
        paquete = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(carpeta), "output": str(tmp_path / "dist")})
        assert paquete["ok"], paquete
        sdk.instalar_plugin(paquete["result"]["path"])
        if not activar:
            return None
        sdk.guardar_autorizados([NOMBRE])
        sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
        sdk._publicar_comandos(catalogo_atajos.CATALOGO, catalogo_cinta.SECCIONES)
        assert sdk.ERRORES_CARGA == {} and NOMBRE in sdk.CARGADOS
        return sdk.CARGADOS[NOMBRE]._anfitrion

    yield poner
    for cargado in list(sdk.CARGADOS.values()):
        cargado._anfitrion.cerrar()
    for tabla in (registro._CATALOGO, operaciones.TIPOS_OPERACION, ui_comandos.CATALOGO, ui_comandos.POR_TIPO,
                  catalogo_atajos.CATALOGO):
        for clave in [c for c in tabla if c.startswith("plugin_lenta__")]:
            del tabla[clave]
    catalogo_cinta.SECCIONES.clear()
    catalogo_cinta.SECCIONES.update(secciones)


def _ver(sesion, pausa):
    return sdk.VISTAS[DIBUJA]({"pausa": pausa}, sesion.doc.estado_final.copia())


def _llegar():
    limite = time.monotonic() + 20
    while sdk_proceso.esperando():
        assert time.monotonic() < limite
        time.sleep(0.02)


def _hola(sesion):
    return api.llamar(sesion, "plugin_lenta__hola", {})


def test_una_vista_lenta_no_mata_el_plugin_y_su_dibujo_llega(instalar):
    host, sesion = instalar(), api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 5, "width": 5, "height": 5})["ok"]   # ya hay un cuerpo (B-453)
    assert _ver(sesion, 0.6) is None and host.vivo() and host.tardia      # sin último dibujo todavía
    pedidos = host._n
    assert _ver(sesion, 0.6) is None and host._n == pedidos               # mientras tarda no se apilan pedidos
    _llegar()
    (linea,) = _ver(sesion, 0.6)
    assert linea.puntos[1][0] == 11 and host._n == pedidos                # el que llegó, sin calcularlo de nuevo
    assert not host.asas and host.vivo() and host.arranques == 1


def test_la_accion_que_sigue_a_una_vista_lenta_anda(instalar):
    host, sesion = instalar(), api.Sesion()
    _ver(sesion, 0.6)
    r = _hola(sesion)                                    # espera a que la vista termine y después pide
    assert r["ok"] and r["result"] == {"hola": 1}, r
    assert host.vivo() and host.arranques == 1 and host.tardia is None


def test_al_cerrar_la_tarjeta_lo_atrasado_no_se_reusa(instalar):
    host, sesion = instalar(), api.Sesion()
    _ver(sesion, 0.6)
    sdk_proceso.olvidar_dibujos()
    _llegar()
    assert host.llegada is None and host.vivo()


def test_una_vista_colgada_se_detiene_al_tope_largo(instalar, monkeypatch):
    host, sesion = instalar(), api.Sesion()
    monkeypatch.setattr(sdk_proceso, "TOPE_LLAMADA", 0.5)
    _ver(sesion, 60)
    _llegar()
    assert not host.vivo() and "no respondió" in host.caido
    assert _hola(sesion)["ok"] and host.arranques == 2    # el pedido siguiente lo relanza


def test_la_tarjeta_repinta_el_dibujo_que_llega_tarde(instalar, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMessageBox

    from omnicad.timeline.documento import Documento
    from omnicad.ui import dialogo_plugins
    from omnicad.ui.preferencias import Preferencias
    from omnicad.ui.ventana import VentanaPrincipal
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setattr(dialogo_plugins, "QSettings",
                        lambda *_: QSettings(str(tmp_path / "d.ini"), QSettings.IniFormat))
    monkeypatch.setattr(QMessageBox, "information", lambda *a: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    try:
        v.resize(1300, 900)
        v.show()
        v.set_documento(Documento())
        instalar(activar=False)
        monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec",
                            lambda dlg: sdk.guardar_autorizados([NOMBRE]) or 1)
        v.gestionar_plugins()                  # activar en la ventana: anda ya, sin reiniciar
        host = sdk.CARGADOS[NOMBRE]._anfitrion
        v.acciones[DIBUJA].trigger()
        assert "plugin_tarjeta" not in v.visor._capas and host.vivo()
        limite = time.monotonic() + 20
        while "plugin_tarjeta" not in v.visor._capas and time.monotonic() < limite:
            QTest.qWait(50)
        assert v.visor._capas["plugin_tarjeta"]
        assert host.vivo() and host.arranques == 1
        v.panel.aceptar()
        QTest.qWait(200)
        assert v.panel is None and host.vivo()
    finally:
        if v.panel is not None:
            v.panel.cancelar()
        v.doc.modificado = False
        v.close()
        app.processEvents()
