# -*- coding: utf-8 -*-
"""Selectores de color de Preferencias: la muestra pintada (color, nunca el código) y sus dos variantes
(interfaz y lienzo/visor). Separados del diálogo para que `preferencias.py` no crezca sin techo;
`preferencias.py` los re-exporta y `pagina_asas.py` los importa de ahí.
"""
from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QColorDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from . import temas


class _Muestra(QPushButton):
    """La muestra de un color: el color mismo, pintado (nunca su código). Dice «Del tema» o «Personalizado»; si el
    color elegido no se pudo aplicar porque se lee mal, lleva el borde rojo."""

    def __init__(self):
        super().__init__(objectName="campo_color")
        self._color = QColor(temas.color("panel"))
        self._texto = ""
        self._rechazado = False
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)

    def sizeHint(self):                       # sigue el tamaño de letra vigente (Preferencias › Apariencia)
        m = self.fontMetrics()
        return QSize(m.horizontalAdvance("Personalizado") + 40, m.height() + 14)

    def poner(self, color, texto, rechazado=False):
        self._color, self._texto, self._rechazado = QColor(color), texto, rechazado
        self.update()

    def paintEvent(self, _evento):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        marco = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        if self._rechazado:
            p.setPen(QPen(QColor(temas.color("error")), 2))
        elif self.hasFocus() or self.underMouse():
            p.setPen(QPen(QColor(temas.color("acento")), 2))
        else:
            p.setPen(QPen(QColor(temas.color("borde")), 1))
        p.setBrush(self._color)
        p.drawRoundedRect(marco, temas.RADIO_CHICO, temas.RADIO_CHICO)
        p.setPen(QColor(temas.contraste_maximo(self._color.name())))
        p.drawText(marco.adjusted(10, 0, -10, 0), Qt.AlignVCenter | Qt.AlignLeft, self._texto)


PALETA_ASAS = ("#ffb400", "#ff6a00", "#e0245e", "#e02e26", "#b44cf0", "#7a3ff2", "#2680ff", "#1fa8e0", "#1fa84f",
               "#9acd32", "#ffffff", "#9aa3ad", "#2c4157", "#101418")      # amarillo, naranja, rosa, rojo, violetas, azules, verdes, grises


