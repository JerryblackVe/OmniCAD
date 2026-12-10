"""Vista científica de solo lectura (P-283); cálculo a pedido fuera de Qt."""
import logging
import threading
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from omnicad import sdk_visualizacion_nativa as visualizacion

from . import temas

try:
    from PySide6.QtSvgWidgets import QSvgWidget
except ImportError:
    QSvgWidget = None

_LOG = logging.getLogger(__name__)


class VistaCientifica(QWidget):
    graficado = Signal()      # el SVG ya se ve: quien la aloja puede crecer

    def __init__(self, resultado, padre=None):
        super().__init__(padre)
        self.resultado = resultado
        self._buzon = None
        self._svg = None
        caja = QVBoxLayout(self)
        fila = QHBoxLayout()
        self.selector_a, self.selector_b = QComboBox(), QComboBox()
        self._csv = resultado.formato == "csv"
        if self._csv:
            self.selector_a.addItem("Fila", None)
            for i, nombre in enumerate(resultado.resumen["header"]):
                texto = f"{i + 1}: {visualizacion._etiqueta(nombre)}"
                self.selector_a.addItem(texto, i)
                self.selector_b.addItem(texto, i)
            etiquetas = ("X", "Y")
            motivo = "Sin filas de datos" if not resultado.resumen["rows"] else ""
        else:
            for nombre in visualizacion.campos_escalares(resultado):
                campo = resultado.rejilla().campos[nombre]
                asociacion = "Puntos" if campo.asociacion == "point" else "Celdas"
                self.selector_a.addItem(f"{visualizacion._etiqueta(nombre)} ({asociacion})", nombre)
            for texto, clave in (("Isométrica", "iso"), ("XY", "xy"), ("XZ", "xz"), ("YZ", "yz")):
                self.selector_b.addItem(texto, clave)
            etiquetas = ("Campo", "Vista")
            motivo = "Sin campos escalares" if not self.selector_a.count() else ""
        for etiqueta, selector in zip(etiquetas, (self.selector_a, self.selector_b), strict=True):
            fila.addWidget(QLabel(etiqueta))
            selector.setToolTip(f"Elegir {etiqueta}")
            fila.addWidget(selector, 1)
        self.boton = QPushButton("Ver gráfico")
        self.boton.setToolTip("Preparar una vista de los datos")
        fila.addWidget(self.boton)
        # P-390: en la misma fila que «Ver gráfico» (debajo del gráfico quedaba tapado por el scroll).
        self.guardar = QPushButton("Guardar vista…")
        self.guardar.setToolTip("Guardar vista como SVG")
        self.guardar.hide()
        fila.addWidget(self.guardar)
        caja.addLayout(fila)
        self.estado = QLabel()
        self.estado.setTextFormat(Qt.PlainText)
        self.estado.setWordWrap(True)
        caja.addWidget(self.estado)
        self.imagen = QSvgWidget() if QSvgWidget is not None else None
        if self.imagen is not None:
            self.imagen.setMinimumHeight(self.fontMetrics().height() * 18)
            self.imagen.hide()
            caja.addWidget(self.imagen)
        else:
            motivo = "Falta QtSvg"
        if motivo:
            mensaje = f"No disponible: {motivo}"
            self.estado.setText(mensaje)
            for control in (self.selector_a, self.selector_b, self.boton):
                control.setEnabled(False)
                control.setToolTip(mensaje)
        self.boton.clicked.connect(self._preparar)
        self.guardar.clicked.connect(self._guardar)
        self.selector_a.currentIndexChanged.connect(self._cambio)
        self.selector_b.currentIndexChanged.connect(self._cambio)
        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._recibir)

    def _cambio(self):
        if self.imagen is not None:
            self.imagen.hide()
        self.guardar.hide()
        if self.boton.isEnabled():
            self.estado.clear()

    def _preparar(self):
        if not self.boton.isEnabled():
            return
        a, b = self.selector_a.currentData(), self.selector_b.currentData()
        opciones = {"x_column": a, "y_column": b} if self._csv else {"field": a, "projection": b}
        colores = {k: temas.color(v) for k, v in (("fondo", "entrada"), ("texto", "texto"),
                                                  ("borde", "borde"), ("acento", "acento"))}
        resultado, buzon = self.resultado, []
        self._buzon = buzon
        self.imagen.hide()
        self.guardar.hide()
        self.estado.setText("Preparando gráfico…")
        for control in (self.selector_a, self.selector_b, self.boton):
            control.setEnabled(False)

        def calcular():
            try:
                modelo = visualizacion.visualizar(resultado, **opciones)
                buzon.append((visualizacion.svg(modelo, **colores), ""))
            except ValueError as exc:
                buzon.append((None, str(exc)[:45]))
            except Exception:
                _LOG.exception("No se pudo preparar gráfico")
                buzon.append((None, "No disponible: error al graficar"))

        threading.Thread(target=calcular, daemon=True).start()
        self._timer.start()

    def _recibir(self):
        if not self._buzon:
            return
        self._timer.stop()
        bruto, aviso = self._buzon[0]
        self._buzon = None
        for control in (self.selector_a, self.selector_b, self.boton):
            control.setEnabled(True)
        self.estado.setText(aviso)
        if bruto is not None:
            self.imagen.load(QByteArray(bruto))
            if self.imagen.renderer().isValid():
                self.imagen.show()
                self._svg = bruto
                self.guardar.show()
                self.graficado.emit()
            else:
                self.estado.setText("No disponible: SVG inválido")

    def _guardar(self):
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar vista", "", "SVG (*.svg)")
        if not ruta:
            return
        # El diálogo ya confirmó reemplazar `ruta`; si acá se le suma «.svg», ese otro nombre no se pisa.
        ruta, modo = Path(ruta), "wb"
        if ruta.suffix.lower() != ".svg":
            ruta, modo = ruta.with_name(ruta.name + ".svg"), "xb"
        try:
            with ruta.open(modo) as archivo:
                archivo.write(self._svg)
        except OSError as exc:
            _LOG.warning("No se pudo guardar la vista: %s", exc)
            motivo = "ya existe ese archivo" if isinstance(exc, FileExistsError) else "revisá la carpeta"
            self.estado.setText(f"No se pudo guardar: {motivo}")
            return
        self.estado.setText("Vista guardada")
