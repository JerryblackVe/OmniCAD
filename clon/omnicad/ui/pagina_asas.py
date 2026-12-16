# -*- coding: utf-8 -*-
"""
P-149 · Preferencias › Apariencia › Selección y herramientas: las asas reales y los ajustes del elemento elegido.
Los valores viven en las mismas claves `asas/<grupo>_*` de `estilo_asas`; este módulo solo arma los controles.
"""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from . import colores_boceto, estilo_asas, temas
from .preferencias import CampoColor
from .vista_previa_asas import VistaPreviaAsas

GRUPOS_ASAS = ("flechas", "anillo", "puntos", "cajas")        # los que mueven los ajustes globales


class _Miniatura(QWidget):
    """El dibujito de un elemento (flecha, anillo, punto, caja, cuerpo…) con su color y su opacidad actuales."""

    def __init__(self, grupo):
        super().__init__()
        self.grupo = grupo
        self.setFixedSize(40, 28)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QColor.fromRgbF(*estilo_asas.rgb(self.grupo))
        c.setAlphaF(estilo_asas.opacidad(self.grupo))
        g, r = self.grupo, QRectF(self.rect()).adjusted(4, 4, -4, -4)
        borde = QPen(QColor(temas.color("borde")), 1)
        if g == "flechas":
            p.setPen(QPen(c, 3))
            p.drawLine(QPointF(6, 22), QPointF(26, 10))
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            p.drawPolygon(QPolygonF([QPointF(34, 6), QPointF(24, 6), QPointF(30, 15)]))
        elif g == "anillo":
            p.setPen(QPen(c, 2.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(r)
        elif g == "puntos":
            p.setBrush(c)
            p.setPen(QPen(QColor("#101418"), 1))
            p.drawEllipse(QRectF(12, 6, 16, 16))
        elif g == "cajas":
            p.setBrush(QColor(colores_boceto.hex("caja_fondo")))
            p.setPen(QPen(c, 2))
            p.drawRoundedRect(r, 3, 3)
            p.setPen(QColor(colores_boceto.hex("caja_texto")))
            p.drawText(r, Qt.AlignCenter, "12")
        else:                                       # cuerpos y caras: un rombo relleno
            p.setBrush(c)
            p.setPen(borde)
            p.drawPolygon(QPolygonF([QPointF(20, 4), QPointF(36, 14), QPointF(20, 24), QPointF(4, 14)]))
        p.end()


class PaginaAsas(QWidget):
    """`controles`: clave → CampoColor o QSlider, los que la ventana de Preferencias guarda y restablece."""
    cambiado = Signal()

    def __init__(self, prefs):
        super().__init__()
        self.prefs = prefs
        self.controles = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.vista = VistaPreviaAsas()
        lay.addWidget(self.vista)
        self.selector = QComboBox(accessibleName="Qué parte querés cambiar")
        self.selector.addItem("Todas las asas", "")
        self.explicacion = QLabel(wordWrap=True)
        temas.poner_rol(self.explicacion, "tenue")
        lay.addWidget(self.selector)
        lay.addWidget(self.explicacion)
        self.filas = {"": self._globales()}
        for grupo, (titulo, *_) in estilo_asas.GRUPOS.items():
            self.selector.addItem(titulo, grupo)
            self.filas[grupo] = self._detalle(grupo)
        for fila in self.filas.values():
            lay.addWidget(fila)
        self.selector.currentIndexChanged.connect(self._mostrar_grupo)
        self.vista.elegido.connect(lambda g: self.elegir(estilo_asas.clave(g, "color")))
        self.restablecer = QPushButton("Restaurar esta sección", objectName="restablecer_asas", autoDefault=False)
        self.restablecer.setToolTip("Vuelve todas las asas y superposiciones al color, tamaño y opacidad de fábrica.")
        lay.addWidget(self.restablecer, 0, Qt.AlignLeft)
        self.sincronizar_globales()
        self._mostrar_grupo()

    # ------------------------------------------------------------ construcción
    def _globales(self):
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 8, 0, 0)
        self.tam_global = QSlider(Qt.Horizontal, minimum=estilo_asas.TAMANO[0], maximum=estilo_asas.TAMANO[1],
                                  singleStep=5, pageStep=10, objectName="tamano_asas")
        self.tam_global.setValue(100)
        self.porcentaje = etiqueta = QLabel("100 %", alignment=Qt.AlignRight | Qt.AlignVCenter)
        etiqueta.setMinimumWidth(48)
        self.tam_global.valueChanged.connect(lambda v: etiqueta.setText(f"{v} %"))
        self.tam_global.valueChanged.connect(self._tam_global_cambiado)
        self.color_global = CampoColor("asas", "", "Color de las asas", fabrica=estilo_asas.fabrica("flechas"))
        self.color_global.cambiado.connect(self._color_global_cambiado)
        g.addWidget(QLabel("<b>Tamaño de las asas</b>"), 0, 0)
        g.addWidget(self.tam_global, 0, 1)
        g.addWidget(etiqueta, 0, 2)
        g.addWidget(QLabel("<b>Color de las asas</b>"), 1, 0)
        g.addWidget(self.color_global, 1, 1)
        g.setColumnStretch(1, 1)
        return w

    def _detalle(self, grupo):
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        titulo, _, tam, op, que = estilo_asas.GRUPOS[grupo]
        mini = _Miniatura(grupo)
        mini.setToolTip(que)
        clave = estilo_asas.clave(grupo, "color")
        self.controles[clave] = color = CampoColor(clave, self.prefs[clave], titulo, fabrica=estilo_asas.fabrica(grupo))
        color.quitar.show()
        g.addWidget(mini, 0, 0)
        g.addWidget(color, 0, 1, 1, 2)
        for fila, (propiedad, nombre, existe, rango) in enumerate((
                ("tamano_pct", "Tamaño", tam, estilo_asas.TAMANO),
                ("opacidad_pct", "Opacidad", op, estilo_asas.OPACIDAD)), 1):
            if existe:
                clave = estilo_asas.clave(grupo, propiedad)
                s = QSlider(Qt.Horizontal, minimum=rango[0], maximum=rango[1], singleStep=5, accessibleName=nombre)
                s.setValue(int(self.prefs[clave]))
                valor = QLabel(f"{s.value()} %")
                s.valueChanged.connect(lambda v, l=valor: l.setText(f"{v} %"))
                self.controles[clave] = s
                g.addWidget(QLabel(nombre), fila, 0)
                g.addWidget(s, fila, 1)
                g.addWidget(valor, fila, 2)
        g.setColumnStretch(1, 1)
        return w

    # ------------------------------------------------------------ comportamiento
    def elegir(self, clave):
        grupo = clave.removeprefix("asas/").removesuffix("_color")
        self.selector.setCurrentIndex(self.selector.findData(grupo))

    def _mostrar_grupo(self):
        elegido = self.selector.currentData()
        for grupo, fila in self.filas.items():
            fila.setVisible(grupo == elegido)
        self.explicacion.setText(estilo_asas.GRUPOS[elegido][-1] if elegido else
                                "Cambia las flechas, los anillos, los puntos y las cajas a la vez.")
        self.vista.resaltar(elegido or "flechas")

    def _tam_global_cambiado(self, valor):
        for g in GRUPOS_ASAS:
            self.controles[estilo_asas.clave(g, "tamano_pct")].setValue(valor)

    def _color_global_cambiado(self):
        for g in GRUPOS_ASAS:
            self.controles[estilo_asas.clave(g, "color")].setValue(self.color_global.value())

    def sincronizar_globales(self):
        """Tras restablecer o cargar: los ajustes globales siguen a los de las flechas."""
        self.tam_global.blockSignals(True)
        self.tam_global.setValue(self.controles[estilo_asas.clave("flechas", "tamano_pct")].value())
        self.tam_global.blockSignals(False)
        self.porcentaje.setText(f"{self.tam_global.value()} %")
        self.color_global.blockSignals(True)
        self.color_global.setValue(self.controles[estilo_asas.clave("flechas", "color")].value())
        self.color_global.blockSignals(False)

    def refrescar(self):
        self.vista.refrescar(self.selector.currentData())
        for grupo in estilo_asas.GRUPOS:
            campo = self.controles[estilo_asas.clave(grupo, "color")]
            campo.fabrica = estilo_asas.fabrica(grupo)
            campo.refrescar()
        for m in self.findChildren(_Miniatura):
            m.update()
