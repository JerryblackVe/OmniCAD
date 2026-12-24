"""Lo que un plugin pone en la vista (SDK 1.14): sus dibujos, con `Visor3D.set_capa`, y los controles flotantes de su
tarjeta. El valor de cada control es el del campo de la tarjeta: acá no se guarda nada."""
import weakref

import numpy as np
import shiboken6
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QSlider, QVBoxLayout, QWidget)

from .. import sdk_proceso, sdk_vista
from ..timeline.parametros import ErrorExpresion
from . import temas
from .visor3d import qss_etiqueta

CAPA_TARJETA = "plugin_tarjeta"
_TOKENS = {"acento": "acento", "ok": "ok", "aviso": "aviso", "error": "error", "guia": "texto_tenue"}
_NUMEROS = ("longitud", "angulo", "escalar", "entero", "deslizador")
_SUFIJOS = {"longitud": " mm", "angulo": " deg"}


def _hex(color):
    """El '#rrggbb' de un color de dibujo: un token del tema (según el tema de ahora) o el que puso el plugin."""
    return temas.color(_TOKENS[color]) if color in _TOKENS else color


def capas_de_visor(capas):
    """Las capas de `sdk_vista.primitivas` como las pide `Visor3D.set_capa`, con el color del tema (o el libre del
    plugin); con `alfa` (resaltador), el color lleva su cuarto valor."""
    salida = []
    for tipo, puntos, color, extra, *alfa in capas:
        if tipo == "malla_color":      # P-563: ya trae un color por vértice
            salida.append((tipo, puntos, color, extra))
        else:
            rgb = temas.rgb_f(_hex(color))
            salida.append((tipo, np.asarray(puntos, float), (*rgb, alfa[0]) if alfa else rgb, extra))
    return salida


def _qss_rotulo(estilo=None):
    """El QSS extra de un rótulo con `letra` o `fondo` (SDK 1.81); '' si usa el del tema."""
    if not estilo:
        return ""
    fondo = estilo["fondo"]
    partes = [f"color: {_hex(estilo['color'])};"]
    if estilo["letra"]:
        partes.append(f"font-size: {int(estilo['letra'])}px;")
    if fondo == "ninguno":
        partes.append("background: transparent; border: none;")
    elif fondo is not None:
        partes.append(f"background: {_hex(fondo)};")
    return "QLabel#etiqueta_cota { " + " ".join(partes) + " }"


def pintar(visor, nombre, dibujos):
    """Los `dibujos` de un plugin como capa `nombre` del visor (los de pantalla, en su vidrio); vacío la borra."""
    dibujos = tuple(dibujos or ())
    capas, rotulos = sdk_vista.primitivas(dibujos)
    visor.set_capa(nombre, capas_de_visor(capas))
    visor.set_etiquetas(nombre, [(p, t, _qss_rotulo(*e)) for p, t, *e in rotulos])
    _poner_leyendas(visor, nombre, [d for d in dibujos if isinstance(d, sdk_vista.MallaDeCampo)])
    planas, textos = sdk_vista.primitivas(dibujos, pantalla=True)
    vidrio = getattr(visor, "_vidrio_plugins", None)
    if vidrio is None and (planas or textos):
        vidrio = visor._vidrio_plugins = _Vidrio(visor)
    if vidrio is not None:
        vidrio.poner(nombre, planas, textos)


