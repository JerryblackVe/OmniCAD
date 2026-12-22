# -*- coding: utf-8 -*-
"""Panel PATRÓN RECTANGULAR / PATRÓN CIRCULAR del boceto (Fusion: Rectangular / Circular Pattern), con la misma cara que
SIMETRÍA: Objetos, Dirección o Centro, cantidades, distancias o ángulo, Vista previa, Aceptar y Cancelar.

No guarda estado de la herramienta: `mostrar` lo llena con lo que manda `ui/patron_boceto.py` y cada cambio sale como
una señal con los TEXTOS de los campos (el controlador los evalúa con las unidades y expresiones del documento). Los
campos son `QLineEdit` a propósito: las asas de la vista (`GestorAsas2D`) escriben en ellos, y el panel y el dibujo
quedan siempre sincronizados. Los botones no toman el foco: Enter y Esc siguen siendo del Lienzo salvo dentro de un
campo, donde Enter acepta y Esc cancela."""
from PySide6.QtCore import QEvent, QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget)

from . import formato, temas
from .campo_medida import CampoMedida
from .comando import _FilaSeleccion
from .formulario import ANCHOS, Seccion, armar_ayuda, armar_cabecera, armar_estado, poner_estado, recordar_en_experto, sin_cortar
from .iconos import icono
from .patron_boceto import DEFECTO

TITULOS = {"rectangular": "PATRÓN RECTANGULAR", "circular": "PATRÓN CIRCULAR"}
MODOS = (("extension", "Extensión", "La distancia es la total: de la primera a la última copia."),
         ("espaciado", "Espaciado", "La distancia es la de cada paso: entre una copia y la siguiente."))
DISTRIBUCIONES = (("completo", "Completa (360°)", "Reparte las copias en la vuelta entera."),
                  ("parcial", "Ángulo", "Reparte las copias en el ángulo total, la primera y la última en los extremos."),
                  ("simetrico", "Simétrica", "Como Ángulo, pero el original queda en el medio."))
# H61: lo que dice el «?» (la ayuda de la herramienta), por tipo de panel
AYUDAS = {"rectangular": "Repite lo elegido en filas. Escribí cuántas copias y a qué distancia.",
          "circular": "Repite lo elegido alrededor de un punto. Escribí cuántas copias."}


def estilo_mal():
    return f"border: 1px solid {temas.color('error')};"


class _Campo(CampoMedida):
    """Campo de valor: Enter acepta y Esc cancela el panel (el foco está acá, no en el Lienzo)."""
    aceptar = Signal()
    cancelar = Signal()
    sufijo = False

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.aceptar.emit()
        elif e.key() == Qt.Key_Escape:
            self.cancelar.emit()
        else:
            super().keyPressEvent(e)


