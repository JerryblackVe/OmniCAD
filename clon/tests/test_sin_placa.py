# -*- coding: utf-8 -*-
"""B-488: si la placa deja la ventana en blanco, la app se reabre dibujando con el procesador."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from omnicad.ui import sin_placa

solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="la salida por software es de Windows")


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ajustes(tmp_path, monkeypatch):
    q = QSettings(str(tmp_path / "a.ini"), QSettings.IniFormat)
    monkeypatch.setattr(sin_placa, "_ajustes", lambda: q)
    monkeypatch.setattr(sin_placa, "version_driver", lambda: "31.0.1")
    monkeypatch.setattr(sin_placa, "reabrir", False)
    return q


def _lisa(color):
    imagen = QImage(60, 40, QImage.Format_RGB32)
    imagen.fill(QColor(color))
    return imagen


def test_imagen_lisa():
    assert sin_placa.imagen_lisa(_lisa("white"))
    assert not sin_placa.imagen_lisa(_lisa("black")), "pantalla bloqueada: no es la placa"
    con_algo = _lisa("white")
    con_algo.setPixelColor(30, 20, QColor("#fefefe"))
    assert not sin_placa.imagen_lisa(con_algo)


def test_se_vuelve_a_probar_la_placa_con_otro_driver(ajustes):
    assert not sin_placa._elegido(ajustes, "31.0.1")
    ajustes.setValue(sin_placa.CLAVE, True)
    assert sin_placa._elegido(ajustes, "31.0.1"), "lo marcó la persona: no depende del driver"
    ajustes.setValue(sin_placa.CLAVE_DRIVER, "31.0.1")
    assert sin_placa._elegido(ajustes, "31.0.1")
    assert not sin_placa._elegido(ajustes, "32.0.0")
    assert not sin_placa._elegido(ajustes, "31.0.1"), "la elección vieja se borra"


class _Ventana:
    """Lo que `vigilar` usa de la ventana, sin abrir una."""
    class visor:
        info_gl = "OpenGL"

    def __init__(self, cierra=True):
        from PySide6.QtCore import QObject
        self.q, self.activa, self.cierra, self.cierres = QObject(), True, cierra, 0

    def isActiveWindow(self):
        return self.activa

    def isMinimized(self):
        return False

    def close(self):
        self.cierres += 1
        return self.cierra


def _vigilar(monkeypatch, ventana, vistas):
    """Corre las miradas a mano: `vistas` dice si cada una encontró la ventana en blanco."""
    from PySide6.QtCore import QTimer
    monkeypatch.setattr(sin_placa, "_en_blanco", lambda v: vistas.pop(0))
    monkeypatch.setattr("PySide6.QtCore.QTimer", lambda padre: QTimer(padre.q))
    return sin_placa.vigilar(ventana)


@pytest.mark.parametrize("cierra", [True, False])
def test_en_blanco_dos_veces_cierra_y_lo_recuerda(qapp, ajustes, monkeypatch, cierra):
    ventana = _Ventana(cierra)
    reloj = _vigilar(monkeypatch, ventana, [True, True])
    reloj.timeout.emit()
    assert ventana.cierres == 0
    reloj.timeout.emit()
    assert ventana.cierres == 1 and not reloj.isActive()
    assert sin_placa.reabrir is cierra, "si la persona cancela el cierre, no se reabre"
    assert sin_placa._elegido(ajustes, "31.0.1")


def test_dibujada_no_toca_nada(qapp, ajustes, monkeypatch):
    ventana = _Ventana()
    reloj = _vigilar(monkeypatch, ventana, [True, False])
    ventana.activa = False
    reloj.timeout.emit()                     # con otra ventana encima no se mira
    ventana.activa = True
    reloj.timeout.emit()
    reloj.timeout.emit()
    assert ventana.cierres == 0 and not reloj.isActive() and not ajustes.allKeys()


@solo_windows
def test_pyopengl_usa_la_misma_biblioteca_que_qt():
    codigo = ("from omnicad.ui import sin_placa; print(sin_placa.preparar()); from OpenGL import platform; "
              "print(platform.PLATFORM.GL._name)")
    salida = subprocess.run([sys.executable, "-c", codigo], env={**os.environ, "QT_OPENGL": "software"},
                            capture_output=True, text=True, timeout=60)
    assert salida.stdout.split()[0] == "True" and "opengl32sw" in salida.stdout, salida.stderr


# B-2136: `main()` hasta donde ya revisó con qué dibuja Qt, sin ventana ni humo (dobles: importan OpenGL)
_ENTRADA = """
import sys, types
import OmniCAD
from PySide6.QtWidgets import QApplication
from omnicad.nucleo import aislado
from omnicad.ui import arranque, sin_placa
arranque.mostrar_portada = lambda app: None
aislado.precalentar = lambda: None
sys.modules["omnicad.prueba_humo"] = types.SimpleNamespace(ejecutar=lambda: 0)
sys.modules["omnicad.ui.ventana"] = types.SimpleNamespace(VentanaPrincipal=lambda: sys.exit(0))
sin_placa.revisar = lambda: print("REVISADA", QApplication.instance() is not None, "OpenGL.GL" not in sys.modules)
OmniCAD.main(sys.argv[1:])
"""


@pytest.mark.parametrize("argumentos", [["--prueba-humo"], []], ids=["humo", "app"])
def test_se_revisa_con_la_aplicacion_creada_y_antes_de_importar_opengl(argumentos, tmp_path):
    entorno = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "LOCALAPPDATA": str(tmp_path)}
    salida = subprocess.run([sys.executable, "-c", _ENTRADA, *argumentos], cwd=Path(__file__).resolve().parents[1],
                            env=entorno, capture_output=True, text=True, timeout=180)
    assert "REVISADA True True" in salida.stdout.splitlines(), salida.stdout + salida.stderr[-2000:]


# Como la app: QApplication, revisar y recién después PyOpenGL sobre un contexto de Qt
_DIBUJAR = """
from PySide6.QtGui import QOffscreenSurface, QOpenGLContext
from PySide6.QtWidgets import QApplication
from omnicad.ui import sin_placa
app = QApplication([])
print(sin_placa.revisar())
contexto, superficie = QOpenGLContext(), QOffscreenSurface()
contexto.create(), superficie.create(), contexto.makeCurrent(superficie)
from OpenGL import GL, contextdata
contextdata.getContext()                        # «no valid context» si PyOpenGL mira otra opengl32
print(GL.glGetString(GL.GL_RENDERER))
"""


@solo_windows
@pytest.mark.parametrize("qt_opengl", ["software", None], ids=["procesador", "lo_que_elija_qt"])
def test_qt_pasa_solo_al_procesador_y_pyopengl_lo_sigue(qt_opengl):
    """B-2136: sin driver de OpenGL Qt usa `opengl32sw.dll` sin que nadie se lo pida."""
    entorno = {k: v for k, v in os.environ.items() if k not in ("QT_OPENGL", "QT_QPA_PLATFORM")}
    if qt_opengl:
        entorno["QT_OPENGL"] = qt_opengl
    salida = subprocess.run([sys.executable, "-c", _DIBUJAR], env=entorno, capture_output=True, text=True, timeout=120)
    assert salida.returncode == 0, salida.stderr[-2000:]
    assert qt_opengl != "software" or salida.stdout.startswith("True")


@solo_windows
def test_version_del_driver_se_puede_leer():
    assert isinstance(sin_placa.version_driver(), str)
