"""Lo que un plugin pone en la vista (SDK 1.14): sus dibujos, con `Visor3D.set_capa`, y los controles flotantes de su
tarjeta. El valor de cada control es el del campo de la tarjeta: acá no se guarda nada."""
import weakref

import numpy as np
import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider

from .. import sdk_vista
from ..timeline.parametros import ErrorExpresion
from . import temas

CAPA_TARJETA = "plugin_tarjeta"
_TOKENS = {"acento": "acento", "ok": "ok", "aviso": "aviso", "error": "error", "guia": "texto_tenue"}
_NUMEROS = ("longitud", "angulo", "escalar", "entero", "deslizador")
_SUFIJOS = {"longitud": " mm", "angulo": " deg"}


def pintar(visor, nombre, dibujos):
    """Los `dibujos` de un plugin como capa `nombre` del visor; vacío la borra."""
    capas, rotulos = sdk_vista.primitivas(dibujos)
    visor.set_capa(nombre, [(tipo, np.asarray(puntos, float), temas.rgb_f(temas.color(_TOKENS[color])), extra)
                            for tipo, puntos, color, extra in capas])
    visor.set_etiquetas(nombre, rotulos)


def pintar_capas_documento(visor, doc):
    """Las capas que los plugins dejaron en `doc` (`Plugin.mostrar`); borra las que ya no están."""
    capas = sdk_vista.capas(doc) if doc is not None else {}
    for nombre in getattr(visor, "_capas_documento", set()) - set(capas):
        pintar(visor, nombre, ())
    for nombre, dibujos in capas.items():
        pintar(visor, nombre, dibujos)
    visor._capas_documento = set(capas)


def escuchar(ventana):
    """La ventana se entera cuando un plugin cambia las capas de su documento. El aviso viaja por una señal, así una
    tarea en otro hilo no toca Qt."""
    ref = weakref.ref(ventana)

    def avisar(doc):
        v = ref()
        if v is None or not shiboken6.isValid(v):
            sdk_vista.OYENTES.remove(avisar)
        elif doc is v.doc:
            v.capas_de_plugin.emit()

    sdk_vista.OYENTES.append(avisar)
    ventana.capas_de_plugin.connect(ventana.pintar_capas_de_plugin)     # método de la ventana: en su hilo


class _Control(QFrame):
    """Un control flotante: `ponga(valor)` lo refresca y, al usarlo, escribe en la tarjeta."""

    def __init__(self, visor, etiqueta):
        super().__init__(visor, objectName="controles_vista")
        self.fila = QHBoxLayout(self)
        self.fila.setContentsMargins(8, 4, 8, 4)
        self.setToolTip(etiqueta)
        self.punto = None

    def agregar(self, *widgets):
        for w in widgets:
            w.setToolTip(self.toolTip())
            self.fila.addWidget(w)


