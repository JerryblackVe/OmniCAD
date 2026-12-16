# -*- coding: utf-8 -*-
"""
Arranque de la app: ícono de las ventanas y portada (pantalla de carga) mientras se importa lo pesado.

Como Fusion, que muestra su portada al abrir: `OmniCAD.py` la muestra apenas existe la QApplication, ANTES de importar
la ventana (kernel, OpenGL… casi 1 s), y la cierra cuando la ventana principal ya está a la vista.
"""
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QSplashScreen

from .. import NOMBRE_APP, RECURSOS, VERSION

ANCHO_PORTADA = 768             # px lógicos (la imagen es de 1536: en pantallas 2x se ve nítida)
FRACCION_PANTALLA = 0.5         # y nunca más que la mitad del ancho de la pantalla
# La versión no va quemada en `portada.jpg`: se dibuja encima, en px de la imagen (1536 de ancho), a la izquierda del
# «| Open Source», con el color y el tamaño de ese texto. El ancho máximo (el de «0.1.0» original) deja libre la barra «|» (x = 365).
VERSION_X, VERSION_BASE, VERSION_ALTO_DIGITOS, VERSION_ANCHO_MAX = 269, 244, 28, 76
VERSION_COLOR = QColor(165, 194, 232)


def desactivar_efectos_menu(app):
    """B-774: evita el desvanecimiento de los menús al cerrarlos."""
    app.setEffectEnabled(Qt.UI_FadeMenu, False)
    app.setEffectEnabled(Qt.UI_AnimateMenu, False)


def poner_icono(app):
    """Ícono de todas las ventanas. En Windows además un AppUserModelID propio: sin él, la barra de tareas agrupa la
    ventana con python.exe y muestra el ícono de Python."""
    app.setWindowIcon(QIcon(str(RECURSOS / "omnicad.ico")))
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"{NOMBRE_APP}.{NOMBRE_APP}")
        except (AttributeError, OSError):
            pass


def _componer_marca(p):
    """Marca nueva sobre la portada: tapa el bloque viejo (logo azul, nombre y textos) con un degradé del
    fondo de bordes desvanecidos y dibuja el logotipo actual, el nombre, el eslogan y el subtítulo.
    La foto del disco no se toca."""
    parche = QImage(720, 495, QImage.Format_ARGB32)
    fondo = QLinearGradient(0, 0, 720, 495)
    fondo.setColorAt(0.0, QColor("#010e21"))
    fondo.setColorAt(1.0, QColor("#01234f"))
    pp = QPainter(parche)
    pp.fillRect(parche.rect(), fondo)
    pp.setCompositionMode(QPainter.CompositionMode_DestinationIn)   # alfa = producto de dos degradés (bordes suaves)
    horizontal = QLinearGradient(0, 0, 720, 0)
    for pos, alfa in ((0.0, 0), (0.04, 255), (0.96, 255), (1.0, 0)):
        horizontal.setColorAt(pos, QColor(0, 0, 0, alfa))
    pp.fillRect(parche.rect(), horizontal)
    vertical = QLinearGradient(0, 0, 0, 495)
    for pos, alfa in ((0.0, 0), (0.06, 255), (0.94, 255), (1.0, 0)):
        vertical.setColorAt(pos, QColor(0, 0, 0, alfa))
    pp.fillRect(parche.rect(), vertical)
    pp.end()
    p.drawImage(QPointF(30, 45), parche)
    logo = QImage(str(RECURSOS / "omnicad_256.png"))
    if not logo.isNull():
        p.drawImage(QRectF(65, 80, 190, 190), logo)
    familias = ["Segoe UI", "Inter", "Noto Sans", "DejaVu Sans"]

    def texto(x, y, que, pixeles, color, negrita=True):
        f = QFont()
        f.setFamilies(familias)
        f.setPixelSize(pixeles)
        f.setBold(negrita)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(x, y, que)
        return x + p.fontMetrics().horizontalAdvance(que)

    x = texto(280, 190, "Omni", 92, "#ffffff")
    texto(x, 190, "CAD", 92, "#34d399")
    texto(358, 244, "|", 40, "#9db8d2", negrita=False)
    texto(385, 244, "Open Source", 40, "#34d399", negrita=False)
    x = texto(60, 340, "Diseñá, creá.", 46, "#ffffff")
    texto(x, 340, " Dale vida a tus ideas.", 46, "#34d399")
    texto(60, 402, "Un entorno CAD moderno", 40, "#d7e5f7", negrita=False)
    x = texto(60, 452, "para ", 40, "#d7e5f7", negrita=False)
    texto(x, 452, "humanos e IA.", 40, "#34d399", negrita=False)


def imagen_portada(version=VERSION):
    """La portada con la marca actual y `version` dibujadas en su lugar (la imagen del disco trae las viejas);
    imagen nula si no se pudo leer."""
    img = QImage(str(RECURSOS / "portada.jpg"))
    if img.isNull():
        return img
    fuente = QFont()
    fuente.setFamilies(["Segoe UI", "Inter", "Noto Sans", "DejaVu Sans"])
    fuente.setPixelSize(round(VERSION_ALTO_DIGITOS / 0.72))      # los dígitos miden ~0,72 del cuerpo
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    _componer_marca(p)
    p.setFont(fuente)
    p.setPen(VERSION_COLOR)
    ancho = p.fontMetrics().horizontalAdvance(version)
    if ancho > VERSION_ANCHO_MAX:                                # versión larga («0.10.12»): achica en vez de pisar la barra
        fuente.setPixelSize(int(fuente.pixelSize() * VERSION_ANCHO_MAX / ancho))
        p.setFont(fuente)
    p.drawText(VERSION_X, VERSION_BASE, version)
    p.end()
    return img


def mostrar_portada(app):
    """Muestra la portada centrada y la devuelve (para `finish`); None si no se pudo leer la imagen."""
    pm = QPixmap.fromImage(imagen_portada())
    if pm.isNull():
        return None
    pantalla = app.primaryScreen()
    dpr = pantalla.devicePixelRatio()
    ancho = min(ANCHO_PORTADA, int(pantalla.availableGeometry().width() * FRACCION_PANTALLA))
    pm = pm.scaledToWidth(int(ancho * dpr), Qt.SmoothTransformation)
    pm.setDevicePixelRatio(dpr)
    portada = QSplashScreen(pm)
    portada.show()
    app.processEvents()
    return portada
