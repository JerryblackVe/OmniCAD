# -*- coding: utf-8 -*-
"""
Diálogos de creación/edición de operaciones y de parámetros.

Cada diálogo arma el "objeto de entrada" de la operación (patrón createInput → add de Fusion,
informe_analisis.md §5): los campos numéricos son EXPRESIONES con unidades que se validan en vivo.
Para editar un paso existente se usa el estado del modelo ANTERIOR a ese paso, como hace Fusion
al editar una feature del timeline.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QRadioButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)
from .formulario import NumeroDecimal     # B-202: acepta «0.25» y «0,25»
from ..io_archivos import proyecto
from ..timeline.operaciones import OPERACIONES_CUERPO, OpPrimitiva
from ..timeline.parametros import ANGULO, ESCALAR, LONGITUD, ErrorExpresion
from . import formato, temas
from .iconos import icono

ETIQUETAS_CAMPO = {"ancho": "Ancho (X)", "largo": "Largo (Y)", "alto": "Alto (Z)", "radio": "Radio",
                   "radio_mayor": "Radio mayor", "radio_menor": "Radio menor", "x": "Posición X",
                   "y": "Posición Y", "z": "Posición Z"}


class CampoExpresion(QLineEdit):
    """Campo de texto que evalúa la expresión en vivo y se pone rojo si no es válida."""
    valido_cambio = Signal(bool)

    def __init__(self, texto, tabla, tipo=LONGITUD, parent=None):
        super().__init__(str(texto), parent)
        self.tabla, self.tipo = tabla, tipo
        self.textChanged.connect(self._validar)
        self._validar()

    def _validar(self):
        try:
            v = self.tabla.evaluar(self.text(), self.tipo)
            self.setToolTip(formato.tooltip_valor(v, self.tipo == ANGULO, self.tipo == ESCALAR))
            self.setStyleSheet("")
            self.valido = True
        except ErrorExpresion as e:
            self.setToolTip(str(e))
            self.setStyleSheet(f"background: {temas.color('campo_error')};")
            self.valido = False
        self.valido_cambio.emit(self.valido)


def _combo(opciones, actual=None):
    c = QComboBox()
    for clave, texto in opciones.items():
        c.addItem(texto, clave)
    if actual is not None:
        i = c.findData(actual)
        if i >= 0:
            c.setCurrentIndex(i)
    return c


def _combo_cuerpos(estado, actual="", vacio="Automático"):
    c = QComboBox()
    if vacio is not None:
        c.addItem(vacio, "")
    for cuerpo in estado.cuerpos.values():
        c.addItem(cuerpo.nombre, cuerpo.id)
    _seleccionar_o_conservar(c, actual)
    return c


def _seleccionar_o_conservar(combo, actual):
    """Selecciona `actual`. Si ya no existe (paso con error o retrocedido), lo agrega marcado como
    no disponible en vez de cambiar en silencio a otra opción."""
    if not actual:
        return
    i = combo.findData(actual)
    if i < 0:
        combo.addItem(f"⚠ {actual} (no disponible)", actual)
        i = combo.count() - 1
    combo.setCurrentIndex(i)


class _DialogoBase(QDialog):
    def __init__(self, titulo, parent=None):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setWindowIcon(icono({etiqueta: forma for forma, etiqueta in OpPrimitiva.ETIQUETAS.items()}.get(titulo, "cuerpo")))
        self.setMinimumWidth(420)
        self.form = QFormLayout()
        self.botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.botones.button(QDialogButtonBox.Ok).setText("Aceptar")
        self.botones.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.botones.accepted.connect(self._aceptar)
        self.botones.rejected.connect(self.reject)
        self.lay = QVBoxLayout(self)
        self.lay.addLayout(self.form)
        self.lay.addWidget(self.botones)
        self.campos = []

    def campo(self, etiqueta, texto, tabla, tipo=LONGITUD):
        c = CampoExpresion(texto, tabla, tipo)
        self.campos.append(c)
        self.form.addRow(etiqueta, c)
        c.valido_cambio.connect(self._actualizar_aceptar)
        self._actualizar_aceptar()
        return c

    def _actualizar_aceptar(self, *_):
        self.botones.button(QDialogButtonBox.Ok).setEnabled(all(c.valido for c in self.campos))

    def _aceptar(self):
        if any(not c.valido for c in self.campos):
            QMessageBox.warning(self, "Expresión inválida", "Hay campos con expresiones inválidas (en rojo).")
            return
        self.accept()


class DialogoRejilla(QDialog):
    """Parámetros de rejilla (Rejilla y forzados): adaptativa o fija con espaciado y subdivisiones."""

    def __init__(self, fija=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Parámetros de rejilla")
        self.setWindowIcon(icono("rejilla"))
        self.adaptativa = QRadioButton("Adaptativa (cambia con el zoom)")
        self.fija = QRadioButton("Fija")
        self.espaciado = NumeroDecimal(decimals=3, minimum=0.001, maximum=100000.0, suffix=" mm")
        self.subdivisiones = NumeroDecimal(decimals=0, minimum=1, maximum=1000)     # P-203: avisa el máximo como el espaciado
        mayor, sub = fija if fija else (10.0, 5)
        self.espaciado.setValue(mayor)
        self.subdivisiones.setValue(sub)
        (self.fija if fija else self.adaptativa).setChecked(True)
        form = QFormLayout()
        form.addRow(self.adaptativa)
        form.addRow(self.fija)
        form.addRow("Espaciado de la rejilla mayor", self.espaciado)
        form.addRow("Subdivisiones de la rejilla menor", self.subdivisiones)
        self.aviso = QLabel()           # P-203 (B-728): el campo rechaza el dígito de más; acá se dice por qué
        self.aviso.hide()
        form.addRow(self.aviso)
        for campo, unidad in ((self.espaciado, " mm"), (self.subdivisiones, "")):
            campo.excedido.connect(lambda m, u=unidad: (self.aviso.setText(f"⚠ Máximo {m:g}{u}"), self.aviso.show()))
        self.fija.toggled.connect(self._activar)    # P-203: con Adaptativa el paso lo da el zoom: los campos no valen
        self._activar(self.fija.isChecked())
        aceptar, cancelar = QPushButton("Aceptar"), QPushButton("Cancelar")
        aceptar.setDefault(True)
        aceptar.clicked.connect(self.accept)
        cancelar.clicked.connect(self.reject)
        botones = QHBoxLayout()         # UX-6: Cancelar a la izquierda, Aceptar abajo a la derecha
        botones.addStretch(1)
        botones.addWidget(cancelar)
        botones.addWidget(aceptar)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addLayout(botones)

    def _activar(self, fija):
        self.espaciado.setEnabled(fija)
        self.subdivisiones.setEnabled(fija)

    def valor(self):
        return (self.espaciado.value(), int(self.subdivisiones.value())) if self.fija.isChecked() else None


class DialogoIncrementos(QDialog):
    """Rejilla y forzados › Definir incrementos (Fusion «Set Increments», P-202): el salto lineal y el angular que usa
    «Desplazamiento incremental» al arrastrar las asas de los comandos."""

    def __init__(self, lineal=5.0, angular=5.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Definir incrementos")
        self.setWindowIcon(icono("rejilla"))
        self.lineal = NumeroDecimal(decimals=3, minimum=0.001, maximum=10000.0, suffix=" mm")
        self.angular = NumeroDecimal(decimals=2, minimum=0.01, maximum=360.0, suffix=" °")
        self.lineal.setValue(lineal)
        self.angular.setValue(angular)
        self.lineal.setToolTip("Cuánto avanza una flecha en cada salto.")
        self.angular.setToolTip("Cuánto gira un anillo en cada salto.")
        form = QFormLayout()
        form.addRow("Incremento lineal", self.lineal)
        form.addRow("Incremento angular", self.angular)
        self.aviso = QLabel()           # B-728: el campo rechaza el dígito de más; acá se dice por qué
        self.aviso.hide()
        form.addRow(self.aviso)
        for campo, unidad in ((self.lineal, "mm"), (self.angular, "°")):
            campo.excedido.connect(lambda m, u=unidad: (self.aviso.setText(f"⚠ Máximo {m:g} {u}"), self.aviso.show()))
        aceptar, cancelar = QPushButton("Aceptar"), QPushButton("Cancelar")
        aceptar.setDefault(True)
        aceptar.clicked.connect(self.accept)
        cancelar.clicked.connect(self.reject)
        botones = QHBoxLayout()         # UX-6: Cancelar a la izquierda, Aceptar abajo a la derecha
        botones.addStretch(1)
        botones.addWidget(cancelar)
        botones.addWidget(aceptar)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addLayout(botones)

    def valor(self):
        return (self.lineal.value(), self.angular.value())


class DialogoPrimitiva(_DialogoBase):
    """Diálogo VIEJO de las primitivas (X/Y/Z y radio escritos a mano). La interfaz ya no lo abre: la cinta y el
    timeline usan los comandos con panel de `comandos/primitivas.py`. Se conserva para scripts y pruebas viejas."""

    def __init__(self, doc, forma="caja", op=None, parent=None):
        forma = op.p["forma"] if op else forma
        super().__init__(OpPrimitiva.ETIQUETAS[forma], parent)
        self.doc, self.op, self.forma = doc, op, forma
        estado = doc.estado_en(doc.indice(op.id)) if op else doc.estado_final
        p = op.p if op else OpPrimitiva.PARAMS
        self.valores = {}
        for clave in OpPrimitiva.CAMPOS[forma] + ["x", "y", "z"]:
            self.valores[clave] = self.campo(ETIQUETAS_CAMPO[clave], p[clave], doc.parametros)
        self.operacion = _combo(OPERACIONES_CUERPO, p["operacion"])
        self.form.addRow("Operación", self.operacion)
        self.objetivo = _combo_cuerpos(estado, p.get("objetivo", ""))
        self.form.addRow("Cuerpo objetivo", self.objetivo)
        nota = {"caja": "La posición es la esquina mínima.", "cilindro": "La posición es el centro de la base (eje Z).",
                "esfera": "La posición es el centro.", "toroide": "La posición es el centro (eje Z)."}[forma]
        self.caja_centrada = bool(op and op.p.get("caja_centrada"))      # cajas creadas con create_box
        if forma == "caja" and self.caja_centrada:
            nota = "La posición es el centro de la base."
        self.form.addRow("", QLabel(nota))

    def crear_operacion(self):
        params = {k: c.text().strip() for k, c in self.valores.items()}
        params.update(forma=self.forma, operacion=self.operacion.currentData(), objetivo=self.objetivo.currentData() or "",
                      caja_centrada=self.caja_centrada)
        if self.op:
            return OpPrimitiva(self.op.id, self.op.nombre, self.op.suprimida, **params)
        return OpPrimitiva(self.doc.nuevo_id(), **params)


class DialogoRecuperados(QDialog):
    """«Documentos recuperados» al arrancar (pendiente 21, como el de Fusion 360): tabla con el nombre
    del archivo, la fecha de recuperación y la carpeta de cada copia de autoguardado, y los botones
    Abrir, Suprimir y Cerrar. Suprimir borra SOLO la copia de autoguardado, nunca el proyecto guardado.
    Tras exec(), ``resultado`` es la fila elegida con Abrir (None si cerró); las suprimidas ya se
    borraron de disco."""

    def __init__(self, filas, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Documentos recuperados")
        self.setWindowIcon(icono("archivo"))
        self.setModal(True)
        self.resultado = None
        self._filas = list(filas)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Se encontraron copias de autoguardado con cambios que no se llegaron a guardar."))
        self.tabla = QTableWidget(len(self._filas), 3)
        self.tabla.setHorizontalHeaderLabels(["Archivo", "Fecha de recuperación", "Carpeta"])
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        for i, fila in enumerate(self._filas):
            for c, valor in enumerate((fila["name"], fila["date"], fila["folder"])):
                self.tabla.setItem(i, c, QTableWidgetItem(valor))
                self.tabla.item(i, c).setToolTip(valor)
        # B-2108: la última columna se quedaba con lo que sobraba («C:…»); el diálogo abre a la medida de la tabla
        self.tabla.setTextElideMode(Qt.ElideMiddle)
        ancho = sum(max(self.tabla.sizeHintForColumn(c), self.tabla.horizontalHeader().sectionSizeHint(c)) for c in range(3))
        self.resize(max(640, min(ancho + 80, 1000)), 360)
        self.tabla.selectRow(0)
        v.addWidget(self.tabla, 1)
        nota = QLabel("Para acceder más tarde, seleccione Archivo › Recuperar documentos.")
        nota.setWordWrap(True)
        v.addWidget(nota)
        botones = QHBoxLayout()
        self.b_abrir = QPushButton("Abrir")
        self.b_abrir.setDefault(True)
        self.b_suprimir = QPushButton("Suprimir")
        b_cerrar = QPushButton("Cerrar")
        botones.addStretch(1)
        botones.addWidget(self.b_abrir)
        botones.addWidget(self.b_suprimir)
        botones.addWidget(b_cerrar)
        v.addLayout(botones)
        self.b_abrir.clicked.connect(self._abrir)
        self.b_suprimir.clicked.connect(self._suprimir)
        b_cerrar.clicked.connect(self.reject)
        self.tabla.itemDoubleClicked.connect(lambda _item: self._abrir())

    def _seleccion(self):
        fila = self.tabla.currentRow()
        return self._filas[fila] if 0 <= fila < len(self._filas) else None

    def _abrir(self):
        fila = self._seleccion()
        if fila is not None:
            self.resultado = fila
            self.accept()

    def _suprimir(self):
        """Borra la copia de autoguardado elegida (solo la copia) y la saca de la tabla."""
        fila = self._seleccion()
        if fila is None:
            return
        try:
            proyecto.suprimir_copia(fila["backup"])
        except (proyecto.ErrorProyecto, OSError) as e:
            QMessageBox.critical(self, "No se pudo suprimir", str(e))
            return
        indice = self._filas.index(fila)
        self._filas.remove(fila)
        self.tabla.removeRow(indice)
        if not self._filas:
            self.reject()                  # no queda nada por recuperar: el diálogo se cierra solo