class PanelPatron(QFrame):
    TIPO_INICIAL = "rectangular"     # `PanelTransformar` (Escala y Mover/copiar) hereda de acá con sus propias filas
    ANCHO = ANCHOS["normal"]
    sin_tapar = True             # H52: pide elegir geometría: en una ventana angosta no nace encima del dibujo
    # H53 (UX-5): las filas de poco uso de cada herramienta, bajo «Más opciones», y sus valores de fábrica
    MAS = {"rectangular": ("angulo1", "modo", "simetrico1", "angulo2", "simetrico2", "suprimir", "previa"),
           "circular": ("centro_x", "centro_y", "suprimir", "previa")}
    FABRICA = {t: {**d, "suprimir": True, "previa": True} for t, d in DEFECTO.items()}
    ESPEJO = ("centro_x", "centro_y", "base_x", "base_y")   # repiten una selección: no cuentan como algo cambiado
    campo = Signal(str)          # lo que va a elegir el próximo clic: seleccion, centro, dir1 o dir2
    limpiar = Signal(str)
    cambio = Signal(object)      # {clave: texto} de todos los campos, a cada tecla
    invertir = Signal(str)       # «distancia1», «distancia2» o «angulo»: cambia el signo del valor
    previa = Signal(bool)
    aceptado = Signal()
    cancelado = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_NoMousePropagation)    # B-469: un clic en el panel (o en un campo deshabilitado) no llega al lienzo
        self.setObjectName("panel_comando")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.tipo = self.TIPO_INICIAL
        self.filas, self.campos, self.combos, self.casillas = {}, {}, {}, {}
        self._rectangular, self._circular = [], []
        self._quieto = False
        self._largos = []          # (campo, rótulo de unidad, ayuda) de los que son un largo (H29)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.b_ayuda, self.ayuda = armar_ayuda(self)
        cab, self.icono, self.titulo = armar_cabecera(self, self.cancelado, [self.b_ayuda])
        v.addWidget(cab)
        v.addWidget(self.ayuda)
        self.cuerpo = QWidget()
        self.g = QGridLayout(self.cuerpo)
        self.g.setContentsMargins(10, 8, 10, 6)
        self.g.setHorizontalSpacing(8)
        self.g.setVerticalSpacing(4)
        self.g.setColumnMinimumWidth(1, 150)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.NoFocus)             # B-731: Tab desde el último campo no cae acá (Enter no aceptaba)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.cuerpo)
        v.addWidget(self.scroll)
        self._armar()
        self.mas = Seccion("Más opciones")
        self.mas.boton.setFocusPolicy(Qt.NoFocus)         # Tab va por los campos; Enter y Esc siguen siendo del Lienzo
        self.mas.plegada.connect(self._plegar_mas)
        self._quiere = {}                # fila → si la herramienta la muestra (abierta o no la sección)
        self._orden_de, self._decidir, self._recordada, self._editando = None, True, False, False
        armar_estado(self, v, self.ANCHO)
        pie = QHBoxLayout()
        pie.setContentsMargins(10, 4, 10, 8)
        pie.addStretch(1)
        self.boton_ok = QPushButton("Aceptar", objectName="boton_primario")
        self.boton_ok.clicked.connect(self.aceptado)
        cancelar = QPushButton("Cancelar")
        cancelar.clicked.connect(self.cancelado)
        pie.addWidget(cancelar)
        pie.addWidget(self.boton_ok)                     # UX-6: Aceptar abajo a la derecha
        v.addLayout(pie)
        for w in self.findChildren(QAbstractButton):
            w.setFocusPolicy(Qt.NoFocus)
        for w in self.findChildren(QWidget):
            if w.focusPolicy() != Qt.NoFocus:
                w.installEventFilter(self)
        self.configurar(self.TIPO_INICIAL)

    def eventFilter(self, obj, e):
        """B-737: Tab desde el último campo vuelve al primero (y Mayús+Tab al revés): el foco no sale del panel."""
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            orden = [w for w in self.findChildren(QWidget) if w.focusPolicy() != Qt.NoFocus and w.isEnabled()
                     and w.isVisibleTo(self) and not isinstance(w.parent(), QComboBox)]
            orden.sort(key=lambda w: (w.mapTo(self, QPoint()).y(), w.mapTo(self, QPoint()).x()))    # como se ve
            atras = e.key() == Qt.Key_Backtab
            if orden and obj is orden[0 if atras else -1]:
                orden[-1 if atras else 0].setFocus(Qt.TabFocusReason)
                return True
        return super().eventFilter(obj, e)

    # ------------------------------------------------------------ armado
    def _fila(self, clave, texto, widget, ayuda, grupo):
        """Una fila de la grilla: etiqueta y widget; `grupo` dice con qué tipo de patrón se ve."""
        etiqueta = QLabel(texto, objectName="etiqueta_cmd")
        etiqueta.setToolTip(ayuda)
        widget.setToolTip(ayuda)
        fila = self.g.rowCount()
        self.g.addWidget(etiqueta, fila, 0)
        self.g.addWidget(widget, fila, 1)
        self.filas[clave] = (etiqueta, widget)
        if grupo in ("rectangular", "ambos"):
            self._rectangular.append(clave)
        if grupo in ("circular", "ambos"):
            self._circular.append(clave)
        return widget

    def _valor(self, clave, texto, ayuda, grupo, unidad="", invertir=None):
        """Fila con un campo de texto (con su unidad al lado) y, si `invertir`, un botón ⇄ que cambia el signo."""
        caja = QWidget()
        h = QHBoxLayout(caja)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(3)
        campo = _Campo()
        campo.setMinimumWidth(70)
        campo.textChanged.connect(self._emitir)
        campo.aceptar.connect(self.aceptado)
        campo.cancelar.connect(self.cancelado)
        h.addWidget(campo, 1)
        if unidad:
            rotulo = QLabel(unidad)
            h.addWidget(rotulo)
            if unidad == "mm":
                self._largos.append((campo, rotulo, ayuda))
        if invertir is not None:
            b = QToolButton(text="⇄")
            b.setToolTip("Invertir el sentido (cambia el signo del valor).")
            b.clicked.connect(lambda: self.invertir.emit(invertir))
            b.setFocusPolicy(Qt.NoFocus)
            h.addWidget(b)
        self.campos[clave] = campo
        self._fila(clave, texto, caja, ayuda, grupo)
        return campo

    def _combo(self, clave, texto, opciones, grupo):
        c = QComboBox()
        for dato, etiqueta, ayuda in opciones:
            c.addItem(etiqueta, dato)
            c.setItemData(c.count() - 1, ayuda, Qt.ToolTipRole)
        c.currentIndexChanged.connect(self._emitir)
        c.setFocusPolicy(Qt.NoFocus)
        self.combos[clave] = c
        self._fila(clave, texto, c, opciones[0][2], grupo)

    def _casilla(self, clave, texto, ayuda, grupo, marcada=False):
        c = QCheckBox(texto)
        c.setChecked(marcada)
        c.toggled.connect(self._emitir)
        c.setFocusPolicy(Qt.NoFocus)
        self.casillas[clave] = c
        self._fila(clave, "", c, ayuda, grupo)

    def _seleccion(self, clave, texto, ayuda, grupo):
        w = _FilaSeleccion(clave)
        w.activar.connect(lambda f: self.campo.emit(f.campo))
        w.limpiar.connect(lambda f: self.limpiar.emit(f.campo))
        self._fila(clave, texto, w, ayuda, grupo)
        return w

    def _armar(self):
        self.sel = {}
        self.sel["seleccion"] = self._seleccion("seleccion", "Objetos", "La geometría a repetir: clic en cada curva o "
                                                "una ventana de selección. Las copias quedan atadas al original.", "ambos")
        # ---- circular
        self.sel["centro"] = self._seleccion("centro", "Centro", "Punto alrededor del cual se reparten las copias: el "
                                             "origen, el centro de un círculo o arco, o cualquier punto del boceto.", "circular")
        self._valor("centro_x", "Centro X", "Coordenada X del centro (mm). Escribirla desata el centro de un punto.",
                    "circular", "mm")
        self._valor("centro_y", "Centro Y", "Coordenada Y del centro (mm).", "circular", "mm")
        self._combo("distribucion", "Distribución", DISTRIBUCIONES, "circular")
        self._valor("angulo_total", "Ángulo total", "Ángulo que recorren las copias. Negativo: sentido horario. La "
                    "cantidad incluye al original.", "circular", "°", invertir="angulo_total")
        self._valor("cantidad", "Cantidad", "Cantidad de ejemplares, contando el original (2 o más).", "circular")
        # ---- rectangular, dirección 1
        self.sel["dir1"] = self._seleccion("dir1", "Dirección 1", "Una línea del boceto que da la dirección (de su "
                                           "inicio a su fin). Sin línea se usa el ángulo de abajo.", "rectangular")
        self._valor("angulo1", "Ángulo 1", "Dirección de la fila 1, en grados desde el eje X del boceto.", "rectangular", "°")
        self._combo("modo", "Distribución", MODOS, "rectangular")
        self._valor("cantidad1", "Cantidad 1", "Ejemplares en la dirección 1, contando el original.", "rectangular")
        self._valor("distancia1", "Extensión total 1", "Total (extensión) o por paso (espaciado). Negativa: sentido contrario.",
                    "rectangular", "mm", invertir="distancia1")
        self._casilla("simetrico1", "Simétrico", "Reparte las copias a los dos lados del original.", "rectangular")
        self._casilla("dos", "Dirección 2", "Agrega una segunda dirección (filas y columnas).", "rectangular")
        # ---- rectangular, dirección 2
        self.sel["dir2"] = self._seleccion("dir2", "Dirección 2", "Una línea del boceto que da la dirección 2. Sin "
                                           "línea se usa el ángulo de abajo (no tiene que ser perpendicular).", "rectangular")
        self._valor("angulo2", "Ángulo 2", "Dirección 2, en grados desde el eje X del boceto.", "rectangular", "°")
        self._valor("cantidad2", "Cantidad 2", "Ejemplares en la dirección 2, contando el original.", "rectangular")
        self._valor("distancia2", "Extensión total 2", "Total (extensión) o por paso (espaciado). Negativa: sentido contrario.",
                    "rectangular", "mm", invertir="distancia2")
        self._casilla("simetrico2", "Simétrico", "Reparte las copias de la dirección 2 a los dos lados del original.",
                      "rectangular")
        self._casilla("suprimir", "Suprimir", "Marcada: una casilla en cada copia del dibujo para excluirla. Desmarcada: "
                      "se quitan las casillas y entran todas las copias (las excluidas se recuerdan).", "ambos", True)
        self.casilla_previa = QCheckBox()
        self.casilla_previa.setChecked(True)
        self.casilla_previa.setToolTip("Muestra las copias antes de aceptar. Clic en una copia del dibujo para excluirla.")
        self.casilla_previa.toggled.connect(self.previa)
        self.casilla_previa.setFocusPolicy(Qt.NoFocus)
        self._fila("previa", "Vista previa", self.casilla_previa, self.casilla_previa.toolTip(), "ambos")

    # ------------------------------------------------------------ valores
    @property
    def lista_campos(self):
        """Los `QLineEdit` en el orden que usan las asas (`asas_patron`)."""
        return [self.campos[k] for k in ("cantidad1", "distancia1", "cantidad2", "distancia2", "cantidad",
                                         "angulo_total", "angulo1", "angulo2")]

    def textos(self):
        d = {k: c.text() for k, c in self.campos.items()}
        d.update({k: c.currentData() for k, c in self.combos.items()})
        d.update({k: c.isChecked() for k, c in self.casillas.items()})
        return d

    def _emitir(self, *_):
        if not self._quieto:
            self.cambio.emit(self.textos())

    def usar_medidas(self, evaluar):
        """H29: los campos de largo muestran y leen en la unidad del documento."""
        for campo, _rotulo, _ayuda in self._largos:
            campo.evaluar = evaluar

    def _rotular(self):
        u = formato.sufijo()
        for campo, rotulo, ayuda in self._largos:
            rotulo.setText(u)
            for w in (rotulo.parentWidget(), campo):
                w.setToolTip(ayuda.replace("(mm)", f"({u})"))

    def poner(self, valores):
        """Fija campos, combos y casillas sin emitir (el controlador ya lo sabe). Un campo con el mismo texto no se toca."""
        self._rotular()
        self._quieto = True
        try:
            for k, t in valores.items():
                if k in self.campos and self.campos[k].text() != t:
                    self.campos[k].setText(t)
                elif k in self.combos:
                    self.combos[k].setCurrentIndex(max(0, self.combos[k].findData(t)))
                elif k in self.casillas:
                    self.casillas[k].setChecked(bool(t))
        finally:
            self._quieto = False

    # ------------------------------------------------------------ «Más opciones»
    def usar_preferencias(self, prefs):
        """UX-16: en modo experto la sección queda como la dejó la persona."""
        self._recordada = recordar_en_experto(self.mas, prefs, f"boceto_{type(self).__name__}")
        self.mas.plegada.connect(lambda abierta: setattr(self, "_recordada", abierta))    # lo que se deja, vale al reabrir

    def hideEvent(self, e):
        super().hideEvent(e)
        if not e.spontaneous():          # minimizar la ventana no cuenta como cerrar la tarjeta
            self._decidir = True

    def _ordenar(self):
        """Lo de uso común arriba y lo demás bajo «Más opciones»; cambia con la herramienta."""
        if self._orden_de == self.tipo:
            return
        self._orden_de, self._decidir = self.tipo, True
        extra = self.MAS[self.tipo]
        for w in (self.mas, *(w for par in self.filas.values() for w in par)):
            self.g.removeWidget(w)
        claves = sorted(self.filas, key=lambda k: k in extra)        # orden estable: cada grupo como se armó
        fila, previo = 0, None
        for clave in claves:
            if clave == next(k for k in claves if k in extra):
                self.g.addWidget(self.mas, fila, 0, 1, 2)
                fila += 1
            for columna, w in enumerate(self.filas[clave]):
                self.g.addWidget(w, fila, columna)
            fila += 1
            campo = self.campos.get(clave)
            if campo is not None:
                if previo is not None:
                    QWidget.setTabOrder(previo, campo)
                previo = campo

    def _ver(self, clave, visible):
        self._quiere[clave] = visible
        for w in self.filas[clave]:
            w.setVisible(visible and (clave not in self.MAS[self.tipo] or self.mas.abierta))

    def _plegar_mas(self, _abierta=None):
        for clave, visible in list(self._quiere.items()):
            self._ver(clave, visible)
        self.ajustar()
        if hasattr(self.parentWidget(), "reubicar"):
            self.parentWidget().reubicar()

    def _revisar_mas(self, e):
        """Al abrir la tarjeta, la sección se abre sola si trae algo distinto de fábrica; cerrada, lo resume. Un valor
        mal escrito nunca queda escondido."""
        fabrica = self.FABRICA[e["tipo"]]
        valores = dict(e["campos"], previa=e["previa"])
        extra = self.MAS[e["tipo"]]
        cambiadas = [k for k in extra if k not in self.ESPEJO and self._quiere.get(k) and k in valores
                     and valores[k] != fabrica.get(k, valores[k])]
        abrir = None
        if self._decidir or e.get("editando", False) != self._editando:      # al editar llegan los valores de lo hecho
            self._editando = e.get("editando", False)
            self._decidir = True
        if self._decidir:
            self._decidir, abrir = False, bool(cambiadas) or self._recordada
        if any(k in e["malos"] for k in extra):
            abrir = True
        if abrir is not None and abrir != self.mas.abierta:
            with QSignalBlocker(self.mas):        # se abre sola: no es lo que la persona eligió recordar
                self.mas.boton.setChecked(abrir)
            self._plegar_mas()
        self.mas.set_resumen(", ".join(self._resumen(k, valores[k]) for k in cambiadas))

    def _resumen(self, clave, valor):
        etiqueta, widget = self.filas[clave]
        nombre = etiqueta.text() or widget.text()
        if isinstance(valor, bool):
            return nombre if valor else f"Sin {nombre.lower()}"
        return f"{nombre}: {self.combos[clave].currentText() if clave in self.combos else self.campos[clave].text()}"

    # ------------------------------------------------------------ estado
    def configurar(self, tipo, editando=False):
        """Muestra las filas del patrón `tipo`; el título cambia al editar uno ya hecho."""
        self._poner_ayuda(tipo, AYUDAS[tipo])
        self.tipo = tipo
        self.titulo.setText(("EDITAR " if editando else "") + TITULOS[tipo])
        self.icono.setPixmap(icono("patron_rectangular" if tipo == "rectangular" else "patron_circular").pixmap(18, 18))
        visibles = set(self._rectangular if tipo == "rectangular" else self._circular)
        self._ordenar()
        for clave in self.filas:
            self._ver(clave, clave in visibles)
        self.ajustar()

    def _poner_ayuda(self, tipo, texto):
        self.ayuda.setText(texto)
        if tipo != self.tipo:                # otra herramienta: la ayuda arranca cerrada
            self.b_ayuda.setChecked(False)

    def mostrar(self, e):
        """Pinta el estado del controlador: conteos de cada selección, campo activo, qué se ve y qué falta."""
        self.configurar(e["tipo"], e["editando"])
        for clave, fila in self.sel.items():
            fila.set_estado(e["conteos"].get(clave, 0), e["campo"] == clave)
            if e["etiquetas"].get(clave):
                fila.boton.setText(e["etiquetas"][clave])
        self.poner({"suprimir": True, **e["campos"]})        # uno nuevo no hereda la casilla desmarcada, ahora escondida
        paso = e["campos"].get("modo") == "espaciado"          # la etiqueta dice qué mide el valor (como en los paneles de comando)
        for n in ("1", "2"):
            self.filas["distancia" + n][0].setText(("Separación " if paso else "Extensión total ") + n)
        dos = bool(e["campos"].get("dos")) or e["tipo"] == "circular"
        for clave in ("dir2", "angulo2", "cantidad2", "distancia2", "simetrico2"):
            self._ver(clave, e["tipo"] == "rectangular" and dos)
        for clave in ("angulo1", "angulo2"):
            self.campos[clave].setEnabled(not e["conteos"]["dir" + clave[-1]])
        self.campos["angulo_total"].setEnabled(e["campos"].get("distribucion") != "completo")
        for clave, c in self.campos.items():
            c.setStyleSheet(estilo_mal() if clave in e["malos"] else "")
        self._revisar_mas(e)
        antes = self.size()
        self.boton_ok.setEnabled(e["valido"])
        self.boton_ok.setText("Aceptar")
        poner_estado(self, e["guia"], e["error"])
        self.casilla_previa.blockSignals(True)
        self.casilla_previa.setChecked(e["previa"])
        self.casilla_previa.blockSignals(False)
        self.ajustar()
        if self.size() != antes and hasattr(self.parentWidget(), "reubicar"):
            self.parentWidget().reubicar()               # un mensaje nuevo agranda el panel: que no lo tape la barra de vista

    def ajustar(self):
        """Tamaño del panel: lo que piden sus filas, y si no entra en la vista el cuerpo se desplaza (ventanas chicas)."""
        sin_cortar(self.sel.values())
        self.cuerpo.adjustSize()
        self.setFixedWidth(max(self.ANCHO, self.cuerpo.minimumSizeHint().width() + 2))
        self.scroll.setFixedHeight(self.cuerpo.sizeHint().height() + 2)
        self.layout().activate()
        self.adjustSize()
        padre = self.parentWidget()
        exceso = self.height() - (padre.height() - 100) if padre is not None else 0     # 100: barra de vista y márgenes
        if exceso > 0:
            self.scroll.setFixedHeight(max(110, self.scroll.height() - exceso))
            self.layout().activate()
            self.adjustSize()
