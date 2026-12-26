"""P-450 (SDK 1.35): el diseño viaja con el nombre y la versión de sus plugins; al abrirlo sin uno, una tarjeta ofrece
instalarlo (desde un archivo que elige la persona: nunca descarga ni activa solo)."""
import json
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox
from test_sdk_paquetes import rueda
import test_sdk_timeline
from test_sdk_timeline import TIPO, _llamar, _sin_plugin

from omnicad import api, sdk, sdk_gestor_nativo
from omnicad.io_archivos import proyecto
from omnicad.timeline.documento import Documento
from omnicad.ui import dialogo_plugins
from omnicad.ui.dialogo_instalar_plugin import DialogoInstalarPlugin
from omnicad.ui.dialogo_plugins import DialogoPluginFaltante, DialogoPlugins
from omnicad.ui.ventana import VentanaPrincipal


plugin_timeline = test_sdk_timeline.plugin_timeline     # la fixture del SDK con un plugin de prueba


def _receta(doc, ruta):
    return json.loads(proyecto._preparar(doc, ruta)[2])


def _guardado_sin_plugin(plugin_timeline, monkeypatch):
    """Un diseño con un paso del plugin, guardado y reabierto como si el plugin no estuviera."""
    monkeypatch.setattr(sdk_gestor_nativo, "carpeta_datos", lambda: plugin_timeline)
    sesion = api.Sesion()
    _llamar(sesion, "run_operation", type=TIPO)
    ruta = plugin_timeline / "a.omnicad"
    _llamar(sesion, "save_document", path=str(ruta))
    _sin_plugin()
    monkeypatch.setattr(sdk, "CARGADOS", {})
    return ruta


def test_el_archivo_guarda_la_version_de_cada_plugin_y_nada_mas(plugin_timeline):
    sesion = api.Sesion()
    assert "plugins" not in _receta(sesion.doc, plugin_timeline / "a.omnicad")     # sin pasos de plugin, sin la clave
    _llamar(sesion, "run_operation", type=TIPO)
    assert _receta(sesion.doc, plugin_timeline / "a.omnicad")["plugins"] == {"prueba_timeline": {"version": "1.0"}}


def test_sin_el_plugin_dice_cual_falta_y_al_guardar_conserva_su_version(plugin_timeline, monkeypatch):
    ruta = _guardado_sin_plugin(plugin_timeline, monkeypatch)
    doc = proyecto.abrir(ruta)
    assert doc.plugins_faltantes() == [("prueba_timeline", "1.0")]
    assert _receta(doc, ruta)["plugins"] == {"prueba_timeline": {"version": "1.0"}}     # el paso congelado no la pierde
    sesion = api.Sesion()
    _llamar(sesion, "open_document", path=str(ruta))
    resultado = _llamar(sesion, "design_plugins")
    assert resultado["missing"] == ["prueba_timeline"]
    assert resultado["plugins"] == [{"id": "prueba_timeline", "version": "1.0", "state": "off", "frozen": True,
                                     "error": None}]


def test_un_archivo_ajeno_con_plugins_raros_se_ignora_lo_que_no_sirve():
    ajeno = {"plugins": {"Mal Id": {"version": "1"}, "ok": {"version": 5}, "bien": {"version": "2"}, "x": "?"}}
    assert Documento.plugins_de(ajeno) == {"ok": {}, "bien": {"version": "2"}, "x": {}}
    assert Documento.plugins_de({"plugins": ["a"]}) == {} and Documento.plugins_de({}) == {}
    assert Documento.plugins_de({"plugins": {"a": {"version": "9" * 65}}}) == {"a": {}}


@pytest.fixture
def app_faltante(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(dialogo_plugins, "QSettings", lambda *_: QSettings(str(tmp_path / "prefs.ini"), QSettings.IniFormat))
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk_gestor_nativo, "carpeta_datos", lambda: tmp_path)
    monkeypatch.setattr(sdk, "CARGADOS", {})
    return app


def _elegir(monkeypatch, ruta, respuesta=QMessageBox.Yes):
    """La persona elige `ruta` en el selector y contesta `respuesta` a «¿Instalar?»; devuelve lo que se le preguntó."""
    preguntas = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(ruta), ""))
    monkeypatch.setattr(DialogoInstalarPlugin, "exec", lambda caja: preguntas.append(caja.detalle.toPlainText())
                        or (QDialog.Accepted if respuesta == QMessageBox.Yes else QDialog.Rejected))
    return preguntas


def test_instalar_rechaza_el_archivo_de_otro_plugin(app_faltante, tmp_path):
    ruta = rueda(tmp_path)                                              # es «prueba»
    with pytest.raises(ValueError, match="«prueba», no «zeta»"):
        sdk.instalar_plugin(ruta, "zeta")
    assert sdk.plugins_instalados() == {}
    assert sdk.instalar_plugin(ruta, "prueba") == "prueba" and sdk.plugins_instalados() == {"prueba": 1}


