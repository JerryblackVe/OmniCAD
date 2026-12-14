"""SDK 1.23 (P-430) en la ventana: el contenido de un panel de plugin (textos, tablas, gráficos, imágenes) y las
barras de botones de los plugins sobre la vista."""
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSizePolicy,
                               QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from .. import sdk, sdk_interfaz
from . import temas

_ANCHO = 280           # ancho útil de una tarjeta: las imágenes más anchas se achican
_FILAS_A_LA_VISTA = 6  # una tabla más larga se recorre con su barra
_SEP = 4               # espacio entre los botones de una barra


def _texto(texto):
    etiqueta = QLabel(texto, wordWrap=True)
    etiqueta.setTextFormat(Qt.PlainText)
    etiqueta.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    etiqueta.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return etiqueta


class _TablaElegible(QTableWidget):
    """Tabla cuyas filas se activan también con el teclado (P-526): Enter, Intro del teclado numérico o Espacio
    sobre la fila actual; al llegar con Tab ya hay una fila marcada."""
    fila_activada = Signal(int)
    _TECLAS = (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space)

    def event(self, evento):
        if evento.type() == QEvent.ShortcutOverride and evento.key() in self._TECLAS and self.currentRow() >= 0:
            evento.accept()         # sin esto un atajo de la ventana (p. ej. Espacio) se queda con la tecla
            return True
        return super().event(evento)

    def keyPressEvent(self, evento):
        if evento.key() in self._TECLAS and self.currentRow() >= 0:
            self.fila_activada.emit(self.currentRow())
            evento.accept()
            return
        super().keyPressEvent(evento)

    def focusInEvent(self, evento):
        super().focusInEvent(evento)
        if evento.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason) and self.currentRow() < 0 and self.rowCount():
            self.setCurrentCell(0, 0)


def _tabla(bloque, al_accion=None):
    tabla = (_TablaElegible if bloque.al_elegir else QTableWidget)(
        len(bloque.filas), len(bloque.columnas), objectName="tabla_plugin")
    tabla.setHorizontalHeaderLabels(list(bloque.columnas))
    for f, fila in enumerate(bloque.filas):
        for c, valor in enumerate(fila):
            celda = QTableWidgetItem(valor)
            celda.setToolTip(valor)
            tabla.setItem(f, c, celda)
    tabla.setEditTriggers(QAbstractItemView.NoEditTriggers)
    tabla.verticalHeader().hide()
    tabla.ensurePolished()      # con el estilo de la app puesto: sin esto las filas se miden más bajas y quedan cortadas
    tabla.resizeColumnsToContents()
    cabecera = tabla.horizontalHeader()
    ancha = cabecera.length() > _ANCHO      # B-1231: 16 columnas no entran en la tarjeta: se recorren con su barra
    if not ancha:
        cabecera.setSectionResizeMode(QHeaderView.Stretch)
    tabla.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded if ancha else Qt.ScrollBarAlwaysOff)
    tabla.resizeRowsToContents()
    alto = cabecera.sizeHint().height() + 2 * tabla.frameWidth() + (tabla.horizontalScrollBar().sizeHint().height() if ancha else 0)
    tabla.setFixedHeight(alto + sum(tabla.rowHeight(f) for f in range(min(len(bloque.filas), _FILAS_A_LA_VISTA))))
    if bloque.al_elegir:        # SDK 1.42: tocar una fila corre la acción del plugin con su número
        tabla.setSelectionBehavior(QAbstractItemView.SelectRows)
        tabla.setSelectionMode(QAbstractItemView.SingleSelection)
        tabla.setEnabled(al_accion is not None)
        tabla.cellClicked.connect(lambda fila, _columna: al_accion(bloque.al_elegir, {"fila": fila}))
        tabla.fila_activada.connect(lambda fila: al_accion(bloque.al_elegir, {"fila": fila}))
    else:
        tabla.setSelectionMode(QAbstractItemView.NoSelection)
    return tabla


def _boton(bloque, al_accion=None):
    boton = QPushButton(bloque.texto, objectName="boton_panel_plugin")
    boton.setEnabled(al_accion is not None)
    boton.clicked.connect(lambda _marcado=False: al_accion(bloque.accion, dict(bloque.valores)))
    return boton


