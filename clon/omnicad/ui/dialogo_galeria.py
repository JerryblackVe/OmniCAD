"""Galería de plugins (P-449): tarjetas con captura, huella verificada y lo que toca cada plugin; un clic instala y activa."""
import logging
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QToolButton, QVBoxLayout,
                               QWidget)

from .. import sdk_galeria
from . import iconos, temas
from .dialogo_plugins import _decir

_LOG = logging.getLogger(__name__)
_ICONO_PERMISO = {"lee": "visualizacion", "cambia": "editar_cara", "archivos": "guardar", "datos": "lista_materiales",
                  "red": "vinculo_movimiento", "programas": "engranaje",
                  "eventos": "secuencias"}
_LADO_ICONO = 16


def _captura(tarjeta, alto):
    """La imagen de la tarjeta, o el ícono de plugins si el ejemplo no trae captura."""
    etiqueta = QLabel(alignment=Qt.AlignCenter)
    etiqueta.setObjectName("galeria_captura")
    etiqueta.setMinimumSize(alto * 4 // 3, alto)
    imagen = QPixmap(tarjeta["screenshot"]) if tarjeta["screenshot"] else QPixmap()
    if imagen.isNull():
        etiqueta.setPixmap(iconos.pixmap("plugins", alto // 2))
    else:
        etiqueta.setPixmap(imagen.scaled(etiqueta.minimumSize(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return etiqueta


def _permiso(permiso):
    """Un permiso es un ícono con 2 a 4 palabras; el nombre completo, al pasar el mouse (UX-3, UX-12)."""
    fila = QWidget()
    fila.setToolTip(permiso["text"])
    caja = QHBoxLayout(fila)
    caja.setContentsMargins(0, 0, temas.ESPACIO_2, 0)
    caja.setSpacing(temas.ESPACIO_1)
    icono = QLabel()
    icono.setPixmap(iconos.pixmap(_ICONO_PERMISO[permiso["key"]], _LADO_ICONO))
    caja.addWidget(icono)
    caja.addWidget(QLabel(permiso["text"]))
    return fila


class DialogoGaleria(QDialog):
    """Los ejemplos de `ejemplos/plugins` como tarjetas: se ve qué toca cada uno antes de instalar (UX-1, UX-3)."""

    def __init__(self, parent=None, carpeta_ejemplos=None):
        super().__init__(parent)
        self.setWindowTitle("Galería de plugins")
        self.setObjectName("dlg_galeria")
        self.ensurePolished()
        self._carpeta = carpeta_ejemplos
        self.setMinimumWidth(self.fontMetrics().averageCharWidth() * 110)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Elegí uno y tocá Instalar. Se activa solo."))
        self.estado = QLabel()
        self.estado.setTextFormat(Qt.PlainText)
        self.botones = {}
        cuerpo = QWidget()
        self._lista = QVBoxLayout(cuerpo)
        self._scroll = scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(cuerpo)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.estado)
        self.texto_ayuda = QLabel("Cada tarjeta dice qué toca el plugin: lee tu diseño, lo cambia, abre archivos…\n"
                                  "«Verificado» quiere decir que el ejemplo es el original, sin cambios.", wordWrap=True)
        self.texto_ayuda.hide()
        temas.poner_rol(self.texto_ayuda, "tenue")
        layout.addWidget(self.texto_ayuda)
        ayuda = QToolButton(text="?", checkable=True, toolTip="Qué hace esta ventana")
        ayuda.toggled.connect(self.texto_ayuda.setVisible)
        cerrar = QPushButton("Cerrar", toolTip="Cerrar (Esc)")
        cerrar.setDefault(True)
        cerrar.clicked.connect(self.accept)
        pie = QHBoxLayout()
        pie.addWidget(ayuda)
        pie.addStretch(1)
        pie.addWidget(cerrar)
        layout.addLayout(pie)
        self._llenar()
        self.resize(self.minimumWidth(), self.fontMetrics().lineSpacing() * 30)

    def _llenar(self):
        while (item := self._lista.takeAt(0)) is not None:
            if item.widget():
                item.widget().deleteLater()
        self.botones.clear()
        try:
            tarjetas = sdk_galeria.listar(self._carpeta)
        except Exception:
            _LOG.exception("No se pudo leer la galería")
            _decir(self.estado, "No se pudo leer la galería", True)
            return
        if not tarjetas:
            self._lista.addWidget(QLabel("No disponible: esta instalación no trae ejemplos."))
        for tarjeta in tarjetas:
            self._lista.addWidget(self._tarjeta(tarjeta))
        self._lista.addStretch(1)
        self._ancho_para_las_tarjetas()

    def _ancho_para_las_tarjetas(self):
        """B-1163: sin barra horizontal, una tarjeta más ancha que la ventana deja «Instalar» cortado: el ancho mínimo
        es el de lo que de verdad contiene la tarjeta (captura, permisos y botón), con el marco y la barra vertical."""
        margen = self.layout().contentsMargins()
        pedido = (self._scroll.widget().minimumSizeHint().width() + 2 * self._scroll.frameWidth()
                  + self._scroll.verticalScrollBar().sizeHint().width() + margen.left() + margen.right())
        self.setMinimumWidth(max(self.minimumWidth(), pedido))

    def _tarjeta(self, t):
        marco = QFrame()
        marco.setObjectName("tarjeta_galeria")
        fila = QHBoxLayout(marco)
        fila.addWidget(_captura(t, self.fontMetrics().lineSpacing() * 5))
        texto = QVBoxLayout()
        titulo = QLabel(t["title"])
        titulo.setObjectName("galeria_titulo")
        texto.addWidget(titulo)
        descripcion = QLabel(t["description"], wordWrap=True)
        descripcion.setToolTip(t["description"])
        temas.poner_rol(descripcion, "tenue")
        texto.addWidget(descripcion)
        permisos = QHBoxLayout()
        permisos.setContentsMargins(0, 0, 0, 0)
        for permiso in t["permissions"]:
            permisos.addWidget(_permiso(permiso))
        permisos.addStretch(1)
        texto.addLayout(permisos)
        texto.addWidget(self._huella(t))
        fila.addLayout(texto, 1)
        boton = QPushButton("Instalar")
        boton.setObjectName(f"galeria_instalar_{t['id']}")
        boton.setToolTip(f"Instalar y activar «{t['title']}»")
        if t["installed"]:
            boton.setText("Instalado")
            boton.setEnabled(False)
        elif t["verified"] is False:
            boton.setEnabled(False)
            boton.setToolTip("No disponible: el ejemplo cambió")
        boton.clicked.connect(lambda _=False, id_plugin=t["id"]: self._instalar(id_plugin))
        self.botones[t["id"]] = boton
        fila.addWidget(boton, 0, Qt.AlignVCenter)
        return marco

    @staticmethod
    def _huella(t):
        corta = t["fingerprint"][:12]
        if t["verified"]:
            etiqueta, rol, ayuda = QLabel("✔ Verificado"), "ok", f"Es el original. Huella {corta}"
        elif t["verified"] is False:
            etiqueta, rol, ayuda = QLabel("⚠ Cambiado"), "error", f"No coincide con el original. Huella {corta}"
        else:
            etiqueta, rol, ayuda = QLabel("Sin verificar"), "tenue", f"Todavía no tiene huella de referencia. Huella {corta}"
        etiqueta.setToolTip(ayuda)
        temas.poner_rol(etiqueta, rol)
        return etiqueta

    def _instalar(self, id_plugin):
        try:
            sdk_galeria.instalar(id_plugin, carpeta_ejemplos=self._carpeta)
        except Exception as exc:
            _LOG.exception("No se pudo instalar desde la galería")
            _decir(self.estado, f"No se pudo instalar: {' '.join(str(exc).split())}", True)
            return
        self._llenar()
        _decir(self.estado, "Instalado. Está en UTILIDADES › COMPLEMENTOS", ok=True)
