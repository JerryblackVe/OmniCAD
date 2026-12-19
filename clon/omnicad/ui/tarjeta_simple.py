# -*- coding: utf-8 -*-
"""Modo simple (P-496, «Diseño C»): la cinta de la tarjeta de un comando con «antes → después» y una frase, y el panel
«¿Qué querés hacer?» de la caja de herramientas (un dibujo y un verbo por herramienta). El modo experto no ve nada de esto.
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel

from ..api.nombres_simples import ANTES, DESPUES, frase_simple
from .iconos import icono

LADO = 40


def es_simple(prefs):
    return prefs is not None and prefs["interfaz/modo"] != "experto"


def _dibujo(nombre):
    d = QLabel()
    d.setPixmap(icono(nombre).pixmap(QSize(LADO, LADO)))
    d.setFixedSize(LADO, LADO)
    return d


def banner(clave):
    """Fila «dibujo antes → dibujo después + frase» de la tarjeta de `clave`; sin dibujos de resultado, solo la frase; None sin frase."""
    frase = frase_simple(clave)
    if not frase:
        return None
    marco = QFrame(objectName="banner_simple")
    h = QHBoxLayout(marco)
    h.setContentsMargins(10, 6, 10, 6)
    h.setSpacing(6)
    if clave in DESPUES:        # las que solo tienen frase (sin dibujo de resultado) muestran la tarjeta de siempre más la frase
        if clave in ANTES:
            h.addWidget(_dibujo(ANTES[clave]))
            h.addWidget(QLabel("→"))
        h.addWidget(_dibujo(DESPUES[clave]))
    texto = QLabel(frase, objectName="pie_comando", wordWrap=True)
    texto.setAlignment(Qt.AlignVCenter)
    h.addWidget(texto, 1)
    return marco
