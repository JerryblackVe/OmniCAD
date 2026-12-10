"""P-282: grilla y resultados de optimización, sin trabajo pesado en Qt."""
import json
import re
import threading

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFormLayout, QHeaderView, QLabel,
                               QLineEdit, QProgressBar, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .. import sdk_barrido_nativo as barrido
from .. import sdk_optimizacion_nativa as optimizacion
from .. import sdk_puertos_nativos as puertos
from .dialogo_plugins import _decir, _motivo, _pie
from .formulario import Seccion, recordar_en_experto

_SI_NO = {"sí": True, "si": True, "true": True, "no": False, "false": False}


def _texto(valor):
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    return str(valor).removesuffix(".0") if isinstance(valor, float) else str(valor)


def _lista(texto, arg):
    """«1, 2, 3» → valores del tipo del argumento. En decimales la coma pegada es decimal: «2,5, 3» son dos."""
    tipo = arg["type"]
    corte = {"float": r"\s*;\s*|,?\s+,?", "int": r"[,;\s]+"}.get(tipo, r"\s*[,;]\s*")
    partes = [p for p in re.split(corte, texto.strip().rstrip(",; ")) if p]
    if not partes:
        raise ValueError("Escribí los valores a probar")
    try:
        if tipo == "float":
            return [float(p.replace(",", ".")) for p in partes]
        if tipo == "int":
            return [int(p) for p in partes]
        if tipo == "bool":
            return [_SI_NO[p.lower()] for p in partes]
    except (KeyError, ValueError):
        raise ValueError("Escribí sí o no" if tipo == "bool" else "Separá con coma y espacio: 1, 2, 3") from None
    return partes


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
        self.argumentos = tarea.get("args", {})
        self._claves = []
        self.argumento = QComboBox()
        self.argumento.setToolTip("Qué argumento probar con distintos valores")
        for nombre, arg in self.argumentos.items():
            self.argumento.addItem(arg.get("label", nombre), nombre)
        self.valores = QLineEdit()
        self.valores.setToolTip("Valores a probar, separados por coma y espacio")
        self.puerto = QComboBox()
        self.puerto.setToolTip("De qué salida se lee la medida")
        for nombre, puerto in puertos.puertos(tarea)[1].items():
            if puerto["format"] == "json":
                self.puerto.addItem(puerto["label"], nombre)
        self.medida = QLineEdit(placeholderText="p. ej. error")
        self.medida.setToolTip("Nombre del número que se compara en la salida")
        self.direccion = QComboBox()
        self.direccion.setToolTip("Qué resultado es mejor")
        self.direccion.addItem("Minimizar", "min")
        self.direccion.addItem("Maximizar", "max")
        for nombre, control in (("Qué cambiar", self.argumento), ("Valores", self.valores), ("Salida", self.puerto),
                                ("Medida", self.medida), ("Objetivo", self.direccion)):
            formulario.addRow(nombre, control)
        formulario.setRowVisible(self.puerto, self.puerto.count() > 1)
        self.corridas = QSpinBox(minimum=1, maximum=barrido.TOPE_CORRIDAS, value=20)
        self.corridas.setToolTip("Rechaza una grilla con más corridas que este límite")
        self.varios = QLineEdit(placeholderText='{"nombre": [1, 2]}')
        self.varios.setToolTip("Opcional: varios argumentos a la vez, en JSON. Reemplaza a «Qué cambiar» y «Valores»")
        self.mas = Seccion("Más opciones")
        recordar_en_experto(self.mas, getattr(parent and parent.parent(), "prefs", None), "optimizacion_nativa")
        self.segundos = QSpinBox(minimum=1, maximum=barrido.TOPE_SEGUNDOS, value=300, suffix=" s")
        self.segundos.setToolTip("Tiempo total, incluida la espera de cola")
        self.cache = QCheckBox("Reusar resultado idéntico")
        self.cache.setToolTip("Solo para tareas deterministas sin efectos externos")
        for fila, (nombre, control) in enumerate((("Tiempo máximo", self.segundos),
                                                  ("Máximo de corridas", self.corridas),
                                                  ("Varios argumentos", self.varios))):
            self.mas.grilla.addWidget(QLabel(nombre), fila, 0)
            self.mas.grilla.addWidget(control, fila, 1)
        self.mas.grilla.addWidget(self.cache, 3, 1)
        self.segundos.valueChanged.connect(self._resumen)
        self.corridas.valueChanged.connect(self._resumen)
        self.varios.textChanged.connect(self._resumen)
        self.cache.toggled.connect(self._resumen)
        self._resumen()
        layout.addWidget(self.mas)
        self.tabla = QTableWidget(0, 4)
        self.tabla.setHorizontalHeaderLabels(["Argumentos", "Trabajo", "Estado", "Valor"])
        self.tabla.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tabla.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)    # sin barra horizontal al 150 %
        self.tabla.verticalHeader().hide()
        self.tabla.setMaximumHeight(9 * self.fontMetrics().lineSpacing())    # al 150 % los botones siguen a la vista
        self.tabla.setToolTip("Cada ID permite ver o exportar el resultado desde Trabajos guardados")
        layout.addWidget(self.tabla)
        self.avance = QProgressBar()
        self.avance.setToolTip("Corridas completadas, no tiempo restante")
        layout.addWidget(self.avance)
        self.tabla.hide()           # vacíos antes de optimizar: aparecen con la primera corrida
        self.avance.hide()
        self.estado = QLabel(wordWrap=True)
        self.estado.setTextFormat(Qt.PlainText)
        self.estado.setMinimumHeight(3 * self.fontMetrics().lineSpacing())     # «Optimización terminada · ID … · Mejor: …» ocupa 3 renglones
        layout.addWidget(self.estado)
        _pie(self, layout, "Busca el mejor valor entre las combinaciones elegidas. Conserva los trabajos "
             "terminados al cancelar; no aplica resultados al documento.", self._aceptar)
        self.boton_ok.setText("Optimizar")
        self.reloj = QTimer(self, interval=250, timeout=self._mirar)
        self.argumento.currentIndexChanged.connect(self._proponer)
        for campo in (self.valores, self.medida, self.varios):
            campo.textChanged.connect(self._revisar)
        self._proponer()

    def _proponer(self, *_):
        arg = self.argumentos.get(self.argumento.currentData())
        if arg:
            self.valores.setPlaceholderText(", ".join(arg["options"]) if arg["type"] == "choice" else
                                            "sí, no" if arg["type"] == "bool" else "1, 2, 3")
            self.valores.setText(_texto(arg["default"]))
        self._revisar()

    def _leer_grilla(self):
        if self.varios.text().strip():
            try:
                return json.loads(self.varios.text())
            except ValueError:
                raise ValueError("«Varios argumentos» está mal escrito") from None
        clave = self.argumento.currentData()
        if clave is None:
            raise ValueError("La tarea no tiene argumentos")
        return {clave: _lista(self.valores.text(), self.argumentos[clave])}

    def _revisar(self, *_):
        """Aceptar queda gris con su motivo (UX-7)."""
        if self._buzon is not None or self._id is not None:
            return
        for control in (self.argumento, self.valores):
            control.setEnabled(not self.varios.text().strip())
        motivo, error = "", True
        try:
            self._leer_grilla()
        except ValueError as exc:
            motivo = str(exc)
        if not motivo and not self.puerto.count():
            motivo = "La tarea no tiene salida JSON"
        if not motivo and not self.medida.text().strip():
            motivo, error = "Escribí la medida para optimizar", False
        self.boton_ok.setEnabled(not motivo)
        self.boton_ok.setToolTip(motivo or "Optimizar (Enter)")
        _decir(self.estado, motivo, bool(motivo) and error)

    def _resumen(self, *_):
        # plegado, también dice por qué «Qué cambiar» y «Valores» están en gris
        self.mas.set_resumen(("Varios argumentos · " if self.varios.text().strip() else "") +
                             f"Hasta {self.corridas.value()} corridas · {self.segundos.value()} s · " +
                             ("Caché activa" if self.cache.isChecked() else "Sin caché"))

    def _pedir(self, funcion, *args):
        buzon = self._buzon = {}

        def ejecutar():
            try:
                buzon["informe"] = funcion(*args)
            except Exception as exc:
                buzon["error"] = _motivo(exc)

        threading.Thread(target=ejecutar, daemon=True, name="optimizacion-dialogo").start()

    def _controles(self):
        return (self.argumento, self.valores, self.puerto, self.medida, self.direccion, self.mas, self.boton_ok)

    def _aceptar(self):
        if self._terminado:
            self.accept()
            return
        if self._buzon is not None:
            return
        try:
            grilla = self._leer_grilla()
            if not self.medida.text().strip():
                raise ValueError("Elegí la clave numérica de salida")
        except ValueError as exc:
            _decir(self.estado, _motivo(exc), True)
            return
        for control in self._controles():
            control.setEnabled(False)
        self._claves = list(grilla) if isinstance(grilla, dict) else []
        with QSignalBlocker(self.mas):          # plegar sin pisar lo que recuerda el modo experto (UX-16)
            self.mas.boton.setChecked(False)    # ya no se puede cambiar: deja lugar a la tabla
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
                for control in self._controles():
                    control.setEnabled(True)
                for control in (self.argumento, self.valores):
                    control.setEnabled(not self.varios.text().strip())
            # Si ya hay ID, seguir consultando/cancelando: no abandonar un motor activo.
            return
        if "informe" not in self._buzon:
            return
        self.informe, self._buzon = self._buzon["informe"], None
        r = self.informe
        self._id = r["optimization"]
        filas = r["rows"]
        if filas and self.tabla.isHidden():
            self.tabla.show()
            self.avance.show()
            self.layout().activate()
            self.resize(self.width(), self.sizeHint().height())
        self.tabla.setRowCount(len(filas))
        for i, f in enumerate(filas):
            args = ", ".join(f"{self.argumentos[k].get('label', k)}: {_texto(f['args'][k])}" for k in self._claves)
            valor_ = f["value"]
            for j, valor in enumerate((args, f["job"] or "", f["state"].replace("_", " "),
                                       "" if valor_ is None else f"{valor_:.6g}")):
                celda = QTableWidgetItem(valor)
                celda.setToolTip(f["message"] or (str(valor_) if j == 3 and valor else valor))
                self.tabla.setItem(i, j, celda)
        self.avance.setRange(0, r["total"])
        self.avance.setValue(sum(f["state"] not in barrido.ACTIVOS and
                                  (f["state"] != "listo" or f["value"] is not None) for f in filas))
        mejor = r["best"]
        estado = r["message"] or ("Cancelando…" if self._corte.is_set() else "Optimizando…")
        if mejor:       # se nombra por sus valores, no por un código (UX-1); los códigos, al pasar el mouse
            cual = next((self.tabla.item(i, 0).text() for i, f in enumerate(filas) if f["job"] == mejor["job"]), "")
            estado += f" · Mejor: {mejor['value']:.6g} ({cual})"
        _decir(self.estado, estado)
        self.estado.setToolTip(f"Optimización {self._id}")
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
