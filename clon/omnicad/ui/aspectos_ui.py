# -*- coding: utf-8 -*-
"""
Panel ASPECTO (MODIFICAR › Aspecto): «En este diseño» con miniaturas y su
menú (Editar, Duplicar, Suprimir, Quitar y suprimir, Copiar en Mis aspectos, Añadir a Favoritos), la biblioteca con
buscador, familias y pestañas (Aspectos de OmniCAD / Mis aspectos / Favoritos), el selector rápido de un aspecto y el
Editor de materiales.

Los widgets solo muestran y editan una copia de trabajo de los aspectos: lo que se elige se ve en el modelo al instante
(el comando lo pasa a la vista) y recién «Aceptar» lo escribe en el diseño (`timeline/aspectos_doc.py`, con las mismas
funciones que las herramientas `set_appearance`, `edit_appearance` y `manage_appearance`).
"""
import base64
import copy
from pathlib import Path

from PySide6.QtCore import QEvent, QMimeData, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QDrag, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPushButton, QRadioButton, QScrollArea, QSlider, QStyle, QStyleOptionSlider,
                               QStylePainter, QTabBar, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..nucleo import aspectos as asp
from . import temas
from .formulario import NumeroDecimal, Seccion
from .iconos import icono

_ICONOS = {}


def cursor_gotero():
    """Pipeta de doble contorno, con el punto de muestreo en la punta."""
    imagen = QPixmap(24, 24)
    imagen.fill(Qt.transparent)
    dibujo = QPainterPath()
    dibujo.moveTo(3, 20)
    dibujo.lineTo(5, 15)
    dibujo.lineTo(13, 7)
    dibujo.lineTo(12, 6)
    dibujo.lineTo(14, 4)
    dibujo.lineTo(16, 6)
    dibujo.lineTo(18, 4)
    dibujo.quadTo(22, 3, 20, 7)
    dibujo.lineTo(18, 9)
    dibujo.lineTo(20, 11)
    dibujo.lineTo(18, 13)
    dibujo.lineTo(17, 12)
    dibujo.lineTo(8, 20)
    dibujo.closeSubpath()
    with QPainter(imagen) as pintor:
        pintor.setRenderHint(QPainter.Antialiasing)
        for color, ancho in ((Qt.white, 3), (Qt.black, 1.4)):
            pintor.strokePath(dibujo, QPen(color, ancho, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    return QCursor(imagen, 3, 20)


def icono_de(aspecto, tam=48):
    """Miniatura (esfera iluminada) de un aspecto como QPixmap, guardada por sus propiedades visibles."""
    a = asp.normalizar(aspecto)
    clave = (tuple(a["color"]), a["aspereza"], a["metalico"], a["transparencia"], a["reflectancia"], a["emisividad"],
             a["luminancia"], tuple(a["color_filtro"]), tam)
    if clave not in _ICONOS:
        if len(_ICONOS) > 600:
            _ICONOS.clear()
        rgba = asp.miniatura_rgba(a, tam)
        img = QImage(rgba.data, tam, tam, tam * 4, QImage.Format_RGBA8888).copy()
        _ICONOS[clave] = QPixmap.fromImage(img)
    return _ICONOS[clave]


def _qcolor(rgb):
    return QColor.fromRgbF(*[float(x) for x in rgb])


def _rgb(c):
    return [c.redF(), c.greenF(), c.blueF()]


# ---------------------------------------------------------------- controles pequeños
class BotonColor(QPushButton):
    """Muestra el color sin códigos; abre el mismo selector que el panel."""
    cambiado = Signal(list)

    def __init__(self, rgb=(1, 1, 1), titulo="Color", parent=None):
        super().__init__(parent)
        self.titulo = titulo
        self.setText("Cambiar color…")
        self.setToolTip(f"{titulo} (Espacio)")
        self.set_color(rgb)
        self.clicked.connect(self._elegir)

    def set_color(self, rgb):
        self.rgb = [float(x) for x in rgb]
        self.setIcon(_icono_color(self.rgb))

    def _elegir(self):
        dialogo = QDialog(self, windowTitle=self.titulo)
        v = QVBoxLayout(dialogo)
        selector = Colores()
        selector.cargar(self.rgb)
        v.addWidget(selector)
        pie = QHBoxLayout()
        pie.addStretch()
        cancelar, aceptar = QPushButton("Cancelar"), QPushButton("Aceptar", objectName="boton_primario")
        cancelar.clicked.connect(dialogo.reject)
        aceptar.clicked.connect(dialogo.accept)
        pie.addWidget(cancelar)
        pie.addWidget(aceptar)
        v.addLayout(pie)
        if dialogo.exec():
            self.set_color(selector.color())
            selector.recordar()
            self.cambiado.emit(list(self.rgb))
        dialogo.deleteLater()


class Deslizante(QWidget):
    """Deslizador de 0 a 1 con su número (como las filas del Editor de materiales)."""
    cambiado = Signal(float)

    def __init__(self, valor=0.0, maximo=1.0, decimales=2, parent=None):
        super().__init__(parent)
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        self.maximo = maximo
        self.numero = NumeroDecimal(decimals=decimales, minimum=0.0, maximum=maximo, singleStep=maximo / 100)
        self.numero.setFixedWidth(72)
        self.barra = QSlider(Qt.Horizontal, minimum=0, maximum=1000)
        fila.addWidget(self.barra, 1)
        fila.addWidget(self.numero)
        self.set_valor(valor)
        self.numero.valueChanged.connect(self._numero)
        self.barra.valueChanged.connect(self._barra)

    def set_valor(self, v):
        for w in (self.numero, self.barra):
            w.blockSignals(True)
        self.numero.setValue(float(v))
        self.barra.setValue(round(float(v) / self.maximo * 1000))
        for w in (self.numero, self.barra):
            w.blockSignals(False)

    def valor(self):
        return self.numero.value()

    def _numero(self, v):
        self.barra.blockSignals(True)
        self.barra.setValue(round(v / self.maximo * 1000))
        self.barra.blockSignals(False)
        self.cambiado.emit(v)

    def _barra(self, n):
        v = n / 1000 * self.maximo
        self.numero.blockSignals(True)
        self.numero.setValue(v)
        self.numero.blockSignals(False)
        self.cambiado.emit(self.numero.value())


def _gradiente_tono(ancho):
    tono = QLinearGradient(0, 0, ancho, 0)
    for i in range(7):
        tono.setColorAt(i / 6, QColor.fromHsvF(i / 6 % 1, 1, 1))
    return tono


class _BarraColor(QSlider):
    """Deslizador nativo con fondo de tono o de opacidad."""

    def __init__(self, nombre, maximo, valor=0):
        super().__init__(Qt.Horizontal, maximum=maximo, value=valor, accessibleName=nombre)
        self.setToolTip(f"{nombre} (flechas)")
        self.rgb = None

    def paintEvent(self, _e):
        p = QStylePainter(self)
        opcion = QStyleOptionSlider()
        self.initStyleOption(opcion)
        caja = self.rect().adjusted(0, 2, 0, -2)
        if not caja.isEmpty():
            if self.rgb is None:
                p.fillRect(caja, _gradiente_tono(caja.width()))
            else:
                lado = temas.LADO_CUADRO_OPACIDAD
                p.fillRect(caja, QColor(temas.color("fondo")))
                p.save()
                p.setClipRect(caja)
                for y in range(caja.top(), caja.bottom() + 1, lado):
                    for x in range((y - caja.top()) // lado % 2 * lado, caja.width(), 2 * lado):
                        p.fillRect(x, y, lado, lado, QColor(temas.color("borde")))
                p.restore()
                color = _qcolor(self.rgb)
                gradiente = QLinearGradient(0, 0, caja.width(), 0)
                gradiente.setColorAt(1, color)
                color.setAlpha(0)
                gradiente.setColorAt(0, color)
                p.fillRect(caja, gradiente)
        opcion.subControls = QStyle.SC_SliderHandle
        p.drawComplexControl(QStyle.CC_Slider, opcion)
        if self.hasFocus():
            p.setPen(QColor(temas.color("acento")))
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class EspectroColor(QWidget):
    """Cuadro de tono y saturación; el brillo se controla aparte."""
    cambiado = Signal(list)
    terminado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(temas.ALTO_ESPECTRO_ASPECTO)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Tono y saturación")
        self.setToolTip("Tono y saturación (flechas)")
        self.h, self.s, self.v = 0.0, 0.0, 1.0

    def set_color(self, rgb):
        c = _qcolor(rgb)
        h, s, v, _a = c.getHsvF()
        if s > 0.001 and v > 0.001:              # el gris no tiene tono: se conserva el que había
            self.h = max(h, 0.0)
        self.s, self.v = s, v
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        ancho, alto = self.width() - 1, self.height() - 1
        p.fillRect(self.rect(), _gradiente_tono(ancho))
        blanco = QLinearGradient(0, 0, 0, alto)
        blanco.setColorAt(0, QColor(255, 255, 255, 0))
        blanco.setColorAt(1, QColor("white"))
        p.fillRect(self.rect(), blanco)
        punto = QPoint(round(self.h * ancho), round((1 - self.s) * alto))
        p.setPen(QColor("black"))
        p.drawEllipse(punto, 5, 5)
        p.setPen(QColor("white"))
        p.drawEllipse(punto, 4, 4)
        if self.hasFocus():
            p.setPen(QColor(temas.color("acento")))
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def mousePressEvent(self, e):
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._poner(e.position().x() / max(self.width() - 1, 1),
                        1 - e.position().y() / max(self.height() - 1, 1))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.terminado.emit()

    def keyPressEvent(self, e):
        paso = {Qt.Key_Left: (-0.02, 0), Qt.Key_Right: (0.02, 0), Qt.Key_Up: (0, 0.02), Qt.Key_Down: (0, -0.02)}
        if e.key() not in paso:
            return super().keyPressEvent(e)
        h, s = paso[e.key()]
        self._poner(self.h + h, self.s + s)
        self.terminado.emit()

    def _poner(self, h, s):
        self.h, self.s = min(0.999, max(0.0, h)), min(1.0, max(0.0, s))
        self.update()
        self.cambiado.emit(self.color())

    def color(self):
        return _rgb(QColor.fromHsvF(self.h, self.s, self.v))


def _icono_color(rgb):
    muestra = QPixmap(temas.LADO_MUESTRA_COLOR, temas.LADO_MUESTRA_COLOR)
    muestra.fill(_qcolor(rgb))
    p = QPainter(muestra)
    p.setPen(QColor(temas.color("borde")))
    p.drawRect(muestra.rect().adjusted(0, 0, -1, -1))
    p.end()
    return QIcon(muestra)


class Colores(QWidget):
    cambiado = Signal(list)
    recientes = []

    def __init__(self, *, en_tarjeta=False):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.espectro = EspectroColor()
        v.addWidget(self.espectro)
        self.brillo = QSlider(Qt.Horizontal, maximum=1000, accessibleName="Brillo")
        self.brillo.setToolTip("Brillo (flechas)")
        self.brillo_numero = NumeroDecimal(decimals=2, minimum=0.0, maximum=1.0, singleStep=0.01,
                                           accessibleName="Brillo")
        form = QFormLayout()
        if en_tarjeta:
            self.espectro.setMinimumHeight(temas.ALTO_TONO_ASPECTO)
            self.tono = _BarraColor("Tono", 999)
            self.tono.valueChanged.connect(self._tono)
            self.tono.sliderReleased.connect(self.recordar)
            v.addWidget(self.tono)
            fila_brillo = QHBoxLayout()
            fila_brillo.addWidget(self.brillo, 1)
            fila_brillo.addWidget(self.brillo_numero)
            form.addRow("Brillo", fila_brillo)
        else:
            form.addRow("Brillo", self.brillo)
        self.muestra = None if en_tarjeta else QLabel(accessibleName="Color actual")
        if self.muestra is not None:
            form.addRow("Color actual", self.muestra)
            self.opacidad = self.opacidad_numero = None
        else:
            self.opacidad = _BarraColor("Opacidad", 100, 100)
            self.opacidad_numero = NumeroDecimal(decimals=2, minimum=0.0, maximum=1.0, singleStep=0.01,
                                                 accessibleName="Opacidad")
            fila_opacidad = QHBoxLayout()
            fila_opacidad.addWidget(self.opacidad, 1)
            fila_opacidad.addWidget(self.opacidad_numero)
            form.addRow("Opacidad", fila_opacidad)
        self.recientes_widget = QWidget()
        fila = QHBoxLayout(self.recientes_widget)
        fila.setContentsMargins(0, 0, 0, 0)
        self._recientes = []
        for i in range(5):
            b = QToolButton()
            b.setToolTip(f"Color reciente {i + 1} (Espacio)")
            b.setAccessibleName(f"Color reciente {i + 1}")
            b.clicked.connect(lambda _b, i=i: self._elegir_reciente(i))
            fila.addWidget(b)
            self._recientes.append(b)
        fila.addStretch()
        if not en_tarjeta:
            form.addRow("Recientes", self.recientes_widget)
        v.addLayout(form)
        self.espectro.cambiado.connect(self._cambio)
        self.espectro.terminado.connect(self.recordar)
        self.brillo.valueChanged.connect(self._brillo)
        self.brillo.sliderReleased.connect(self.recordar)
        self.brillo_numero.valueChanged.connect(lambda x: self.brillo.setValue(round(x * 1000)))
        if en_tarjeta:
            self.opacidad.valueChanged.connect(self._opacidad_barra)
            self.opacidad_numero.valueChanged.connect(lambda x: self.opacidad.setValue(round(x * 100)))
        self.cargar([1, 1, 1])

    def cargar(self, rgb):
        self.espectro.set_color(rgb)
        for w in (self.brillo, self.brillo_numero):
            w.blockSignals(True)
        self.brillo.setValue(round(self.espectro.v * 1000))
        self.brillo_numero.setValue(self.espectro.v)
        for w in (self.brillo, self.brillo_numero):
            w.blockSignals(False)
        self._mostrar(rgb)
        for i, b in enumerate(self._recientes):
            b.setVisible(i < len(self.recientes))
            if i < len(self.recientes):
                b.setIcon(_icono_color(self.recientes[i]))

    def set_opacidad(self, valor):
        """Carga la opacidad de 0 a 100 sin emitir un cambio del aspecto."""
        if self.opacidad is None:
            return
        for w in (self.opacidad, self.opacidad_numero):
            w.blockSignals(True)
        self.opacidad.setValue(round(valor))
        self.opacidad_numero.setValue(valor / 100)
        for w in (self.opacidad, self.opacidad_numero):
            w.blockSignals(False)

    def color(self):
        return self.espectro.color()

    def _mostrar(self, rgb):
        lado = temas.LADO_MUESTRA_COLOR
        if self.muestra is not None:
            self.muestra.setPixmap(_icono_color(rgb).pixmap(lado, lado))
        else:
            self.tono.blockSignals(True)
            self.tono.setValue(round(self.espectro.h * 1000))
            self.tono.blockSignals(False)
            self.opacidad.rgb = rgb
            self.opacidad.update()

    def _cambio(self, rgb):
        self._mostrar(rgb)
        self.cambiado.emit(rgb)

    def _brillo(self, n):
        self.brillo_numero.blockSignals(True)
        self.brillo_numero.setValue(n / 1000)
        self.brillo_numero.blockSignals(False)
        self.espectro.v = n / 1000
        self._cambio(self.color())
        if self.muestra is None and not self.brillo.isSliderDown():
            self.recordar()

    def _opacidad_barra(self, n):
        self.opacidad_numero.blockSignals(True)
        self.opacidad_numero.setValue(n / 100)
        self.opacidad_numero.blockSignals(False)

    def _tono(self, n):
        self.espectro._poner(n / 1000, self.espectro.s)
        if not self.tono.isSliderDown():
            self.recordar()

    def recordar(self):
        rgb = self.color()
        self.recientes[:] = [rgb] + [c for c in self.recientes if c != rgb][:4]
        self.cargar(rgb)

    def _elegir_reciente(self, i):
        rgb = self.recientes[i]
        self.cargar(rgb)
        self.recordar()
        self._cambio(rgb)


# ---------------------------------------------------------------- selector rápido (imagen 5 de Fusion)
class SelectorRapido(QFrame):
    """Ventanita para cambiar un aspecto a las apuradas: nombre, color, aspereza, reflectancia y
    profundidad de translucidez. «Avanzada…» abre el Editor de materiales. Cada cambio sale por `cambiado` al instante."""
    cambiado = Signal(dict)
    avanzada = Signal()
    terminado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("selector_rapido")
        self.setFrameShape(QFrame.StyledPanel)
        v = QVBoxLayout(self)
        self.nombre = QLineEdit()
        v.addWidget(self.nombre)
        self.bibliotecas = QPushButton("Bibliotecas de color")
        self.menu_colores = QMenu(self.bibliotecas)
        self.bibliotecas.setMenu(self.menu_colores)
        v.addWidget(self.bibliotecas)
        self.colores = Colores()
        v.addWidget(self.colores)
        self.aspereza, self.reflectancia = Deslizante(), Deslizante()
        self.profundidad = Deslizante(maximo=5.0)
        mas = Seccion("Más opciones")
        for fila, (nombre, w) in enumerate((("Aspereza", self.aspereza), ("Reflectancia", self.reflectancia),
                                           ("Profundidad de translucidez", self.profundidad))):
            mas.grilla.addWidget(QLabel(nombre), fila, 0)
            mas.grilla.addWidget(w, fila, 1)
        v.addWidget(mas)
        pie = QHBoxLayout()
        self.b_avanzada = QPushButton("Avanzada…")
        self.b_terminar = QPushButton("Terminar", objectName="boton_primario")
        pie.addWidget(self.b_avanzada)
        pie.addStretch(1)
        pie.addWidget(self.b_terminar)
        v.addLayout(pie)
        self.colores.cambiado.connect(lambda rgb: self.cambiado.emit({"color": rgb}))
        self.nombre.textEdited.connect(lambda t: self.cambiado.emit({"nombre": t}))
        self.aspereza.cambiado.connect(lambda x: self.cambiado.emit({"aspereza": x}))
        self.reflectancia.cambiado.connect(lambda x: self.cambiado.emit({"reflectancia": x}))
        self.profundidad.cambiado.connect(lambda x: self.cambiado.emit({"profundidad": x, "translucidez": x > 0}))
        self.b_avanzada.clicked.connect(self.avanzada.emit)
        self.b_terminar.clicked.connect(self._terminar)
        for nombre, color in (("Blanco", (1, 1, 1)), ("Negro", (0.05, 0.05, 0.05)), ("Gris", (0.5, 0.5, 0.5)),
                              ("Rojo", (0.8, 0.1, 0.1)), ("Naranja", (0.95, 0.5, 0.1)), ("Amarillo", (0.97, 0.8, 0.1)),
                              ("Verde", (0.15, 0.6, 0.25)), ("Azul", (0.1, 0.3, 0.8)), ("Violeta", (0.5, 0.2, 0.7))):
            self.menu_colores.addAction(nombre, lambda c=color: self._color(list(c)))

    def cargar(self, a):
        self.nombre.setText(a["nombre"])
        self.colores.cargar(a["color"])
        self.aspereza.set_valor(a["aspereza"])
        self.reflectancia.set_valor(a["reflectancia"])
        self.profundidad.set_valor(min(a["profundidad"], 5.0) if a["translucidez"] else 0.0)

    def _color(self, rgb):
        self.colores.cargar(rgb)
        self.colores.recordar()
        self.cambiado.emit({"color": rgb})

    def _terminar(self):
        self.terminado.emit()
        self.close()


# ---------------------------------------------------------------- Editor de materiales (imagen 6 de Fusion)
class EditorMateriales(QDialog):
    """«Editor de materiales»: nombre, parámetros, translucidez, emisividad, patrón de relieve, corte y controles
    avanzados de resaltes. Cada cambio sale por `cambiado(propiedades)` al instante (el modelo lo muestra); «Aplicar»
    fija el estado como punto de vuelta, «Cancelar» vuelve al estado del último «Aplicar» (o de la apertura)."""
    cambiado = Signal(dict)
    revertido = Signal(dict)

    def __init__(self, aspecto, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editor de materiales")
        self.setModal(False)
        self.a = asp.normalizar(aspecto)
        self._base = copy.deepcopy(self.a)
        raiz = QVBoxLayout(self)
        cuerpo = QWidget()                                   # todo menos los botones se desplaza: Aceptar/Cancelar siempre se ven
        v = QVBoxLayout(cuerpo)
        v.setContentsMargins(0, 0, 4, 0)
        self.miniatura = QLabel(alignment=Qt.AlignCenter)
        self.miniatura.setFixedHeight(84)
        v.addWidget(self.miniatura)
        self.nombre = QLineEdit(self.a["nombre"])
        v.addWidget(self.nombre)

        form = QFormLayout()
        self.color = BotonColor(self.a["color"], "Color")
        self.reflectancia, self.aspereza, self.metalico = Deslizante(), Deslizante(), Deslizante()
        form.addRow("Color", self.color)
        form.addRow("Reflectancia", self.reflectancia)
        form.addRow("Aspereza", self.aspereza)
        form.addRow("Metálico", self.metalico)
        grupo = QGroupBox("Parámetros")
        grupo.setLayout(form)
        v.addWidget(grupo)

        self.g_transl = QGroupBox("Translucidez")
        self.g_transl.setCheckable(True)
        f = QFormLayout(self.g_transl)
        self.profundidad = NumeroDecimal(decimals=3, minimum=0.0, maximum=1000.0, suffix=" mm")
        self.grosor = BotonColor(self.a["grosor_color"], "Grosor")
        self.transparencia = Deslizante()
        f.addRow("Profundidad", self.profundidad)
        f.addRow("Grosor", self.grosor)
        f.addRow("Transparencia", self.transparencia)
        v.addWidget(self.g_transl)

        self.g_emi = QGroupBox("Emisividad")
        self.g_emi.setCheckable(True)
        f = QFormLayout(self.g_emi)
        self.luminancia = NumeroDecimal(decimals=2, minimum=0.0, maximum=1e6, suffix=" cd/m²")
        self.filtro = BotonColor(self.a["color_filtro"], "Color de filtro")
        f.addRow("Luminancia", self.luminancia)
        f.addRow("Color de filtro", self.filtro)
        v.addWidget(self.g_emi)

        self.imagenes = {}
        for clave, titulo in (("relieve", "Patrón de relieve"), ("corte", "Corte")):
            g = QGroupBox(titulo)
            g.setCheckable(True)
            f = QFormLayout(g)
            fila = QHBoxLayout()
            etiqueta = QLabel("(ninguna imagen seleccionada)")
            b_elegir, b_quitar = QPushButton("Imagen…"), QPushButton("Quitar")
            fila.addWidget(b_elegir)
            fila.addWidget(b_quitar)
            f.addRow("Imagen", fila)
            f.addRow("", etiqueta)
            if clave == "relieve":
                cantidad = Deslizante(maximo=10.0)
                f.addRow("Cantidad", cantidad)
                cantidad.cambiado.connect(self._cantidad_relieve)
                self.cantidad = cantidad
            b_elegir.clicked.connect(lambda _c=False, k=clave: self.elegir_imagen(k))
            b_quitar.clicked.connect(lambda _c=False, k=clave: self.poner_imagen(k, None))
            g.toggled.connect(lambda activo, k=clave: None if activo else self.poner_imagen(k, None))
            self.imagenes[clave] = (g, etiqueta)
            v.addWidget(g)

        avanzado = QGroupBox("Controles avanzados de resaltes")
        f = QFormLayout(avanzado)
        self.anisotropia = Deslizante()
        self.orientacion = NumeroDecimal(decimals=2, minimum=-360.0, maximum=360.0, suffix="°")
        self.color_resalte = BotonColor((1, 1, 1), "Color del resalte")
        self.forma = QComboBox()
        self.forma.addItems(asp.FORMAS_RESALTE)
        f.addRow("Anisotropía", self.anisotropia)
        f.addRow("Orientación", self.orientacion)
        f.addRow("Color", self.color_resalte)
        f.addRow("Forma", self.forma)
        v.addWidget(avanzado)

        pie = QHBoxLayout()
        pie.addStretch(1)
        self.b_aceptar = QPushButton("Aceptar", objectName="boton_primario")
        self.b_cancelar = QPushButton("Cancelar")
        self.b_aplicar = QPushButton("Aplicar")
        for b in (self.b_aplicar, self.b_cancelar, self.b_aceptar):
            pie.addWidget(b)
        desplazador = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        desplazador.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        desplazador.setWidget(cuerpo)
        raiz.addWidget(desplazador, 1)
        raiz.addLayout(pie)
        self._grupos_plegables = [self.g_transl, self.g_emi, *(g for g, _e in self.imagenes.values())]
        for g in self._grupos_plegables:                     # un grupo apagado se pliega: solo ocupa su título
            g.toggled.connect(lambda activo, g=g: self._plegar(g, activo))
        self._cargar(self.a)
        self._conectar()
        pantalla = self.screen().availableGeometry() if self.screen() is not None else None
        tope = int(pantalla.height() * 0.85) if pantalla is not None else 640
        self.resize(max(self.sizeHint().width(), 340), min(self.sizeHint().height(), tope))

    @staticmethod
    def _plegar(grupo, activo):
        for w in grupo.findChildren(QWidget):
            w.setVisible(activo)

    # ------------------------------------------------------------ carga y cambios
    def _cargar(self, a):
        self._cargando = True
        self.nombre.setText(a["nombre"])
        self.color.set_color(a["color"])
        self.reflectancia.set_valor(a["reflectancia"])
        self.aspereza.set_valor(a["aspereza"])
        self.metalico.set_valor(a["metalico"])
        self.g_transl.setChecked(a["translucidez"])
        self.profundidad.setValue(a["profundidad"])
        self.grosor.set_color(a["grosor_color"])
        self.transparencia.set_valor(a["transparencia"])
        self.g_emi.setChecked(a["emisividad"])
        self.luminancia.setValue(a["luminancia"])
        self.filtro.set_color(a["color_filtro"])
        for clave in ("relieve", "corte"):
            self._mostrar_imagen(clave, a[clave])
        self.cantidad.set_valor((a["relieve"] or {}).get("cantidad", 1.0))
        r = a["resalte"]
        self.anisotropia.set_valor(r["anisotropia"])
        self.orientacion.setValue(r["orientacion"])
        self.color_resalte.set_color(r["color"])
        self.forma.setCurrentText(r["forma"])
        self.miniatura.setPixmap(icono_de(a, 72))
        for g in self._grupos_plegables:
            self._plegar(g, g.isChecked())
        self._cargando = False

    def _mostrar_imagen(self, clave, imagen):
        grupo, etiqueta = self.imagenes[clave]
        grupo.blockSignals(True)
        grupo.setChecked(imagen is not None)
        grupo.blockSignals(False)
        etiqueta.setText(imagen["archivo"] if imagen else "(ninguna imagen seleccionada)")

    def _conectar(self):
        self.nombre.textEdited.connect(lambda t: self._poner(nombre=t))
        self.color.cambiado.connect(lambda c: self._poner(color=c))
        self.reflectancia.cambiado.connect(lambda x: self._poner(reflectancia=x))
        self.aspereza.cambiado.connect(lambda x: self._poner(aspereza=x))
        self.metalico.cambiado.connect(lambda x: self._poner(metalico=x))
        self.g_transl.toggled.connect(lambda b: self._poner(translucidez=b))
        self.profundidad.valueChanged.connect(lambda x: self._poner(profundidad=x))
        self.grosor.cambiado.connect(lambda c: self._poner(grosor_color=c))
        self.transparencia.cambiado.connect(lambda x: self._poner(transparencia=x))
        self.g_emi.toggled.connect(lambda b: self._poner(emisividad=b))
        self.luminancia.valueChanged.connect(lambda x: self._poner(luminancia=x))
        self.filtro.cambiado.connect(lambda c: self._poner(color_filtro=c))
        self.anisotropia.cambiado.connect(lambda x: self._resalte(anisotropia=x))
        self.orientacion.valueChanged.connect(lambda x: self._resalte(orientacion=x))
        self.color_resalte.cambiado.connect(lambda c: self._resalte(color=c))
        self.forma.currentTextChanged.connect(lambda t: self._resalte(forma=t))
        self.b_aceptar.clicked.connect(self.aceptar)
        self.b_cancelar.clicked.connect(self.cancelar)
        self.b_aplicar.clicked.connect(self.aplicar)

    def _poner(self, **cambios):
        if getattr(self, "_cargando", False):
            return
        self.a = asp.normalizar(dict(self.a, **cambios))
        self.miniatura.setPixmap(icono_de(self.a, 72))
        self.cambiado.emit(dict(cambios))

    def _resalte(self, **cambios):
        self._poner(resalte=dict(self.a["resalte"], **cambios))

    def _cantidad_relieve(self, x):
        if self.a["relieve"] is not None and not getattr(self, "_cargando", False):
            self._poner(relieve=dict(self.a["relieve"], cantidad=x))

    # ------------------------------------------------------------ imágenes
    def elegir_imagen(self, clave, ruta=None):
        if ruta is None:
            ruta, _ = QFileDialog.getOpenFileName(self, "Imagen", "", "Imágenes (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if not ruta:
            return
        p = Path(ruta)
        if not p.is_file() or p.stat().st_size > 6 * 1024 * 1024:       # el tamaño se mira ANTES de leerla entera
            return
        datos = p.read_bytes()
        if QImage.fromData(datos).isNull():                              # no es una imagen que se pueda leer
            return
        self.poner_imagen(clave, {"archivo": p.name, "imagen": base64.b64encode(datos).decode("ascii"),
                                  "cantidad": 1.0})

    def poner_imagen(self, clave, imagen):
        self._mostrar_imagen(clave, imagen)
        self._poner(**{clave: imagen})

    # ------------------------------------------------------------ botones
    def aplicar(self):
        self._base = copy.deepcopy(self.a)

    def aceptar(self):
        self.aplicar()
        self.accept()

    def cancelar(self):
        self.a = copy.deepcopy(self._base)
        self._cargar(self.a)
        self.revertido.emit(copy.deepcopy(self.a))
        self.reject()


# ---------------------------------------------------------------- el panel
class RadiosAplicarA(QWidget):
    """«Aplicar a» del panel Aspecto de Render; Diseño usa selección mixta."""
    cambiado = Signal(str)

    def __init__(self, valor="cuerpos", parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel("<b>Aplicar a:</b>"))
        self.r_cuerpos = QRadioButton("Cuerpos/componentes")
        self.r_caras = QRadioButton("Caras")
        v.addWidget(self.r_cuerpos)
        v.addWidget(self.r_caras)
        self.set_valor(valor)
        self.r_cuerpos.toggled.connect(lambda b: self.cambiado.emit("cuerpos" if b else "caras"))

    def set_valor(self, valor):
        (self.r_cuerpos if valor != "caras" else self.r_caras).setChecked(True)


MIME_ASPECTO = "application/x-omnicad-aspecto"


class _Muestras:
    """Solo el panel que inicia el arrastre conoce el aspecto; no se decodifica nada de otro proceso."""

    def conectar_muestras(self, panel, obtener, arrastrable):
        self.panel_aspectos, self.obtener = panel, obtener
        self.setMouseTracking(True)
        self.setDragEnabled(arrastrable)

    def startDrag(self, _acciones):
        a = self.obtener(self.currentItem())
        if a is None:
            return
        panel = self.panel_aspectos
        panel._sobre(None)
        panel.arrastrado = a
        mime = QMimeData()
        mime.setData(MIME_ASPECTO, b"")
        arrastre = QDrag(self)
        arrastre.setMimeData(mime)
        arrastre.setPixmap(icono_de(a))
        try:
            arrastre.exec(Qt.CopyAction)
        finally:
            panel.arrastrado = None
            arrastre.deleteLater()

    def mouseMoveEvent(self, e):
        if not e.buttons():
            self.panel_aspectos._sobre(self.obtener(self.itemAt(e.position().toPoint())))
        super().mouseMoveEvent(e)

    def viewportEvent(self, e):
        if e.type() == QEvent.Leave and hasattr(self, "panel_aspectos"):
            self.panel_aspectos._sobre(None)
        return super().viewportEvent(e)


class _ListaMuestras(_Muestras, QListWidget):
    pass


class _ArbolMuestras(_Muestras, QTreeWidget):
    pass


class PanelAspectos(QWidget):
    """Lo de adentro del panel Aspecto: «En este diseño» y la biblioteca. Guarda la copia de trabajo de
    los aspectos del diseño (`diseno`), el aspecto elegido (`elegido`) y avisa con `cambiado` cada vez que algo
    cambia (para que el modelo lo muestre al instante)."""
    cambiado = Signal()
    sobre_muestra = Signal(object)
    elegir_usos = Signal(str)
    recientes = []

    def __init__(self, diseno, parent=None, *, visor=False, experto=False):
        super().__init__(parent)
        self.diseno = copy.deepcopy(diseno)            # copia de trabajo: [{"id", …}] del diseño
        self.elegido = None                            # dict de aspecto (con "id" si es del diseño) o None
        self._proximo = 1
        self.usados = set()                            # ids con quien los usa (no se pueden suprimir)
        self.quitar_usos = set()                       # ids de «Quitar y suprimir»: al aplicar se sacan de todos
        self.selector = None
        self.editor = None
        self.arrastrado = self._muestra_sobre = None
        self._favoritos = set()
        self._favoritas_guardadas = {}
        self._aspectos_biblioteca = {}
        self._actuales = []
        self._tarjeta_diseno = visor
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.muestra = QLabel(accessibleName="Color actual")
        self.nombre_muestra = QLabel()
        self.gotero = QPushButton("Gotero", checkable=True)
        self.gotero.setToolTip("Gotero (Espacio): copiar un aspecto o un color de pantalla. Esc cancela.")
        self.estrella = QToolButton()
        self.estrella.clicked.connect(self._favorito_elegido)
        self.copiar = QToolButton(text="Copiar aspecto")
        self.copiar.setToolTip("Copiar en Mis aspectos (Espacio)")
        self.copiar.clicked.connect(lambda: self.copiar_en_mis(self._actual()))
        if visor:
            self.quitar_color = QPushButton("Quitar color propio", enabled=False)
            self.quitar_color.setToolTip("Quita el color del cuerpo entero o solo de las caras elegidas (Espacio).")
        self.titulo_diseno = QLabel("<b>En este diseño</b>")
        self.lista = _ListaMuestras(objectName="muestras_aspecto")
        self.lista.conectar_muestras(self, self._de_lista, visor)
        self.lista.setViewMode(QListView.IconMode)
        self.lista.setIconSize(QSize(48, 48))
        self.lista.setResizeMode(QListView.Adjust)
        self.lista.setMovement(QListView.Static)
        self.lista.setMinimumHeight(temas.ALTO_MUESTRAS_ASPECTO)
        self.lista.setMaximumHeight(temas.ALTO_MUESTRAS_ASPECTO)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        self.lista.customContextMenuRequested.connect(self._menu_diseno)
        self.lista.itemClicked.connect(lambda it: self.elegir(it.data(Qt.UserRole)))
        self.lista.itemActivated.connect(lambda it: self.elegir(it.data(Qt.UserRole)))
        self.buscador = QLineEdit(placeholderText="Buscar aspecto", accessibleName="Buscar aspecto")
        self.buscador.setClearButtonEnabled(True)
        self.buscador.textChanged.connect(self._filtrar)
        self.opciones = Seccion("Más opciones", abierta=experto)
        if visor:
            self._armar_tarjeta(v, experto)
        else:
            fila = QHBoxLayout()
            fila.addWidget(self.muestra)
            fila.addStretch()
            self.gotero.hide()
            fila.addWidget(self.gotero)
            fila.addWidget(self.estrella)
            self.copiar.hide()
            fila.addWidget(self.copiar)
            v.addLayout(fila)
            v.addWidget(self.titulo_diseno)
            v.addWidget(self.lista)
            self._armar_biblioteca_render(v)
        self.llenar_biblioteca()
        self.llenar_diseno()
        self._mostrar_elegido()

    def _armar_tarjeta(self, v, experto):
        editor = QHBoxLayout()
        izquierda = QVBoxLayout()
        self.previa = QLabel(alignment=Qt.AlignCenter, accessibleName="Vista previa del material")
        self.previa.setMinimumSize(QSize(temas.LADO_PREVIA_ASPECTO, temas.LADO_PREVIA_ASPECTO))
        izquierda.addWidget(self.previa)
        self.renderizar = QPushButton("Renderizar", toolTip="Renderizar la esfera con el aspecto elegido (Espacio)")
        self.tiempo_real = QPushButton("Vista en tiempo real", checkable=True, checked=True,
                                       toolTip="Vista en tiempo real: actualizar la esfera al editar (Espacio)")
        self.tiempo_real.setAccessibleName("Vista en tiempo real")
        self.renderizar.clicked.connect(self._renderizar_previa)
        self.tiempo_real.toggled.connect(lambda activo: self._actualizar_previa() if activo else None)
        izquierda.addWidget(self.renderizar)
        izquierda.addWidget(self.tiempo_real)
        izquierda.addWidget(self.quitar_color)
        izquierda.addStretch(1)
        editor.addLayout(izquierda)

        derecha = QVBoxLayout()
        nombre = QHBoxLayout()
        self.nombre_muestra.setAccessibleName("Nombre del aspecto")
        nombre.addWidget(self.nombre_muestra, 1)
        nombre.addWidget(self.estrella)
        nombre.addWidget(self.copiar)
        derecha.addLayout(nombre)
        derecha.addWidget(QLabel("Color:"))
        color = QHBoxLayout()
        color.addWidget(self.muestra)
        self.hex = QLineEdit(accessibleName="Color hexadecimal", placeholderText="#RRGGBB", maxLength=7)
        self.hex.setToolTip("Código de color #rrggbb (editable)")
        self.hex.textEdited.connect(self._hex_editado)
        color.addWidget(self.hex, 1)
        color.addWidget(self.gotero)
        derecha.addLayout(color)
        self.error_hex = QLabel("✖ Usá un color como #2C5CFF.")
        self.error_hex.setProperty("rol", "error")
        self.error_hex.hide()
        derecha.addWidget(self.error_hex)
        self.colores = Colores(en_tarjeta=True)
        self.colores.cambiado.connect(lambda rgb: self._personalizar(color=rgb, _recargar=False))
        self.opacidad = self.colores.opacidad
        self.opacidad.valueChanged.connect(
            lambda n: self._personalizar(transparencia=1 - n / 100, _recargar=False))
        derecha.addWidget(self.colores)
        editor.addLayout(derecha, 1)
        v.addLayout(editor)

        self.avanzadas = Seccion("Propiedades avanzadas", abierta=experto)
        self.rugosidad, self.metalicidad = Deslizante(), Deslizante()
        for fila, (titulo, control) in enumerate((("Rugosidad", self.rugosidad), ("Metalicidad", self.metalicidad))):
            self.avanzadas.grilla.addWidget(QLabel(titulo), fila, 0)
            self.avanzadas.grilla.addWidget(control, fila, 1)
        self.rugosidad.cambiado.connect(lambda x: self._personalizar(aspereza=x, _recargar=False))
        self.metalicidad.cambiado.connect(lambda x: self._personalizar(metalico=x, _recargar=False))
        v.addWidget(self.avanzadas)

        v.addWidget(QLabel("<b>Biblioteca</b>"))
        v.addWidget(self.buscador)
        self.pestanas = QTabBar(objectName="chips_aspecto", expanding=False, usesScrollButtons=False,
                                accessibleName="Material")
        for nombre in ("Todos", "Metal", "Plástico", "Madera", "Vidrio", "Goma"):
            self.pestanas.setTabToolTip(self.pestanas.addTab(nombre), nombre)
        self.pestanas.currentChanged.connect(self._filtrar)
        v.addWidget(self.pestanas)
        self.grilla = self._grilla("Biblioteca", vbox=None)
        self.grilla.setFlow(QListView.LeftToRight)
        self.grilla.setWrapping(False)
        self.grilla.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.grilla.setMinimumHeight(temas.ALTO_BIBLIOTECA_ASPECTO)
        self.grilla.setMaximumHeight(temas.ALTO_BIBLIOTECA_ASPECTO)
        v.addWidget(self.grilla)

        self.recientes_seccion = Seccion("Recientes")
        self.recientes_grilla = self._grilla("Aspectos recientes", vbox=None)
        self.recientes_seccion.grilla.addWidget(self.recientes_grilla, 0, 0, 1, 2)
        self.recientes_seccion.grilla.addWidget(QLabel("Colores"), 1, 0)
        self.recientes_seccion.grilla.addWidget(self.colores.recientes_widget, 1, 1)
        v.addWidget(self.recientes_seccion)
        self.modelo = Seccion(f"En este modelo ({len(self.diseno)})")
        self.modelo.grilla.addWidget(self.lista, 0, 0)
        v.addWidget(self.modelo)

        self.favoritas = self._grilla("Favoritos", vbox=None)
        self.mis = self._grilla("Mis aspectos", vbox=None)
        self.opciones.set_resumen("Favoritos, Mis aspectos y exportar")
        self.opciones.grilla.addWidget(QLabel("Favoritos"), 0, 0)
        self.opciones.grilla.addWidget(self.favoritas, 0, 1)
        self.opciones.grilla.addWidget(QLabel("Mis aspectos"), 1, 0)
        self.opciones.grilla.addWidget(self.mis, 1, 1)
        exportar = QPushButton("Exportar biblioteca propia…")
        exportar.clicked.connect(self._exportar)
        self.opciones.grilla.addWidget(exportar, 2, 1)
        v.addWidget(self.opciones)

    def _base_visible(self):
        return self._actual() or (self._actuales[0] if self._actuales else asp.PREDETERMINADO)

    def _actualizar_previa(self, forzar=False):
        if not hasattr(self, "previa") or (not forzar and not self.tiempo_real.isChecked()):
            return
        base = self._base_visible()
        self.previa.setPixmap(icono_de(base, temas.LADO_PREVIA_ASPECTO))
        self.previa.setToolTip(f"Vista previa de {base['nombre']}")

    def _renderizar_previa(self):
        self._actualizar_previa(forzar=True)

    def _hex_editado(self, texto):
        limpio = texto.strip().lstrip("#")
        try:
            if len(limpio) != 6:
                raise ValueError(texto)
            rgb = [int(limpio[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        except ValueError:
            self.error_hex.show()
            self.hex.setProperty("error_aspecto", True)
        else:
            self.error_hex.hide()
            self.hex.setProperty("error_aspecto", False)
            self._personalizar(color=rgb)
        self.hex.style().unpolish(self.hex)
        self.hex.style().polish(self.hex)

    def _grilla(self, nombre, vbox):
        w = _ListaMuestras(accessibleName=nombre)
        w.conectar_muestras(self, lambda it: it.data(Qt.UserRole) if it is not None else None, True)
        w.setViewMode(QListView.IconMode)
        w.setMovement(QListView.Static)
        w.setResizeMode(QListView.Adjust)
        w.setIconSize(QSize(32, 32))
        w.setMinimumHeight(temas.ALTO_GRILLA_ASPECTO)
        w.setMaximumHeight(temas.ALTO_GRILLA_ASPECTO)
        w.setContextMenuPolicy(Qt.CustomContextMenu)
        w.customContextMenuRequested.connect(lambda pos: self._menu_muestra(w, pos))
        w.itemClicked.connect(lambda it: self.elegir(w.obtener(it), desde_biblioteca=True))
        w.itemActivated.connect(lambda it: self.elegir(w.obtener(it), desde_biblioteca=True))
        if vbox is not None:
            vbox.addWidget(w)
        return w

    def _exportar(self):
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar biblioteca propia", "aspectos.json", "JSON (*.json)")
        if ruta:
            try:
                asp.guardar_usuario(asp.cargar_usuario(), ruta)
            except OSError:
                QMessageBox.warning(self, "Aspecto", "No se pudo guardar la biblioteca.")

    def _armar_biblioteca_render(self, v):
        v.addWidget(QLabel("<b>Biblioteca</b>"))
        self.pestanas = QTabBar(elideMode=Qt.ElideRight, usesScrollButtons=True)
        for t in ("OmniCAD", "Mis aspectos", "Favoritos"):
            self.pestanas.setTabToolTip(self.pestanas.addTab(t), t)
        v.addWidget(self.pestanas)
        self.arbol = _ArbolMuestras()
        self.arbol.conectar_muestras(self, self._de_arbol, False)
        self.arbol.setColumnCount(2)
        self.arbol.header().setStretchLastSection(False)
        self.arbol.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.arbol.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.arbol.setHeaderHidden(True)
        self.arbol.setIconSize(QSize(28, 28))
        self.arbol.setMinimumHeight(150)
        self.arbol.setContextMenuPolicy(Qt.CustomContextMenu)
        self.arbol.customContextMenuRequested.connect(self._menu_biblioteca)
        self.arbol.itemClicked.connect(self._clic_biblioteca)
        self.arbol.itemActivated.connect(lambda item, col: self._clic_biblioteca(item, col) if col == 0 else None)
        v.addWidget(self.arbol)
        self.pestanas.currentChanged.connect(lambda _i: self.llenar_biblioteca())
        self.filtro = QComboBox(accessibleName="Material")
        self.filtro.addItems(("Todos los materiales", *asp.CATEGORIAS))
        self.filtro.currentIndexChanged.connect(self._filtrar)
        self.opciones.grilla.addWidget(QLabel("Material"), 0, 0)
        self.opciones.grilla.addWidget(self.filtro, 0, 1)
        self.opciones.grilla.addWidget(QLabel("Buscar"), 1, 0)
        self.opciones.grilla.addWidget(self.buscador, 1, 1)
        v.addWidget(self.opciones)

    # ------------------------------------------------------------ estado
    def _id_nuevo(self):
        usados = {a["id"] for a in self.diseno}
        while f"nuevo{self._proximo}" in usados:
            self._proximo += 1
        return f"nuevo{self._proximo}"

    def _con_nombre_unico(self, nombre, ignorar=None):
        usados = {a["nombre"].casefold() for a in self.diseno if a["id"] != ignorar}
        if nombre.casefold() not in usados:
            return nombre
        n = 1
        while f"{nombre} ({n})".casefold() in usados:
            n += 1
        return f"{nombre} ({n})"

    def entrada(self, aid):
        return next((a for a in self.diseno if a["id"] == aid), None)

    def _de_lista(self, item):
        return self.entrada(item.data(Qt.UserRole)) if item is not None else None

    def _de_arbol(self, item):
        return self._aspectos_biblioteca.get(item.data(0, Qt.UserRole)) if item is not None else None

    def _sobre(self, aspecto):
        if aspecto is self._muestra_sobre:
            return
        self._muestra_sobre = aspecto
        self._mostrar_muestra(aspecto)
        self.sobre_muestra.emit(aspecto)

    def _filtrar(self):
        self.llenar_biblioteca()
        self._resumir()

    def _resumir(self):
        if self._tarjeta_diseno:
            return
        resumen = [self.filtro.currentText()] if self.filtro.currentIndex() else []
        if self.buscador.text().strip():
            resumen.append("Búsqueda activa")
        self.opciones.set_resumen(" · ".join(resumen))

    def _personalizar(self, _recargar=True, **cambio):
        base = {k: v for k, v in (self._actual() or {}).items() if k not in ("id", "origen")}
        self.elegido = asp.normalizar(dict(base, **cambio))
        self._mostrar_elegido(cargar_controles=_recargar)
        self.cambiado.emit()

    def mostrar_actuales(self, aspectos):
        self._actuales = aspectos
        self._mostrar_elegido()

    def _actual(self):
        a = self.elegido
        if a is None and self._actuales and all(b == self._actuales[0] for b in self._actuales):
            a = self._actuales[0]
        return a

    def _mostrar_muestra(self, sobre=None):
        a = self._actual()
        if not self._tarjeta_diseno:
            a = sobre or a
            self.muestra.setPixmap(icono_de(a, 28) if a is not None else QPixmap())
            if a is None:
                self.muestra.setText("Elegí una muestra")
            self.muestra.setToolTip(a["nombre"] if a else "")
            return
        colores = list(dict.fromkeys(tuple(b["color"]) for b in ([a] if a else self._actuales)))
        lado = temas.LADO_MUESTRA_ACTUAL_ASPECTO
        muestra = QPixmap(lado, lado)
        muestra.fill(QColor(temas.color("fondo")))
        p = QPainter(muestra)
        for i, rgb in enumerate(colores[:lado]):
            x, fin = i * lado // min(len(colores), lado), (i + 1) * lado // min(len(colores), lado)
            p.fillRect(x, 0, fin - x, lado, _qcolor(rgb))
        p.setPen(QColor(temas.color("borde")))
        p.drawRect(muestra.rect().adjusted(0, 0, -1, -1))
        p.end()
        base = self._base_visible() if colores else None
        texto = "Varios" if len(self._actuales) > 1 and a is None else (base["nombre"] if base else "Sin selección")
        self.muestra.setPixmap(muestra)
        self.muestra.setAccessibleName(texto)
        self.nombre_muestra.setText(texto)
        self.muestra.setToolTip(base["nombre"] if base else texto)

    def _mostrar_elegido(self, cargar_controles=True):
        a = self._actual()
        self._mostrar_muestra(self._muestra_sobre)
        self.estrella.setVisible(self._tarjeta_diseno or a is not None)
        self.estrella.setEnabled(a is not None)
        self.copiar.setEnabled(a is not None)
        marcado = a is not None and self._nombre_favorito(a) in self._favoritos
        self.estrella.setIcon(icono("estrella" if marcado else "estrella_vacia"))
        ayuda = "Quitar de Favoritos" if marcado else "Añadir a Favoritos"
        self.estrella.setAccessibleName(ayuda)
        self.estrella.setToolTip(f"{ayuda} (Espacio)")
        if hasattr(self, "colores"):
            base = self._base_visible()
            self.hex.setText(_qcolor(base["color"]).name().upper())
            self.error_hex.hide()
            self.hex.setProperty("error_aspecto", False)
            self.hex.style().unpolish(self.hex)
            self.hex.style().polish(self.hex)
            self.avanzadas.set_resumen(f"Rugosidad {base['aspereza']:.2f} · Metalicidad {base['metalico']:.2f}")
            if cargar_controles:
                self.colores.cargar(base["color"])
                self.colores.set_opacidad(100 * (1 - base["transparencia"]))
                self.rugosidad.set_valor(base["aspereza"])
                self.metalicidad.set_valor(base["metalico"])
            self._actualizar_previa()

    def _nombre_favorito(self, a):
        nombre = a["nombre"]
        ficha = asp.normalizar(a)
        if self._favoritas_guardadas.get(nombre) == ficha:
            return nombre
        return next((n for n, b in self._favoritas_guardadas.items()
                     if n.startswith(f"{nombre} (") and dict(b, nombre=nombre) == ficha), None)

    def _favorito_elegido(self):
        if (a := self._actual()) is not None:
            self.favorito(a, self._nombre_favorito(a) not in self._favoritos)

    def llenar_diseno(self):
        if self._tarjeta_diseno:
            self.lista.setVisible(bool(self.diseno))
            self.modelo.titulo = f"En este modelo ({len(self.diseno)})"
            self.modelo.set_resumen("")
        self.lista.clear()
        for a in self.diseno:
            it = QListWidgetItem(icono_de(a, 48), "★" if self._nombre_favorito(a) in self._favoritos else "")
            it.setToolTip(a["nombre"])
            it.setData(Qt.UserRole, a["id"])
            self.lista.addItem(it)
            if self.elegido is not None and self.elegido.get("id") == a["id"]:
                self.lista.setCurrentItem(it)

    def llenar_biblioteca(self):
        usuario = asp.cargar_usuario()
        self._favoritos = set(usuario["favoritos"])
        disponibles = {**asp.BIBLIOTECA, **usuario["mis"]}
        self._favoritas_guardadas = {n: disponibles[n] for n in usuario["favoritos"] if n in disponibles}
        if self._tarjeta_diseno:
            self._llenar_grillas(usuario)
            return
        pestana = self.pestanas.currentIndex()
        if pestana == 0:
            origen = asp.BIBLIOTECA
        elif pestana == 1:
            origen = usuario["mis"]
        else:
            disponibles = {**asp.BIBLIOTECA, **usuario["mis"]}
            origen = {n: disponibles[n] for n in usuario["favoritos"] if n in disponibles}
        q = self.buscador.text().strip().casefold()
        categoria = self.filtro.currentText() if self.filtro.currentIndex() else None
        filtrados = {n: a for n, a in origen.items() if (categoria is None or a["categoria"] == categoria)
                     and (not q or q in n.casefold() or q in a["categoria"].casefold())}
        self._sobre(None)
        self._aspectos_biblioteca = filtrados
        abiertas = {it.text(0) for i in range(self.arbol.topLevelItemCount())
                    if (it := self.arbol.topLevelItem(i)).isExpanded()}
        scroll = self.arbol.verticalScrollBar().sliderPosition()
        self.arbol.clear()
        for categoria, nombres in asp.categorias_con_aspectos(filtrados).items():
            padre = QTreeWidgetItem(self.arbol, [categoria])
            for n in nombres:
                hoja = QTreeWidgetItem(padre, [n])
                hoja.setIcon(0, icono_de(filtrados[n], 28))
                hoja.setData(0, Qt.UserRole, n)
                marcado = n in self._favoritos
                hoja.setIcon(1, icono("estrella" if marcado else "estrella_vacia"))
                hoja.setToolTip(1, "Quitar de Favoritos" if marcado else "Añadir a Favoritos")
            padre.setExpanded(bool(q or categoria) or pestana == 2 or categoria in abiertas)
        self.arbol.verticalScrollBar().setValue(scroll)

    def _llenar_grillas(self, usuario):
        q = self.buscador.text().strip().casefold()
        chip = self.pestanas.tabText(self.pestanas.currentIndex())
        categorias = {"Vidrio": ("Cristal",), "Madera": ("Madera", "Madera (sólido)")}
        filtrados = [a for n, a in asp.BIBLIOTECA.items()
                     if (not q or q in n.casefold() or q in a["categoria"].casefold())
                     and (chip == "Todos" or (n.startswith("Goma") if chip == "Goma"
                                              else a["categoria"] in categorias.get(chip, (chip,))))]
        self._sobre(None)
        for grilla, muestras in ((self.grilla, filtrados), (self.favoritas, self._favoritas_guardadas.values()),
                                 (self.mis, usuario["mis"].values()), (self.recientes_grilla, self.recientes)):
            self._poblar_grilla(grilla, muestras)

    def _poblar_grilla(self, grilla, muestras):
        grilla.clear()
        for a in muestras:
            marca = "★" if grilla is not self.favoritas and a["nombre"] in self._favoritos else " "
            item = QListWidgetItem(icono_de(a, 32), marca if grilla is not self.favoritas else "")
            item.setToolTip(a["nombre"])
            item.setData(Qt.AccessibleTextRole, a["nombre"])
            item.setData(Qt.UserRole, a)
            grilla.addItem(item)

    def _clic_biblioteca(self, item, _col):
        nombre = item.data(0, Qt.UserRole)
        if nombre is None:
            item.setExpanded(not item.isExpanded())
            return
        a = self._de_arbol(item)
        if a is not None:
            if _col == 1:
                self.favorito(a, nombre not in self._favoritos)
            else:
                self.elegir(a, desde_biblioteca="id" not in a)

    def elegir(self, aspecto_o_id, desde_biblioteca=False):
        """Elige el aspecto que se va a aplicar (el modelo lo muestra al instante). Acepta el id de uno del diseño o
        el dict de uno de la biblioteca."""
        a = self.entrada(aspecto_o_id) if isinstance(aspecto_o_id, str) else aspecto_o_id
        if a is None:
            return
        if desde_biblioteca:
            existente = next((x for x in self.diseno if x["nombre"] == a["nombre"]
                              and {k: v for k, v in x.items() if k not in ("id", "origen")}
                              == {k: v for k, v in a.items() if k not in ("id", "origen")}), None)
            a = existente or dict(a)
            reciente = {k: copy.deepcopy(v) for k, v in a.items() if k not in ("id", "origen")}
            type(self).recientes[:] = [reciente] + [b for b in self.recientes if b["nombre"] != a["nombre"]][:8]
            if self._tarjeta_diseno:
                self._poblar_grilla(self.recientes_grilla, self.recientes)
        self.elegido = copy.deepcopy(a)
        self._sobre(None)
        self._mostrar_elegido()
        self._resumir()
        self.llenar_diseno()
        self.cambiado.emit()

    def sincronizar(self, diseno, usados, mapa=None):
        """Pone la copia de trabajo al día con el diseño (después de escribirlo o de que cambió por otro lado): `usados`
        son los ids con quien los usa y `mapa` los ids definitivos de los aspectos nuevos ({provisorio: definitivo})."""
        self.diseno = copy.deepcopy(diseno)
        self.usados = set(usados)
        self.quitar_usos.clear()                       # lo de «Quitar y suprimir» ya se escribió (o se descartó)
        if self.elegido is not None and self.elegido.get("id") in (mapa or {}):
            self.elegido["id"] = mapa[self.elegido["id"]]
        self.llenar_diseno()

    # ------------------------------------------------------------ «En este diseño»
    def _menu_diseno(self, pos):
        it = self.lista.itemAt(pos)
        if it is None:
            return
        self._menu_de_diseno(it.data(Qt.UserRole)).exec(self.lista.mapToGlobal(pos))

    def _menu_de_diseno(self, aid):
        """El menú de «En este diseño» (clic derecho): Editar, Duplicar, Suprimir, Quitar y suprimir, Copiar en Mis
        aspectos y Favoritos."""
        a = self.entrada(aid)
        m = QMenu(self.lista)
        self._accion_elegir_usos(m, aid)
        m.addAction("Editar", lambda: self.editar(aid))
        m.addAction("Duplicar", lambda: self.duplicar(aid))
        suprimir = m.addAction("Suprimir", lambda: self.suprimir(aid))
        suprimir.setEnabled(aid not in self.usados)
        if aid in self.usados:
            suprimir.setToolTip("Lo usan cuerpos o caras del diseño: quitáselo antes.")
        m.addAction("Quitar y suprimir", lambda: self.quitar_y_suprimir(aid))
        m.addAction("Copiar en Mis aspectos", lambda: self.copiar_en_mis(a))
        favorito = self._nombre_favorito(a) in self._favoritos
        m.addAction("Quitar de Favoritos" if favorito else "Añadir a Favoritos", lambda: self.favorito(a, not favorito))
        return m

    def _accion_elegir_usos(self, menu, aid):
        if self._tarjeta_diseno:
            accion = menu.addAction("Elegir los que lo usan", lambda: self.elegir_usos.emit(aid))
            accion.setEnabled(aid in self.usados)

    def editar(self, aid):
        """Abre el selector rápido sobre un aspecto del diseño: lo que se cambia se ve en el modelo al instante."""
        a = self.entrada(aid)
        if a is None:
            return None
        self.selector = SelectorRapido(self)
        self.selector.cargar(a)
        self.selector.cambiado.connect(lambda cambios, k=aid: self.cambiar(k, cambios))
        self.selector.avanzada.connect(lambda k=aid: self.abrir_editor(k))
        self.selector.move(self.mapToGlobal(QPoint(0, 0)) + QPoint(-self.selector.sizeHint().width() - 10, 40))
        self.selector.show()
        return self.selector

    def abrir_editor(self, aid):
        """Editor de materiales (imagen 6 de Fusion) sobre un aspecto del diseño; sigue abierto mientras se edita."""
        a = self.entrada(aid)
        if a is None:
            return None
        if self.selector is not None:
            self.selector.close()
        self.editor = EditorMateriales(a, self)
        self.editor.cambiado.connect(lambda cambios, k=aid: self.cambiar(k, cambios))
        self.editor.revertido.connect(lambda original, k=aid: self.cambiar(k, original))
        self.editor.show()
        return self.editor

    def cambiar(self, aid, cambios):
        """Cambia propiedades de un aspecto del diseño (copia de trabajo)."""
        a = self.entrada(aid)
        if a is None:
            return
        nuevo = dict(asp.normalizar(asp.mezclar(a, cambios)), id=aid)
        if "origen" in a:
            nuevo["origen"] = a["origen"]
        if "nombre" in cambios:
            nuevo["nombre"] = self._con_nombre_unico(nuevo["nombre"], ignorar=aid) if cambios["nombre"].strip() \
                else a["nombre"]
        self.diseno = [nuevo if x["id"] == aid else x for x in self.diseno]
        if self.elegido is not None and self.elegido.get("id") == aid:
            self.elegido = copy.deepcopy(nuevo)
            self._mostrar_elegido()
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            if it.data(Qt.UserRole) == aid:
                it.setIcon(icono_de(nuevo, 48))
                it.setToolTip(nuevo["nombre"])
        self.cambiado.emit()

    def duplicar(self, aid):
        a = self.entrada(aid)
        copia = dict(copy.deepcopy(a), id=self._id_nuevo(), nombre=self._con_nombre_unico(a["nombre"]))
        self.diseno.append(copia)
        self.llenar_diseno()
        self.cambiado.emit()
        return copia

    def suprimir(self, aid):
        if aid in self.usados:
            return False
        self.diseno = [a for a in self.diseno if a["id"] != aid]
        if self.elegido is not None and self.elegido.get("id") == aid:
            self.elegido = None
            self._mostrar_elegido()
        self.llenar_diseno()
        self.cambiado.emit()
        return True

    def quitar_y_suprimir(self, aid):
        """«Unassign and Delete» de Fusion: saca el aspecto de todos los cuerpos y caras que lo usan y lo borra del
        diseño. Se escribe al aplicar el panel, en el mismo paso de deshacer."""
        if self.entrada(aid) is None:
            return False
        self.usados.discard(aid)
        self.quitar_usos.add(aid)
        return self.suprimir(aid)

    def copiar_en_mis(self, a):
        """«Copiar en Mis aspectos»: guarda una copia con un nombre libre y devuelve el nombre con que quedó."""
        nombre = asp.agregar_mio(dict(a, nombre=asp.nombre_para_mio(a["nombre"])))["nombre"]
        self.llenar_biblioteca()
        return nombre

    def favorito(self, a, valor):
        nombre = self._nombre_favorito(a) or a["nombre"]
        if valor and asp.buscar(nombre) != asp.normalizar(dict(a, nombre=nombre)):
            nombre = asp.nombre_para_mio(nombre)
            asp.agregar_mio(dict(a, nombre=nombre))
        asp.marcar_favorito(nombre, valor)
        self.llenar_biblioteca()
        self.llenar_diseno()
        self._mostrar_elegido(cargar_controles=False)

    # ------------------------------------------------------------ biblioteca
    def _menu_muestra(self, grilla, pos):
        a = grilla.obtener(grilla.itemAt(pos))
        if a is None:
            return
        aid = next((b["id"] for b in self.diseno if asp.normalizar(b) == a), "")
        self._menu_de_biblioteca(a, grilla, aid).exec(grilla.viewport().mapToGlobal(pos))

    def _menu_biblioteca(self, pos):
        it = self.arbol.itemAt(pos)
        nombre = it.data(0, Qt.UserRole) if it is not None else None
        if nombre is None:
            return
        a = self._de_arbol(it)
        self._menu_de_biblioteca(a, self.arbol).exec(self.arbol.viewport().mapToGlobal(pos))

    def _menu_de_biblioteca(self, a, widget, aid=""):
        nombre = a["nombre"]
        mis = nombre in asp.cargar_usuario()["mis"]
        m = QMenu(widget)
        self._accion_elegir_usos(m, aid)
        m.addAction("Editar (copia en el diseño)", lambda: self.editar_de_biblioteca(a))
        if not mis:
            m.addAction("Copiar en Mis aspectos", lambda: self.copiar_en_mis(a))
        else:
            m.addAction("Suprimir de Mis aspectos", lambda: (asp.quitar_mio(nombre), self.llenar_biblioteca()))
        favorito = nombre in asp.cargar_usuario()["favoritos"]
        m.addAction("Quitar de Favoritos" if favorito else "Añadir a Favoritos", lambda: self.favorito(a, not favorito))
        return m

    def editar_de_biblioteca(self, a):
        """Editar un aspecto de la biblioteca hace una copia en el diseño («X (1)») y edita esa: el original no cambia."""
        copia = dict(copy.deepcopy(a), id=self._id_nuevo(), nombre=self._con_nombre_unico(a["nombre"]),
                     origen="mis" if a["nombre"] in asp.cargar_usuario()["mis"] else "biblioteca")
        self.diseno.append(copia)
        self.elegir(copia["id"])
        return self.editar(copia["id"])
