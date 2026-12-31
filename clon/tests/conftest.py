# -*- coding: utf-8 -*-
import gc
import os
import sys
import tempfile
from pathlib import Path

import pytest

# Permite `import omnicad` corriendo pytest desde cualquier carpeta.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Todas las pruebas corren sin ventanas. Va acá, ANTES de importar cualquier módulo: en Linux `omnicad.ui` elige con
# esto la API de contexto de PyOpenGL (GLX para offscreen) y algunos archivos de prueba importan la interfaz sin fijarlo.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Sin esto, la primera QApplication que se crea (según el archivo que corra antes) dibuja el texto de los íconos con otra
# fuente que Segoe UI y cambia sus colores (B-112: test_iconos_gramatica); en Linux Qt ya usa fontconfig.
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
# Las vistas animadas (P-45) no corren en pruebas: cada prueba espera la cámara al instante.
os.environ.setdefault("OMNICAD_SIN_ANIMACION", "1")
# FL-1: la app calcula las previas en el proceso aparte; las pruebas de cada comando las piden en la ventana para leer el
# resultado al volver de `_calcular_previa`. Lo aparte lo prueban test_fl1_previa_aparte.py y scripts/prueba_ui.
os.environ.setdefault("OMNICAD_PREVIA_EN_VENTANA", "1")
# Las pruebas no cargan plugins reales ni las autorizaciones guardadas del usuario.
os.environ["OMNICAD_SIN_FABRICA"] = "1"     # P-570: los plugins de fabrica no se instalan solos en cada prueba (test_plugins_fabrica los prueba)
os.environ["OMNICAD_PLUGINS"] = ","     # «,» y no «»: Windows borra la variable vacía y el proceso hijo no la hereda
# B-562: en Windows esa variable además apaga el trabajador (salida de escape de B-418): las pruebas lo usan como la app.
if sys.platform == "win32":
    from omnicad.nucleo import aislado
    aislado.TRABAJADOR = True
# El proveedor del Asistente sin elegir no depende de los CLI instalados en la máquina que corre las pruebas (P-261).
os.environ.setdefault("OMNICAD_PROVEEDOR_DEFECTO", "anthropic")
os.environ.setdefault("OMNICAD_LLAVERO", "0")     # B-2535: ninguna prueba lee ni escribe el llavero de verdad
os.environ.setdefault("OMNICAD_SIN_AVISO_VERSION", "1")   # P-731: ninguna prueba consulta GitHub
# El historial del Asistente (asistente/historial.py) nunca se escribe en la carpeta del usuario durante las pruebas.
os.environ.setdefault("OMNICAD_ASISTENTE_DIR", tempfile.mkdtemp(prefix="omnicad_chats_"))
os.environ.setdefault("OMNICAD_PREAJUSTES", os.path.join(tempfile.mkdtemp(prefix="omnicad_preajustes_"), "preajustes.json"))
# B-1167: tampoco al importar: hay archivos de prueba que arman el catálogo (con las macros) al recolectarse, antes de
# cualquier fixture. Cada prueba además tiene el suyo (`_macros_en_carpeta_propia`).
from omnicad import sdk_macros  # noqa: E402
_MACROS_DE_LA_SUITE = Path(tempfile.mkdtemp(prefix="omnicad_macros_")) / "macros.json"
sdk_macros.ruta = lambda: _MACROS_DE_LA_SUITE
os.environ.setdefault("OMNICAD_ARCHIVOS_PERMITIDOS", os.path.join(tempfile.mkdtemp(prefix="omnicad_archivos_"), "a.json"))
os.environ.setdefault("OMNICAD_REGLAS_PLASTICO", os.path.join(tempfile.mkdtemp(prefix="omnicad_plastico_"), "reglas.json"))

@pytest.fixture(autouse=True)
def _sin_plugins_sueltos_entre_pruebas():
    """P-516: cada plugin .whl es un proceso; los que una prueba dejó vivos se cierran para no sumar memoria."""
    yield
    if "omnicad.sdk_proceso" in sys.modules:
        sys.modules["omnicad.sdk_proceso"].cerrar_todos()


