# -*- coding: utf-8 -*-
"""
P-584 (B-1906): las curvas del boceto trazadas por la placa de video, en una imagen aparte que el lienzo pega como la
de siempre. Son las mismas órdenes de QPainter; cambia quién rellena los píxeles.

Es una vía rápida: sin placa de verdad (OpenGL por software es más lento que dibujar sin él) o si algo falla, `imagen`
devuelve None y el lienzo dibuja como siempre, sin avisar. `OMNICAD_BOCETO_PLACA=0` la apaga; `=1` la usa también por
software (pruebas).
"""
import os

from PySide6.QtCore import QCoreApplication, QSize
from PySide6.QtGui import QOffscreenSurface, QOpenGLContext, QPainter
from PySide6.QtOpenGL import (QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat, QOpenGLPaintDevice)

SIN_PLACA = ("llvmpipe", "softpipe", "swiftshader", "gdi generic", "microsoft basic", "software")
GL_RENDERER, GL_COLOR, GL_STENCIL = 0x1F01, 0x4000, 0x400
_contexto = None        # (QOpenGLContext, QOffscreenSurface), o False si no se usa
_bufer = None           # el del último tamaño: reservarlo en cada rearmado costaba tanto como dibujar


def _soltar():
    """Al cerrar la app: el búfer y el contexto se van antes que Qt."""
    global _contexto, _bufer
    if _contexto:
        _contexto[0].makeCurrent(_contexto[1])
        _bufer = None
        _contexto[0].doneCurrent()
    _contexto = False


def _abrir():
    modo = os.environ.get("OMNICAD_BOCETO_PLACA")
    if modo == "0" or (modo != "1" and os.environ.get("QT_OPENGL") == "software"):    # la casilla «sin la placa» (B-488)
        return False
    contexto, superficie = QOpenGLContext(), QOffscreenSurface()
    if not contexto.create():
        return False
    superficie.create()
    if not contexto.makeCurrent(superficie):
        return False
    nombre = str(contexto.functions().glGetString(GL_RENDERER)).lower()
    if modo != "1" and any(s in nombre for s in SIN_PLACA):
        return False
    QCoreApplication.instance().aboutToQuit.connect(_soltar)
    return contexto, superficie


def imagen(ancho, alto, dpr, dibujar):
    """QImage de `ancho`×`alto` píxeles de pantalla, transparente, con lo que `dibujar(pintor)` trace (en píxeles
    lógicos, como sobre el lienzo); None si no hay placa o falló."""
    global _contexto, _bufer
    if _contexto is False:
        return None
    antes = QOpenGLContext.currentContext()
    pantalla = antes.surface() if antes is not None else None
    contexto = None
    try:
        if _contexto is None:
            _contexto = _abrir()
            if _contexto is False:
                return None
        contexto, superficie = _contexto
        if not contexto.makeCurrent(superficie):
            raise RuntimeError("sin contexto")
        if _bufer is None or _bufer.size() != QSize(ancho, alto):
            formato = QOpenGLFramebufferObjectFormat()
            formato.setSamples(8)
            formato.setAttachment(QOpenGLFramebufferObject.CombinedDepthStencil)
            _bufer = QOpenGLFramebufferObject(QSize(ancho, alto), formato)
        if not (_bufer.isValid() and _bufer.bind()):
            raise RuntimeError("sin búfer")
        gl = contexto.functions()
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(GL_COLOR | GL_STENCIL)
        destino = QOpenGLPaintDevice(ancho, alto)
        destino.setDevicePixelRatio(dpr)
        pintor = QPainter(destino)
        try:
            pintor.setRenderHint(QPainter.Antialiasing)
            dibujar(pintor)
        finally:
            pintor.end()
        salida = _bufer.toImage()
        _bufer.release()
        if salida.isNull():
            raise RuntimeError("imagen vacía")
        salida.setDevicePixelRatio(dpr)
        return salida
    except Exception:           # vía rápida: en esta sesión no se vuelve a intentar
        _contexto, _bufer = False, None
        return None
    finally:
        if contexto is not None:
            contexto.doneCurrent()
        if antes is not None:
            antes.makeCurrent(pantalla)