class _Vidrio(QWidget):
    """Los dibujos «de pantalla» de los plugins, en píxeles de la vista (negativos: desde la derecha o desde abajo),
    encima del modelo. No recibe el mouse y no se mueve con la cámara."""

    def __init__(self, visor):
        super().__init__(visor)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.capas = {}       # nombre → (primitivas, [(punto, QLabel)])
        visor.installEventFilter(self)
        self.resize(visor.size())

    def px(self, q):
        return QPointF(q[0] + (self.width() if q[0] < 0 else 0), q[1] + (self.height() if q[1] < 0 else 0))

    def poner(self, nombre, capas, textos):
        for _p, rotulo in self.capas.pop(nombre, ((), []))[1]:
            rotulo.hide()
            rotulo.setParent(None)
            rotulo.deleteLater()
        if capas or textos:
            rotulos = []
            for punto, texto, *estilo in textos:
                rotulo = QLabel(str(texto), self, objectName="etiqueta_cota")
                rotulo.setStyleSheet(qss_etiqueta() + _qss_rotulo(*estilo))
                rotulo.show()
                rotulos.append((punto, rotulo))
            self.capas[nombre] = (capas, rotulos)
        self.setVisible(bool(self.capas))
        self.lower()                                    # las cajas de valor van encima
        self._ubicar()
        self.update()

    def _ubicar(self):
        for _capas, rotulos in self.capas.values():
            for punto, rotulo in rotulos:
                rotulo.adjustSize()
                c = self.px(punto)                       # el texto arranca en su punto (negativo: termina ahí)
                x = c.x() - (rotulo.width() if punto[0] < 0 else 0)
                y = c.y() - (rotulo.height() if punto[1] < 0 else 0)
                rotulo.move(int(max(0, min(x, self.width() - rotulo.width()))),
                            int(max(0, min(y, self.height() - rotulo.height()))))

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        for capas, _rotulos in self.capas.values():
            for tipo, puntos, color, extra, *alfa in capas:
                tinta, pts = QColor(_hex(color)), [self.px(p) for p in puntos]
                if alfa:
                    tinta.setAlphaF(alfa[0])
                if tipo == "lineas":
                    pintor.setPen(QPen(tinta, extra))
                    for a, b in zip(pts[::2], pts[1::2], strict=False):
                        pintor.drawLine(a, b)
                elif tipo == "puntos":
                    pintor.setPen(Qt.NoPen)
                    pintor.setBrush(tinta)
                    for p in pts:
                        pintor.drawEllipse(p, extra / 2, extra / 2)
                else:
                    tinta.setAlphaF(extra)
                    forma = QPainterPath()
                    forma.setFillRule(Qt.WindingFill)
                    for i in range(0, len(pts) - 2, 3):
                        forma.addPolygon(QPolygonF(pts[i:i + 3]))
                        forma.closeSubpath()
                    pintor.fillPath(forma, tinta)
        pintor.end()

    def eventFilter(self, objeto, evento):
        if evento.type() == QEvent.Resize:
            self.resize(objeto.size())
            self._ubicar()
        return False


def pintar_capas_documento(visor, doc):
    """Las capas que los plugins dejaron en `doc` (`Plugin.mostrar`); borra las que ya no están."""
    capas = sdk_vista.capas(doc) if doc is not None else {}
    for nombre in getattr(visor, "_capas_documento", set()) - set(capas):
        pintar(visor, nombre, ())
    for nombre, dibujos in capas.items():
        pintar(visor, nombre, dibujos)
    visor._capas_documento = set(capas)
    boton = getattr(visor, "_quitar_dibujos", None)
    sueltas = bool(capas) and bool(sdk_vista.capas_sueltas(doc))     # B-2153: las fijas no se quitan desde acá
    if sueltas and boton is None:
        boton = visor._quitar_dibujos = _QuitarDibujos(visor)
    if boton is not None:
        boton.doc = doc
        boton.setVisible(sueltas)
        boton.ubicar()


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
    atrasadas = QTimer(ventana)     # B-1266: lo que un plugin aislado pide mientras termina fuera de tiempo
    atrasadas.timeout.connect(sdk_proceso.esperando)
    atrasadas.start(100)


class _Control(QFrame):
    """Una caja flotante: un control solo, o (con `grupo`) un panelcito con título y una fila por control."""

    def __init__(self, visor, etiqueta, grupo=None):
        super().__init__(visor, objectName="controles_vista")
        self.grupo = grupo
        self.fila = (QVBoxLayout if grupo else QHBoxLayout)(self)
        self.fila.setContentsMargins(8, 4, 8, 4)
        self.setToolTip(grupo or etiqueta)
        if grupo:
            self.fila.addWidget(QLabel(grupo))

    def agregar(self, ayuda, *widgets):
        """Pone los widgets de un control y devuelve lo que se oculta cuando su campo no se ve."""
        destino, fila = self, self.fila
        if self.grupo:
            destino = QWidget(self)
            fila = QHBoxLayout(destino)
            fila.setContentsMargins(0, 0, 0, 0)
            self.fila.addWidget(destino)
        for w in widgets:
            w.setToolTip(ayuda)
            fila.addWidget(w)
        return destino