@pytest.fixture(autouse=True)
def _sin_trabajador_entre_pruebas():
    """El trabajador de `nucleo/aislado.py` vive más que un cálculo: cada prueba arranca el suyo (con su `_comando`)."""
    yield
    if "omnicad.nucleo.aislado" in sys.modules:
        sys.modules["omnicad.nucleo.aislado"].cerrar_trabajador()


@pytest.fixture(autouse=True)
def _basura_de_qt_en_su_hilo():
    """B-1057: la regla de la app (`ui/basura.py`) también en las pruebas de lienzo sin ventana. Sin recolección
    automática ni bucle de eventos la basura se acumula: se junta acá, en el hilo principal."""
    yield
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is not None:
        from omnicad.ui import basura
        basura.recoger_solo_en_el_hilo_de_qt()
        for w in QApplication.topLevelWidgets():   # la recolección completa que dejó pendiente una ventana viva (B-901)
            if reloj := getattr(w, "_t_basura", None):    # no cae en medio de la medición de la prueba siguiente
                reloj.stop()
        gc.collect(1)


@pytest.fixture(autouse=True, scope="module")
def _basura_entera_al_terminar_cada_archivo():
    yield
    if not gc.isenabled():
        gc.collect()


def cerrar_modales():
    """Cierra los diálogos modales y los menús desplegados que una prueba dejó abiertos: bloquean el mouse de las ventanas de las pruebas
    siguientes del mismo proceso (B-870: `test_b555_...` dejaba `DialogoNuevoParametro` y los `test_raro_*` no veían el mouse)."""
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtWidgets import QApplication
    while QApplication.instance() is not None and (w := QApplication.activeModalWidget() or QApplication.activePopupWidget()) is not None:
        w.close()
        w.hide()                           # un modal o menú que se niega a cerrarse no puede quedar activo
    soltar_botones_del_mouse()


def soltar_botones_del_mouse():
    """Suelta los botones del mouse que una prueba dejó «apretados» (el doble clic que abre otro modo se come el release):
    `QApplication.mouseButtons()` queda en 1 y los clics de las pruebas siguientes del mismo proceso no llegan (B-873)."""
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget
    if QApplication.instance() is None or QApplication.mouseButtons() == Qt.NoButton:
        return
    destino = QWidget()
    destino.show()
    for boton in (Qt.LeftButton, Qt.RightButton, Qt.MiddleButton):
        if QApplication.mouseButtons() & boton:
            QTest.mouseRelease(destino, boton, Qt.NoModifier, QPoint(1, 1))
    destino.close()
    destino.deleteLater()


@pytest.fixture(autouse=True)
def _unidades_en_mm_despues():
    """La unidad de pantalla es estado de módulo (formato y avisos del boceto): un documento en pulgadas no se filtra."""
    yield
    if "omnicad.ui.formato" in sys.modules:
        sys.modules["omnicad.ui.formato"].configurar_unidades()


@pytest.fixture(autouse=True)
def _sin_modales_entre_pruebas():
    yield
    cerrar_modales()
    if "arnes" in sys.modules:                         # B-874: `arnes.iniciar` parcha QDialog.exec y no lo devuelve
        sys.modules["arnes"].restaurar_modales()


@pytest.fixture(autouse=True)
def _sin_ventanas_pendientes_de_borrar():
    """B-1342: `deleteLater()` + `processEvents()` no borra nada fuera de un bucle de eventos propio: la ventana que una
    prueba cerró seguía viva (553 widgets y sus filtros de eventos de `temas.py`) y cada prueba siguiente arrancaba más
    lenta (`test_b409`: 776 s → 22 s). Cada prueba termina entregando los borrados pendientes."""
    yield
    if "PySide6.QtWidgets" in sys.modules:
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture(autouse=True)
def _sdk_sin_estado_entre_pruebas():
    """B-1218: `sdk._cargar_plugins` escribe en diccionarios del módulo (plugin cargado, errores, comandos…). Una prueba que
    carga un plugin sin parchearlos dejaba «prueba» cargado y rompía las tarjetas de `test_sdk_dialogo_plugins` en la
    corrida junta. Cada prueba termina con lo mismo que tenía al empezar."""
    sdk = sys.modules.get("omnicad.sdk")
    if sdk is None:
        yield
        return
    nombres = ("CARGADOS", "ERRORES_CARGA", "COMANDOS_VISUALES", "UBICACIONES", "VISTAS", "BOCETOS", "MENUS", "ICONOS", "ESTILOS_VISUALES")
    antes = {n: dict(getattr(sdk, n)) for n in nombres}
    manejadores = {e: list(m) for e, m in sdk._MANEJADORES.items()}
    yield
    for n, previo in antes.items():
        actual = getattr(sdk, n)
        actual.clear()
        actual.update(previo)
    sdk._MANEJADORES.clear()
    sdk._MANEJADORES.update(manejadores)


