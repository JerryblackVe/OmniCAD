"""Gestor de instalación y activación de plugins; no ejecuta código de terceros."""
import logging
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout)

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
        self.instalar = QPushButton("Instalar plugin…")
        self.instalar.setToolTip("Instalar un paquete local de confianza")
        self.instalar.clicked.connect(self._instalar)
        layout.addWidget(self.instalar)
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
        self._listar(set(sdk.autorizados()))

    def _listar(self, seleccion):
        self.lista.clear()
        self._items.clear()
        self.estado.clear()
        try:
            instalados = sdk.plugins_instalados()
        except Exception:
            _LOG.exception("No se pudieron descubrir plugins")
            self.estado.setText("No se pudieron listar los plugins")
            self.botones.button(QDialogButtonBox.Ok).setEnabled(False)
            self.instalar.setEnabled(False)
            return False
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
            self.instalar.setEnabled(False)
            self.lista.setEnabled(False)
            self.botones.button(QDialogButtonBox.Ok).setEnabled(False)
            self.estado.setText("Controlado por OMNICAD_PLUGINS")
        return True

    def _instalar(self):
        ruta, _ = QFileDialog.getOpenFileName(self, "Instalar plugin", "", "Paquetes Python (*.whl)")
        if not ruta:
            return
        respuesta = QMessageBox.question(self, "Instalar plugin", "¿Instalar este plugin de confianza?\nLa copia se guarda aunque canceles.",
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if respuesta != QMessageBox.Yes:
            return
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        try:
            sdk.instalar_plugin(ruta)
        except Exception:
            _LOG.exception("No se pudo instalar el plugin")
            self.estado.setText("No disponible: paquete inválido o repetido")
            return
        if self._listar(seleccion):
            self.estado.setText("Plugin instalado. Marcá para activar.")

    def _guardar(self):
        nombres = [n for n, item in self._items.items() if item.checkState() == Qt.Checked]
        try:
            sdk.guardar_autorizados(nombres)
        except Exception:
            _LOG.exception("No se pudo guardar la selección de plugins")
            self.estado.setText("No se pudo guardar la selección")
            return
        self.accept()
