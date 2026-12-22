"""Tarjeta «Correr tarea» de un plugin nativo (P-268): elegir la tarea, los cuerpos y sus valores, ver el avance,
cancelar y aplicar o exportar el resultado. Usa `sdk_tareas_nativas`, lo mismo que el MCP, el Asistente y la CLI.
Nada pesado corre en el hilo de la ventana: la copia de los cuerpos y el motor van aparte y un reloj mira el estado."""
import logging
import threading
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import NOMBRE_APP
from .. import sdk_cache_nativa as cache
from .. import sdk_datos_nativos as datos
from .. import sdk_gestor_nativo as gestor
from .. import sdk_paquetes_nativos as paquetes
from .. import sdk_puertos_nativos as puertos
from .. import sdk_tareas_nativas as tareas
from ..timeline.parametros import TEXTO
from .dialogo_plugins import _decir, _motivo, _pie
from .formulario import ANCHO_ETIQUETA, NumeroDecimal, Seccion, recordar_en_experto

_LOG = logging.getLogger(__name__)
PAUSA_MS = 100           # cada cuánto se mira el trabajo
VISIBLES = 5             # campos a la vista (UX); el resto en «Más opciones»


class _Decimal(NumeroDecimal):      # punto o coma: en es-AR «2.5» se leía 25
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


class _ArchivoEntrada(QWidget):
    """Selector de archivo científico; recuerda la carpeta, no el contenido."""

    def __init__(self, puerto):
        super().__init__()
        self.formato = puerto["format"]
        fila = QHBoxLayout(self)
        fila.setContentsMargins(0, 0, 0, 0)
        self.ruta = QLineEdit(readOnly=True, placeholderText="Sin archivo")
        self.ruta.setToolTip("Ruta del archivo; se envía una copia")
        fila.addWidget(self.ruta, 1)
        self.elegir = QPushButton("Elegir…", toolTip=f"Elegir archivo {self.formato.upper()}")
        self.elegir.setAutoDefault(False)
        self.elegir.clicked.connect(self._elegir)
        fila.addWidget(self.elegir)
        if not puerto["required"]:
            quitar = QPushButton("Quitar", toolTip="Omitir esta entrada opcional")
            quitar.setAutoDefault(False)
            quitar.clicked.connect(self.ruta.clear)
            fila.addWidget(quitar)

    def _elegir(self):
        ajustes = QSettings(NOMBRE_APP, NOMBRE_APP)
        carpeta = ajustes.value("plugins/ultima_carpeta_datos", "", type=str)
        ruta, _ = QFileDialog.getOpenFileName(self, "Elegir archivo", carpeta,
                                              f"{self.formato.upper()} (*.{self.formato})")
        if ruta:
            ajustes.setValue("plugins/ultima_carpeta_datos", str(Path(ruta).absolute().parent))
            self.ruta.setText(ruta)


def _resumen_ciencia(resultado):
    r = resultado.resumen
    if resultado.formato == "gcode":
        caja = "sin caja" if r["bbox"] is None else " × ".join(
            f"{b - a:.4g}" for a, b in zip(*r["bbox"], strict=True)) + " mm"
        return f"{r['layers']} capas · {r['extrude_mm']:.4g} mm · {caja}"
    return f"{r['points']} puntos · {r['cells']} celdas · {len(r['point_fields']) + len(r['cell_fields'])} campos"


