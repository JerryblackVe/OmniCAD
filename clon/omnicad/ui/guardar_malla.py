# -*- coding: utf-8 -*-
"""Diálogo Guardar como malla (Save As Mesh / 3D Print de Fusion)."""
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QVBoxLayout, QWidget)

from .formulario import NumeroDecimal     # B-202: acepta «0.25» y «0,25»
from ..io_archivos import exportar as ex
from ..nucleo import geometria as geo
from ..timeline.ops_ensamblar import cuerpos_ocultos
from .dialogos import _combo


def ocultos_de_ventana(ventana, cuerpos):
    """Ids de los cuerpos que la ventana no muestra: ojos del navegador, incluidos «Cuerpos» y el del documento."""
    doc = getattr(ventana, "doc", None)
    if doc is None:
        return set()
    vis = getattr(ventana, "vis", None)
    if vis and not (vis["todo"] and vis["cuerpos"]):
        return {c.id for c in cuerpos}
    guardados = doc.propiedades.get("__navegador__", {}).get("ocultos", [])
    return cuerpos_ocultos(doc.estado_final, getattr(ventana, "ocultos", guardados))


class DialogoGuardarMalla(QDialog):
    _recuento_listo = Signal(int, int, str, bool)      # (vuelta, triángulos, texto, válido): llega del hilo del cálculo

    def __init__(self, cuerpos, seleccionados=(), nombres=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Guardar como malla")
        self.setMinimumWidth(440)
        self._cuerpos = list(cuerpos)
        self.triangulos = 0
        self._vuelta = 0
        self._recuento_listo.connect(self._mostrar_recuento)
        self.objetos = QListWidget()
        # B-942: se tildan solo los visibles; lo elegido a mano que está todo oculto se respeta (clic derecho sobre él).
        ocultos = ocultos_de_ventana(parent, self._cuerpos)
        elegidos = {c.id for c in self._cuerpos if c.id in seleccionados}
        tildados = elegidos - ocultos or elegidos or {c.id for c in self._cuerpos} - ocultos
        for c in self._cuerpos:
            nombre = (nombres or {}).get(c.id, c.nombre)
            item = QListWidgetItem(f"{nombre} (oculto)" if c.id in ocultos else nombre, self.objetos)
            item.setData(Qt.UserRole, c.id)
            item.setCheckState(Qt.Checked if c.id in tildados else Qt.Unchecked)
        self.objetos.setMaximumHeight(140)
        self.tipo_envio = _combo({"exportar": "Exportar", "utilidad": "Utilidad de impresión"}, "exportar")
        self.utilidades = ex.utilidades_impresion()
        self.aplicacion_combo = _combo({**{n: n for n in self.utilidades}, "": "Personalizada…"})
        self.aplicacion_ruta = QLineEdit()
        self.aplicacion_ruta.setPlaceholderText("Ruta del programa")
        examinar = QPushButton("…")
        examinar.setFixedWidth(28)
        examinar.clicked.connect(self._examinar_aplicacion)
        self.aplicacion = QWidget()
        fila = QHBoxLayout(self.aplicacion)
        fila.setContentsMargins(0, 0, 0, 0)
        for w in (self.aplicacion_combo, self.aplicacion_ruta, examinar):
            fila.addWidget(w)
        self.aviso_aplicacion = QLabel()
        self.aviso_aplicacion.setWordWrap(True)
        self.formato = _combo(ex.FORMATOS_MALLA, "stl_binario")
        self.unidad = _combo({k: f"{v} ({k})" if k != v else k for k, v in ex.UNIDADES_MALLA.items()}, "mm")
        self.estructura = _combo({"un_archivo": "Un archivo", "uno_por_cuerpo": "Uno por cuerpo"})
        self.refinamiento = _combo({"bajo": "Bajo", "medio": "Medio", "alto": "Alto",
                                    "personalizado": "Personalizado"}, "personalizado")
        formulario = QFormLayout()
        for texto, campo in (("Tipo", self.tipo_envio), ("Aplicación", self.aplicacion),
                             ("", self.aviso_aplicacion), ("Objeto", self.objetos), ("Formato", self.formato),
                             ("Unidad", self.unidad), ("Estructura", self.estructura),
                             ("Refinado", self.refinamiento)):
            formulario.addRow(texto, campo)
        self._formulario = formulario
        self.personalizado = QGroupBox("Controles personalizados")
        controles = QFormLayout(self.personalizado)
        self.campos = {}
        for clave, texto, valor, minimo, maximo, sufijo in (
                ("desviacion", "Desviación de superficie", 0.02, 0.000001, 1e6, " mm"),
                ("angulo", "Desviación de normal", ex.ANGULO_MALLA, 0.000001, 179.999999, "°"),
                ("longitud_maxima", "Longitud máxima de arista", 0.0, 0.0, 1e6, " mm"),
                ("relacion_aspecto", "Relación de aspecto", 0.0, 0.0, 1e6, "")):
            campo = NumeroDecimal()
            campo.setDecimals(9)
            campo.setRange(minimo, maximo)
            campo.setValue(valor)
            campo.setSuffix(sufijo)
            campo.setKeyboardTracking(False)
            if minimo == 0:
                campo.setSpecialValueText("Sin límite")
            controles.addRow(texto, campo)
            self.campos[clave] = campo
        self.campos["relacion_aspecto"].setToolTip("Arista mayor / altura menor; mayor que 1,154701, o 0 sin límite.")
        self.recuento = QLabel()
        self.recuento.setWordWrap(True)
        self.botones = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.botones.button(QDialogButtonBox.Ok).setText("Aceptar")
        self.botones.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.botones.accepted.connect(self.accept)
        self.botones.rejected.connect(self.reject)
        caja = QVBoxLayout(self)
        caja.addLayout(formulario)
        caja.addWidget(self.personalizado)
        caja.addWidget(self.recuento)
        caja.addWidget(self.botones)
        self._temporizador = QTimer(self)
        self._temporizador.setSingleShot(True)
        self._temporizador.setInterval(180)
        self._temporizador.timeout.connect(self._actualizar_recuento)
        self.tipo_envio.currentIndexChanged.connect(self._actualizar_aplicacion)
        self.aplicacion_combo.currentIndexChanged.connect(self._actualizar_aplicacion)
        self.aplicacion_ruta.textChanged.connect(self._actualizar_aplicacion)
        self.objetos.itemChanged.connect(self._programar_recuento)
        self.refinamiento.currentIndexChanged.connect(self._programar_recuento)
        for campo in self.campos.values():
            campo.valueChanged.connect(self._programar_recuento)
        self._actualizar_aplicacion()
        self._actualizar_recuento()

    def tipo(self):
        """'exportar' (guarda el archivo) o 'utilidad' (lo guarda y lo abre en la utilidad de impresión)."""
        return self.tipo_envio.currentData()

    def aplicacion_elegida(self):
        """Nombre de la utilidad instalada o ruta de la Personalizada; '' si no hay ninguna válida."""
        if self.aplicacion_combo.currentData():
            return self.aplicacion_combo.currentData()
        ruta = self.aplicacion_ruta.text().strip()
        return ruta if Path(ruta).is_file() else ""

    def _examinar_aplicacion(self):
        ruta, _ = QFileDialog.getOpenFileName(self, "Utilidad de impresión", "", "Programas (*.exe);;Todos (*)")
        if ruta:
            self.aplicacion_ruta.setText(ruta)

    def _actualizar_aplicacion(self):
        utilidad = self.tipo() == "utilidad"
        self._formulario.setRowVisible(self.aplicacion, utilidad)
        self.aplicacion_ruta.setVisible(not self.aplicacion_combo.currentData())
        elegida = self.aplicacion_elegida()
        self.aviso_aplicacion.setText("" if elegida or not utilidad else
                                      "No hay una utilidad de impresión elegida: solo se guardará el archivo, sin abrirlo.")
        self._formulario.setRowVisible(self.aviso_aplicacion, utilidad and not elegida)

    def cuerpos_elegidos(self):
        """Cuerpos marcados para exportar, en el orden del documento."""
        return [c for i, c in enumerate(self._cuerpos) if self.objetos.item(i).checkState() == Qt.Checked]

    def opciones(self):
        """Opciones compartidas con io_archivos.exportar_malla. `propiedades`: nombres y colores del documento, copiados
        porque se escribe en otro hilo (B-939)."""
        doc = getattr(self.parent(), "doc", None)
        return dict(propiedades={k: dict(v) for k, v in doc.propiedades.items()} if doc else None,
                    formato=self.formato.currentData(), unidades=self.unidad.currentData(),
                    estructura=self.estructura.currentData(), refinamiento=self.refinamiento.currentData(),
                    **{k: campo.value() for k, campo in self.campos.items()})

    def _programar_recuento(self):
        self.botones.button(QDialogButtonBox.Ok).setEnabled(False)
        self.personalizado.setEnabled(self.refinamiento.currentData() == "personalizado")
        self.recuento.setText("Calculando triángulos…")
        self._temporizador.start()

    def _actualizar_recuento(self):
        """Cuenta los triángulos en otro hilo (B-882: teselar todos los cuerpos en el hilo de la ventana la trababa
        ~1,4 s por cambio). `preparar_mallas` trabaja sobre una copia de cada cuerpo; solo vale la última vuelta."""
        opciones = self.opciones()
        for k in ("formato", "unidades", "estructura", "propiedades"):
            opciones.pop(k)
        cuerpos = self.cuerpos_elegidos()
        self._vuelta += 1
        vuelta = self._vuelta
        self.botones.button(QDialogButtonBox.Ok).setEnabled(False)
        self.recuento.setText("Calculando triángulos…")

        emitir = self._recuento_listo.emit     # B-1591: el hilo no guarda `self` (un QDialog)

        def contar():
            try:
                n = sum(len(m.caras) for m in ex.preparar_mallas(cuerpos, **opciones))
                resultado = (n, f"Triángulos: {n}", True)
            except (geo.ErrorGeometria, ex.ErrorExportacion, RuntimeError) as e:
                resultado = (0, str(e), False)
            try:
                emitir(vuelta, *resultado)
            except RuntimeError:        # el diálogo ya se cerró y se destruyó
                pass
        threading.Thread(target=contar, daemon=True, name="recuento_malla").start()

    def _mostrar_recuento(self, vuelta, triangulos, texto, valido):
        if vuelta != self._vuelta:      # llegó una cuenta vieja: otra más nueva está en camino
            return
        self.triangulos = triangulos
        self.recuento.setText(texto)
        self.botones.button(QDialogButtonBox.Ok).setEnabled(valido)
