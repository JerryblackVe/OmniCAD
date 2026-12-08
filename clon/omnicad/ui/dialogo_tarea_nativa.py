"""Tarjeta «Correr tarea» de un plugin nativo (P-268): elegir la tarea, los cuerpos y sus valores, ver el avance,
cancelar y aplicar o exportar el resultado. Usa `sdk_tareas_nativas`, lo mismo que el MCP, el Asistente y la CLI.
Nada pesado corre en el hilo de la ventana: la copia de los cuerpos y el motor van aparte y un reloj mira el estado."""
import logging
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QGridLayout, QLabel,
                               QListWidget, QListWidgetItem, QProgressBar, QPushButton, QSpinBox, QVBoxLayout)

from .. import sdk_gestor_nativo as gestor
from .. import sdk_tareas_nativas as tareas
from .dialogo_plugins import _decir, _motivo, _pie
from .formulario import ANCHO_ETIQUETA, Seccion

_LOG = logging.getLogger(__name__)
PAUSA_MS = 100           # cada cuánto se mira el trabajo
VISIBLES = 5             # campos a la vista (UX); el resto en «Más opciones»


class _Decimal(QDoubleSpinBox):
    """Hasta 4 decimales, pero muestra solo los que hacen falta: «2», no «2,0000»."""

    def textFromValue(self, valor):
        texto = self.locale().toString(valor, "f", self.decimals()).replace(self.locale().groupSeparator(), "")
        coma = self.locale().decimalPoint()
        return texto.rstrip("0").rstrip(coma) if coma in texto else texto


def _control(arg):
    tipo = arg["type"]
    if tipo == "bool":
        control = QCheckBox()
        control.setChecked(arg["default"])
    elif tipo == "choice":
        control = QComboBox()
        control.addItems(arg["options"])
        control.setCurrentText(arg["default"])
    else:
        control = QSpinBox() if tipo == "int" else _Decimal(decimals=4)
        tope = 2 ** 31 - 1          # QSpinBox es de 32 bits
        control.setRange(max(arg.get("min", -tope), -tope), min(arg.get("max", tope), tope))
        control.setValue(arg["default"])
    control.setToolTip(arg.get("help") or arg["label"])
    return control


def _valor(control):
    if isinstance(control, QCheckBox):
        return control.isChecked()
    if isinstance(control, QComboBox):
        return control.currentText()
    return control.value()


SIN_PREVIA = "Previa no disponible: el motor corre fuera de OmniCAD"


