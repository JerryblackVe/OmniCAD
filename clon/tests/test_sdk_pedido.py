"""«Pedile a la IA tu herramienta» (P-448): arma el pedido para cualquier IA, sin red ni gasto ni instalar nada."""
import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QWidget

from omnicad import api, sdk, sdk_pedido
from omnicad.ui.dialogo_pedido_ia import DialogoPedidoIA
from omnicad.ui.dialogo_plugins import DialogoPlugins


def test_el_pedido_lleva_lo_que_la_persona_cuenta_y_las_reglas():
    texto = sdk_pedido.armar_pedido("Quiero saber cuánto pesa mi pieza si es de aluminio")
    assert "cuánto pesa mi pieza" in texto
    assert f"hoy el SDK es el {sdk.VERSION_SDK}" in texto
    assert sdk_pedido.URL_GUIA in texto
    assert "No instales ni actives nada vos" in texto


def test_vacio_o_solo_espacios_no_arma_nada():
    for vacio in ("", "   \n\t "):
        with pytest.raises(ValueError, match="Contá primero"):
            sdk_pedido.armar_pedido(vacio)


def test_texto_largo_se_acota_y_los_caracteres_de_control_se_van():
    assert len(sdk_pedido.limpiar("a" * 5000)) == sdk_pedido.TOPE_DESCRIPCION
    limpio = sdk_pedido.limpiar("hola\x00\x07 mundo\nsigue")
    assert '"""' not in sdk_pedido.limpiar('dice """ado')
    assert "\x00" not in limpio and "\x07" not in limpio and "\nsigue" in limpio


def test_el_molde_del_pedido_se_empaqueta_y_la_herramienta_lo_acepta(tmp_path):
    carpeta = tmp_path / "demo"
    carpeta.mkdir()
    (carpeta / "pyproject.toml").write_text(sdk_pedido.PYPROJECT.replace("<id>", "demo"), encoding="utf-8")
    (carpeta / "omnicad_plugin_demo.py").write_text(sdk_pedido.MODULO, encoding="utf-8")
    sesion = api.Sesion()
    hecho = api.llamar(sesion, "pack_plugin", {"folder": str(carpeta)})
    assert hecho["ok"], hecho
    revisado = api.llamar(sesion, "check_plugin_package", {"path": hecho["result"]["path"]})
    assert revisado["ok"] and revisado["result"]["id"] == "demo", revisado


def test_la_herramienta_del_molde_anda_de_verdad():
    """Si el molde usara una API que no existe, cada IA haría plugins rotos: se corre sobre una caja de 10x20x30."""
    espacio = {}
    exec(sdk_pedido.MODULO, espacio)  # noqa: S102 - el molde es texto de este módulo, no de la persona
    sesion = api.Sesion()
    assert api.llamar(sesion, "create_box", {"length": 10, "width": 20, "height": 30})["ok"]
    resultado = espacio["nombre_de_la_herramienta"](sesion)
    assert resultado["bodies"] == 1 and resultado["volume_mm3"] == pytest.approx(6000)


def test_la_herramienta_devuelve_el_pedido_y_falla_en_un_renglon_si_esta_vacio():
    sesion = api.Sesion()
    respuesta = api.llamar(sesion, "build_plugin_request", {"description": "medir el peso"})
    assert respuesta["ok"] and "medir el peso" in respuesta["result"]["request"]
    assert respuesta["result"]["sdk_version"] == sdk.VERSION_SDK
    vacio = api.llamar(sesion, "build_plugin_request", {"description": " "})
    assert not vacio["ok"] and vacio["error_kind"] == "INVALID_ARGUMENTS" and "\n" not in vacio["mensaje"]


def test_la_ventana_copia_solo_con_algo_escrito():
    QApplication.instance() or QApplication([])
    dlg = DialogoPedidoIA()
    assert not dlg.copiar.isEnabled() and dlg.copiar.toolTip().startswith("No disponible")
    assert not dlg.escribir.isVisibleTo(dlg)  # suelto: no hay Asistente donde escribir
    dlg.campo.setPlainText("medir el peso")
    assert dlg.copiar.isEnabled()
    dlg.copiar.click()
    assert "medir el peso" in QGuiApplication.clipboard().text()
    assert dlg.estado.text().startswith("✓") and len(dlg.estado.text()) <= 60
    dlg.ver.setChecked(True)
    assert "medir el peso" in dlg.vista.toPlainText()
    dlg.campo.clear()
    assert not dlg.copiar.isEnabled() and dlg.vista.toPlainText() == ""


def test_escribirlo_en_el_asistente_no_lo_envia():
    QApplication.instance() or QApplication([])

    class Campo:
        texto = ""
        enfocado = False

        def setPlainText(self, texto):
            self.texto = texto

        def setFocus(self):
            self.enfocado = True

    class Ventana(QWidget):
        asistente = type("A", (), {"campo": Campo()})()
        abierto = False

        def mostrar_asistente(self, visible=True):
            self.abierto = visible

    ventana = Ventana()
    dlg = DialogoPedidoIA(ventana)
    assert dlg.escribir.isVisibleTo(dlg)
    dlg.campo.setPlainText("una cota rápida")
    dlg.escribir.click()
    assert ventana.abierto and "una cota rápida" in ventana.asistente.campo.texto and ventana.asistente.campo.enfocado
    assert dlg.estado.text().startswith("✓")


def test_el_gestor_tiene_el_boton_y_sigue_andando_con_omnicad_plugins(monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setenv("OMNICAD_PLUGINS", "")
    dlg = DialogoPlugins()
    assert dlg.pedir.text() == "Pedile a la IA…" and dlg.pedir.isEnabled()