class CampoColor(QWidget):
    """Color de texto de la interfaz: una muestra del color (el del tema o el elegido) que abre el selector;
    «Quitar» vuelve al del tema. Nunca muestra el código del color."""
    cambiado = Signal()

    def __init__(self, token, valor, titulo="Color", fabrica=None):
        super().__init__()
        self.token = token
        self.base = None
        self.titulo = titulo
        self.fabrica = fabrica               # (r, g, b) de 0 a 1 si el vacío es un color propio del programa y no el del tema
        self.paleta = bool(fabrica)          # P-149: con color de fábrica propio se elige en una paleta de muestras
        self._valor = temas.normalizar_color(valor) or ""
        self._rechazado = False              # el color elegido no se pudo aplicar: se lee mal sobre el tema
        self.boton = _Muestra()
        self.quitar = QPushButton("Restaurar", objectName="quitar_color", autoDefault=False)
        self.quitar.setToolTip("Vuelve al color de fábrica." if fabrica else "Vuelve al color del tema.")
        self.quitar.setVisible(not fabrica or token.startswith("lienzo/"))
        self.boton.clicked.connect(self._elegir)
        self.quitar.clicked.connect(lambda: self.setValue(""))
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.addWidget(self.boton, 1)
        fila.addWidget(self.quitar)
        self._pintar()

    def _pintar(self):
        propio = bool(self._valor)
        vacio = "Automático" if self.fabrica else "Del tema"
        base = QColor.fromRgbF(*self.fabrica) if self.fabrica else self.base or temas.color(self.token)
        texto = "Personalizado" if propio and not self._rechazado else vacio
        self.boton.poner(base if self._rechazado else self._valor or base, texto, self._rechazado)
        self.boton.setToolTip("Este color no se aplicó: se lee mal sobre el fondo del tema." if self._rechazado
                              else "Clic para elegir otro color.")
        self.boton.setAccessibleName(f"{self.titulo}: {texto.lower()}")
        self.quitar.setEnabled(propio)

    def marcar_rechazado(self, rechazado):
        """El color elegido no se aplicó (se lee mal sobre el tema): la muestra lo dice con el borde rojo."""
        if rechazado != self._rechazado:
            self._rechazado = rechazado
            self._pintar()

    def refrescar(self):
        self._pintar()

    def _elegir(self):
        if self.paleta:
            self._elegir_de_paleta()
            return
        self._elegir_otro()

    def _elegir_de_paleta(self):
        """P-149: una paleta de muestras para tocar (y «Otro color…» para el selector completo)."""
        from PySide6.QtWidgets import QGridLayout, QMenu, QWidgetAction
        menu = QMenu(self)
        panel = QWidget()
        grilla = QGridLayout(panel)
        grilla.setSpacing(4)
        colores = [QColor.fromRgbF(*self.fabrica).name()] + [c for c in PALETA_ASAS if c != QColor.fromRgbF(*self.fabrica).name()]
        for i, hexa in enumerate(colores):
            m = QPushButton(objectName="muestra_paleta")
            m.setFixedSize(26, 26)
            m.setCursor(Qt.PointingHandCursor)
            m.setToolTip("Color automático" if i == 0 else f"Elegir color {i}")
            m.setStyleSheet(temas.estilo_muestra(hexa, hexa == self._valor))
            m.clicked.connect(lambda _=False, h=hexa, fab=(i == 0): (self.setValue("" if fab else h), menu.close()))
            grilla.addWidget(m, i // 6, i % 6)
        otro = QPushButton("Otro color…")
        otro.clicked.connect(lambda: (menu.close(), self._elegir_otro()))
        grilla.addWidget(otro, (len(colores) + 5) // 6, 0, 1, 6)
        accion = QWidgetAction(menu)
        accion.setDefaultWidget(panel)
        menu.addAction(accion)
        menu.exec(self.boton.mapToGlobal(self.boton.rect().bottomLeft()))

    def _elegir_otro(self):
        from PySide6.QtWidgets import QColorDialog
        inicial = QColor.fromRgbF(*self.fabrica) if self.fabrica else QColor(self.base or temas.color(self.token))
        color = QColorDialog.getColor(QColor(self._valor) if self._valor else inicial, self, self.titulo)
        if color.isValid():
            self.setValue(color.name())

    def value(self):
        return self._valor

    def setValue(self, valor):
        color = temas.normalizar_color(valor) if valor else None
        color = color or ""
        if color == self._valor:
            return
        self._valor = color
        self._rechazado = False              # el color nuevo todavía no se evaluó
        self._pintar()
        self.cambiado.emit()


class CampoColorLienzo(QWidget):
    cambiado = Signal()

    def __init__(self, clave, valor, titulo):
        super().__init__()
        self.clave, self.titulo = clave, titulo
        self._valor = temas.normalizar_color(valor) or ""
        self.muestras = []
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        fondo = clave == temas.FONDO_VISOR
        if fondo:
            for cantidad in (4, 3):
                fila = QHBoxLayout()
                for _ in range(cantidad):
                    boton = QPushButton(checkable=True, autoDefault=False)
                    boton.clicked.connect(lambda _=False, b=boton: self.setValue(b.property("color_lienzo")))
                    fila.addWidget(boton)
                    self.muestras.append(boton)
                fila.addStretch()
                caja.addLayout(fila)
        fila = QHBoxLayout()
        if not fondo:
            self.automatica = QPushButton("Automática", checkable=True, autoDefault=False)
            self.automatica.clicked.connect(lambda: self.setValue(""))
            fila.addWidget(self.automatica)
        self.elegir = QPushButton("Elegir…", autoDefault=False, accessibleName=f"Elegir color: {titulo}")
        self.elegir.clicked.connect(self._elegir)
        fila.addWidget(self.elegir)
        fila.addStretch()
        caja.addLayout(fila)
        self.refrescar()

    def changeEvent(self, evento):
        super().changeEvent(evento)
        if evento.type() == QEvent.PaletteChange:
            self.refrescar()

    def refrescar(self, lienzo=None):
        if lienzo:
            fondo, grilla, _oscuro, base = lienzo
        else:
            fondo, grilla, _ = temas.colores_lienzo()
            base = temas.color("visor_arriba")
        self._lienzo = (fondo, grilla, base)
        if self.clave == temas.FONDO_VISOR:
            for boton, (nombre, color) in zip(self.muestras, temas.muestras_fondo(base), strict=True):
                boton.setProperty("color_lienzo", color)
                boton.setIcon(temas.icono_muestra(color or base))
                boton.setToolTip(nombre)
                boton.setAccessibleName(f"Fondo: {nombre}")
                boton.setChecked(color == self._valor)
            actual = self._valor or base
        else:
            self.automatica.setChecked(not self._valor)
            actual = self._valor or grilla
        self.elegir.setIcon(temas.icono_muestra(actual))
        self.elegir.setText("Personalizado…" if self._valor else "Del tema…" if self.clave == temas.FONDO_VISOR else "Elegir…")

    def _elegir(self):
        fondo, grilla, _base = getattr(self, "_lienzo", temas.colores_lienzo()[:2] + (None,))
        inicial = self._valor or (fondo if self.clave == temas.FONDO_VISOR else grilla)
        color = QColorDialog.getColor(QColor(inicial), self, self.titulo)
        if color.isValid():
            self.setValue(color.name())

    def value(self):
        return self._valor

    def setValue(self, valor):
        color = temas.normalizar_color(valor) or ""
        if color != self._valor:
            self._valor = color
            self.cambiado.emit()
        self.refrescar()