class ControlesEnVista(QObject):
    """Los controles y dibujos de la tarjeta de un comando mientras está abierta. `ancla(ancla, valores)` da el punto
    3D de un ancla (None si lo elegido todavía no la da)."""

    def __init__(self, panel, ancla):
        super().__init__(panel)
        self.panel, self.visor, self.ancla = panel, panel.visor, ancla
        self.comando = panel.comando
        self.items = []        # (clave, tipo, extras, control, widget de control, _Control)
        self._aviso = ""
        for clave, etiqueta, tipo, extras, control in sdk_vista.controles_de(self.comando.CAMPOS_SDK):
            self.items.append(self._armar(clave, etiqueta, tipo, extras, control))
        self.visor.camara_cambiada.connect(self.ubicar)
        panel.previa.connect(self._tras_previa)
        self.visor.installEventFilter(self)
        self.actualizar()

    # ------------------------------------------------------------ armado
    def _armar(self, clave, etiqueta, tipo, extras, control):
        boton = isinstance(control, sdk_vista.BotonVista)
        caja = _Control(self.visor, control.texto if boton else etiqueta)
        if boton:
            w = QPushButton(control.texto)
            w.clicked.connect(lambda _=False, p=control.poner: [self.panel.set_valor(k, v) for k, v in p.items()])
            caja.agregar(w)
        elif tipo == "casilla":
            w = QCheckBox(etiqueta)
            w.toggled.connect(lambda v, c=clave: self.panel.set_valor(c, v))
            caja.agregar(w)
        elif tipo == "opciones":
            w = QComboBox()
            for k, texto in extras["opciones"].items():
                w.addItem(texto, k)
            w.currentIndexChanged.connect(lambda _i, c=clave, w=w: self.panel.set_valor(c, w.currentData()))
            caja.agregar(QLabel(etiqueta), w)
        elif tipo == "calculado":
            w = QLabel()
            caja.agregar(QLabel(etiqueta), w)
        elif tipo in _NUMEROS and "minimo" in extras and "maximo" in extras:
            decimales = 0 if tipo == "entero" else extras.get("decimales", 0 if tipo == "deslizador" else 1)
            paso = 10 ** decimales
            w = QSlider(Qt.Horizontal)
            w.setRange(round(extras["minimo"] * paso), round(extras["maximo"] * paso))
            w.setFixedWidth(120)
            w.valor = QLabel()
            w.paso, w.decimales = paso, decimales
            w.valueChanged.connect(lambda n, c=clave, t=tipo, w=w: self._deslizado(c, t, w, n))
            caja.agregar(QLabel(etiqueta), w, w.valor)
        else:
            w = QLineEdit()
            w.setFixedWidth(90)
            w.editingFinished.connect(lambda c=clave, w=w: w.isModified() and self.panel.set_valor(c, w.text()))
            caja.agregar(QLabel(etiqueta), w)
        return clave, tipo, extras, control, w, caja

    def _deslizado(self, clave, tipo, deslizador, n):
        valor = n / deslizador.paso
        deslizador.valor.setText(f"{valor:g}")
        if tipo in ("entero", "deslizador"):
            self.panel.set_valor(clave, round(valor) if not deslizador.decimales else valor)
        else:                       # con unidad: un número suelto tomaría la del documento
            self.panel.set_valor(clave, f"{valor:g}{_SUFIJOS.get(tipo, '')}")

    # ------------------------------------------------------------ valores → controles
    def actualizar(self):
        """Pone en cada control el valor de la tarjeta, repinta los dibujos del plugin y reubica."""
        valores = self.panel.valores
        for clave, tipo, extras, control, w, _caja in self.items:
            if isinstance(control, sdk_vista.BotonVista):
                continue
            w.blockSignals(True)
            if tipo == "casilla":
                w.setChecked(bool(valores[clave]))
            elif tipo == "opciones":
                w.setCurrentIndex(max(w.findData(valores[clave]), 0))
            elif tipo == "calculado":
                w.setText(self.comando._calculado(extras["calcular"], valores, self.panel.ctx))
            elif isinstance(w, QSlider):
                try:
                    n = (self.panel.ctx.evaluar(valores[clave], tipo) if tipo in ("longitud", "angulo", "escalar")
                         else float(valores[clave]))
                    w.setValue(round(n * w.paso))
                    w.valor.setText(f"{n:g}")
                except (ErrorExpresion, TypeError, ValueError):
                    w.valor.setText("—")
            elif not w.hasFocus():
                w.setText(str(valores[clave]))
            w.blockSignals(False)
        self._dibujar()
        self.ubicar()

    def _dibujar(self):
        aviso = ""
        try:
            pintar(self.visor, CAPA_TARJETA, self.comando.dibujos(self.panel.valores, self.panel.ctx))
        except Exception as exc:        # el error del plugin: un renglón, y la tarjeta sigue andando
            pintar(self.visor, CAPA_TARJETA, ())
            aviso = f"⚠ Vista del plugin: {exc}"
        if aviso and aviso != self._aviso:
            self.panel._mostrar(aviso if len(aviso) <= 60 else aviso[:59] + "…", aviso=True)
        self._aviso = aviso

    def _tras_previa(self, _estado):
        if not self.panel.cerrando:
            self.actualizar()

    # ------------------------------------------------------------ posición
    def _obstaculos(self):
        """Lo que flota sobre la vista y no se tapa: el ViewCube y la tarjeta del comando."""
        ventana = self.panel.ctx.ventana
        cubo = getattr(getattr(ventana, "area", None), "viewcube", None)
        for w in (cubo, self.panel):
            if w is not None and w.isVisible():
                yield QRect(self.visor.mapFromGlobal(w.mapToGlobal(QPoint(0, 0))), w.size())

    def ubicar(self):
        """Cada control junto a su ancla, apilados, dentro de la vista; oculto si su campo no se ve o el ancla queda
        detrás de la cámara."""
        visibles = self.comando.campos_visibles(self.panel.valores)
        usados = self.visor.cajas_etiquetas()          # el valor de una flecha no se tapa
        obstaculos = list(self._obstaculos())
        for clave, _tipo, _extras, control, _w, caja in self.items:
            punto = self.ancla(control.ancla, self.panel.valores)
            pos = None if punto is None or clave not in visibles else self.visor.proyectar(punto)
            if pos is None:
                caja.hide()
                continue
            caja.adjustSize()
            r = QRect(int(pos.x()) + 16, int(pos.y()) + 16, caja.width(), caja.height())
            for otro in obstaculos:
                if r.intersects(otro):
                    r.moveRight(otro.left() - 4)
            r.moveLeft(max(0, min(r.left(), self.visor.width() - r.width())))
            r.moveTop(max(0, min(r.top(), self.visor.height() - r.height())))
            while choque := next((u for u in usados if r.intersects(u)), None):
                r.moveTop(choque.bottom() + 4)
            usados.append(r)
            caja.move(r.topLeft())
            caja.show()
            caja.raise_()

    def eventFilter(self, objeto, evento):
        if evento.type() == QEvent.Resize:
            self.ubicar()
        return False

    def cerrar(self):
        self.visor.removeEventFilter(self)
        try:
            self.visor.camara_cambiada.disconnect(self.ubicar)
            self.panel.previa.disconnect(self._tras_previa)
        except (RuntimeError, TypeError):
            pass
        for *_resto, caja in self.items:
            caja.hide()
            caja.setParent(None)
            caja.deleteLater()
        self.items = []
        pintar(self.visor, CAPA_TARJETA, ())