@pytest.fixture(autouse=True)
def _iconos_sin_estado_entre_pruebas():
    """B-1228: `_icono_comando` y los paquetes de íconos de un plugin escriben en `ui.iconos.DIBUJOS` (global). Los PNG que una
    prueba dejaba ahí hacían fallar `test_iconos_extra::test_ninguno_repetido` en la corrida junta. Cada prueba termina con
    los dibujos que tenía al empezar."""
    modulo = sys.modules.get("omnicad.ui.iconos")
    antes = dict(modulo.DIBUJOS) if modulo is not None else None
    yield
    modulo = sys.modules.get("omnicad.ui.iconos")
    if modulo is not None and antes is not None and modulo.DIBUJOS != antes:
        modulo.DIBUJOS.clear()
        modulo.DIBUJOS.update(antes)


@pytest.fixture(autouse=True)
def _disco_libre_de_sobra(monkeypatch):
    """B-312: el registro de uso se pausa con menos de 2 GB libres, y el disco de los temporales (C:) baja de eso cuando
    crece el archivo de paginación: las pruebas no dependen del disco real. Las de la pausa lo vuelven a parchear."""
    from omnicad.registro_uso import sistema
    monkeypatch.setattr(sistema, "disco_libre", lambda ruta: 10**12)


@pytest.fixture(autouse=True)
def _macros_en_carpeta_propia(monkeypatch, tmp_path):
    """B-1167: el plugin interno de macros lee `macros.json` de la carpeta de datos de quien corre la suite: con una
    macro guardada en la app, cualquier prueba que cargue plugins fallaba («Herramienta repetida»). Ninguna prueba toca
    el archivo real: cada una tiene el suyo, vacío."""
    from omnicad import sdk_macros
    propio = tmp_path / "macros_de_la_prueba.json"
    monkeypatch.setattr(sdk_macros, "ruta", lambda: propio)


@pytest.fixture(autouse=True)
def _plugins_nativos_de_windows(monkeypatch):
    """P-272: los paquetes de prueba (`tests/_omplugin.py`) son win-amd64; en el Linux de la VPS también se validan
    así. Las pruebas de Linux vuelven a parchear «linux-x64»."""
    from omnicad import sdk_paquetes_nativos
    monkeypatch.setattr(sdk_paquetes_nativos, "plataforma_actual", lambda: "win-amd64")


@pytest.fixture(autouse=True)
def _validacion_comparada():
    """REN-15: con OMNICAD_VALIDACION=comparar (la suite de la noche), un «válido» por partes que la revisión entera
    desmiente hace fallar el test que lo produjo."""
    yield
    geo = sys.modules.get("omnicad.nucleo.geometria")
    if geo is not None and geo.DISCREPANCIAS:
        hallado = list(geo.DISCREPANCIAS)
        geo.DISCREPANCIAS.clear()
        pytest.fail(f"REN-15, validación por partes desmentida: {hallado}")


def pytest_sessionfinish(session, exitstatus):
    """Cierra y borra las ventanas que quedaron ANTES de que Python se apague: si las destruye el cierre del intérprete,
    Qt llama a métodos de objetos Python ya borrados y el proceso aborta («pure virtual method called») con todas las
    pruebas en verde (Linux; en Windows, segfault al salir)."""
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        return
    for w in app.topLevelWidgets():
        if w.windowType() == Qt.WindowType.Popup:     # lo borra su QCompleter: borrarlo acá es un borrado doble y Qt aborta
            continue
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
