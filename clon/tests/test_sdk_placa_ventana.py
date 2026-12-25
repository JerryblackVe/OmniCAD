"""P-240: el ejemplo 02 (Placa) en la ventana real, usado como una persona: teclear valores raros, Aceptar sin tocar
nada, Esc, deshacer, editar el paso, asignarle atajo, anclarlo en la cinta y modo experto. El plugin se carga con el cargador real, desde su .whl."""
import sys
from pathlib import Path

import pytest
from _calculo_aparte import esperar_barra
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QToolButton

from omnicad import api, sdk
from omnicad.api import catalogo_atajos, catalogo_cinta, registro
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import operaciones
from omnicad.ui import comando as ui_comando
from omnicad.ui.comando import hit_desde_ref
from omnicad.ui import comandos as ui_comandos
from omnicad.ui import dialogo_plugins
from omnicad.ui import temas
from omnicad.ui import ventana as ui_ventana
from omnicad.ui.administrar import DialogoScripts
from omnicad.ui.comandos.plugins import crear_comando
from omnicad.ui.preferencias import DialogoPreferencias, Preferencias
from omnicad.ui.ventana import VentanaPrincipal

EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "02_dialogo"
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
    # Lo que hace `omnicad.api` al arrancar: el comando entra en los catálogos de atajos y de cinta.
    monkeypatch.setitem(catalogo_atajos.CATALOGO, TIPO, ("Placa con agujeros", ""))
    seccion = "UTILIDADES/COMPLEMENTOS"
    monkeypatch.setitem(catalogo_cinta.SECCIONES, seccion, list(catalogo_cinta.SECCIONES[seccion]))
    sdk._publicar_comandos(catalogo_atajos.CATALOGO, catalogo_cinta.SECCIONES)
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
    # P-516: el plugin corre en su proceso; la cuenta de referencia se lee del archivo, no de un módulo cargado acá.
    import importlib.util
    spec = importlib.util.spec_from_file_location("placa_de_referencia", next(EJEMPLO.glob("omnicad_plugin_*.py")))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    esperado = modulo.volumen_esperado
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


def _preferencias(v, pagina):
    dlg = DialogoPreferencias(v.prefs, v, pagina)
    dlg.aplicado.connect(v._aplicar_ahora)
    dlg.show()
    return dlg


def _aceptar_preferencias(dlg):
    boton = next(b for b in dlg.findChildren(QAbstractButton) if b.text() == "Aceptar")
    QTest.mouseClick(boton, Qt.LeftButton)
    QTest.qWait(50)


def test_atajo_y_cinta_del_comando_de_plugin(ventana):
    """UX-14 y UX-15: se le asigna una tecla y se ancla en la cinta desde Preferencias, como a cualquier comando."""
    v = ventana
    dlg = _preferencias(v, "atajos")
    pagina = dlg.controles["atajos/teclas"]
    QTest.keyClicks(pagina.buscar, "agujeros")
    QTest.mouseClick(pagina.arbol.viewport(), Qt.LeftButton,
                     pos=pagina.arbol.visualItemRect(pagina.items[TIPO]).center())
    pagina.editor.setFocus()
    QTest.keyClick(pagina.editor, Qt.Key_J, Qt.ControlModifier | Qt.AltModifier)
    QTest.qWait(1200)                     # el editor de teclas confirma al rato de soltar
    _aceptar_preferencias(dlg)
    accion = v.acciones[TIPO]
    assert accion.shortcut() == QKeySequence("Ctrl+Alt+J")
    assert "Placa con agujeros" in accion.toolTip() and "J" in accion.toolTip()          # UX-12: nombre y tecla

    dlg = _preferencias(v, "cinta")
    pagina = dlg.controles["cinta/personal"]
    item = next(pagina.lista.item(i) for i in range(pagina.lista.count())
                if pagina.lista.item(i).data(Qt.UserRole) == TIPO)
    pagina.lista.itemDoubleClicked.emit(item)
    _aceptar_preferencias(dlg)
    assert TIPO in v.prefs["cinta/personal"]
    assert any(b.defaultAction() is accion for b in v.cinta.findChildren(QToolButton, "boton_cinta"))


def test_mas_opciones_se_recuerda_solo_en_experto(ventana):
    v = ventana

    def abrir():
        panel = v.ejecutar_comando(ui_comandos.CATALOGO[TIPO]())
        QTest.qWait(20)
        return panel

    for modo, esperado in (("simple", False), ("experto", True)):
        v.prefs.q.setValue("interfaz/modo", modo)
        ui_comando._SECCIONES_ABIERTAS.clear()
        panel = abrir()
        assert not panel.seccion.abierta
        panel.seccion.boton.click()
        panel.cancelar()
        ui_comando._SECCIONES_ABIERTAS.clear()      # como al volver a abrir OmniCAD
        panel = abrir()
        assert panel.seccion.abierta is esperado, modo
        panel.cancelar()


