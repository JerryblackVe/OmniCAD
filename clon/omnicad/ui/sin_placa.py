# -*- coding: utf-8 -*-
"""Dibujar sin la placa de video en Windows (B-488).

Hay drivers (AMD 22.20, de 2023) que dejan en blanco TODA ventana con OpenGL, no solo la de OmniCAD: el visor pinta
pero Windows no lo muestra. No hay forma de pedirle a OpenGL que lo diga, así que se mira la pantalla. Si la ventana
quedó en blanco, la app lo recuerda y se vuelve a abrir dibujando con el procesador (`opengl32sw.dll`, que trae Qt).
Con otro driver se vuelve a probar la placa.

Sin ningún driver de OpenGL (máquina virtual, escritorio remoto, Windows recién instalado) Qt pasa solo a
`opengl32sw.dll`, y ahí PyOpenGL tiene que usar la misma desde el arranque (B-2136)."""
import os
import sys

from .. import NOMBRE_APP

CLAVE = "graficos/sin_placa"                  # la casilla de Preferencias › Gráficos
CLAVE_DRIVER = "graficos/sin_placa_driver"    # el driver que falló; vacío si la marcó la persona
AVISO = "OMNICAD_AVISO_SIN_PLACA"             # se lo deja a la ventana nueva la que quedó en blanco
CADA_MS, INTENTOS = 1500, 40
reabrir = False                               # lo lee OmniCAD.py al cerrar


def _ajustes():
    from PySide6.QtCore import QSettings
    return QSettings(NOMBRE_APP, NOMBRE_APP)


def version_driver():
    """Versiones de los drivers de video instalados («31.0.12027.9001»); vacío si no se pueden leer."""
    import winreg
    versiones = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Class"
                            r"\{4d36e968-e325-11ce-bfc1-08002be10318}") as clase:
            for i in range(winreg.QueryInfoKey(clase)[0]):
                try:
                    with winreg.OpenKey(clase, winreg.EnumKey(clase, i)) as placa:
                        versiones.append(winreg.QueryValueEx(placa, "DriverVersion")[0])
                except OSError:               # «Properties» no se deja leer; un adaptador viejo no trae versión
                    continue
    except OSError:
        return ""
    return ";".join(sorted(versiones))


def _elegido(ajustes, driver):
    """¿Hay que dibujar sin la placa? Si la app lo decidió por un driver que ya cambió, se vuelve a probar la placa."""
    if str(ajustes.value(CLAVE, False)).lower() not in ("true", "1"):
        return False
    fallo = ajustes.value(CLAVE_DRIVER, "")
    if fallo and fallo != driver:
        ajustes.setValue(CLAVE, False)
        ajustes.remove(CLAVE_DRIVER)
        return False
    return True


def preparar():
    """Antes de crear la QApplication y de importar OpenGL. Devuelve si se dibuja sin la placa."""
    if sys.platform != "win32":
        return False
    if "QT_OPENGL" not in os.environ and _elegido(_ajustes(), version_driver()):
        os.environ["QT_OPENGL"] = "software"
    if os.environ.get("QT_OPENGL") != "software":
        return False
    _usar_la_de_qt()
    return True


def revisar():
    """Con la QApplication creada y antes de importar `OpenGL.GL`: ¿Qt pasó solo al dibujo por procesador? Entonces
    PyOpenGL usa su misma biblioteca. Con placa de video no hace nada."""
    if sys.platform != "win32":
        return False
    from PySide6.QtGui import QOpenGLContext
    QOpenGLContext.openGLModuleType()     # Qt elige y carga acá la biblioteca que va a usar (una vez; no es trabajo de más)
    if not _cargada("opengl32sw.dll"):
        return False
    _usar_la_de_qt()
    return True


def _cargada(dll):
    import ctypes
    buscar = ctypes.WinDLL("kernel32").GetModuleHandleW
    buscar.restype = ctypes.c_void_p
    return bool(buscar(dll))


def _usar_la_de_qt():
    # PyOpenGL carga la opengl32.dll de Windows y Qt dibuja con la suya: sin esto, GLError 1282 en el primer glClear
    import ctypes.util

    import PySide6
    buscar = ctypes.util.find_library
    ctypes.util.find_library = lambda n: (os.path.join(os.path.dirname(PySide6.__file__), "opengl32sw.dll")
                                          if n == "opengl32" else buscar(n))
    try:
        from OpenGL import platform
        platform.PLATFORM.GL                  # se carga acá y queda guardada
    finally:
        ctypes.util.find_library = buscar


def imagen_lisa(imagen):
    """¿Toda del mismo color, y no negra? Una captura negra es la pantalla bloqueada o apagada, no la placa."""
    import numpy as np
    from PySide6.QtGui import QImage
    imagen = imagen.convertToFormat(QImage.Format_RGB32)
    pixeles = np.frombuffer(imagen.constBits(), np.uint32) & 0xFFFFFF
    return bool(pixeles.size and pixeles[0] and (pixeles == pixeles[0]).all())


def _en_blanco(ventana):
    """La franja de arriba tiene siempre pestañas, íconos y textos: en la pantalla no puede ser lisa."""
    pantalla, zona = ventana.screen(), ventana.geometry()
    esquina = zona.topLeft() - pantalla.geometry().topLeft()
    return imagen_lisa(pantalla.grabWindow(0, esquina.x(), esquina.y(), zona.width(), min(200, zona.height())).toImage())


def vigilar(ventana):
    """Mira la pantalla hasta ver la ventana dibujada; en blanco dos veces seguidas, la cierra para reabrirla sin la
    placa. Solo mira con la ventana al frente: otra encima no dice nada de la placa."""
    from PySide6.QtCore import QTimer
    reloj = QTimer(ventana)
    cuenta = {"miradas": 0, "blancas": 0}

    def mirar():
        global reabrir
        cuenta["miradas"] += 1
        if cuenta["miradas"] >= INTENTOS:
            reloj.stop()
        if not ventana.isActiveWindow() or ventana.isMinimized() or not ventana.visor.info_gl:
            return
        if not _en_blanco(ventana):
            reloj.stop()
            return
        cuenta["blancas"] += 1
        if cuenta["blancas"] < 2:
            return
        reloj.stop()
        ajustes = _ajustes()
        ajustes.setValue(CLAVE, True)
        ajustes.setValue(CLAVE_DRIVER, version_driver())
        ajustes.sync()
        reabrir = ventana.close()             # con algo sin guardar pregunta, como siempre

    reloj.timeout.connect(mirar)
    reloj.start(CADA_MS)
    return reloj


def abrir_de_nuevo(programa, argumentos):
    """Abre otra vez la app con los mismos argumentos, ya sin la placa."""
    from PySide6.QtCore import QProcess
    os.environ[AVISO] = "1"
    orden = argumentos if getattr(sys, "frozen", False) else [programa, *argumentos]
    return QProcess.startDetached(sys.executable, orden, os.getcwd())