_MS_AVANCE = 500


def _poner_miniatura(etiqueta, dato, lado, error=""):
    """La imagen (ruta o bytes de un PNG/JPG) en la etiqueta, ajustada a `lado`; sin imagen, vacía."""
    pix = QPixmap()
    if isinstance(dato, (bytes, bytearray)):
        pix.loadFromData(bytes(dato))
    elif dato:
        pix.load(str(dato))
    if pix.isNull():
        etiqueta.clear()
        etiqueta.setText("⚠" if error or dato else "")
        etiqueta.setToolTip(error or ("No se pudo leer la imagen" if dato else ""))
        return
    etiqueta.setToolTip("")
    etiqueta.setPixmap(pix.scaled(lado, lado, Qt.KeepAspectRatio, Qt.SmoothTransformation))
class _QuitarDibujos(_Control):
    """P-431: arriba de la vista, solo mientras un plugin tiene dibujos puestos en el documento."""

    def __init__(self, visor):
        ayuda = "Quita las líneas y marcas que dejaron los plugins (no borra nada del diseño)"
        super().__init__(visor, ayuda)
        self.doc = None
        boton = QPushButton("✕ Quitar dibujos", objectName="quitar_dibujos")
        boton.clicked.connect(lambda: sdk_vista.quitar_capas(self.doc, fijas=False))
        self.agregar(ayuda, boton)
        visor.installEventFilter(self)

    def ubicar(self):
        self.adjustSize()
        self.move((self.parentWidget().width() - self.width()) // 2, 8)
        self.raise_()

    def eventFilter(self, objeto, evento):
        if evento.type() == QEvent.Resize:
            self.ubicar()
        return False


def _numero(x):
    return f"{x:.3g}"


class _Leyenda(_Control):
    """P-563 · Un renglón abajo a la derecha de la vista: título, mínimo, la rampa y máximo con su unidad."""
    ANCHO_RAMPA, ALTO_RAMPA = 120, 10

    def __init__(self, visor, malla):
        ayuda = "Leyenda de colores de la malla: azul es el valor más bajo y rojo el más alto"
        super().__init__(visor, ayuda)
        minimo, maximo = sdk_vista.rango_de_campo(malla)
        rampa = QLinearGradient(0, 0, self.ANCHO_RAMPA, 0)
        for t, c in temas.RAMPA_CAMPO:
            rampa.setColorAt(t, QColor(c))
        pix = QPixmap(self.ANCHO_RAMPA, self.ALTO_RAMPA)
        pintor = QPainter(pix)
        pintor.fillRect(pix.rect(), rampa)
        pintor.end()
        muestra = QLabel()
        muestra.setPixmap(pix)
        muestra.setAccessibleName("Rampa de colores")
        textos = [QLabel(malla.titulo)] if malla.titulo else []
        self.agregar(ayuda, *textos, QLabel(_numero(minimo)), muestra,
                     QLabel(" ".join(t for t in (_numero(maximo), malla.unidad) if t)))


def _poner_leyendas(visor, nombre, mallas):
    """Una leyenda por capa con malla de campo (la primera malla de la capa); sin mallas, la quita."""
    leyendas = visor.__dict__.setdefault("_leyendas_campo", {})
    vieja = leyendas.pop(nombre, None)
    if vieja is not None:
        vieja.hide()
        vieja.setParent(None)
        vieja.deleteLater()
    if mallas:
        leyendas[nombre] = _Leyenda(visor, mallas[0])
        leyendas[nombre].show()
    if not hasattr(visor, "_filtro_leyendas"):
        visor._filtro_leyendas = _UbicarLeyendas(visor)
    visor._filtro_leyendas.ubicar()


class _UbicarLeyendas(QObject):
    """Las leyendas van una sobre otra desde el borde de abajo a la derecha, y siguen al tamaño de la vista."""

    def __init__(self, visor):
        super().__init__(visor)
        self.visor = visor
        visor.installEventFilter(self)

    def ubicar(self):
        y = self.visor.height() - 8
        for leyenda in self.visor.__dict__.get("_leyendas_campo", {}).values():
            leyenda.adjustSize()
            y -= leyenda.height()
            leyenda.move(self.visor.width() - leyenda.width() - 8, y)
            leyenda.raise_()
            y -= 4

    def eventFilter(self, objeto, evento):
        if evento.type() == QEvent.Resize:
            self.ubicar()
        return False


class ControlesEnVista(QObject):
    """Los controles y dibujos de la tarjeta de un comando mientras está abierta. `ancla(ancla, valores)` da el punto
    3D de un ancla (None si lo elegido todavía no la da)."""

    def __init__(self, panel, ancla):
        super().__init__(panel)
        self.panel, self.visor, self.ancla = panel, panel.visor, ancla
        self.comando = panel.comando
        self.items = []        # (clave, tipo, extras, control, widget de control, _Control, lo que se oculta)
        self._grupos = {}      # título del grupo → su _Control
        self._dinamicos = []   # SDK 1.77: (BotonVista, _Control) de los botones que devuelve la `vista`; se rehacen al cambiar
        self._aviso = ""
        self._tarde = QTimer(self)     # B-1266: la vista que pasa su tope se repinta cuando llega
        self._tarde.setSingleShot(True)
        self._tarde.setInterval(50)
        self._tarde.timeout.connect(self._al_llegar)
        for clave, etiqueta, tipo, extras, control in sdk_vista.controles_de(self.comando.CAMPOS_SDK):
            self.items.append(self._armar(clave, etiqueta, tipo, extras, control))
        self._reloj = None     # el avance de una tarea cambia solo: las barras se releen mientras la tarjeta está abierta
        if any(isinstance(item[3], sdk_vista.ProgresoVista) for item in self.items):
            self._reloj = QTimer(self)
            self._reloj.timeout.connect(self._releer_vivos)
            self._reloj.start(_MS_AVANCE)
        self.visor.camara_cambiada.connect(self.ubicar)
        panel.previa.connect(self._tras_previa)
        self.visor.installEventFilter(self)
        self.actualizar()

    # ------------------------------------------------------------ armado
    def _armar(self, clave, etiqueta, tipo, extras, control):
        if extras.get("etiqueta_si") is not None:
            try:
                etiqueta = extras["etiqueta_si"](self.panel.valores)
            except Exception:      # la etiqueta del control flotante es la de fábrica si la función falla
                pass
        boton = isinstance(control, sdk_vista.BotonVista)
        ayuda = control.texto if boton else etiqueta
        caja = self._grupos.get(control.grupo) or _Control(self.visor, ayuda, control.grupo)
        if control.grupo:
            self._grupos[control.grupo] = caja
        if boton:
            w = QPushButton(control.texto)
            w.clicked.connect(lambda _=False, p=control.poner: [self.panel.set_valor(k, v) for k, v in p.items()])
            partes = (w,)
        elif isinstance(control, sdk_vista.MiniaturaVista):
            w = QLabel()
            w.setFixedSize(control.lado, control.lado)
            w.setAlignment(Qt.AlignCenter)
            partes = (w,)
        elif isinstance(control, sdk_vista.ProgresoVista):
            w = QProgressBar()
            w.setFixedWidth(120)
            w.setTextVisible(False)
            partes = (QLabel(control.texto), w) if control.texto else (w,)
        elif tipo == "casilla":
            w = QCheckBox(etiqueta)
            w.toggled.connect(lambda v, c=clave: self.panel.set_valor(c, v))
            partes = (w,)
        elif tipo == "opciones":
            w = QComboBox()
            for k, texto in extras["opciones"].items():
                w.addItem(texto, k)
            w.currentIndexChanged.connect(lambda _i, c=clave, w=w: self.panel.set_valor(c, w.currentData()))
            partes = (QLabel(etiqueta), w)
        elif tipo == "calculado":
            w = QLabel()
            partes = (QLabel(etiqueta), w)
        elif tipo in _NUMEROS and "minimo" in extras and "maximo" in extras:
            decimales = 0 if tipo == "entero" else extras.get("decimales", 0 if tipo == "deslizador" else 1)
            paso = 10 ** decimales
            w = QSlider(Qt.Horizontal)
            tope = extras["maximo"] if getattr(control, "maximo", None) is None else control.maximo
            w.setRange(round(extras["minimo"] * paso), round(tope * paso))
            w.setFixedWidth(120)
            w.valor = QLabel()
            w.paso, w.decimales = paso, decimales
            w.valueChanged.connect(lambda n, c=clave, t=tipo, w=w: self._deslizado(c, t, w, n))
            partes = (QLabel(etiqueta), w, w.valor)
        else:
            w = QLineEdit()
            w.setFixedWidth(90)
            w.editingFinished.connect(lambda c=clave, w=w: w.isModified() and self.panel.set_valor(c, w.text()))
            partes = (QLabel(etiqueta), w)
        return clave, tipo, extras, control, w, caja, caja.agregar(ayuda, *partes)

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
        for clave, tipo, extras, control, w, _caja, _fila in self.items:
            if isinstance(control, sdk_vista.BotonVista):
                continue
            if isinstance(control, (sdk_vista.MiniaturaVista, sdk_vista.ProgresoVista)):
                self._vivo(control, w)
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

    def _vivo(self, control, w):
        """Pone en una miniatura o una barra lo que da la función del plugin; si falla, un ⚠ con el motivo."""
        funcion = control.imagen if isinstance(control, sdk_vista.MiniaturaVista) else control.avance
        try:
            dato = funcion(self.comando._valores_vivos(self.panel.valores, self.panel.ctx),
                           self.panel.ctx.estado.copia())
            if dato is not None and isinstance(control, sdk_vista.ProgresoVista):
                dato = min(1.0, max(0.0, float(dato)))
            error = ""
        except Exception as exc:        # el error del plugin: un renglón en la ayuda del control
            dato, error = None, f"⚠ No disponible: {exc}"
        if isinstance(control, sdk_vista.MiniaturaVista):
            _poner_miniatura(w, dato, control.lado, error)
        elif dato is None or error:
            w.setRange(0, 0 if not error else 100)     # sin porcentaje: la barra «ocupada»
            w.setValue(0)
            w.setToolTip(error)
        else:
            w.setRange(0, 100)
            w.setValue(round(100 * dato))

    def _releer_vivos(self):
        if self.panel.cerrando:
            return
        for _c, _t, _e, control, w, _caja, _fila in self.items:
            if isinstance(control, sdk_vista.ProgresoVista):
                self._vivo(control, w)

    def _dibujar(self):
        aviso = ""
        try:
            botones, dibujos = sdk_vista.separar_botones(self.comando.dibujos(self.panel.valores, self.panel.ctx))
            pintar(self.visor, CAPA_TARJETA, dibujos)
            self._poner_dinamicos(botones)
        except Exception as exc:        # el error del plugin: un renglón, y la tarjeta sigue andando
            pintar(self.visor, CAPA_TARJETA, ())
            self._poner_dinamicos(())
            aviso = f"⚠ Vista del plugin: {exc}"
        gestor = getattr(self.panel, "manipuladores", None)
        if gestor is not None:
            gestor._ubicar_cajas()          # B-1257: las cajas esquivan las copias recién dibujadas
        if aviso and aviso != self._aviso:
            self.panel._mostrar(aviso if len(aviso) <= 60 else aviso[:59] + "…", aviso=True)
        self._aviso = aviso
        if sdk_proceso.esperando():
            self._tarde.start()

    def _poner_dinamicos(self, botones):
        """SDK 1.77: los botones que la `vista` del plugin pide ahora, cada uno flotando en su punto. Si son los mismos que
        ya están no se tocan (así un clic no se pierde con un recálculo)."""
        if [b for b, _w in self._dinamicos] == list(botones):
            return
        for _b, caja in self._dinamicos:
            caja.hide()
            caja.setParent(None)
            caja.deleteLater()
        self._dinamicos = []
        for b in botones:
            caja = _Control(self.visor, b.texto)
            w = QPushButton(b.texto)
            w.clicked.connect(lambda _=False, p=b.poner: self._poner_de_boton(p))
            caja.agregar(b.texto, w)
            self._dinamicos.append((b, caja))

    def _poner_de_boton(self, poner):
        try:
            for clave, valor in poner.items():
                self.panel.set_valor(clave, valor)
        except Exception as exc:        # un campo que no existe en la tarjeta: lo dice la tarjeta, no se cae
            self.panel._mostrar(f"⚠ Botón del plugin: {exc}"[:60], aviso=True)

    def _ubicar_dinamicos(self):
        for b, caja in self._dinamicos:
            pos = self.visor.proyectar(b.ancla)
            if pos is None:
                caja.hide()
                continue
            caja.adjustSize()
            dx, dy = (int(c) for c in b.desplazamiento)
            caja.move(max(0, min(int(pos.x()) + dx, self.visor.width() - caja.width())),
                      max(0, min(int(pos.y()) + dy, self.visor.height() - caja.height())))
            caja.show()
            caja.raise_()

    def _al_llegar(self):
        if not self.panel.cerrando:
            if sdk_proceso.esperando():
                self._tarde.start()
            else:
                self._dibujar()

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
        self._ubicar_dinamicos()
        visibles = self.comando.campos_visibles(self.panel.valores)
        usados = self.visor.cajas_etiquetas()          # el valor de una flecha no se tapa
        obstaculos = list(self._obstaculos())
        barra = getattr(self.panel.ctx.ventana, "barra_nav", None)     # la de abajo: una caja alta se sube
        cajas = {}
        for clave, _tipo, _extras, control, _w, caja, fila in self.items:
            cajas.setdefault(caja, []).append((clave, control, fila))
        for caja, filas in cajas.items():
            vistas = []
            for clave, control, fila in filas:
                if fila is not caja:
                    fila.setVisible(clave in visibles)
                if clave in visibles:
                    vistas.append(control.ancla)
            punto = self.ancla(vistas[0], self.panel.valores) if vistas else None
            pos = None if punto is None else self.visor.proyectar(punto)
            if pos is None:
                caja.hide()
                continue
            caja.adjustSize()
            dx, dy = (int(c) for c in filas[0][1].desplazamiento)
            r = QRect(int(pos.x()) + dx, int(pos.y()) + dy, caja.width(), caja.height())
            for otro in obstaculos:
                if r.intersects(otro):
                    r.moveRight(otro.left() - 4)
            r.moveLeft(max(0, min(r.left(), self.visor.width() - r.width())))
            r.moveTop(max(0, min(r.top(), self.visor.height() - r.height())))
            while choque := next((u for u in usados if r.intersects(u)), None):
                r.moveTop(choque.bottom() + 4)
            if barra is not None and barra.isVisible():
                # Dónde queda (superposiciones.AreaVisor), no dónde está: al achicar, la barra se mueve después.
                abajo = QRect((self.visor.width() - barra.width()) // 2,
                              self.visor.height() - barra.height() - 8, barra.width(), barra.height())
                if r.intersects(abajo):
                    r.moveBottom(abajo.top() - 4)
                    if r.contains(pos.toPoint()):                      # y no tapa su ancla (ni el asa que hay ahí)
                        r.moveRight(int(pos.x()) - dx)
                        r.moveLeft(max(0, r.left()))
            nav = getattr(self.panel.ctx.ventana, "navegador", None)   # va por encima del visor: taparía el panel
            if nav is not None and nav.isVisible():
                arriba = QRect(self.visor.mapFromGlobal(nav.mapToGlobal(QPoint(0, 0))), nav.size())
                if r.intersects(arriba):
                    r.moveLeft(arriba.right() + 4)
            usados.append(r)
            caja.move(r.topLeft())
            caja.show()
            caja.raise_()

    def eventFilter(self, objeto, evento):
        if evento.type() == QEvent.Resize:
            self.ubicar()
        return False

    def cerrar(self):
        if self._reloj is not None:
            self._reloj.stop()
        self._tarde.stop()
        sdk_proceso.olvidar_dibujos()
        self.visor.removeEventFilter(self)
        try:
            self.visor.camara_cambiada.disconnect(self.ubicar)
            self.panel.previa.disconnect(self._tras_previa)
        except (RuntimeError, TypeError):
            pass
        for caja in {item[5] for item in self.items}:
            caja.hide()
            caja.setParent(None)
            caja.deleteLater()
        self.items, self._grupos = [], {}
        self._poner_dinamicos(())
        pintar(self.visor, CAPA_TARJETA, ())
