# -*- coding: utf-8 -*-
"""Pestañas de documento (P-255), como las de Fusion: la casa (Inicio) primero, una pestaña por diseño abierto con su
miniatura, su nombre, un punto si tiene cambios sin guardar y su ×, y «＋» al final para un diseño nuevo.

El widget solo muestra y avisa; qué hace cada cosa lo decide la ventana (`VentanaPrincipal._al_elegir_pestana`)."""
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTabBar, QToolButton, QWidget

from .iconos import icono

# Lo que se lee en la barra contra el fondo que tiene: (token de texto, token de fondo, mínimo). Lo recorre el test de
# temas (`tests/test_pestanas_documentos.py`): el texto pide `temas.MIN_CONTRASTE`; el contorno del punto, 3 (WCAG 1.4.11).
PARES_CONTRASTE = (("texto_tenue", "fondo", None), ("texto", "hover", None), ("texto", "entrada", None),
                   ("texto", "fondo", None), ("texto_tenue", "fondo", 3.0), ("texto_tenue", "entrada", 3.0),
                   ("texto_tenue", "hover", 3.0))
LADO_MINIATURA = 20


@dataclass
class Pestana:
    """Lo que guarda cada documento abierto mientras otro está a la vista. El deshacer vive en el propio documento."""
    doc: object
    camara: dict | None = None          # `Visor3D._camara()` al dejar la pestaña
    orto_cara: bool = False
    seleccion: list = field(default_factory=list)
    mallas: dict = field(default_factory=dict)      # `Visor3D._cache`: volver no tesela de nuevo
    por_autoguardar: bool = False       # quedó atrás con cambios que el autoguardado todavía no escribió


def misma_ruta(a, b):
    """True si las dos rutas son el mismo archivo (sin importar mayúsculas en Windows ni rutas relativas)."""
    try:
        return a is not None and b is not None and Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


class PestanasDocumentos(QWidget):
    """Barra de pestañas: índice 0 = Inicio; los documentos van del 1 en adelante (en las señales, desde 0; Inicio = -1)."""
    elegida = Signal(int)           # documento elegido (0, 1, …) o -1 = Inicio
    cerrar_pedido = Signal(int)     # × de un documento
    nuevo_pedido = Signal()         # ＋

    def __init__(self, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        self.barra = QTabBar(objectName="pestanas_docs")
        self.barra.setDocumentMode(True)
        self.barra.setExpanding(False)
        self.barra.setDrawBase(False)
        self.barra.setElideMode(Qt.ElideRight)
        self.barra.setUsesScrollButtons(True)
        self.barra.setIconSize(QSize(LADO_MINIATURA, LADO_MINIATURA))
        self.barra.addTab(icono("casa"), "")
        self.poner_inicio_disponible(False)
        self.barra.currentChanged.connect(lambda i: self.elegida.emit(i - 1))
        h.addWidget(self.barra)
        self.mas = QToolButton(objectName="pestana_mas", text="+")
        self.mas.setToolTip("<b>Nuevo diseño</b> (Ctrl+N)")
        self.mas.setAccessibleName("Nuevo diseño")
        self.mas.clicked.connect(self.nuevo_pedido)
        h.addWidget(self.mas)
        h.addStretch(1)                 # el ＋ va pegado a la última pestaña, como en Fusion

    # ------------------------------------------------------------ Inicio
    def poner_inicio_disponible(self, si):
        """Regla 16: sin pantalla Inicio, la casa queda en gris con su motivo (la pone `ui/pantalla_inicio.py`)."""
        self.barra.setTabEnabled(0, si)
        self.barra.setTabToolTip(0, "<b>Inicio</b><br>Proyectos recientes y diseño nuevo." if si else
                                 "<b>Inicio</b><br>No disponible: la pantalla Inicio todavía no está.")

    # ------------------------------------------------------------ documentos
    def cantidad(self):
        return self.barra.count() - 1

    def actual(self):
        return self.barra.currentIndex() - 1

    def poner_actual(self, i):
        """Marca la pestaña `i` (-1 = Inicio) SIN avisar: la ventana ya hizo el cambio."""
        self.barra.blockSignals(True)
        self.barra.setCurrentIndex(i + 1)
        self.barra.blockSignals(False)

    def agregar(self, nombre, modificado=False, ruta=None):
        """Agrega una pestaña al final y devuelve su índice (sin elegirla)."""
        i = self.barra.addTab(icono("archivo"), "")
        punto = QLabel(objectName="punto_sin_guardar")
        punto.setFixedSize(8, 8)
        self.barra.setTabButton(i, QTabBar.LeftSide, punto)
        cerrar = QToolButton(objectName="cerrar_pestana", text="×")
        cerrar.setToolTip("<b>Cerrar</b> (Ctrl+W)")
        cerrar.setAccessibleName("Cerrar diseño")
        cerrar.clicked.connect(lambda: self.cerrar_pedido.emit(self._indice_de(cerrar)))
        self.barra.setTabButton(i, QTabBar.RightSide, cerrar)
        self.refrescar(i - 1, nombre, modificado, ruta)
        return i - 1

    def _indice_de(self, boton):
        return next(i - 1 for i in range(1, self.barra.count()) if self.barra.tabButton(i, QTabBar.RightSide) is boton)

    def quitar(self, i):
        self.barra.blockSignals(True)
        self.barra.removeTab(i + 1)
        self.barra.blockSignals(False)

    def refrescar(self, i, nombre, modificado, ruta=None):
        self.barra.setTabText(i + 1, nombre)
        punto = self.barra.tabButton(i + 1, QTabBar.LeftSide)
        punto.setProperty("visible_punto", bool(modificado))
        punto.style().unpolish(punto)
        punto.style().polish(punto)
        punto.setToolTip("Cambios sin guardar" if modificado else "")
        estado = "Cambios sin guardar" if modificado else "Guardado"
        self.barra.setTabToolTip(i + 1, f"<b>{nombre}</b><br>{ruta or 'Todavía no se guardó'}<br>{estado}")

    def poner_miniatura(self, i, icono_):
        self.barra.setTabIcon(i + 1, icono_)

    def texto(self, i):
        return self.barra.tabText(i + 1)

    def tiene_punto(self, i):
        return bool(self.barra.tabButton(i + 1, QTabBar.LeftSide).property("visible_punto"))
