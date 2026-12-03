"""P-240: la tarjeta del ejemplo 02 (Placa) en la ventana real, usada como una persona: teclear valores raros,
Aceptar sin tocar nada, Esc, deshacer y editar el paso. El plugin se carga con el cargador real, desde su .whl."""
import sys
from pathlib import Path

import pytest
from _calculo_aparte import esperar_barra
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from omnicad import api, sdk
from omnicad.api import registro
from omnicad.nucleo import geometria as geo
from omnicad.timeline import operaciones
from omnicad.ui import comando as ui_comando
from omnicad.ui import comandos as ui_comandos
from omnicad.ui import temas
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.preferencias import Preferencias
from omnicad.ui.ventana import VentanaPrincipal

EJEMPLO = Path(__file__).resolve().parents[2] / "ejemplos" / "plugins" / "02_dialogo"
TIPO = "plugin_placa__placa_v1"


@pytest.fixture
def ventana(monkeypatch, tmp_path):
    # La carpeta de datos (plugins.json y el .whl) también para el proceso aparte, que la lee de LOCALAPPDATA.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "datos"))
    monkeypatch.delenv("OMNICAD_PLUGINS", raising=False)
    monkeypatch.setenv("OMNICAD_PREAJUSTES", str(tmp_path / "preajustes.json"))
    monkeypatch.setattr(ui_comando, "PREVIA_APARTE", False)
    for nombre, valor in (("COMANDOS_VISUALES", {}), ("CARGADOS", {}), ("ERRORES_CARGA", {}),
                          ("_MANEJADORES", {e: [] for e in sdk.EVENTOS})):
        monkeypatch.setattr(sdk, nombre, valor)
    respuesta = api.llamar(api.Sesion(), "pack_plugin", {"folder": str(EJEMPLO), "output": str(tmp_path / "dist")})
    assert respuesta["ok"], respuesta
    sdk.guardar_autorizados([sdk.instalar_plugin(respuesta["result"]["path"])])
    sdk._cargar_plugins(registro.herramienta, registro._CATALOGO, operaciones)
    assert sdk.ERRORES_CARGA == {} and "placa" in sdk.CARGADOS
    clase = crear_comando(TIPO, sdk.COMANDOS_VISUALES[TIPO])
    monkeypatch.setitem(ui_comandos.CATALOGO, TIPO, clase)
    monkeypatch.setitem(ui_comandos.POR_TIPO, TIPO, clase)
    app = QApplication.instance() or QApplication([])
    v = VentanaPrincipal(prefs=Preferencias(QSettings(str(tmp_path / "p.ini"), QSettings.IniFormat)))
    v.resize(1280, 800)
    v.show()
    yield v
    if v.panel is not None:
        v.panel.cancelar()
    v.doc.modificado = False
    v.close()
    v.deleteLater()
    app.processEvents()
    for clave in [c for c in registro._CATALOGO if c.startswith("plugin_placa__")]:
        del registro._CATALOGO[clave]
    operaciones.TIPOS_OPERACION.pop(TIPO, None)
    sys.modules.pop("omnicad_plugin_placa", None)