def test_la_tarjeta_instala_sin_activar_y_avisa_si_la_version_cambia(app_faltante, monkeypatch, tmp_path):
    tarjeta = DialogoPluginFaltante([("prueba", "2.5"), ("otro", None)])
    assert tarjeta.texto.text() == "Este diseño necesita «prueba» 2.5 (+1). No está instalado."
    assert tarjeta.boton_ok.text() == "Instalar…" and tarjeta.boton_cancelar.text() == "Ahora no"
    preguntas = _elegir(monkeypatch, rueda(tmp_path))
    tarjeta.boton_ok.click()
    assert tarjeta.instalado == "prueba" and sdk.plugins_instalados() == {"prueba": 1}
    assert sdk.autorizados() == ()                                      # instalar no es activar
    assert "usa la versión 2.5" in preguntas[0] and "la 1.0" in preguntas[0]


def test_la_tarjeta_no_instala_si_dice_que_no_o_es_otro_plugin(app_faltante, monkeypatch, tmp_path):
    ruta = rueda(tmp_path)
    tarjeta = DialogoPluginFaltante([("prueba", "1.0")])
    _elegir(monkeypatch, ruta, QMessageBox.No)
    tarjeta.boton_ok.click()
    assert tarjeta.instalado is None and sdk.plugins_instalados() == {}
    otra = DialogoPluginFaltante([("zeta", None)])
    _elegir(monkeypatch, ruta)
    otra.boton_ok.click()
    assert otra.instalado is None and sdk.plugins_instalados() == {}
    assert otra.estado.text().startswith("⚠") and "no «zeta»" in otra.estado.toolTip()
    propio = DialogoPluginFaltante([("prueba", None)])
    _elegir(monkeypatch, tmp_path / "x.omplugin")
    propio.boton_ok.click()
    assert propio.instalado is None and "Archivo › Administrar plugins" in propio.estado.toolTip()


def test_si_ya_esta_instalado_ofrece_activar_y_plugins_lo_deja_tildado_sin_autorizar(app_faltante, tmp_path):
    sdk.instalar_plugin(rueda(tmp_path))
    tarjeta = DialogoPluginFaltante([("prueba", "1.0")])
    assert tarjeta.texto.text().endswith("Está apagado.") and tarjeta.boton_ok.text() == "Activar…"
    tarjeta.boton_ok.click()
    assert tarjeta.instalado == "prueba"
    lista = DialogoPlugins(None, "prueba")
    assert lista._items["prueba"].checkState().name == "Checked" and sdk.autorizados() == ()   # Aceptar lo activa


def test_con_la_variable_de_plugins_la_tarjeta_queda_en_gris_con_motivo(app_faltante, monkeypatch):
    monkeypatch.setenv("OMNICAD_PLUGINS", "otro")
    tarjeta = DialogoPluginFaltante([("prueba", None)])
    assert not tarjeta.boton_ok.isEnabled() and "No disponible" in tarjeta.estado.toolTip()


def test_ofrecer_plugins_abre_plugins_y_no_insiste_si_no_lo_activo(monkeypatch):
    faltan = [[("a", "1")], [("a", "1")]]                    # siguen faltando después de abrir Plugins
    doc = SimpleNamespace(plugins_faltantes=lambda: faltan[0])
    abiertos = []
    ventana = SimpleNamespace(gestionar_plugins=lambda marcar: abiertos.append(marcar))
    tarjetas = []

    def exec_(tarjeta):
        tarjetas.append(tarjeta.nombre)
        tarjeta.instalado = tarjeta.nombre
        return 1

    monkeypatch.setattr(DialogoPluginFaltante, "exec", exec_)
    monkeypatch.setattr(DialogoPluginFaltante, "__init__", lambda self, faltan, parent: setattr(self, "nombre", faltan[0][0]))
    VentanaPrincipal.ofrecer_plugins(ventana, doc)
    assert tarjetas == ["a"] and abiertos == ["a"]            # una sola vuelta: no se insiste

    estado = {"quedan": [("a", "1"), ("b", None)]}

    def activar(marcar):
        abiertos.append(marcar)
        estado["quedan"] = estado["quedan"][1:]

    abiertos.clear(), tarjetas.clear()
    doc = SimpleNamespace(plugins_faltantes=lambda: estado["quedan"])
    VentanaPrincipal.ofrecer_plugins(SimpleNamespace(gestionar_plugins=activar), doc)
    assert tarjetas == ["a", "b"] and abiertos == ["a", "b"]  # activó el primero: ofrece el siguiente