class DialogoTareaNativa(QDialog):
    """Una tarjeta para una tarea: Correr → barra de avance (Cancelar la corta) → Aplicar o Exportar…"""

    def __init__(self, nombre, doc, parent=None):
        super().__init__(parent)
        self.nombre, self.doc, self.trabajo, self._lanzando = nombre, doc, None, None
        self.setWindowTitle(f"Correr tarea de {nombre}")
        self.setObjectName("dlg_tarea_nativa")
        self.ensurePolished()     # como la lista de plugins: un error de 60 letras entra en un renglón (UX-9)
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 60)
        manifiesto = gestor.instalados()[nombre]["manifest"]
        self.tareas = manifiesto.get("tasks", {})
        self.puede_aplicar = "aplicar_resultados" in manifiesto["permissions"]
        layout = QVBoxLayout(self)
        self.grilla = QGridLayout()
        self.grilla.setColumnStretch(1, 1)
        layout.addLayout(self.grilla)
        self.tarea = QComboBox(toolTip="Qué hace el plugin")
        for clave, tarea in self.tareas.items():
            self.tarea.addItem(tarea["title"], clave)
        self.cuerpos = QListWidget(toolTip="Los cuerpos que recibe el motor (una copia: el diseño no cambia)")
        self.cuerpos.setMaximumHeight(self.fontMetrics().lineSpacing() * 5)
        for cuerpo in doc.estado_final.cuerpos.values():
            item = QListWidgetItem(doc.propiedad(cuerpo.id, "nombre") or cuerpo.nombre)
            item.setData(Qt.UserRole, cuerpo.id)
            item.setCheckState(Qt.Checked if len(doc.estado_final.cuerpos) == 1 else Qt.Unchecked)
            self.cuerpos.addItem(item)
        self.mas = Seccion("Más opciones")
        layout.addWidget(self.mas)
        self.avance = QProgressBar(textVisible=False, toolTip="Avance de la tarea")
        self.avance.hide()
        layout.addWidget(self.avance)
        self.estado = QLabel(wordWrap=True)
        layout.addWidget(self.estado)
        _pie(self, layout, "El motor corre fuera de OmniCAD con topes de tiempo, memoria y disco, sobre una copia de "
             "los cuerpos. Al terminar, Aplicar suma el resultado como un paso nuevo que se deshace.", self._aceptar)
        self.boton_ok.setText("Correr")
        self.exportar = QPushButton("Exportar…", toolTip="Guardar el resultado como .step o .stl")
        self.exportar.setAutoDefault(False)
        self.exportar.clicked.connect(self._exportar)
        self.exportar.setEnabled(False)
        fila = layout.itemAt(layout.count() - 1).layout()
        fila.insertWidget(fila.indexOf(self.boton_cancelar), self.exportar)   # el pie de _pie es la última fila
        self.reloj = QTimer(self, interval=PAUSA_MS, timeout=self._mirar)
        self.tarea.currentIndexChanged.connect(self._armar)
        self._armar()
        if not gestor.disponible():
            self.boton_ok.setEnabled(False)
            _decir(self.estado, gestor.NO_DISPONIBLE, True)
        else:     # UX-8: el resultado se ve recién al aplicar (un paso que se deshace)
            _decir(self.estado, SIN_PREVIA)

    # ---------------------------------------------------------------- armar los campos de la tarea elegida
    def _armar(self, *_):
        for grilla in (self.grilla, self.mas.grilla):
            while grilla.count():
                widget = grilla.takeAt(0).widget()
                if widget is not None and widget not in (self.tarea, self.cuerpos):
                    widget.deleteLater()
        tarea = self.tareas[self.tarea.currentData()]
        filas = [("Tarea", self.tarea)] + ([("Cuerpos", self.cuerpos)] if tarea["input"] else [])
        self.cuerpos.setVisible(bool(tarea["input"]))
        self.controles = {}
        for clave, arg in tarea.get("args", {}).items():
            self.controles[clave] = _control(arg)
            self.controles[clave].setObjectName(f"arg_{clave}")
            filas.append((arg["label"], self.controles[clave]))
        for i, (etiqueta, control) in enumerate(filas):
            grilla, fila = (self.grilla, i) if i < VISIBLES else (self.mas.grilla, i - VISIBLES)
            rotulo = QLabel(etiqueta, objectName="etiqueta_cmd", wordWrap=True)
            rotulo.setFixedWidth(ANCHO_ETIQUETA)
            grilla.addWidget(rotulo, fila, 0)
            grilla.addWidget(control, fila, 1)
        self.mas.setVisible(len(filas) > VISIBLES)

    def _elegidos(self):
        items = (self.cuerpos.item(i) for i in range(self.cuerpos.count()))
        return [self.doc.estado_final.cuerpos[it.data(Qt.UserRole)] for it in items if it.checkState() == Qt.Checked]

    # ---------------------------------------------------------------- correr, mirar, aplicar
    def _aceptar(self):
        if self.trabajo is not None and self.trabajo.estado == "listo":
            return self._aplicar()
        tarea_id = self.tarea.currentData()
        cuerpos = self._elegidos() if self.tareas[tarea_id]["input"] else None
        valores = {clave: _valor(c) for clave, c in self.controles.items()}
        self._lanzando = {}

        def lanzar():      # la copia de los cuerpos puede tardar: fuera del hilo de la ventana
            try:
                self._lanzando["trabajo"] = tareas.iniciar(self.nombre, tarea_id, valores, cuerpos)
            except Exception as exc:    # cualquier falla vuelve a la tarjeta: si no, queda trabada esperando
                if not isinstance(exc, (ValueError, PermissionError, OSError)):
                    _LOG.exception("No se pudo lanzar la tarea del plugin")
                self._lanzando["error"] = exc
        threading.Thread(target=lanzar, daemon=True, name="tarea-nativa-lanzar").start()
        self._ocupado(True)
        _decir(self.estado, "Preparando la copia de los cuerpos…")
        self.reloj.start()

    def _ocupado(self, si):
        for widget in (self.tarea, self.cuerpos, self.mas, self.boton_ok, self.exportar,
                       *self.controles.values()):
            widget.setEnabled(not si)
        self.avance.setVisible(si)
        self.boton_cancelar.setToolTip("Cortar la tarea (Esc)" if si else "Cancelar (Esc)")

    def _mirar(self):
        if self.trabajo is None:
            if "error" in self._lanzando:
                self.reloj.stop()
                self._ocupado(False)
                _decir(self.estado, _motivo(self._lanzando["error"]), True)
            elif "trabajo" in self._lanzando:
                self.trabajo = self._lanzando["trabajo"]
            return
        t = self.trabajo
        if t.estado in tareas.ACTIVOS:
            avance = t.progreso
            self.avance.setRange(0, 0 if avance is None else 100)     # sin avance del motor: barra «ocupada»
            if avance is not None:
                self.avance.setValue(round(100 * avance))
            _decir(self.estado, "Revisando el resultado…" if t.estado == "revisando" else t.mensaje or "Corriendo…")
            return
        self.reloj.stop()
        self._ocupado(False)
        if t.estado != "listo":
            self.trabajo = None
            if t.estado == "cancelado":
                _decir(self.estado, "Tarea cancelada")
            else:
                _decir(self.estado, f"La tarea terminó: {t.estado}" + (f" ({t.mensaje})" if t.mensaje else ""), True)
            return
        if t.resultado is None:
            _decir(self.estado, "Listo: la tarea no devuelve un resultado")
            self.trabajo = None
            return
        self.exportar.setEnabled(True)
        self.boton_ok.setText("Aplicar")
        self.boton_ok.setEnabled(self.puede_aplicar)
        self.boton_ok.setToolTip("Sumar el resultado como un paso nuevo (Enter)" if self.puede_aplicar else
                                 "No disponible: el plugin no pide permiso para cambiar el diseño")
        _decir(self.estado, "Listo. Aplicalo o exportalo.")

    def _aplicar(self):
        try:
            tareas.aplicar_trabajo(self.doc, self.trabajo.id)
        except Exception as exc:        # un slot de Qt no deja escapar errores: se dicen en la tarjeta
            _LOG.exception("No se pudo aplicar el resultado del plugin")
            _decir(self.estado, f"No se pudo aplicar: {_motivo(exc)}", True)
            return
        self.accept()

    def _exportar(self):
        malla = self.trabajo.resultado is not None and isinstance(self.trabajo.resultado, tareas.ml.Malla)
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar resultado", "",
                                              "Malla (*.stl)" if malla else "STEP (*.step *.stp)")
        if not ruta:
            return
        try:
            tareas.exportar_resultado(self.trabajo.id, ruta)
        except (OSError, ValueError, RuntimeError) as exc:
            _LOG.exception("No se pudo exportar el resultado del plugin")
            _decir(self.estado, f"No se pudo exportar: {_motivo(exc)}", True)
            return
        _decir(self.estado, "Exportado")

    def reject(self):
        """Cancelar con la tarea corriendo la corta (motor, hijos y carpeta) y deja la tarjeta abierta."""
        if self.trabajo is not None and self.trabajo.estado in tareas.ACTIVOS:
            tareas.cancelar(self.trabajo.id)
            _decir(self.estado, "Cancelando…")
            return
        if self._lanzando is not None and not self._lanzando and self.reloj.isActive():
            return      # todavía copiando los cuerpos: el reloj lo atiende apenas haya trabajo
        self.reloj.stop()
        super().reject()
