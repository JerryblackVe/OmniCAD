"""P-579: los firmantes de confianza de los plugins (firma de .whl, P-516): ver, agregar y quitar.

La misma lista sirve de página de Preferencias y de ventana suelta desde Archivo › Administrar plugins. Agregar o quitar
se guarda en el acto (no espera a Aceptar): es una lista de esta PC, no una preferencia de la interfaz."""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from .. import sdk_firmas_whl
from . import temas

_AYUDA = "Un plugin firmado por alguien de esta lista se muestra «de confianza». Agregá solo claves que te dio su autor por otro canal."


def _linea(firmante):
    return f"{firmante['name']} · huella {firmante['fingerprint'][:16]}"


class DialogoAgregarFirmante(QDialog):
    """Nombre y clave pública (64 letras) de quien firma. Confiar es decisión de la persona: las herramientas del agente no pasan por acá
    (docs/brechas_mcp.md)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Agregar firmante de confianza")
        self.setObjectName("dlg_agregar_firmante")
        self.ensurePolished()
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 70)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.nombre = QLineEdit(placeholderText="Ana", maxLength=100, toolTip="Cómo querés ver a este firmante (hasta 100 letras)")
        self.clave = QLineEdit(placeholderText="64 letras y números (a-f, 0-9)",
                               toolTip="La clave pública que te dio el autor del plugin")
        form.addRow("Nombre", self.nombre)
        form.addRow("Clave pública", self.clave)
        layout.addLayout(form)
        self.estado = QLabel()
        self.estado.setTextFormat(Qt.PlainText)
        layout.addWidget(self.estado)
        from .dialogo_plugins import _pie
        _pie(self, layout, "Confiá solo en claves que te dio su autor por otro canal. Podés quitarlas cuando quieras.",
             self._guardar)
        self.boton_ok.setToolTip("Agregar a la lista (Enter)")

    def _guardar(self):
        from .dialogo_plugins import _decir
        clave, nombre = self.clave.text().strip().lower(), self.nombre.text().strip()
        if not nombre:
            _decir(self.estado, "Poné un nombre para este firmante.", True)
        elif not re.fullmatch(r"[0-9a-f]{64}", clave):
            _decir(self.estado, "La clave tiene 64 letras y números (a-f, 0-9).", True)
        else:
            try:
                sdk_firmas_whl.confiar(clave, nombre)
            except OSError as exc:
                _decir(self.estado, f"No se pudo guardar: {exc}", True)
            else:
                self.accept()


class PaginaFirmantes(QWidget):
    def __init__(self, parent=None, ayuda=True):
        """`ayuda=False` cuando la página de Preferencias ya dice lo mismo arriba."""
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if ayuda:
            texto = QLabel(_AYUDA, wordWrap=True)
            temas.poner_rol(texto, "tenue")
            layout.addWidget(texto)
        self.lista = QListWidget(accessibleName="Firmantes de confianza")
        self.lista.setMinimumHeight(self.fontMetrics().lineSpacing() * 6)
        layout.addWidget(self.lista, 1)
        botones = QHBoxLayout()
        self.agregar = QPushButton("Agregar…", toolTip="Confiar en una clave pública nueva")
        self.agregar.setAutoDefault(False)
        self.agregar.clicked.connect(self._agregar)
        self.quitar = QPushButton("Quitar", toolTip="Dejar de confiar en el firmante elegido")
        self.quitar.setAutoDefault(False)
        self.quitar.clicked.connect(self._quitar)
        botones.addWidget(self.agregar)
        botones.addWidget(self.quitar)
        botones.addStretch(1)
        layout.addLayout(botones)
        self.estado = QLabel()
        self.estado.setTextFormat(Qt.PlainText)
        layout.addWidget(self.estado)
        self.lista.currentItemChanged.connect(lambda *_: self._habilitar())
        self.refrescar()

    def refrescar(self):
        self.lista.clear()
        for firmante in sdk_firmas_whl.claves_confiables():
            self.lista.addItem(_linea(firmante))
            self.lista.item(self.lista.count() - 1).setData(Qt.UserRole, firmante["fingerprint"])
            self.lista.item(self.lista.count() - 1).setToolTip(f"Huella SHA-256: {firmante['fingerprint']}")
        if not self.lista.count():
            self.estado.setText("Todavía no confiás en ningún firmante.")
            temas.poner_rol(self.estado, "tenue")
        self._habilitar()

    def _habilitar(self):
        elegido = self.lista.currentItem() is not None
        self.quitar.setEnabled(elegido)
        self.quitar.setToolTip("Dejar de confiar en el firmante elegido" if elegido else "No disponible: elegí un firmante")

    def _agregar(self):
        from .dialogo_plugins import _decir
        dialogo = DialogoAgregarFirmante(self)
        if dialogo.exec() == QDialog.Accepted:
            self.refrescar()
            _decir(self.estado, f"Ahora confiás en {dialogo.nombre.text().strip()}", ok=True)

    def _quitar(self):
        from .dialogo_plugins import _decir
        item = self.lista.currentItem()
        if item is None:
            return
        huella = item.data(Qt.UserRole)
        nombre = next((c["name"] for c in sdk_firmas_whl.claves_confiables() if c["fingerprint"] == huella), "este firmante")
        caja = QMessageBox(QMessageBox.Question, "Quitar firmante", f"¿Dejar de confiar en {nombre} (huella {huella[:8]})? "
                           "Para volver a confiar vas a necesitar su clave pública.", QMessageBox.Yes | QMessageBox.No, self)
        caja.setTextFormat(Qt.PlainText)             # el nombre lo escribió alguien: nunca como HTML
        caja.setDefaultButton(QMessageBox.No)
        if caja.exec() != QMessageBox.Yes:
            return
        sdk_firmas_whl.olvidar(huella)
        self.refrescar()
        _decir(self.estado, f"Ya no confiás en {nombre}", ok=True)


class DialogoFirmantes(QDialog):
    """La lista suelta, desde Archivo › Administrar plugins."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Firmantes de confianza")
        self.setObjectName("dlg_firmantes")
        self.ensurePolished()
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 70)
        layout = QVBoxLayout(self)
        self.pagina = PaginaFirmantes(self)
        layout.addWidget(self.pagina, 1)
        cerrar = QPushButton("Cerrar", toolTip="Cerrar (Esc)")
        cerrar.clicked.connect(self.accept)
        fila = QHBoxLayout()
        fila.addStretch(1)
        fila.addWidget(cerrar)
        layout.addLayout(fila)
