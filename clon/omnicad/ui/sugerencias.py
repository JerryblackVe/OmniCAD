# -*- coding: utf-8 -*-
"""Comandos sugeridos según lo elegido (PL5: «Suggested Commands» de Plasticity).

Al elegir una cara, una arista, un perfil o un cuerpo en la vista aparece una tira corta, junto a la barra de
navegación, con los comandos que aplican; un clic ejecuta el comando con lo elegido. Es la misma lista que el
clic derecho (menú radial) muestra debajo, pero siempre visible. Se oculta si no hay nada elegido, si hay un comando
abierto o si se está dibujando un boceto. Una cara PLANA además ofrece «Extruir cara».
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QToolButton

from ..api import cinta_personal as cp

MAXIMO = 6


def tipos_de_seleccion(seleccion):
    """Tipos de lo elegido, más el pseudo-tipo «cara_plana» si alguna cara elegida es plana (tiene plano)."""
    hits = list(seleccion or [])
    tipos = {h["tipo"] for h in hits}
    if any(h.get("tipo") == "cara" and h.get("plano") is not None for h in hits):
        tipos.add("cara_plana")
    return tipos


def comandos_sugeridos(tipos, disponibles, maximo=MAXIMO, catalogo=None):
    """Claves de los comandos que aplican a la selección de `tipos`, sin repetir y solo los que están en
    `disponibles`; con `maximo=None`, todos. `catalogo` (P-394): lo oculto no sale y las agregadas (plugins o
    elegidas) tienen hasta `cp.EXTRAS` lugares al final."""
    base, extras = ([c for c in lista if c in disponibles] for lista in cp.sugeridos(tipos, catalogo or {}))
    if maximo is None:
        return base + extras
    extras = extras[:cp.EXTRAS]
    return base[:maximo - len(extras)] + extras


def filas_clic_derecho(lugar, acciones, catalogo):
    """P-513 · [(título, función)] de las herramientas de plugin que piden el clic derecho de `lugar` (SDK 1.58);
    cada una se lanza como su botón de la cinta."""
    return [(a.property("titulo"), a.trigger) for c in cp.clic_derecho(lugar, catalogo) if (a := acciones.get(c))]


def agregar_filas(menu, filas):
    """Suma `filas` al final de un QMenu, tras un separador."""
    if filas:
        menu.addSeparator()
        for titulo, funcion in filas:
            menu.addAction(titulo, funcion)


class TiraSugerencias(QFrame):
    """La tira de botones. `acciones`: dict clave → QAction de la ventana; se usan su título, su ícono y su globo, y
    el clic dispara la acción."""

    def __init__(self, acciones, parent=None):
        super().__init__(parent)
        self.setObjectName("tira_sugerencias")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.acciones = acciones
        self.claves = []
        self.catalogo = {}      # P-394: `cinta/catalogo` (lo pone la ventana al aplicar preferencias)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        self.hide()

    def mostrar_para(self, tipos):
        """Arma los botones de los `tipos` elegidos (conjunto vacío = ocultar). Devuelve las claves mostradas."""
        claves = comandos_sugeridos(tipos, self.acciones, catalogo=self.catalogo)
        if claves != self.claves:
            self.claves = claves
            lay = self.layout()
            while lay.count():
                lay.takeAt(0).widget().deleteLater()
            for clave in claves:
                a = self.acciones[clave]
                b = QToolButton(self)
                b.setText(a.property("titulo"))
                b.setIcon(a.icon())
                b.setIconSize(QSize(18, 18))
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                b.setToolTip(a.toolTip())
                b.clicked.connect(a.trigger)
                lay.addWidget(b)
        self.setVisible(bool(claves))
        self.adjustSize()
        return claves
