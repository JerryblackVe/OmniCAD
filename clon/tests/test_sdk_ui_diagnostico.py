"""P-276: autorización y diagnóstico en la misma ventana, con el motor sustituido."""
import threading
import time

import pytest

from omnicad.ui import dialogo_plugins as ui


@pytest.mark.parametrize("disponible,aprobada", [(True, True), (True, False), (False, False)])
def test_diagnostico_no_bloquea_y_autoprueba_al_autorizar(monkeypatch, disponible, aprobada):
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    estado = {"autorizado": False}
    manifiesto = {"format": 5, "id": "motor", "version": "1.0.0", "permissions": ["motores", "datos"],
                  "self_tests": {"motor": "prueba"}, "tasks": {}}
    registro = {"sha256": "a" * 64, "manifest": manifiesto}
    monkeypatch.setattr(ui.sdk, "plugins_instalados", lambda: {})
    monkeypatch.setattr(ui.sdk, "plugins_editables", lambda: set())
    monkeypatch.setattr(ui.sdk, "autorizados", lambda: [])
    monkeypatch.setattr(ui.sdk_gestor_nativo, "instalados", lambda: {"motor": registro})
    monkeypatch.setattr(ui.sdk_gestor_nativo, "config", lambda _: {})
    monkeypatch.setattr(ui.sdk_gestor_nativo, "concedido", lambda _: estado["autorizado"])
    monkeypatch.setattr(ui.sdk_gestor_nativo, "disponible", lambda: disponible)
    llamadas = []
    liberar = threading.Event()

    def diagnosticar(nombre, *, ejecutar, cancelacion):
        llamadas.append(ejecutar)
        assert liberar.wait(3)
        resultado = ("passed", "Prueba aprobada") if aprobada else ("failed", "Comprobación fallida")
        if not ejecutar:
            resultado = ("not_run", "Inventario comprobado")
        return {"integrity": True, "motors": [{"engine": "motor", "state": resultado[0],
                    "message": resultado[1],
                    "checks": [{"name": "calculo", "ok": aprobada, "message": "<b>texto</b>"}],
                    "engine_output": ""}]}

    monkeypatch.setattr(ui.sdk_diagnostico_nativo, "diagnosticar", diagnosticar)

    class Autorizar:
        def __init__(self, *args):
            pass

        def exec(self):
            estado["autorizado"] = True
            return 1

    monkeypatch.setattr(ui.DialogoAutorizarNativo, "_avisos", lambda _: "MIT")
    tarjeta = ui.DialogoAutorizarNativo("motor")
    assert ("Al autorizar, corre su autoprueba." in tarjeta.tareas.text()) is disponible
    tarjeta.close()
    monkeypatch.setattr(ui, "DialogoAutorizarNativo", Autorizar)
    dlg = ui.DialogoPlugins()
    dlg.lista.setCurrentItem(dlg._nativos["motor"])

    def hasta_fin():
        fin = time.monotonic() + 5
        while dlg._hilo_diagnostico is not None:
            assert time.monotonic() < fin
            app.processEvents()
            time.sleep(0.01)

    try:
        dlg.diagnostico.click()
        assert not dlg.lista.isEnabled() and dlg.diagnostico.text() == "Cancelar prueba"
        liberar.set()
        hasta_fin()
        assert llamadas == [False]
        liberar.clear()
        dlg.autorizar.click()
        if not disponible:
            assert dlg._hilo_diagnostico is None and estado["autorizado"]
            assert not dlg.correr.isEnabled()
            liberar.set()
            dlg.diagnostico.click()
            hasta_fin()
            assert llamadas == [False, False]
            return
        assert dlg._hilo_diagnostico is not None
        liberar.set()
        hasta_fin()
        assert llamadas == [False, True] and dlg.lista.isEnabled()
        assert "<b>texto</b>" in dlg.detalle_diagnostico.toPlainText()
        assert dlg.estado.text() == ("Pruebas declaradas aprobadas" if aprobada else "⚠ Diagnóstico con fallas")
        assert estado["autorizado"]
    finally:
        liberar.set()
        hasta_fin()
        dlg.reject()


@pytest.mark.parametrize("texto", [
    "El paso «Caja1» (op1) falló y se deshizo (el documento quedó como estaba): Las medidas de la caja deben ser positivas",
    "No se pudo aplicar: El paso «Resultado» falló y se deshizo (el documento quedó como estaba): Las medidas de la "
    "caja deben ser positivas"])
def test_el_aviso_dice_la_causa_del_paso_deshecho(texto):
    """B-1079: el renglón muestra el motivo, no el prefijo del paso; el texto completo queda al pasar el mouse."""
    from PySide6.QtWidgets import QApplication, QLabel

    QApplication.instance() or QApplication([])
    estado = QLabel()
    ui._decir(estado, texto, True)
    assert estado.text() == "⚠ Las medidas de la caja deben ser positivas"
    assert estado.toolTip() == texto


@pytest.mark.parametrize("region", ["es_AR", "C"])
@pytest.mark.parametrize("texto", ["2.5", "2,5"])
def test_los_decimales_de_la_tarea_aceptan_punto_y_coma(region, texto):
    """En es-AR «2.5» (y con configuración inglesa «2,5») se leía 25 sin avisar."""
    from PySide6.QtCore import QLocale
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from omnicad.ui.dialogo_tarea_nativa import _control

    QApplication.instance() or QApplication([])
    campo = _control({"type": "float", "label": "X", "default": 1.0, "min": -1000.0, "max": 1000.0})
    campo.setLocale(QLocale(region))
    campo.selectAll()
    QTest.keyClicks(campo, texto)
    campo.interpretText()
    assert campo.value() == 2.5
