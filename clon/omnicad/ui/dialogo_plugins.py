"""Gestor de instalación y activación de plugins; no ejecuta código de terceros."""
import logging
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QGridLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QVBoxLayout)

from .. import sdk
from .formulario import ANCHO_ETIQUETA, Seccion

_LOG = logging.getLogger(__name__)


def _motivo(exc, tope=140):
    """El error en un renglón, para la línea de estado."""
    texto = " ".join(str(exc).split()) or type(exc).__name__
    return texto if len(texto) <= tope else texto[:tope - 1] + "…"


class DialogoPlugins(QDialog):
    """Selecciona complementos de confianza para el próximo arranque."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Plugins")
        self.setObjectName("dlg_plugins")
        layout = QVBoxLayout(self)
        aviso = QLabel("Activá solo plugins de confianza.\nLos cambios se aplican al reiniciar.\n"
                       "Para actualizar o eliminar, desactivá primero.")
        aviso.setWordWrap(True)
        aviso.setToolTip("Cerrá las otras sesiones de OmniCAD, CLI y MCP.")
        layout.addWidget(aviso)
        self.lista = QListWidget()
        layout.addWidget(self.lista)
        self.instalar = QPushButton("Instalar plugin…")
        self.instalar.setToolTip("Instalar un paquete local de confianza")
        self.instalar.clicked.connect(self._instalar)
        layout.addWidget(self.instalar)
        self.actualizar = QPushButton("Actualizar plugin…")
        self.actualizar.clicked.connect(self._actualizar)
        layout.addWidget(self.actualizar)
        self.eliminar = QPushButton("Eliminar plugin…")
        self.eliminar.clicked.connect(self._eliminar)
        layout.addWidget(self.eliminar)
        self.preferencias = QPushButton("Preferencias…")
        self.preferencias.clicked.connect(self._preferencias)
        layout.addWidget(self.preferencias)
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
        self._editables = set()
        self.lista.currentItemChanged.connect(self._habilitar_edicion)
        self._listar(set(sdk.autorizados()))

    def _listar(self, seleccion):
        self._editables = set()
        self.lista.clear()
        self._items.clear()
        self._habilitar_edicion()
        self.estado.clear()
        try:
            instalados = sdk.plugins_instalados()
            self._editables = sdk.plugins_editables()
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
                if nombre in sdk.ERRORES_CARGA:
                    item.setText(f"{nombre} (no cargó)")
                    item.setToolTip(f"No disponible: {_motivo(sdk.ERRORES_CARGA[nombre], 300)}")
                elif nombre in sdk.CARGADOS:
                    item.setToolTip(sdk.CARGADOS[nombre].descripcion or "Activo")
        self._habilitar_edicion()
        if not instalados:
            self.estado.setText("No hay plugins instalados")
        if "OMNICAD_PLUGINS" in os.environ:
            self.instalar.setEnabled(False)
            self.lista.setEnabled(False)
            self.botones.button(QDialogButtonBox.Ok).setEnabled(False)
            self.estado.setText("Controlado por OMNICAD_PLUGINS")
        return True

    def _nombre_elegido(self):
        return next((n for n, item in self._items.items() if item is self.lista.currentItem()), None)

    def _habilitar_edicion(self, *_):
        nombre = self._nombre_elegido()
        habilitado = nombre in self._editables
        motivo = "No disponible: externo, activo o en uso"
        if nombre is None:
            motivo = "No disponible: elegí un plugin"
        elif "OMNICAD_PLUGINS" in os.environ:
            motivo = "No disponible: configuración externa"
        for boton, texto in ((self.actualizar, "Actualizar el plugin elegido"),
                             (self.eliminar, "Eliminar el plugin elegido")):
            boton.setEnabled(habilitado)
            boton.setToolTip(texto if habilitado else motivo)
        con_preferencias = nombre in sdk.CARGADOS and bool(sdk.CARGADOS[nombre]._preferencias)
        self.preferencias.setEnabled(con_preferencias)
        self.preferencias.setToolTip("Opciones del plugin elegido" if con_preferencias
                                     else "No disponible: el plugin no está activo o no tiene opciones")
        if nombre in sdk.ERRORES_CARGA:
            self.estado.setText(f"No cargó: {_motivo(sdk.ERRORES_CARGA[nombre])}")

    def _preferencias(self):
        nombre = self._nombre_elegido()
        if nombre in sdk.CARGADOS:
            DialogoPreferenciasPlugin(nombre, self).exec()

    def _actualizar(self):
        nombre = self._nombre_elegido()
        if nombre not in self._editables:
            return
        ruta, _ = QFileDialog.getOpenFileName(self, "Actualizar plugin", "", "Paquetes Python (*.whl)")
        if not ruta or QMessageBox.question(self, "Actualizar plugin", "¿Reemplazar? No se puede deshacer.",
                                             QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        # El código nuevo no hereda un tilde puesto sobre la versión anterior.
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked} - {nombre}
        try:
            sdk.actualizar_plugin(nombre, ruta)
        except Exception as exc:
            _LOG.exception("No se pudo actualizar el plugin")
            self.estado.setText(f"No se pudo actualizar: {_motivo(exc)}")
            return
        if self._listar(seleccion):
            self.estado.setText("Plugin actualizado. Marcá para activar.")

    def _eliminar(self):
        nombre = self._nombre_elegido()
        if nombre not in self._editables:
            return
        if QMessageBox.question(self, "Eliminar plugin", "¿Eliminar? Sus diseños necesitarán el plugin.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        seleccion = {n for n, item in self._items.items() if item.checkState() == Qt.Checked}
        try:
            sdk.eliminar_plugin(nombre)
        except Exception as exc:
            _LOG.exception("No se pudo eliminar el plugin")
            self.estado.setText(f"No se pudo eliminar: {_motivo(exc)}")
            return
        if self._listar(seleccion - {nombre}):
            self.estado.setText("Plugin eliminado")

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
        except Exception as exc:
            _LOG.exception("No se pudo instalar el plugin")
            self.estado.setText(f"No se pudo instalar: {_motivo(exc)}")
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


class DialogoPreferenciasPlugin(QDialog):
    """Opciones declaradas con `plugin.preferencia`: cinco a la vista y el resto en «Más opciones»."""

    def __init__(self, nombre, parent=None):
        super().__init__(parent)
        self.nombre = nombre
        self.setWindowTitle(f"Preferencias de {nombre}")
        self.setObjectName("dlg_preferencias_plugin")
        layout = QVBoxLayout(self)
        plugin, valores = sdk.CARGADOS[nombre], sdk.preferencias_de(nombre)
        mas, resumen = Seccion("Más opciones"), []
        principal = QGridLayout()      # como la grilla de «Más opciones», para que las dos columnas queden alineadas
        principal.setHorizontalSpacing(mas.grilla.horizontalSpacing())
        principal.setVerticalSpacing(mas.grilla.verticalSpacing())
        principal.setColumnStretch(1, 1)
        self.controles = {}
        for i, (clave, (etiqueta, defecto, ayuda)) in enumerate(plugin._preferencias.items()):
            valor = valores[clave]
            if type(defecto) is bool:
                control = QCheckBox()
                control.setChecked(valor)
            elif type(defecto) is int:
                control = QSpinBox()
                control.setRange(-10 ** 9, 10 ** 9)
                control.setValue(valor)
            elif type(defecto) is float:
                control = QDoubleSpinBox()
                control.setRange(-1e9, 1e9)
                control.setDecimals(4)
                control.setValue(valor)
            else:
                control = QLineEdit(valor)
                control.setMaxLength(1000)
            control.setObjectName(f"pref_{clave}")
            control.setToolTip(ayuda or etiqueta)
            grilla, fila = (principal, i) if i < 5 else (mas.grilla, i - 5)
            rotulo = QLabel(etiqueta, objectName="etiqueta_cmd", wordWrap=True)
            rotulo.setFixedWidth(ANCHO_ETIQUETA)
            grilla.addWidget(rotulo, fila, 0)
            grilla.addWidget(control, fila, 1)
            if i >= 5 and valor != defecto:
                resumen.append(f"{etiqueta}: {valor}")
            self.controles[clave] = control
        layout.addLayout(principal)
        if len(self.controles) > 5:
            mas.set_resumen(", ".join(resumen))
            self.mas = mas.boton
            layout.addWidget(mas)
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        layout.addWidget(self.estado)
        botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        botones.button(QDialogButtonBox.Ok).setText("Aceptar")
        botones.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botones.accepted.connect(self._guardar)
        botones.rejected.connect(self.reject)
        layout.addWidget(botones)

    def valores(self):
        salida = {}
        for clave, control in self.controles.items():
            if isinstance(control, QCheckBox):
                salida[clave] = control.isChecked()
            elif isinstance(control, (QSpinBox, QDoubleSpinBox)):
                salida[clave] = control.value()
            else:
                salida[clave] = control.text()
        return salida

    def _guardar(self):
        try:
            sdk.guardar_preferencias(self.nombre, self.valores())
        except (OSError, ValueError) as exc:
            _LOG.exception("No se pudieron guardar las preferencias del plugin")
            self.estado.setText(f"No se pudo guardar: {_motivo(exc)}")
            return
        self.accept()