class _Grafico(QWidget):
    """Barras o línea con su valor máximo arriba y la primera y última etiqueta abajo; el detalle, al pasar el mouse."""

    def __init__(self, bloque):
        super().__init__()
        self.bloque = bloque
        self.setMinimumHeight(140)
        self.setToolTip("\n".join(f"{e}: {v:g}" for e, v in zip(bloque.etiquetas, bloque.valores, strict=True))[:1500])

    def sizeHint(self):
        return QSize(_ANCHO, 140)

    def paintEvent(self, _evento):
        b, pintor = self.bloque, QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        renglon = self.fontMetrics().height()
        zona = QRectF(2, renglon + 4, self.width() - 4, self.height() - 2 * renglon - 8)
        acento, tenue = QColor(temas.color("acento")), QColor(temas.color("texto_tenue"))
        paso = zona.width() / len(b.valores)
        puntos = [(zona.left() + (i + 0.5) * paso, zona.bottom() - h * zona.height())
                  for i, h in enumerate(sdk_interfaz.altura_barra(b.valores))]
        cero = zona.bottom() - sdk_interfaz.altura_barra((*b.valores, 0.0))[-1] * zona.height()
        if b.tipo == "barras":
            for x, y in puntos:
                pintor.fillRect(QRectF(x - paso * 0.35, min(y, cero), max(1.0, paso * 0.7), abs(cero - y)), acento)
        else:
            if b.tipo == "area":        # SDK 1.55: la línea con el relleno hasta el cero
                relleno = QColor(acento)
                relleno.setAlpha(70)
                pintor.setPen(Qt.NoPen)
                pintor.setBrush(relleno)
                pintor.drawPolygon(QPolygonF([QPointF(puntos[0][0], cero), *(QPointF(x, y) for x, y in puntos),
                                              QPointF(puntos[-1][0], cero)]))
                pintor.setBrush(Qt.NoBrush)
            pintor.setPen(QPen(acento, 2))
            if b.tipo != "puntos":
                for (x1, y1), (x2, y2) in zip(puntos, puntos[1:], strict=False):
                    pintor.drawLine(int(x1), int(y1), int(x2), int(y2))
            if b.tipo != "area":
                for x, y in puntos:
                    pintor.drawEllipse(QRectF(x - 2, y - 2, 4, 4))
        pintor.setPen(QPen(tenue, 1))
        pintor.drawLine(int(zona.left()), int(cero), int(zona.right()), int(cero))
        pintor.setPen(self.palette().windowText().color())
        medidas, ancho = self.fontMetrics(), self.width() - 4

        def corto(texto, hasta):        # un texto largo se acorta: nunca encima de otro
            return medidas.elidedText(texto, Qt.ElideRight, max(0, int(hasta)))

        maximo = f"máx. {max(b.valores):g}"
        arriba = QRectF(2, 0, ancho, renglon)
        pintor.drawText(arriba, Qt.AlignRight, maximo)
        pintor.drawText(arriba, Qt.AlignLeft, corto(b.titulo, ancho - medidas.horizontalAdvance(maximo) - 8))
        abajo = QRectF(2, self.height() - renglon, ancho, renglon)
        pintor.drawText(abajo, Qt.AlignLeft, corto(b.etiquetas[0], ancho / 2 - 4))
        if len(b.etiquetas) > 1:
            pintor.drawText(abajo, Qt.AlignRight, corto(b.etiquetas[-1], ancho / 2 - 4))


def _imagen(bloque):
    pixmap = QPixmap()
    if not pixmap.loadFromData(bloque.png, "PNG"):
        return _texto("⚠ No disponible: la imagen está rota")
    if pixmap.width() > _ANCHO:
        pixmap = pixmap.scaledToWidth(_ANCHO, Qt.SmoothTransformation)
    etiqueta = QLabel(objectName="imagen_plugin")
    etiqueta.setPixmap(pixmap)
    etiqueta.setToolTip(bloque.texto)
    etiqueta.setAccessibleName(bloque.texto)
    return etiqueta


def contenido(salida, al_accion=None):
    """El widget con lo que devolvió la función de un panel. `al_accion(nombre, valores)`: lo que hace un botón o una
    fila con acción (sin él, esos controles quedan en gris)."""
    caja = QWidget(objectName="contenido_panel_plugin")
    columna = QVBoxLayout(caja)
    columna.setContentsMargins(0, 0, 0, 0)
    for bloque in sdk_interfaz.bloques(salida):
        if isinstance(bloque, (sdk_interfaz.Tabla, sdk_interfaz.Boton)):
            columna.addWidget((_tabla if isinstance(bloque, sdk_interfaz.Tabla) else _boton)(bloque, al_accion))
            continue
        crear = {str: _texto, sdk_interfaz.Grafico: _Grafico, sdk_interfaz.Imagen: _imagen}[type(bloque)]
        columna.addWidget(crear(bloque))
    return caja


