"""P-511: las dos ventanas de los formatos de archivo de plugin: el informe de lo que pasó al importar y las opciones al exportar."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

from .. import sdk_formatos_archivo as sfa
from . import temas
from .dialogo_plugins import _motivo, _pie
from .formulario import Seccion

_VISIBLES = 5                      # UX-2: hasta 5 campos a la vista; el resto, en «Más opciones»


def hay_para_mostrar(informe):
    """Un informe que solo trae información no interrumpe a nadie: se abre solo si hay un aviso o un error."""
    return any(e["severidad"] != "info" for e in informe or ())


class DialogoInformeImportacion(QDialog):
    """Lo que dijo el plugin al leer el archivo, agrupado y con los errores primero. Copiar y Guardar… sacan el mismo texto
    que `get_import_report`. Es solo para leer: Cerrar es lo único que cambia la ventana."""

    def __init__(self, informe, titulo, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Informe de importación")
        self.setObjectName("dlg_informe_importacion")
        self.informe, self.titulo = list(informe), titulo
        self.texto = sfa.informe_a_texto(self.informe, titulo)
        self.ensurePolished()
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 70)
        capa = QVBoxLayout(self)
        cuenta = sfa.resumen_informe(self.informe)
        self.resumen = QLabel(textFormat=Qt.PlainText)
        self.resumen.setText(_motivo(f"{'⚠ ' if cuenta['error'] or cuenta['aviso'] else ''}{titulo}: {cuenta['error']} error(es), "
                                     f"{cuenta['aviso']} aviso(s)", 80))
        temas.poner_rol(self.resumen, "error" if cuenta["error"] else "tenue")
        capa.addWidget(self.resumen)
        self.detalle = QPlainTextEdit(readOnly=True)       # puede ser largo (hasta 500 renglones): con su propia barra
        self.detalle.setPlainText(self.texto)
        self.detalle.setMinimumHeight(self.fontMetrics().lineSpacing() * 12)
        capa.addWidget(self.detalle)
        self.estado = QLabel()
        temas.poner_rol(self.estado, "tenue")
        self.boton_copiar = QPushButton("Copiar", toolTip="Copiar el informe al portapapeles")
        self.boton_copiar.setAutoDefault(False)
        self.boton_copiar.clicked.connect(self.copiar)
        self.boton_guardar = QPushButton("Guardar…", toolTip="Guardar el informe en un archivo de texto")
        self.boton_guardar.setAutoDefault(False)
        self.boton_guardar.clicked.connect(self.guardar)
        fila = _pie(self, capa, "Lo que el plugin avisó al leer el archivo. Los cuerpos que se pudieron leer ya están en tu diseño.",
                    self.accept)
        self.boton_cancelar.hide()                         # solo hay para leer: un único botón, Cerrar
        self.boton_ok.setText("Cerrar")
        self.boton_ok.setToolTip("Cerrar (Enter o Esc)")
        fila.insertWidget(fila.indexOf(self.boton_ok), self.boton_guardar)
        fila.insertWidget(fila.indexOf(self.boton_guardar), self.boton_copiar)
        capa.addWidget(self.estado)

    def copiar(self):
        QGuiApplication.clipboard().setText(self.texto)
        self.estado.setText("✓ Copiado")

    def guardar(self, ruta=None):
        """Guarda el informe. `ruta` solo la pasan las pruebas; sin ella, la persona elige el archivo."""
        if not isinstance(ruta, str):
            ruta, _ = QFileDialog.getSaveFileName(self, "Guardar informe", f"{self.titulo}.txt", "Texto (*.txt)")
        if not ruta:
            return
        try:
            Path(ruta).write_text(self.texto, encoding="utf-8")
            self.estado.setText(f"✓ Guardado en {Path(ruta).name}")
        except OSError as e:
            self.estado.setText(_motivo(f"⚠ No se pudo guardar: {e}", 80))
            temas.poner_rol(self.estado, "error")


class DialogoOpcionesExportacion(QDialog):
    """Las opciones que el plugin pidió para exportar, armadas desde lo que declaró (`Plugin.formato(opciones_exportar=...)`).
    Los 5 primeros campos a la vista; el resto, en «Más opciones». `valores()` los devuelve ya con su tipo."""

    def __init__(self, formato, parent=None):
        super().__init__(parent)
        self.formato = formato
        self.setWindowTitle(f"Exportar a {formato.etiqueta}")
        self.setObjectName("dlg_opciones_exportacion")
        self.ensurePolished()
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 50)
        capa = QVBoxLayout(self)
        principal = QFormLayout()
        capa.addLayout(principal)
        self.campos = {}
        mas = None
        for k, (clave, o) in enumerate(formato.opciones.items()):
            campo = self._campo(o)
            self.campos[clave] = campo
            if k < _VISIBLES:
                principal.addRow(o["etiqueta"], campo)
            else:
                if mas is None:
                    mas = Seccion("Más opciones", parent=self)
                    capa.addWidget(mas)
                mas.grilla.addWidget(QLabel(o["etiqueta"]), k - _VISIBLES, 0)
                mas.grilla.addWidget(campo, k - _VISIBLES, 1)
        _pie(self, capa, "Lo que pide el plugin para escribir este formato. Se puede repetir con otros valores.", self.accept)

    @staticmethod
    def _campo(o):
        tipo, defecto = o["tipo"], o["defecto"]
        if tipo == "casilla":
            campo = QCheckBox(checked=defecto)
        elif tipo == "entero":
            campo = QSpinBox(minimum=int(o.get("minimo", -1e6)), maximum=int(o.get("maximo", 1e6)), value=defecto)
        elif tipo == "numero":
            campo = QDoubleSpinBox(minimum=o.get("minimo", -1e6), maximum=o.get("maximo", 1e6), decimals=4, value=defecto)
        elif tipo == "texto":
            campo = QLineEdit(defecto, maxLength=200)
        else:
            campo = QComboBox()
            for clave, texto in o["opciones"].items():
                campo.addItem(texto, clave)
            campo.setCurrentIndex(campo.findData(defecto))
        campo.setToolTip(o["etiqueta"])
        return campo

    def valores(self):
        """{clave: valor} con lo que quedó en cada campo."""
        salida = {}
        for clave, campo in self.campos.items():
            if isinstance(campo, QCheckBox):
                salida[clave] = campo.isChecked()
            elif isinstance(campo, QSpinBox):
                salida[clave] = campo.value()
            elif isinstance(campo, QDoubleSpinBox):
                salida[clave] = campo.value()
            elif isinstance(campo, QLineEdit):
                salida[clave] = campo.text()
            else:
                salida[clave] = campo.currentData()
        return salida


def mostrar_informe(ventana, informe, titulo):
    """Abre el informe sin bloquear la ventana (si hay avisos o errores). Devuelve el diálogo o None."""
    if not hay_para_mostrar(informe):
        return None
    dialogo = DialogoInformeImportacion(informe, titulo, ventana)
    ventana._dialogo_informe = dialogo                      # una referencia: abierto con open(), no se borra solo
    dialogo.finished.connect(lambda _r: setattr(ventana, "_dialogo_informe", None))
    dialogo.finished.connect(dialogo.deleteLater)           # cerrado, se va (no se acumulan como hijos de la ventana)
    dialogo.open()
    return dialogo
