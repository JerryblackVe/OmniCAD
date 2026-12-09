"""P-282: grilla y resultados de optimización, sin trabajo pesado en Qt."""
import json
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QLineEdit,
                               QProgressBar, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .. import sdk_barrido_nativo as barrido
from .. import sdk_optimizacion_nativa as optimizacion
from .. import sdk_puertos_nativos as puertos
from .dialogo_plugins import _decir, _motivo, _pie
from .formulario import Seccion


class DialogoOptimizacionNativa(QDialog):
    def __init__(self, job, tarea, parent=None):
        super().__init__(parent)
        self.job, self.informe = job, None
        self._buzon = None
        self._corte = threading.Event()
        self._id = None
        self._terminado = False
        self.setWindowTitle("Optimizar tarea")
        self.setObjectName("dlg_optimizacion_nativa")
        self.ensurePolished()
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 70)     # con 4 columnas, «Estado» y «Valor» quedaban fuera de vista
        layout = QVBoxLayout(self)
        rotulo = QLabel(f"Trabajo base: {job}")
        rotulo.setTextFormat(Qt.PlainText)
        layout.addWidget(rotulo)
        formulario = QFormLayout()
        layout.addLayout(formulario)
        argumentos = tarea.get("args", {})
        primero = next(iter(argumentos), None)
        inicial = {primero: [argumentos[primero]["default"]]} if primero else {}
        self.grilla = QLineEdit(json.dumps(inicial, ensure_ascii=False))
        self.grilla.setToolTip("Objeto JSON: un argumento por clave y una lista de valores")
        self.puerto = QComboBox()
        for nombre, puerto in puertos.puertos(tarea)[1].items():
            if puerto["format"] == "json":
                self.puerto.addItem(puerto["label"], nombre)
        self.medida = QLineEdit(placeholderText="error")
        self.medida.setToolTip("Clave numérica del primer nivel del JSON de salida")
        self.direccion = QComboBox()
        self.direccion.addItem("Minimizar", "min")
        self.direccion.addItem("Maximizar", "max")
        self.corridas = QSpinBox(minimum=1, maximum=barrido.TOPE_CORRIDAS, value=20)
        self.corridas.setToolTip("Rechaza una grilla con más corridas que este límite")
        for nombre, control in (("Valores (JSON)", self.grilla), ("Salida JSON", self.puerto),
                                ("Medida", self.medida), ("Objetivo", self.direccion),
                                ("Máximo de corridas", self.corridas)):
            formulario.addRow(nombre, control)
        self.mas = Seccion("Más opciones")
        self.segundos = QSpinBox(minimum=1, maximum=barrido.TOPE_SEGUNDOS, value=300, suffix=" s")
        self.segundos.setToolTip("Tiempo total, incluida la espera de cola")
        self.cache = QCheckBox("Reusar resultado idéntico")
        self.cache.setToolTip("Solo para tareas deterministas sin efectos externos")
        self.mas.grilla.addWidget(QLabel("Tiempo máximo"), 0, 0)
        self.mas.grilla.addWidget(self.segundos, 0, 1)
        self.mas.grilla.addWidget(self.cache, 1, 1)
        self.segundos.valueChanged.connect(self._resumen)
        self.cache.toggled.connect(self._resumen)
        self._resumen()
        layout.addWidget(self.mas)
        self.tabla = QTableWidget(0, 4)
        self.tabla.setHorizontalHeaderLabels(["Argumentos", "Trabajo", "Estado", "Valor"])
        self.tabla.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.tabla.setToolTip("Cada ID permite ver o exportar el resultado desde Trabajos guardados")
        layout.addWidget(self.tabla)
        self.avance = QProgressBar()
        self.avance.setToolTip("Corridas completadas, no tiempo restante")
        layout.addWidget(self.avance)
        self.estado = QLabel(wordWrap=True)
        self.estado.setTextFormat(Qt.PlainText)
        self.estado.setMinimumHeight(3 * self.fontMetrics().lineSpacing())     # «Optimización terminada · ID … · Mejor: …» ocupa 3 renglones
        layout.addWidget(self.estado)
        _pie(self, layout, "Busca el mejor valor entre las combinaciones elegidas. Conserva los trabajos "
             "terminados al cancelar; no aplica resultados al documento.", self._aceptar)
        self.boton_ok.setText("Optimizar")
        self.boton_ok.setEnabled(bool(primero and self.puerto.count()))
        self.reloj = QTimer(self, interval=250, timeout=self._mirar)

    def _resumen(self, *_):
        self.mas.set_resumen(f"{self.segundos.value()} s · " + ("Caché activa" if self.cache.isChecked() else "Sin caché"))

    def _pedir(self, funcion, *args):
        buzon = self._buzon = {}

        def ejecutar():
            try:
                buzon["informe"] = funcion(*args)
            except Exception as exc:
                buzon["error"] = _motivo(exc)

        threading.Thread(target=ejecutar, daemon=True, name="optimizacion-dialogo").start()

    def _aceptar(self):
        if self._terminado:
            self.accept()
            return
        if self._buzon is not None:
            return
        try:
            grilla = json.loads(self.grilla.text())
            if not self.medida.text().strip():
                raise ValueError("Elegí la clave numérica de salida")
        except ValueError as exc:
            _decir(self.estado, _motivo(exc), True)
            return
        for control in (self.grilla, self.puerto, self.medida, self.direccion, self.corridas, self.mas, self.boton_ok):
            control.setEnabled(False)
        self._pedir(optimizacion.iniciar, self.job, grilla, self.puerto.currentData(), self.medida.text().strip(),
                    self.direccion.currentData(), self.corridas.value(), self.segundos.value(), self.cache.isChecked())
        _decir(self.estado, "Preparando optimización…")
        self.reloj.start()

    def _mirar(self):
        if self._buzon is None:
            if self._id is not None:
                funcion = optimizacion.cancelar if self._corte.is_set() else optimizacion.consultar
                self._pedir(funcion, self._id)
            return
        if "error" in self._buzon:
            mensaje = self._buzon["error"]
            self._buzon = None
            _decir(self.estado, mensaje, True)
            if self._id is None:
                self.reloj.stop()
                for control in (self.grilla, self.puerto, self.medida, self.direccion, self.corridas, self.mas, self.boton_ok):
                    control.setEnabled(True)
            # Si ya hay ID, seguir consultando/cancelando: no abandonar un motor activo.
            return
        if "informe" not in self._buzon:
            return
        self.informe, self._buzon = self._buzon["informe"], None
        r = self.informe
        self._id = r["optimization"]
        filas = r["rows"]
        self.tabla.setRowCount(len(filas))
        for i, f in enumerate(filas):
            for j, valor in enumerate((json.dumps(f["args"], ensure_ascii=False), f["job"] or "",
                                       f["state"], "" if f["value"] is None else str(f["value"]))):
                celda = QTableWidgetItem(valor)
                celda.setToolTip(f["message"] or valor)
                self.tabla.setItem(i, j, celda)
        self.avance.setRange(0, r["total"])
        self.avance.setValue(sum(f["state"] not in barrido.ACTIVOS and
                                  (f["state"] != "listo" or f["value"] is not None) for f in filas))
        mejor = r["best"]
        estado = r["message"] or ("Cancelando…" if self._corte.is_set() else "Optimizando…")
        _decir(self.estado, f"{estado} · ID {self._id}" +
               (f" · Mejor: {mejor['value']} ({mejor['job']})" if mejor else ""))
        if r["state"] != "corriendo":
            self.reloj.stop()
            self._terminado = True
            self.boton_cancelar.setEnabled(False)
            self.boton_ok.setText("Cerrar")
            self.boton_ok.setEnabled(True)

    def reject(self):
        if self._terminado or self._id is None and self._buzon is None:
            super().reject()
            return
        self._corte.set()
        _decir(self.estado, "Cancelando… se conservan los resultados")