class BarrasPlugins(QFrame):
    """Las barras de botones de los plugins, una fila por barra, sobre la barra de navegación. `acciones`: dict clave →
    QAction de la ventana (como en la tira de sugeridos)."""
    cerrada = Signal(str)

    def __init__(self, acciones, parent=None):
        super().__init__(parent)
        self.setObjectName("barras_plugins")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.acciones = acciones
        self._columna = QVBoxLayout(self)
        self._columna.setContentsMargins(6, 4, 6, 4)
        self._columna.setSpacing(2)
        self._armado = None
        self._ancho = 100000          # hasta que la vista dice cuánto hay
        self._barras = []
        self.botones = []
        self.hide()

    def mostrar(self, libre, ajustes, ocultos=()):
        """Rehace las filas si cambiaron. `libre`: sin comando ni boceto abiertos; `ocultos`: claves ocultas de la
        cinta."""
        barras = [(tipo, d[0]) for tipo, d in sdk.COMANDOS_VISUALES.items() if isinstance(d[0], sdk_interfaz.Barra)]
        if barras:
            cerradas = sdk_interfaz.barras_ocultas(ajustes)
            barras = [(tipo, barra.ETIQUETA, [(c, self.acciones[c]) for c in barra.claves
                                             if c in self.acciones and c not in ocultos])
                      for tipo, barra in barras if tipo not in cerradas]
        armado = [(tipo, titulo, [(c, id(a), a.isEnabled()) for c, a in botones]) for tipo, titulo, botones in barras]
        if armado != self._armado:
            self._armado = armado
            self._armar(barras)
        self.setVisible(libre and bool(barras))
        if not self.isHidden():
            self.adjustSize()

    def _armar(self, barras):
        while self._columna.count():
            fila = self._columna.takeAt(0).widget()
            fila.hide()
            fila.deleteLater()
        self.botones = []
        self._barras = []
        for tipo, titulo, botones in barras:
            fila = QWidget(self)
            caja = QHBoxLayout(fila)
            caja.setContentsMargins(0, 0, 0, 0)
            caja.setSpacing(_SEP)
            rotulo = QLabel(titulo, fila)
            rotulo.setTextFormat(Qt.PlainText)
            temas.poner_rol(rotulo, "tenue")
            caja.addWidget(rotulo, 0, Qt.AlignTop)
            cuerpo = QVBoxLayout()         # B-1230: los botones, en las filas que entren (ver `ajustar`)
            cuerpo.setContentsMargins(0, 0, 0, 0)
            cuerpo.setSpacing(2)
            caja.addLayout(cuerpo, 1)
            propios = []
            for clave, accion in botones:
                b = QToolButton(fila)
                b.setObjectName(clave)
                b.setText(accion.property("titulo"))
                b.setIcon(accion.icon())
                b.setIconSize(QSize(18, 18))
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                b.setToolTip(accion.toolTip())
                b.setEnabled(accion.isEnabled())
                b.clicked.connect(accion.trigger)
                propios.append(b)
            self.botones += propios
            cerrar = QToolButton(fila)
            cerrar.setObjectName(f"cerrar_{tipo}")
            cerrar.setText("×")
            cerrar.setToolTip("Cerrar la barra (vuelve en Utilidades › Complementos)")
            cerrar.clicked.connect(lambda _=False, t=tipo: self.cerrada.emit(t))
            caja.addWidget(cerrar, 0, Qt.AlignTop)
            self._barras.append([rotulo, propios, cerrar, cuerpo, None])
            self._columna.addWidget(fila)
            fila.show()
        self.ajustar(self._ancho)

    def ajustar(self, ancho):
        """B-1230: si los botones no entran en una fila quedan solo con el ícono (el nombre, al pasar el mouse) y, si
        todavía no entran, pasan a más filas: la barra nunca es más ancha que `ancho`."""
        self._ancho = ancho
        margen = self._columna.contentsMargins()
        for entrada in self._barras:
            rotulo, botones, cerrar, cuerpo, hecho = entrada
            libre = ancho - margen.left() - margen.right() - rotulo.sizeHint().width() - cerrar.sizeHint().width() - 2 * _SEP
            for estilo in (Qt.ToolButtonTextBesideIcon, Qt.ToolButtonIconOnly):
                for b in botones:
                    b.setToolButtonStyle(estilo)
                if sum(b.sizeHint().width() + _SEP for b in botones) - _SEP <= libre:
                    break
            filas, usado = [[]], 0
            for b in botones:
                necesita = b.sizeHint().width() + _SEP
                if filas[-1] and usado + necesita > libre + _SEP:
                    filas.append([])
                    usado = 0
                filas[-1].append(b)
                usado += necesita
            forma = (estilo, [len(f) for f in filas])
            if forma != hecho:
                self._repartir(cuerpo, filas)
                entrada[4] = forma
        for entrada in self._barras:
            entrada[0].parentWidget().layout().activate()      # el mínimo de cada fila al día: si no, la barra no se achica
        self._columna.activate()
        self.adjustSize()

    @staticmethod
    def _repartir(cuerpo, filas):
        while cuerpo.count():
            vieja = cuerpo.takeAt(0).layout()
            while vieja.count():
                vieja.takeAt(0)         # los botones siguen vivos: solo cambian de fila
            vieja.deleteLater()
        for botones in filas:
            caja = QHBoxLayout()
            caja.setContentsMargins(0, 0, 0, 0)
            caja.setSpacing(_SEP)
            for b in botones:
                caja.addWidget(b)
            caja.addStretch(1)
            cuerpo.addLayout(caja)
