"""Gestor de activación de plugins instalados; no ejecuta código de terceros."""
import logging
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from .. import sdk

_LOG = logging.getLogger(__name__)


class DialogoPlugins(QDialog):
    """Selecciona complementos de confianza para el próximo arranque."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Plugins")
        self.setObjectName("dlg_plugins")
        layout = QVBoxLayout(self)
        aviso = QLabel("Activá solo plugins de confianza.\nLos cambios se aplican al reiniciar.")
        aviso.setWordWrap(True)
        layout.addWidget(aviso)
        self.lista = QListWidget()
        layout.addWidget(self.lista)
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        layout.addWidget(self.estado)
        self.botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.botones.button(QDialogButtonBox.Ok).setText("Aceptar")
        self.botones.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.botones.accepted.connect(self._guardar)
        self.botones.rejected.connect(self.reject)
        layout.addWidget(self.botones)
        self._items = {}
        try:
            instalados = sdk.plugins_instalados()
        except Exception:
            _LOG.exception("No se pudieron descubrir plugins")
            self.estado.setText("No se pudieron listar los plugins")
            self.botones.button(QDialogButtonBox.Ok).setEnabled(False)
            return
        seleccion = set(sdk.autorizados())
        for nombre in sorted(set(instalados) | seleccion):
            cantidad = instalados.get(nombre, 0)
            texto = nombre if cantidad == 1 else f"{nombre} (no disponible)"
            item = QListWidgetItem(texto, self.lista)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if nombre in seleccion and cantidad == 1 else Qt.Unchecked)
            if cantidad != 1:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
                item.setToolTip("No disponible: ausente o duplicado")
            else:
                self._items[nombre] = item
        if not instalados:
            self.estado.setText("No hay plugins instalados")
        if "OMNICAD_PLUGINS" in os.environ:
            self.lista.setEnabled(False)
            self.botones.button(QDialogButtonBox.Ok).setEnabled(False)
            self.estado.setText("Controlado por OMNICAD_PLUGINS")

    def _guardar(self):
        nombres = [n for n, item in self._items.items() if item.checkState() == Qt.Checked]
        try:
            sdk.guardar_autorizados(nombres)
        except Exception:
            _LOG.exception("No se pudo guardar la selección de plugins")
            self.estado.setText("No se pudo guardar la selección")
            return
        self.accept()