def test_plugins_avisa_que_hay_que_reiniciar(ventana, monkeypatch):
    avisos = []
    monkeypatch.setattr(ui_ventana.QMessageBox, "information", lambda *a: avisos.append(a[2]))

    def destildar(dlg):
        dlg.lista.item(0).setCheckState(Qt.Unchecked)
        dlg.show()
        QTest.qWait(20)
        assert dlg.boton_cancelar.x() < dlg.boton_ok.x()                      # UX-6, igual en todos los sistemas
        assert dlg.texto_ayuda.isHidden()
        QTest.mouseClick(dlg.boton_ayuda, Qt.LeftButton)                     # UX-13
        assert not dlg.texto_ayuda.isHidden()
        QTest.mouseClick(dlg.boton_ok, Qt.LeftButton)
        return dlg.result()

    monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec", destildar)
    ventana.gestionar_plugins()
    assert len(avisos) == 1 and "volvé a abrirlo" in avisos[0]
    monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec", lambda dlg: 1)       # Aceptar sin cambiar nada
    ventana.gestionar_plugins()
    assert len(avisos) == 1


def test_complementos_abre_plugins_desde_cinta_y_secuencias(ventana, monkeypatch, tmp_path):
    v = ventana
    abiertos = []
    monkeypatch.setattr(dialogo_plugins.DialogoPlugins, "exec", lambda dlg: abiertos.append(dlg.windowTitle()) or 0)
    pestana = next(b for b in v.cinta.pestanas if b.text() == "UTILIDADES")
    QTest.mouseClick(pestana, Qt.LeftButton)
    for simple in (True, False):
        v.cinta.personalizar({}, simple=simple)
        pagina = v.cinta.pila.currentWidget()
        boton = next(b for b in pagina.findChildren(QToolButton, "boton_cinta")
                     if b.defaultAction() is v.acciones["plugins"])
        assert boton.isVisible() and boton.isEnabled() and not boton.icon().isNull() and "Administrar plugins" in boton.toolTip()
        grupo = next(b for b in pagina.findChildren(QToolButton, "titulo_grupo")
                     if b.property("seccion_cinta") == "UTILIDADES/COMPLEMENTOS")
        assert grupo.menu().actions()[0] is v.acciones[TIPO]
        QTest.mouseClick(boton, Qt.LeftButton)
    assert abiertos == ["Plugins", "Plugins"]

    dialogo = DialogoScripts(v, tmp_path / "scripts")
    dialogo.show()
    boton = next(b for b in dialogo.findChildren(QAbstractButton) if b.text() == "Administrar plugins…")
    assert boton.isVisible() and boton.isEnabled()
    QTest.mouseClick(boton, Qt.LeftButton)
    dialogo.close()
    assert abiertos == ["Plugins", "Plugins", "Plugins"]


class _EnCara(operaciones.Operacion):
    TIPO = "plugin_prueba__en_cara_v1"
    ETIQUETA = "En una cara"
    PARAMS = {"cara": None}

    def ejecutar(self, estado, ctx):
        """Alcanza con que la tarjeta arme el paso: no cambia el modelo."""


def test_aceptar_gris_hasta_elegir_la_cara(ventana, monkeypatch):
    """UX-7: una tarjeta de plugin que pide una selección no deja Aceptar encendido sin ella."""
    v = ventana
    monkeypatch.setitem(operaciones.TIPOS_OPERACION, _EnCara.TIPO, _EnCara)
    v.doc.agregar(operaciones.OpPrimitiva(v.doc.nuevo_id(), forma="caja"))
    clase = crear_comando(_EnCara.TIPO, (_EnCara, (("cara", "Cara", "cara"),), "caja", "Elegí una cara."))
    panel = v.ejecutar_comando(clase())
    QTest.qWait(300)
    assert not panel.boton_ok.isEnabled() and "una cara" in panel.mensaje.text()
    cuerpo = next(iter(v.doc.estado_final.cuerpos))
    forma = v.doc.estado_final.cuerpos[cuerpo].forma
    cara = refs.referencia(cuerpo, list(refs.subformas(forma, "cara"))[0], forma)
    panel.set_valor("cara", [hit_desde_ref(cara, v.doc.estado_final)])
    QTest.qWait(300)
    assert panel.boton_ok.isEnabled()