def _tabla_campos(resultado):
    """Solo metadatos ya calculados por Trabajo; nunca lee el archivo en Qt."""
    r = resultado.resumen
    filas = [(etiqueta, campo) for asociacion, etiqueta in (("point", "Puntos"), ("cell", "Celdas"))
             for campo in r[f"{asociacion}_fields"]]
    tabla = QTableWidget(len(filas), 5)
    tabla.setHorizontalHeaderLabels(["Campo", "Asociación", "Componentes", "Mínimo", "Máximo"])
    tabla.setEditTriggers(QAbstractItemView.NoEditTriggers)
    tabla.verticalHeader().hide()
    for i, (etiqueta, campo) in enumerate(filas):
        valores = (" ".join(campo["name"].split())[:128], etiqueta, str(campo["components"]),
                   "—" if campo["min"] is None else f"{campo['min']:.6g}",
                   "—" if campo["max"] is None else f"{campo['max']:.6g}")
        for j, valor in enumerate(valores):
            tabla.setItem(i, j, QTableWidgetItem(valor))
    tabla.resizeColumnsToContents()
    tabla.setMinimumWidth(tabla.horizontalHeader().length() + 2 * tabla.frameWidth() + 2)     # Mínimo y Máximo a la vista
    tabla.setToolTip("Campos científicos: exportá para leer los valores")
    return tabla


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
        self._python = manifiesto.get("python_engines", {})
        self._dependencias = manifiesto.get("dependencies", {})
        self._manifiesto_cache = manifiesto
        self.puede_aplicar = "aplicar_resultados" in manifiesto["permissions"]
        layout = QVBoxLayout(self)
        contenido = QWidget()
        interior = QVBoxLayout(contenido)
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setWidget(contenido)
        layout.addWidget(self.scroll)
        self.grilla = QGridLayout()
        self.grilla.setColumnStretch(1, 1)
        interior.addLayout(self.grilla)
        self.python_incluido = QLabel(wordWrap=True)
        self.python_incluido.setTextFormat(Qt.PlainText)
        self.python_incluido.setToolTip("Usa el intérprete del paquete, no el de OmniCAD")
        interior.addWidget(self.python_incluido)
        self.dependencias_incluidas = QLabel(wordWrap=True)
        self.dependencias_incluidas.setTextFormat(Qt.PlainText)
        interior.addWidget(self.dependencias_incluidas)
        self.tarea = QComboBox(toolTip="Qué hace el plugin")
        for clave, tarea in self.tareas.items():
            self.tarea.addItem(tarea["title"], clave)
        self.cuerpos = self._lista_cuerpos(True)
        self.entradas = {}
        self.enlaces = {}
        self._enlaces_ausentes = {}
        self._salidas_enlazables = []
        self._extras_tarea = []
        self.mas = Seccion("Más opciones")
        recordar_en_experto(self.mas, getattr(parent, "prefs", None), "tarea_nativa")     # UX-16
        self.mas.resumen.setTextFormat(Qt.PlainText)
        self.mas.plegada.connect(lambda *_: QTimer.singleShot(0, self._crecer))
        self.rotulo_historial = QLabel("Trabajos guardados")
        self.panel_historial = QWidget()
        fila_historial = QHBoxLayout(self.panel_historial)
        fila_historial.setContentsMargins(0, 0, 0, 0)
        self.historial = QComboBox(toolTip="Trabajos guardados de este plugin")
        self.historial.addItem("Sin trabajos guardados", None)
        self.ver_guardado = QPushButton("Ver", toolTip="Recuperar el resultado guardado")
        self.repetir_guardado = QPushButton("Volver a correr", toolTip="Usar las entradas originales guardadas")
        self.optimizar_guardado = QPushButton("Optimizar…", toolTip="Buscar los mejores argumentos con estas entradas")
        for boton in (self.ver_guardado, self.repetir_guardado, self.optimizar_guardado):
            boton.setAutoDefault(False)
            boton.setEnabled(False)
        fila_historial.addWidget(self.historial, 1)
        fila_historial.addWidget(self.ver_guardado)
        fila_historial.addWidget(self.repetir_guardado)
        fila_historial.addWidget(self.optimizar_guardado)
        self.historial.currentIndexChanged.connect(self._estado_guardado)
        self.ver_guardado.clicked.connect(lambda: self._abrir_guardado(False))
        self.repetir_guardado.clicked.connect(lambda: self._abrir_guardado(True))
        self.optimizar_guardado.clicked.connect(self._optimizar_guardado)
        interior.addWidget(self.mas)
        self.salidas = QWidget()
        self.filas_salidas = QGridLayout(self.salidas)
        layout.addWidget(self.salidas)      # fuera del scroll: los resultados siempre a la vista
        self.salidas.hide()
        self._botones_aplicar = {}
        self._cancelar_lanzamiento = threading.Event()
        self.avance = QProgressBar(textVisible=False, toolTip="Avance de la tarea")
        self.avance.hide()
        layout.addWidget(self.avance)
        self.estado = QLabel(wordWrap=True)
        self.estado.setTextFormat(Qt.PlainText)
        layout.addWidget(self.estado)
        _pie(self, layout, "El motor corre fuera de OmniCAD con topes de tiempo, memoria y disco, sobre una copia de "
             "los cuerpos o datos. Aplicar cambia el diseño en un solo paso de deshacer.", self._aceptar)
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
            _decir(self.estado, gestor.motivo_no_disponible(), True)
        else:     # UX-8: el resultado se ve recién al aplicar (un paso que se deshace)
            _decir(self.estado, SIN_PREVIA)
            self._validar_campos()
        self._historial_buzon = {}
        self._reloj_historial = QTimer(self, interval=PAUSA_MS, timeout=self._leer_historial)
        self._actualizar_historial()

    def _actualizar_historial(self):
        buzon = self._historial_buzon = {}
        nombre = self.nombre

        def cargar():
            try:
                lista = tareas.trabajos()
                buzon["salidas"] = tareas.salidas_enlazables(lista)
                buzon["filas"] = [t.datos() for t in lista if t.plugin == nombre]
            except Exception:
                _LOG.exception("No se pudo leer el historial")
                buzon["filas"] = []

        threading.Thread(target=cargar, daemon=True, name="historial-nativo").start()
        self._reloj_historial.start()

    def _leer_historial(self):
        if "filas" not in self._historial_buzon:
            return
        self._reloj_historial.stop()
        anterior = self.historial.currentData()
        self.historial.blockSignals(True)
        self.historial.clear()
        self.historial.addItem("Elegí un trabajo guardado", None)
        for t in self._historial_buzon["filas"]:
            self.historial.addItem(f"{t['title']} · {t['state']} · {t['job']}", t)
            if anterior and t["job"] == anterior["job"]:
                self.historial.setCurrentIndex(self.historial.count() - 1)
        self.historial.blockSignals(False)
        self._salidas_enlazables = self._historial_buzon.get("salidas", [])
        if not self.reloj.isActive() and self.trabajo is None:
            self._actualizar_enlaces(refresco=True)
            self._mostrar_historial()
        elif self.trabajo is not None and not self.reloj.isActive():
            # Conservar las vistas previas y el estado Aplicar, pero mostrar el historial actualizado.
            self.rotulo_historial.setVisible(self.historial.count() > 1)
            self.panel_historial.setVisible(self.historial.count() > 1)
        self._estado_guardado()

    def _estado_guardado(self, *_):
        t = self.historial.currentData()
        self.ver_guardado.setEnabled(bool(t and t["state"] == "listo"))
        self.repetir_guardado.setEnabled(bool(t and t["can_retry"]))
        self.repetir_guardado.setToolTip("Usar las entradas originales guardadas" if t and t["can_retry"]
                                        else "No disponible: elegí nuevas entradas")
        declaracion = self.tareas.get(t["task"]) if t else None
        optimizable = bool(t and t["can_retry"] and declaracion and declaracion.get("args") and
                           any(p["format"] == "json" for p in puertos.puertos(declaracion)[1].values()))
        self.optimizar_guardado.setEnabled(optimizable)
        self.optimizar_guardado.setToolTip("Buscar los mejores argumentos con estas entradas" if optimizable else
                                           "No disponible: requiere argumentos y una salida JSON")
        if t and t["state"] in ("interrumpido", "no_recuperable"):
            _decir(self.estado, t["message"], True)

    def _optimizar_guardado(self):
        fila = self.historial.currentData()
        if not fila or not self.optimizar_guardado.isEnabled():
            return
        from .dialogo_optimizacion_nativa import DialogoOptimizacionNativa

        DialogoOptimizacionNativa(fila["job"], self.tareas[fila["task"]], self).exec()
        self._actualizar_historial()

    def _abrir_guardado(self, repetir):
        fila = self.historial.currentData()
        if not fila or not (self.repetir_guardado if repetir else self.ver_guardado).isEnabled():
            return
        self.trabajo = None
        self.boton_ok.setText("Correr")
        self.salidas.hide()
        indice = self.tarea.findData(fila["task"])
        if indice >= 0:
            self.tarea.setCurrentIndex(indice)
        self._armar()
        self._lanzando = buzon = {}
        self._cancelar_lanzamiento.clear()
        cancelar = self._cancelar_lanzamiento

        def cargar():
            try:
                t = tareas.repetir(fila["job"], cancelar) if repetir else tareas.trabajo(fila["job"])
                if not repetir:
                    tareas.resultados_listos(t)
                    _ = t.vistas_datos  # también preparar las vistas fuera de Qt
                buzon["trabajo"] = t
                if repetir and cancelar.is_set():
                    t.cancelar()
            except Exception as exc:
                buzon["error"] = exc

        threading.Thread(target=cargar, daemon=True, name="historial-recuperar").start()
        self._ocupado(True)
        _decir(self.estado, "Recuperando trabajo…")
        self.reloj.start()

    def _lista_cuerpos(self, obligatorio):
        lista = QListWidget(toolTip="Elegí los cuerpos (se envía una copia)")
        lista.setMaximumHeight(self.fontMetrics().lineSpacing() * 5)
        cuerpos = self.doc.estado_final.cuerpos
        for cuerpo in cuerpos.values():
            item = QListWidgetItem(self.doc.propiedad(cuerpo.id, "nombre") or cuerpo.nombre)
            item.setData(Qt.UserRole, cuerpo.id)
            item.setCheckState(Qt.Checked if obligatorio and len(cuerpos) == 1 else Qt.Unchecked)
            lista.addItem(item)
        return lista

    def _selector(self, puerto):
        if puerto.get("source") == "file":
            control = _ArchivoEntrada(puerto)
            control.ruta.textChanged.connect(self._validar_campos)
        elif puerto.get("source") == "parameters":
            cantidad = sum(p.tipo != TEXTO for p in self.doc.parametros)
            control = QLabel(f"Parámetros del documento ({cantidad})")
            control.setTextFormat(Qt.PlainText)
            control.setToolTip("Se envía una copia de los parámetros numéricos")
            return control
        elif puerto["multiple"]:
            control = self._lista_cuerpos(puerto["required"])
            control.itemChanged.connect(self._validar_campos)
        else:
            control = QComboBox()
            control.addItem("Elegí un cuerpo" if puerto["required"] else "Sin cuerpo", None)
            for cuerpo in self.doc.estado_final.cuerpos.values():
                control.addItem(self.doc.propiedad(cuerpo.id, "nombre") or cuerpo.nombre, cuerpo.id)
            if puerto["required"] and control.count() == 2:
                control.setCurrentIndex(1)
            control.currentIndexChanged.connect(self._validar_campos)
        control.setToolTip(f"{puerto['label']}: copia {puerto['format'].upper()}")
        return control

    def _actualizar_enlaces(self, *, refresco=False):
        declarados, _ = puertos.puertos(self.tareas[self.tarea.currentData()])
        ausentes_anteriores = self._enlaces_ausentes
        self._enlaces_ausentes = {}
        for nombre, combo in self.enlaces.items():
            anterior = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Usar entrada normal", None)
            formato = declarados[nombre]["format"]
            for salida in self._salidas_enlazables:
                if salida["format"] == formato:
                    combo.addItem(f"{salida['plugin']} · {salida['title']} · {salida['label']} · {salida['job']}",
                                  {"job": salida["job"], "output": salida["output"]})
            indice = combo.findData(anterior)
            if anterior is not None and indice < 0:
                # Nunca sustituir una salida elegida por la entrada manual sin una decisión explícita.
                self._enlaces_ausentes[nombre] = anterior
                combo.addItem(f"Salida no disponible · {anterior['job']} · {anterior['output']}", anterior)
                indice = combo.count() - 1
            combo.setCurrentIndex(max(indice, 0))
            combo.setEnabled(combo.count() > 1)
            combo.setToolTip("Elegí una salida guardada del mismo formato" if combo.count() > 1
                             else "No disponible: no hay salidas del mismo formato")
            combo.blockSignals(False)
        # Una consulta de metadatos que no cambia la selección no debe borrar el
        # mensaje de error del último intento de ejecución.
        if not refresco or ausentes_anteriores != self._enlaces_ausentes:
            self._cambio_enlace()

    def _mostrar_historial(self):
        tiene_historial = self.historial.count() > 1
        self.rotulo_historial.setVisible(tiene_historial)
        self.panel_historial.setVisible(tiene_historial)
        extras = self._extras_tarea + (["Trabajos guardados"] if tiene_historial else [])
        self.mas.setVisible(bool(extras))
        self.mas.set_resumen(", ".join(extras))

    def _cambio_enlace(self, *_):
        for nombre, combo in self.enlaces.items():
            self.entradas[nombre].setEnabled(combo.currentData() is None)
        self._validar_campos()

    # ---------------------------------------------------------------- armar los campos de la tarea elegida
    def _armar(self, *_):
        for grilla in (self.grilla, self.mas.grilla):
            while grilla.count():
                widget = grilla.takeAt(0).widget()
                if widget is not None and widget not in (self.tarea, self.cuerpos, self.panel_historial, self.rotulo_historial):
                    widget.deleteLater()
        tarea = self.tareas[self.tarea.currentData()]
        python = self._python.get(tarea.get("engine"))
        self.python_incluido.setText(f"Python incluido {python['version']} · fuera de OmniCAD" if python else "")
        self.python_incluido.setVisible(bool(python))
        dep = self._dependencias.get(tarea.get("engine"))
        componentes = dep["components"] if dep else []
        texto = ", ".join(componentes[:2])               # tres no entraban en un renglón (UX-3)
        if len(componentes) > 2:
            texto += f" y {len(componentes) - 2} más"
        self.dependencias_incluidas.setText("Dependencias: " + texto if dep else "")
        self.dependencias_incluidas.setToolTip("\n".join(dep["libraries"] + dep["python_paths"]) if dep else "")
        self.dependencias_incluidas.setVisible(bool(dep))
        filas = [("Tarea", self.tarea)]
        declaradas, _ = puertos.puertos(tarea)
        self.entradas = {}
        self.enlaces = {}
        antigua = "inputs" not in tarea
        self.cuerpos.setVisible(antigua and bool(declaradas))
        self.exportar.setVisible(antigua)
        self.exportar.setEnabled(False)
        self.salidas.hide()
        for nombre, puerto in declaradas.items():
            control = self.cuerpos if antigua else self._selector(puerto)
            self.entradas[nombre] = control
            filas.append((puerto["label"], control))
        self.controles = {}
        for clave, arg in tarea.get("args", {}).items():
            self.controles[clave] = _control(arg)
            self.controles[clave].setObjectName(f"arg_{clave}")
            filas.append((arg["label"], self.controles[clave]))
        for i, (etiqueta, control) in enumerate(filas):
            grilla, fila = (self.grilla, i) if i < VISIBLES else (self.mas.grilla, i - VISIBLES)
            rotulo = QLabel(etiqueta, objectName="etiqueta_cmd", wordWrap=True)
            rotulo.setTextFormat(Qt.PlainText)
            rotulo.setFixedWidth(ANCHO_ETIQUETA)
            grilla.addWidget(rotulo, fila, 0)
            grilla.addWidget(control, fila, 1)
        extras = [etiqueta for etiqueta, _ in filas[VISIBLES:]]
        for nombre, puerto in declaradas.items():
            if puerto.get("source") == "parameters":
                continue
            etiqueta = f"Enlazar: {puerto['label']}"
            combo = QComboBox()
            combo.setObjectName(f"enlace_{nombre}")
            combo.currentIndexChanged.connect(self._cambio_enlace)
            self.enlaces[nombre] = combo
            rotulo = QLabel(etiqueta)
            rotulo.setTextFormat(Qt.PlainText)
            self.mas.grilla.addWidget(rotulo, len(extras), 0)
            self.mas.grilla.addWidget(combo, len(extras), 1)
            extras.append(etiqueta)
        self._actualizar_enlaces()
        self.exclusivo = QCheckBox("Correr en exclusiva")
        self.exclusivo.setToolTip("Esperar hasta que no haya otros motores corriendo")
        self.mas.grilla.addWidget(self.exclusivo, len(extras), 1)
        extras.append("Modo de ejecución")
        self.usar_cache = QCheckBox("Reusar resultado idéntico", self)
        self.usar_cache.setObjectName("usar_cache")
        self.usar_cache.setToolTip("Solo para tareas deterministas sin efectos externos")
        self.mas.grilla.addWidget(self.usar_cache, len(extras), 1)
        self.usar_cache.setEnabled(cache.permitida(self._manifiesto_cache, self.tarea.currentData()))
        extras.append("Caché")
        self._extras_tarea = extras
        self.mas.grilla.addWidget(self.rotulo_historial, len(extras), 0)
        self.mas.grilla.addWidget(self.panel_historial, len(extras), 1)
        self._mostrar_historial()
        if antigua:
            disponible = gestor.disponible()
            self.boton_ok.setEnabled(disponible)
            self.boton_ok.setToolTip("Correr la tarea (Enter)" if disponible else gestor.motivo_no_disponible())
            _decir(self.estado, SIN_PREVIA if disponible else gestor.motivo_no_disponible(), not disponible)
        else:
            self._validar_campos()

    def _elegidos(self, control=None):
        control = self.cuerpos if control is None else control
        cuerpos = self.doc.estado_final.cuerpos
        if isinstance(control, QComboBox):
            elegido = control.currentData()
            return [cuerpos[elegido]] if elegido in cuerpos else []
        items = (control.item(i) for i in range(control.count()))
        return [cuerpos[it.data(Qt.UserRole)] for it in items
                if it.checkState() == Qt.Checked and it.data(Qt.UserRole) in cuerpos]

    def _seleccion(self):
        declarados, _ = puertos.puertos(self.tareas[self.tarea.currentData()])
        seleccion = {}
        for nombre, control in self.entradas.items():
            combo = self.enlaces.get(nombre)
            if combo is not None and combo.currentData() is not None:
                seleccion[nombre] = combo.currentData()
                continue
            fuente = declarados[nombre].get("source")
            if fuente == "file":
                if control.ruta.text():
                    seleccion[nombre] = {"file": control.ruta.text()}
            elif fuente == "parameters":
                seleccion[nombre] = {"parameters": True}
            else:
                seleccion[nombre] = self._elegidos(control)
        return seleccion

    def _validar_campos(self, *_):
        tarea = self.tareas[self.tarea.currentData()]
        if self.trabajo is not None:
            return
        if any(n in self.enlaces and self.enlaces[n].currentData() == ref
               for n, ref in self._enlaces_ausentes.items()):
            motivo = "La salida guardada ya no está disponible"
            self.boton_ok.setEnabled(False)
            self.boton_ok.setToolTip(motivo)
            _decir(self.estado, motivo, True)
            return
        if not gestor.disponible():
            self.boton_ok.setEnabled(False)
            self.boton_ok.setToolTip(gestor.motivo_no_disponible())
            _decir(self.estado, gestor.motivo_no_disponible(), True)
            return
        if "inputs" not in tarea:
            self.boton_ok.setEnabled(True)
            self.boton_ok.setToolTip("Correr la tarea (Enter)")
            _decir(self.estado, SIN_PREVIA)
            return
        entradas = puertos.puertos(tarea)[0]
        try:
            puertos.validar_seleccion(entradas, seleccion=self._seleccion())
        except ValueError as exc:
            texto = next((f"Falta entrada: {p['label']}" for n, p in entradas.items()     # la persona ve la etiqueta
                          if str(exc) == f"Falta entrada: {n}"), str(exc))                  # y la API, la clave
            self.boton_ok.setEnabled(False)
            self.boton_ok.setToolTip(f"No disponible: {texto}")
            _decir(self.estado, texto, True)
        else:
            self.boton_ok.setEnabled(True)
            self.boton_ok.setToolTip("Correr la tarea (Enter)")
            _decir(self.estado, SIN_PREVIA)

    # ---------------------------------------------------------------- correr, mirar, aplicar
    def _aceptar(self):
        if self.trabajo is not None and self.trabajo.estado == "listo":
            return self._aplicar()
        if not gestor.disponible():
            self.boton_ok.setEnabled(False)
            self.boton_ok.setToolTip(gestor.motivo_no_disponible())
            _decir(self.estado, gestor.motivo_no_disponible(), True)
            return
        tarea_id = self.tarea.currentData()
        antigua = "inputs" not in self.tareas[tarea_id]
        enlazada = any(c.currentData() is not None for c in self.enlaces.values())
        cuerpos = self._elegidos() if antigua and not enlazada and self.tareas[tarea_id]["input"] else None
        entradas = self._seleccion() if not antigua or enlazada else None
        valores = {clave: _valor(c) for clave, c in self.controles.items()}
        opciones = {"documento": self.doc} if entradas and any(
            isinstance(v, dict) and v.get("parameters") is True for v in entradas.values()) else {}
        modo = {}
        if self.exclusivo.isChecked():
            modo["exclusivo"] = True
        if self.usar_cache.isEnabled() and self.usar_cache.isChecked():
            modo["usar_cache"] = True
        self.usar_cache.setChecked(False)
        self._lanzando = {}
        self._cancelar_lanzamiento.clear()

        nombre, cancelacion, lanzando = self.nombre, self._cancelar_lanzamiento, self._lanzando     # B-1591: el hilo no guarda `self`

        def lanzar():      # la copia de los cuerpos puede tardar: fuera del hilo de la ventana
            try:
                if antigua and entradas is None:
                    trabajo = tareas.iniciar(nombre, tarea_id, valores, cuerpos, cancelacion=cancelacion, **modo)
                else:
                    trabajo = tareas.iniciar(nombre, tarea_id, valores, entradas=entradas, cancelacion=cancelacion,
                                             **opciones, **modo)
                lanzando["trabajo"] = trabajo
                if cancelacion.is_set():
                    trabajo.cancelar()
            except Exception as exc:    # cualquier falla vuelve a la tarjeta: si no, queda trabada esperando
                if not isinstance(exc, (ValueError, PermissionError, OSError)):
                    _LOG.exception("No se pudo lanzar la tarea del plugin")
                lanzando["error"] = exc
        threading.Thread(target=lanzar, daemon=True, name="tarea-nativa-lanzar").start()
        self._ocupado(True)
        _decir(self.estado, "Preparando las entradas…")
        self.reloj.start()

    def _ocupado(self, si):
        for widget in (self.tarea, self.cuerpos, self.mas, self.boton_ok, self.exportar, self.panel_historial,
                       *self.entradas.values(), *self.controles.values()):
            widget.setEnabled(not si)
        if not si:
            for nombre, combo in self.enlaces.items():
                self.entradas[nombre].setEnabled(combo.currentData() is None)
        self.avance.setVisible(si)
        self.boton_cancelar.setToolTip("Cortar la tarea (Esc)" if si else "Cancelar (Esc)")

    def _mirar(self):
        if self.trabajo is None:
            if "error" in self._lanzando:
                self.reloj.stop()
                self._ocupado(False)
                self.exportar.setEnabled(False)
                self._validar_campos()
                error = self._lanzando["error"]
                _decir(self.estado, "Tarea cancelada" if isinstance(error, InterruptedError) else _motivo(error),
                       not isinstance(error, InterruptedError))
                self._actualizar_historial()
            elif "trabajo" in self._lanzando:
                self.trabajo = self._lanzando["trabajo"]
            return
        t = self.trabajo
        if t.estado in tareas.ACTIVOS:
            avance = t.progreso
            self.avance.setRange(0, 0 if avance is None else 100)     # sin avance del motor: barra «ocupada»
            if avance is not None:
                self.avance.setValue(round(100 * avance))
            mensaje = "En cola: esperando turno" if t.estado == "en_cola" else (
                "Revisando el resultado…" if t.estado == "revisando" else t.mensaje or "Corriendo…")
            aviso = getattr(t, "aviso_dispositivo", "")
            _decir(self.estado, f"{aviso} {mensaje}" if aviso else mensaje)
            return
        self.reloj.stop()
        self._ocupado(False)
        self.exportar.setEnabled(False)
        self._actualizar_historial()
        if t.estado != "listo":
            self.trabajo = None
            self._validar_campos()
            if t.estado == "cancelado":
                _decir(self.estado, "Tarea cancelada")
            else:
                _decir(self.estado, f"La tarea terminó: {t.estado}" + (f" ({t.mensaje})" if t.mensaje else ""), True)
            return
        if not t.resultados:
            _decir(self.estado, f"{t.aviso_dispositivo} Listo." if getattr(t, "aviso_dispositivo", "") else "Listo: la tarea no devuelve un resultado")
            self.trabajo = None
            return
        for combo in self.enlaces.values():
            combo.setEnabled(False)
        if "inputs" in t.tarea:
            self._mostrar_salidas()
            if getattr(t, "mensaje", "") == "Resultado reutilizado de caché":
                _decir(self.estado, t.mensaje)
            return
        self.exportar.setEnabled(True)
        self.boton_ok.setText("Aplicar")
        aplicable = self.puede_aplicar and tareas.version_vigente(t) and gestor.concedido(self.nombre)
        self.boton_ok.setEnabled(aplicable)
        self.boton_ok.setToolTip("Sumar el resultado como un paso nuevo (Enter)" if aplicable else
                                 "No disponible: el plugin no pide permiso para cambiar el diseño")
        _decir(self.estado, t.mensaje if getattr(t, "mensaje", "") == "Resultado reutilizado de caché" else "Listo. Aplicalo o exportalo.")

    def _mostrar_salidas(self):
        while self.filas_salidas.count():
            widget = self.filas_salidas.takeAt(0).widget()
            if widget is not None:
                widget.deleteLater()
        self._botones_aplicar.clear()
        permisos = gestor.instalados().get(self.nombre, {}).get("manifest", {}).get("permissions", ())
        autorizado = gestor.concedido(self.nombre) and tareas.version_vigente(self.trabajo)
        for fila, (nombre, salida) in enumerate(self.trabajo.resultados.items()):
            rotulo = QLabel(salida["label"])
            rotulo.setTextFormat(Qt.PlainText)
            if salida["format"] in ("gcode", "vtk", "vtu"):
                resultado = salida["resultado"]
                rotulo.setText(f"{salida['label']}\n{_resumen_ciencia(resultado)}")
                if salida["format"] == "gcode":
                    rotulo.setToolTip(f"Caja (mm): {resultado.resumen['bbox']}")
            aplicar = QPushButton("Aplicar", toolTip="Sumar este resultado al diseño")
            aplicar.setAutoDefault(False)
            if paquetes.REGISTRO_FORMATOS[salida["format"]]["aplicable"]:
                permiso = "aplicar_resultados"
            elif salida["format"] == "json" and tareas.aplicacion_salida(self.trabajo, nombre) == "parameters":
                permiso = "parametros"
            else:
                permiso = None
            habilitado = permiso is not None and permiso in permisos and autorizado
            aplicar.setEnabled(habilitado)
            if not habilitado:
                motivo = ("Salida solo para leer o exportar" if permiso is None else
                          f"Falta permiso «{permiso}»" if permiso not in permisos else "Plugin no autorizado")
                if salida["format"] in ("vtk", "vtu", "csv"):
                    motivo = "Solo para ver o exportar"
                aplicar.setToolTip(f"No disponible: {motivo}")
            elif permiso == "parametros":
                aplicar.setToolTip("Actualizar parámetros existentes (deshacer)")
            aplicar.clicked.connect(lambda _=False, n=nombre: self._aplicar_puertos([n]))
            exportar = QPushButton("Exportar…", toolTip="Guardar este resultado")
            exportar.setAutoDefault(False)
            exportar.clicked.connect(lambda _=False, n=nombre: self._exportar(n))
            self._botones_aplicar[nombre] = aplicar
            for columna, widget in enumerate((rotulo, aplicar, exportar)):
                self.filas_salidas.addWidget(widget, fila, columna)
        for control in (self.tarea, *self.entradas.values(), *self.controles.values()):
            control.setEnabled(False)
        self._mostrar_vistas_datos()
        self.salidas.show()
        self._crecer()
        self.boton_ok.setText("Aplicar todo")
        self.boton_ok.setEnabled(any(b.isEnabled() for b in self._botones_aplicar.values()))
        self.boton_ok.setToolTip("Aplicar los resultados pendientes (Enter)" if self.boton_ok.isEnabled() else
                                 "No disponible: no hay resultados aplicables")
        aviso = getattr(self.trabajo, "aviso_dispositivo", "")
        mensaje = "Listo. Aplicá o exportá los resultados." if self.boton_ok.isEnabled() else "Listo. Leé o exportá los resultados."
        _decir(self.estado, f"{aviso} Listo." if aviso else mensaje)

    def _crecer(self, *_):
        """Crece (nunca se achica) hasta mostrar todo el contenido, a lo alto y a lo ancho, sin pasar el 80 % de la pantalla.
        Sin el ancho, «Ver gráfico» y los botones de Trabajos guardados quedaban fuera de vista tras una barra horizontal."""
        self.layout().activate()
        contenido, marco = self.scroll.widget().sizeHint(), 2 * self.scroll.frameWidth()
        barra = self.scroll.verticalScrollBar().sizeHint().width()      # se reserva: con barra visible el contenido no entra justo
        pantalla = self.screen().availableGeometry()
        ancho = min(self.width() + max(0, contenido.width() + marco + barra - self.scroll.width()), pantalla.width() * 8 // 10)
        alto = min(self.height() + max(0, contenido.height() + marco + barra - self.scroll.height()), pantalla.height() * 8 // 10)
        self.resize(self.size().expandedTo(self.sizeHint()).expandedTo(QSize(ancho, alto)))

    def _mostrar_vistas_datos(self):
        vistas = getattr(self.trabajo, "vistas_datos", {})
        if not vistas:
            return
        for nombre, texto in vistas.items():
            fila = self.mas.grilla.rowCount()
            rotulo = QLabel(self.trabajo.resultados[nombre]["label"], wordWrap=True)
            rotulo.setTextFormat(Qt.PlainText)
            salida = self.trabajo.resultados[nombre]
            if salida["format"] in ("vtk", "vtu"):
                previa = _tabla_campos(salida["resultado"])
            else:
                previa = QPlainTextEdit(readOnly=True, lineWrapMode=QPlainTextEdit.NoWrap)
                previa.setPlainText(texto)
                previa.setToolTip("Vista previa; exportá para leer todos los datos")
            previa.setMaximumHeight(self.fontMetrics().lineSpacing() * 8)
            self.mas.grilla.addWidget(rotulo, fila, 0)
            self.mas.grilla.addWidget(previa, fila, 1)
            if salida["format"] in ("vtk", "vtu", "csv") and isinstance(salida.get("resultado"), datos.Datos):
                from .visualizacion_cientifica import VistaCientifica

                grafico = VistaCientifica(salida["resultado"], self)
                grafico.graficado.connect(lambda: QTimer.singleShot(0, self._crecer))      # el gráfico entra sin scroll
                self.mas.grilla.addWidget(grafico, self.mas.grilla.rowCount(), 0, 1, 2)
        self.mas.setVisible(True)
        self.mas.set_resumen("Vistas previas de datos")

    def _aplicar_puertos(self, nombres):
        from ..api.sesion import Sesion

        try:
            with Sesion(self.doc).transaccion():
                for nombre in nombres:
                    tareas.aplicar_trabajo(self.doc, self.trabajo.id, self.trabajo.resultados[nombre]["label"], nombre)
        except Exception as exc:
            _LOG.exception("No se pudieron aplicar los resultados")
            _decir(self.estado, _motivo(exc), True)
            return False
        for nombre in nombres:
            self._botones_aplicar[nombre].setEnabled(False)
        self.boton_ok.setEnabled(any(b.isEnabled() for b in self._botones_aplicar.values()))
        _decir(self.estado, "Resultados aplicados")
        return True

    def _aplicar(self):
        if "inputs" in self.trabajo.tarea:
            nombres = [n for n, b in self._botones_aplicar.items() if b.isEnabled()]
            if nombres and self._aplicar_puertos(nombres):
                self.accept()
            return
        try:
            tareas.aplicar_trabajo(self.doc, self.trabajo.id)
        except Exception as exc:        # un slot de Qt no deja escapar errores: se dicen en la tarjeta
            _LOG.exception("No se pudo aplicar el resultado del plugin")
            _decir(self.estado, f"No se pudo aplicar: {_motivo(exc)}", True)
            return
        self.accept()

    def _exportar(self, puerto=None):
        # clicked de Qt puede enviar False al botón antiguo.
        puerto = puerto if isinstance(puerto, str) else None
        resultado = tareas.resultado_listo(self.trabajo, puerto)
        if isinstance(resultado, datos.Datos):
            filtro = f"{resultado.formato.upper()} (*.{resultado.formato})"
        else:
            filtro = ("STL (*.stl);;3MF (*.3mf)" if isinstance(resultado, tareas.ml.Malla) else
                      "STEP (*.step *.stp);;BREP (*.brep)")
            if puerto is not None:
                formato = self.trabajo.resultados[puerto]["format"]
                if formato in ("3mf", "brep"):
                    opciones = filtro.split(";;")
                    filtro = ";;".join(reversed(opciones))
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar resultado", "", filtro)
        if not ruta:
            return
        try:
            tareas.exportar_resultado(self.trabajo.id, ruta, puerto)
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
        if self.trabajo is None and self._lanzando is not None and self.reloj.isActive():
            self._cancelar_lanzamiento.set()
            if trabajo := self._lanzando.get("trabajo"):
                trabajo.cancelar()
            _decir(self.estado, "Cancelando…")
            return
        self.reloj.stop()
        super().reject()
