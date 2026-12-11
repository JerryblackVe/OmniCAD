"""«Pedile a la IA tu herramienta» (P-448): la persona cuenta qué quiere y sale el pedido listo para cualquier IA.

No llama a ninguna IA ni gasta nada: copia el texto o lo deja escrito en el panel del Asistente sin enviarlo (enviar
es de la persona, con su cuenta). Lo que la IA entregue se instala después en Archivo › Plugins."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QToolButton, QVBoxLayout

from .. import sdk_pedido
from . import temas
from .dialogo_plugins import _decir

_SIN_TEXTO = "No disponible: contá primero qué querés"


def _ventana_con_asistente(widget):
    """La ventana principal que sabe mostrar el panel del Asistente, o None si este diálogo está suelto."""
    while widget is not None:
        if hasattr(widget, "mostrar_asistente"):
            return widget
        widget = widget.parent()
    return None


class DialogoPedidoIA(QDialog):
    """Una caja de texto y un botón: «Copiar pedido» (UX-1, UX-2)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Pedile a la IA tu herramienta")
        self.setObjectName("dlg_pedido_ia")
        self.ensurePolished()
        self._ventana = _ventana_con_asistente(parent)
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 80)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Contá con tus palabras qué herramienta querés."))
        self.campo = QPlainTextEdit()
        self.campo.setObjectName("pedido_ia_texto")
        self.campo.setPlaceholderText("Ej.: una herramienta que me diga cuánto pesa mi pieza si es de aluminio")
        self.campo.setAccessibleName("Qué herramienta querés")
        self.campo.setTabChangesFocus(True)
        self.campo.setMinimumHeight(self.fontMetrics().lineSpacing() * 6)
        layout.addWidget(self.campo, 1)
        self.vista = QPlainTextEdit(readOnly=True)
        self.vista.setObjectName("pedido_ia_vista")
        self.vista.setMinimumHeight(self.fontMetrics().lineSpacing() * 10)
        self.vista.hide()
        layout.addWidget(self.vista, 1)
        acciones = QHBoxLayout()
        self.copiar = QPushButton("Copiar pedido")
        self.copiar.setObjectName("pedido_ia_copiar")
        self.copiar.clicked.connect(self._copiar)
        acciones.addWidget(self.copiar)
        self.escribir = QPushButton("Escribirlo en el asistente")
        self.escribir.setObjectName("pedido_ia_asistente")
        self.escribir.clicked.connect(self._escribir)
        self.escribir.setVisible(self._ventana is not None)
        acciones.addWidget(self.escribir)
        self.ver = QToolButton(text="Ver el pedido", checkable=True, toolTip="Mirar el texto completo antes de copiarlo")
        self.ver.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.ver.toggled.connect(self._ver)
        acciones.addWidget(self.ver)
        acciones.addStretch(1)
        layout.addLayout(acciones)
        self.estado = QLabel()
        self.estado.setTextFormat(Qt.PlainText)
        layout.addWidget(self.estado)
        self.texto_ayuda = QLabel("Se arma un pedido para la IA que uses. No se envía nada solo.\n"
                                  "Lo que te devuelva se instala en Archivo › Plugins.\n"
                                  "Un plugin corre dentro de OmniCAD: instalá solo lo que entendés o te da confianza.",
                                  wordWrap=True)
        self.texto_ayuda.hide()
        temas.poner_rol(self.texto_ayuda, "tenue")
        layout.addWidget(self.texto_ayuda)
        ayuda = QToolButton(text="?", checkable=True, toolTip="Qué hace esta ventana")
        ayuda.toggled.connect(self.texto_ayuda.setVisible)
        cerrar = QPushButton("Cerrar", toolTip="Cerrar (Esc)")
        cerrar.setAutoDefault(False)
        cerrar.clicked.connect(self.accept)
        pie = QHBoxLayout()
        pie.addWidget(ayuda)
        pie.addStretch(1)
        pie.addWidget(cerrar)
        layout.addLayout(pie)
        self.setTabOrder(self.campo, self.copiar)
        self.campo.textChanged.connect(self._al_escribir)
        self._al_escribir()

    def pedido(self):
        """El pedido armado con lo escrito; ValueError si no hay nada escrito."""
        return sdk_pedido.armar_pedido(self.campo.toPlainText())

    def _al_escribir(self):
        hay = bool(self.campo.toPlainText().strip())
        for boton, normal in ((self.copiar, "Copiar el pedido para pegarlo en tu IA"),
                              (self.escribir, "Dejar el pedido escrito en el Asistente, sin enviarlo")):
            boton.setEnabled(hay)
            boton.setToolTip(normal if hay else _SIN_TEXTO)
        self.estado.setText("")
        if self.ver.isChecked():
            self._ver(True)

    def _ver(self, visible):
        self.vista.setVisible(visible)
        if visible:
            try:
                self.vista.setPlainText(self.pedido())
            except ValueError:
                self.vista.setPlainText("")

    def _copiar(self):
        try:
            QGuiApplication.clipboard().setText(self.pedido())
        except ValueError as exc:
            _decir(self.estado, str(exc), True)
            return
        _decir(self.estado, "Copiado. Pegalo en tu IA", ok=True)

    def _escribir(self):
        try:
            pedido = self.pedido()
        except ValueError as exc:
            _decir(self.estado, str(exc), True)
            return
        self._ventana.mostrar_asistente(True)
        campo = getattr(self._ventana.asistente, "campo", None)
        if campo is None:
            _decir(self.estado, "No se pudo abrir el asistente", True)
            return
        campo.setPlainText(pedido)
        campo.setFocus()
        _decir(self.estado, "Escrito en el Asistente. Revisalo y enviá vos", ok=True)