def _teclear(campo, texto):
    campo.setFocus()
    QTest.keyClick(campo, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClicks(campo, texto)


def _esperar_mensaje(panel, texto):
    for _ in range(150):
        if texto in panel.mensaje.text():
            return
        QTest.qWait(20)
    assert texto in panel.mensaje.text(), panel.mensaje.text()


def _volumen(v):
    return geo.volumen(next(iter(v.doc.estado_final.cuerpos.values())).forma)


def test_placa_como_usuario(ventana, tmp_path):
    v = ventana
    esperado = sys.modules["omnicad_plugin_placa"].volumen_esperado
    panel = v.ejecutar_comando(ui_comandos.CATALOGO[TIPO]())
    QTest.qWait(50)
    # 5 campos a la vista; Forma y Margen en «Más opciones», cerrada.
    visibles = [c.clave for c in panel.campos if panel.widgets[c.clave].isVisible()]
    assert visibles == ["ancho", "largo", "espesor", "agujeros", "diametro"]
    assert panel.seccion is not None and not panel.seccion.abierta
    panel.grab().save(str(tmp_path / "tarjeta_placa.png"))

    # Aceptar sin tocar nada: una placa válida con los valores por defecto (UX-7).
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    esperar_barra(v)
    assert v.panel is None and len(v.doc.operaciones) == 1
    assert geo.es_valida(next(iter(v.doc.estado_final.cuerpos.values())).forma)
    assert _volumen(v) == pytest.approx(esperado(), rel=1e-3)

    # Esc cierra la tarjeta sin agregar nada, aunque se haya tecleado.
    panel = v.ejecutar_comando(ui_comandos.CATALOGO[TIPO]())
    _teclear(panel.widgets["ancho"], "90")
    QTest.keyClick(panel.widgets["ancho"], Qt.Key_Escape)
    QTest.qWait(50)
    assert v.panel is None and len(v.doc.operaciones) == 1

    # Valores raros: texto, cero y agujeros que se tocan; Aceptar no crea el paso y el motivo sale en 1 renglón.
    panel = v.ejecutar_comando(ui_comandos.CATALOGO[TIPO]())
    ancho = panel.widgets["ancho"]
    _teclear(ancho, "abc")
    QTest.qWait(50)
    assert temas.color("campo_error") in ancho.styleSheet()
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    assert v.panel is panel and len(v.doc.operaciones) == 1
    _teclear(ancho, "0")
    _esperar_mensaje(panel, "mayores que cero")
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    assert v.panel is panel and len(v.doc.operaciones) == 1
    _teclear(ancho, "60 + 20")            # expresión con unidades implícitas
    agujeros = panel.widgets["agujeros"]
    _teclear(agujeros, "999")             # el entero no pasa de su máximo: Qt no deja escribir más de 50
    assert agujeros.value() <= 50
    _teclear(agujeros, "40")
    _esperar_mensaje(panel, "se tocan")
    panel.grab().save(str(tmp_path / "tarjeta_placa_error.png"))
    assert "\n" not in panel.mensaje.text() and len(panel.mensaje.text().lstrip("⚠ ")) <= 60   # UX-9
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    assert v.panel is panel and len(v.doc.operaciones) == 1
    _teclear(agujeros, "2")
    panel.seccion.boton.click()           # «Más opciones»: forma cuadrada
    QTest.qWait(20)
    panel.set_valor("forma", "cuadrado")
    QTest.keyClick(agujeros, Qt.Key_Return)
    esperar_barra(v)
    assert v.panel is None and len(v.doc.operaciones) == 2
    assert v.doc.operaciones[-1].p | {"ancho": "60 + 20", "agujeros": 2, "forma": "cuadrado"} == v.doc.operaciones[-1].p
    cuerpos = list(v.doc.estado_final.cuerpos.values())
    assert geo.volumen(cuerpos[-1].forma) == pytest.approx(esperado(ancho=80, agujeros=2, forma="cuadrado"))

    # Deshacer en un paso (Ctrl+Z) y editar el paso que queda: la tarjeta vuelve con sus valores.
    v.acciones["deshacer"].trigger()
    assert len(v.doc.operaciones) == 1
    op = v.doc.operaciones[0]
    panel = v.ejecutar_comando(ui_comandos.POR_TIPO[TIPO](), op=op)
    assert panel.widgets["ancho"].text() == "60 mm" and panel.widgets["agujeros"].value() == 3
    _teclear(panel.widgets["espesor"], "10 mm")
    QTest.mouseClick(panel.boton_ok, Qt.LeftButton)
    esperar_barra(v)
    assert len(v.doc.operaciones) == 1 and _volumen(v) == pytest.approx(esperado(espesor=10), rel=1e-3)
