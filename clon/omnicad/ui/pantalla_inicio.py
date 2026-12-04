# -*- coding: utf-8 -*-
"""
Pantalla de Inicio (P-256): empezar, seguir con el último documento, recientes, recuperar y ejemplos.

El widget no abre ni crea nada: solo emite señales y quien lo muestra hace el trabajo. Colores, radios y tamaños salen
de `temas` (la hoja de estilo, regla «#tarjeta_inicio»…; lo que se pinta a mano lee `temas.color` al pintar).
`recargar(en_uso=…)` vuelve a leer recientes y recuperables; se llama solo al volver a mostrarse.
"""
import unicodedata
import zipfile
import zlib
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QBoxLayout, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import RECURSOS
from ..api import atajos
from ..ejemplo import EJEMPLOS
from ..io_archivos import proyecto, recientes
from . import temas
from .iconos import icono

FILTROS = (("todos", "Todos"), ("diseno", "Diseños"), ("step", "STEP"))
_SIN_TOPE = 16777215          # QWIDGETSIZE_MAX


def _plano(texto):
    """Para buscar sin distinguir mayúsculas ni acentos."""
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold()) if not unicodedata.combining(c))


def _etiqueta(texto, nombre="", rol="", ajustar=True):
    e = QLabel(texto)
    e.setTextFormat(Qt.PlainText)           # nombres de archivo ajenos: nunca como HTML
    e.setWordWrap(ajustar)
    if nombre:
        e.setObjectName(nombre)
    if rol:
        e.setProperty("rol", rol)
    return e


def _miniatura_de(ruta):
    try:
        return proyecto.leer_miniatura(ruta)
    # RuntimeError: ErrorProyecto (dañado o miniatura sobre el tope) o miembro cifrado: la tarjeta muestra el ícono.
    except (OSError, ValueError, KeyError, RuntimeError, zlib.error, zipfile.BadZipFile):
        return None


class _Elidido(QLabel):
    """Un renglón que se recorta con «…» según su ancho (nombres de archivo largos); el entero va en el globo."""

    def __init__(self, texto, nombre="", rol=""):
        super().__init__()
        self.completo = texto
        self.setTextFormat(Qt.PlainText)
        self.setObjectName(nombre)
        if rol:
            self.setProperty("rol", rol)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(texto)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.setText(self.fontMetrics().elidedText(self.completo, Qt.ElideRight, self.contentsRect().width()))

    def minimumSizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance("MMMM…"), self.fontMetrics().height())


class _Miniatura(QWidget):
    """Imagen (o ícono) sobre un fondo redondeado, pintada con el tema vigente. `rayada`: el archivo no está."""

    def __init__(self, alto, png=None, dibujo="componente", rayada=False):
        super().__init__()
        self.rayada, self.dibujo = rayada, dibujo
        self.imagen = QPixmap()
        if png:
            self.imagen.loadFromData(png)
        self.setMinimumHeight(alto)
        self.setMaximumHeight(alto)
        self.setMinimumWidth(min(alto, temas.ANCHO_MINI_INICIO_EJEMPLO))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        marco = QRectF(self.rect())
        forma = QPainterPath()
        forma.addRoundedRect(marco, temas.RADIO_MEDIANO, temas.RADIO_MEDIANO)
        p.setClipPath(forma)
        p.fillPath(forma, QColor(temas.color("entrada")))
        if self.rayada:
            p.setOpacity(0.35)
        if not self.imagen.isNull():
            medida = self.imagen.size().scaled(self.size(), Qt.KeepAspectRatio)
            p.drawPixmap(QRectF((self.width() - medida.width()) / 2, (self.height() - medida.height()) / 2,
                                medida.width(), medida.height()), self.imagen, QRectF(self.imagen.rect()))
        else:
            lado = round(min(48, self.height() * 0.65))
            icono(self.dibujo).paint(p, (self.width() - lado) // 2, (self.height() - lado) // 2, lado, lado)
        if self.rayada:
            p.setOpacity(1.0)
            p.setPen(QPen(QColor(temas.color("borde")), 2))
            for x in range(-self.height(), self.width(), 12):
                p.drawLine(x, self.height(), x + self.height(), 0)


class _Tarjeta(QFrame):
    """Tarjeta redondeada. Con `pulsable`, se activa con clic, Enter o Espacio (`pulsada`)."""
    pulsada = Signal()

    def __init__(self, pulsable=False, primaria=False, nombre=""):
        super().__init__()
        self.setObjectName("tarjeta_inicio")
        self.setProperty("pulsable", pulsable)
        self.setProperty("primaria", primaria)
        self.pulsable = pulsable
        if pulsable:
            self.setFocusPolicy(Qt.StrongFocus)
            self.setCursor(Qt.PointingHandCursor)
            self.setAccessibleName(nombre)

    def mousePressEvent(self, e):
        if self.pulsable and e.button() == Qt.LeftButton:
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self.pulsable and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.pulsada.emit()
        else:
            super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if self.pulsable and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space) and not e.isAutoRepeat():
            self.pulsada.emit()
        else:
            super().keyPressEvent(e)


class _Grilla(QWidget):
    """Grilla que se reacomoda sola: tantas columnas como entren de `ancho_min` (en altos de letra, así acompaña
    el tamaño de letra elegido)."""

    def __init__(self, ancho_min, columnas_max=0):
        super().__init__()
        self.ancho_min, self.columnas_max = ancho_min, columnas_max
        self.piezas, self.visibles, self.columnas = [], [], 0
        self.malla = QGridLayout(self)
        self.malla.setContentsMargins(0, 0, 0, 0)
        self.malla.setSpacing(temas.ESPACIO_3)

    def poner(self, piezas):
        for p in self.piezas:
            self.malla.removeWidget(p)
            p.hide()
            p.deleteLater()
        self.piezas = list(piezas)
        for p in self.piezas:
            p.setParent(self)
        self.mostrar(self.piezas)

    def mostrar(self, visibles):
        self.visibles = list(visibles)
        for p in self.piezas:
            self.malla.removeWidget(p)
            p.setVisible(p in self.visibles)
        self.columnas = 0
        self._acomodar()

    def _acomodar(self):
        sep = self.malla.horizontalSpacing()
        n = max(1, (self.width() + sep) // (round(self.ancho_min * self.fontMetrics().height()) + sep))
        if self.columnas_max:
            n = min(n, self.columnas_max)
        if n == self.columnas:
            return
        for i in range(self.malla.columnCount()):
            self.malla.setColumnStretch(i, 0)
        for i, p in enumerate(self.visibles):
            self.malla.removeWidget(p)
            self.malla.addWidget(p, i // n, i % n)
        for i in range(n):
            self.malla.setColumnStretch(i, 1)
        self.columnas = n
        self.updateGeometry()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._acomodar()

    def minimumSizeHint(self):                  # el ancho de UNA columna: si no, la grilla no podría achicarse
        return QSize(max((p.minimumSizeHint().width() for p in self.visibles), default=0),
                     self.malla.minimumSize().height())


class _Reparto(QWidget):
    """Columna principal y columna derecha; si no entran lado a lado (ventana chica, letra grande), una bajo otra, y
    `urgente` (Recuperar) sube arriba de todo para que no quede escondido al fondo."""

    def __init__(self, principal, lateral, urgente):
        super().__init__()
        self.setObjectName("inicio_contenido")
        self.principal, self.lateral, self.urgente = principal, lateral, urgente
        self.caja = QBoxLayout(QBoxLayout.LeftToRight, self)
        self.caja.setContentsMargins(*[temas.ESPACIO_4] * 4)
        self.caja.setSpacing(temas.ESPACIO_4)
        self.caja.addWidget(principal, 1)
        self.caja.addWidget(lateral)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        letra = self.fontMetrics().height()
        al_lado = self.width() >= 52 * letra
        destino = (self.lateral if al_lado else self.principal).layout()
        if destino.indexOf(self.urgente) < 0:
            visible = not self.urgente.isHidden()
            self.urgente.parentWidget().layout().removeWidget(self.urgente)
            destino.insertWidget(0, self.urgente)
            self.urgente.setVisible(visible)
        if al_lado:
            self.caja.setDirection(QBoxLayout.LeftToRight)
            self.lateral.setMinimumWidth(18 * letra)
            self.lateral.setMaximumWidth(18 * letra)
        else:
            self.caja.setDirection(QBoxLayout.TopToBottom)
            self.lateral.setMinimumWidth(0)
            self.lateral.setMaximumWidth(_SIN_TOPE)

    def minimumSizeHint(self):
        margen = 2 * temas.ESPACIO_4
        return QSize(max(self.principal.minimumSizeHint().width(), self.lateral.minimumSizeHint().width()) + margen,
                     self.caja.minimumSize().height())


class PantallaInicio(QWidget):
    nuevo = Signal(str)             # unidad de longitud: "mm" o "in"
    abrir = Signal()                # elegir un proyecto (también «Buscar…» de un reciente que no está)
    importar = Signal()
    abrir_ruta = Signal(str)        # un reciente
    continuar = Signal(str)         # el último documento
    recuperar = Signal()            # ver los documentos sin guardar
    abrir_ejemplo = Signal(str)     # clave de `ejemplo.EJEMPLOS`
    recientes_cambiados = Signal()  # se quitó uno de la lista

    def __init__(self, prefs, parent=None, en_uso=()):
        super().__init__(parent)
        self.setObjectName("pantalla_inicio")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.prefs = prefs
        self.unidad = "mm"
        self.filtro = "todos"
        self._en_uso = set()
        self._vieja = False

        principal, lateral = QWidget(), QWidget()
        izq = QVBoxLayout(principal)
        der = QVBoxLayout(lateral)
        for caja in (izq, der):
            caja.setContentsMargins(0, 0, 0, 0)
            caja.setSpacing(temas.ESPACIO_3)

        izq.addWidget(_etiqueta("Empezá", "inicio_titulo"))
        self.grilla_empezar = _Grilla(11, columnas_max=3)
        self.grilla_empezar.poner(self._tarjetas_empezar())
        izq.addWidget(self.grilla_empezar)

        self.seccion_ultimo = QWidget()
        caja = QVBoxLayout(self.seccion_ultimo)
        caja.setContentsMargins(0, temas.ESPACIO_2, 0, 0)
        caja.addWidget(_etiqueta("Seguí donde quedaste", "inicio_titulo"))
        self.caja_ultimo = QVBoxLayout()
        caja.addLayout(self.caja_ultimo)
        izq.addWidget(self.seccion_ultimo)

        izq.addSpacing(temas.ESPACIO_2)
        cabecera = QHBoxLayout()
        cabecera.setSpacing(temas.ESPACIO_2)
        cabecera.addWidget(_etiqueta("Recientes", "inicio_titulo", ajustar=False))
        self.buscar = QLineEdit(placeholderText="Buscar…", clearButtonEnabled=True, objectName="inicio_buscar")
        self.buscar.setAccessibleName("Buscar en recientes")
        self.buscar.textChanged.connect(self._filtrar)
        cabecera.addWidget(self.buscar, 1)
        grupo = QButtonGroup(self)
        self.botones_filtro = {}
        for clave, texto in FILTROS:
            b = QToolButton(text=texto, checkable=True, objectName="inicio_filtro")
            b.setToolTip(f"Mostrar: {texto}")
            b.clicked.connect(lambda _=False, c=clave: self._elegir_filtro(c))
            grupo.addButton(b)
            cabecera.addWidget(b)
            self.botones_filtro[clave] = b
        self.botones_filtro["todos"].setChecked(True)
        izq.addLayout(cabecera)
        self.sin_recientes = _etiqueta("", rol="tenue")
        izq.addWidget(self.sin_recientes)
        self.grilla_recientes = _Grilla(11)
        izq.addWidget(self.grilla_recientes)
        izq.addStretch(1)

        self.tarjeta_recuperar = _Tarjeta()
        v = QVBoxLayout(self.tarjeta_recuperar)
        v.setContentsMargins(*[temas.ESPACIO_3] * 4)
        v.addWidget(_etiqueta("Recuperar", "inicio_titulo"))
        self.aviso_recuperar = _etiqueta("", rol="aviso")
        v.addWidget(self.aviso_recuperar)
        self.nombres_recuperar = QVBoxLayout()
        v.addLayout(self.nombres_recuperar)
        self.boton_recuperar = QPushButton("Recuperar…", objectName="boton_primario")
        self.boton_recuperar.setToolTip("Ver los documentos que quedaron sin guardar")
        self.boton_recuperar.clicked.connect(lambda: self.recuperar.emit())
        v.addWidget(self.boton_recuperar, 0, Qt.AlignRight)
        der.addWidget(self.tarjeta_recuperar)
        der.addWidget(_etiqueta("Aprendé con ejemplos", "inicio_titulo"))
        self.grilla_ejemplos = _Grilla(17)
        self.grilla_ejemplos.poner([self._tarjeta_ejemplo(c) for c in EJEMPLOS])
        der.addWidget(self.grilla_ejemplos)
        der.addStretch(1)

        self.scroll = QScrollArea(objectName="inicio_scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.contenido = _Reparto(principal, lateral, self.tarjeta_recuperar)
        self.scroll.setWidget(self.contenido)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.addWidget(self.scroll)
        self.recargar(en_uso)

    # ------------------------------------------------------------ Empezá
    def _tarjetas_empezar(self):
        self._con_atajo = []
        salida = []
        for titulo, linea, dibujo, comando, atributo, accion in (
                ("Nuevo diseño", "Un diseño en blanco.", "archivo", "nuevo", "tarjeta_nuevo",
                 lambda: self.nuevo.emit(self.unidad)),
                ("Abrir", "Un diseño guardado (.omnicad).", "carpeta", "abrir", "tarjeta_abrir",
                 lambda: self.abrir.emit()),
                ("Importar", "STEP · STL · .f3d · DXF", "importar", "", "tarjeta_importar",
                 lambda: self.importar.emit())):
            primaria = comando == "nuevo"
            t = _Tarjeta(pulsable=True, primaria=primaria, nombre=titulo)
            self._con_atajo.append((t, titulo, comando))
            v = QVBoxLayout(t)
            v.setContentsMargins(*[temas.ESPACIO_3] * 4)
            v.setSpacing(temas.ESPACIO_2)
            v.addWidget(_Miniatura(temas.ALTO_MINI_INICIO_ACCION, dibujo=dibujo))
            v.addWidget(_etiqueta(titulo, "inicio_nombre_grande"))
            v.addWidget(_etiqueta(linea, rol="" if primaria else "tenue"))
            t.pulsada.connect(accion)
            setattr(self, atributo, t)
            if primaria:
                fila = QHBoxLayout()
                fila.setSpacing(temas.ESPACIO_1)
                grupo = QButtonGroup(t)
                self.botones_unidad = {}
                for unidad, texto, nombre in (("mm", "mm", "Milímetros"), ("in", "pulg", "Pulgadas")):
                    b = QToolButton(text=texto, checkable=True, checked=unidad == self.unidad,
                                    objectName="inicio_unidad")
                    b.setToolTip(nombre)
                    b.setAccessibleName(nombre)
                    b.clicked.connect(lambda _=False, u=unidad: setattr(self, "unidad", u))
                    grupo.addButton(b)
                    fila.addWidget(b)
                    self.botones_unidad[unidad] = b
                fila.addStretch(1)
                v.addLayout(fila)
            v.addStretch(1)
            salida.append(t)
        return salida

    # ------------------------------------------------------------ último y recientes
    def _tarjeta_ultimo(self, d):
        t = _Tarjeta()
        h = QHBoxLayout(t)
        h.setContentsMargins(*[temas.ESPACIO_3] * 4)
        h.setSpacing(temas.ESPACIO_4)
        h.addWidget(_Miniatura(temas.ALTO_MINI_INICIO_ULTIMO, _miniatura_de(d["ruta"])), 3)
        v = QVBoxLayout()
        v.addStretch(1)
        v.addWidget(_Elidido(d["nombre"], "inicio_nombre_grande"))
        v.addWidget(_Elidido(recientes.fecha_relativa(d["modificado"]), rol="tenue"))
        n = recientes.cuerpos(d["ruta"])
        if n is not None:
            v.addWidget(_Elidido(f"{n} cuerpo" if n == 1 else f"{n} cuerpos", rol="tenue"))
        v.addSpacing(temas.ESPACIO_2)
        self.boton_continuar = QPushButton("Continuar ▶", objectName="boton_primario")
        self.boton_continuar.setToolTip(f"Abrir {d['nombre']}")
        self.boton_continuar.clicked.connect(lambda: self.continuar.emit(d["ruta"]))
        v.addWidget(self.boton_continuar, 0, Qt.AlignLeft)
        v.addStretch(1)
        h.addLayout(v, 2)
        t.setToolTip(d["ruta"])
        return t

    def _tarjeta_reciente(self, d):
        t = _Tarjeta(pulsable=True, nombre=d["nombre"])
        t.datos = d
        v = QVBoxLayout(t)
        v.setContentsMargins(*[temas.ESPACIO_2] * 4)
        v.addWidget(_Miniatura(temas.ALTO_MINI_INICIO_RECIENTE,
                               _miniatura_de(d["ruta"]) if d["existe"] and d["tipo"] == "diseno" else None,
                               rayada=not d["existe"]))
        v.addWidget(_Elidido(d["nombre"], "inicio_nombre", "" if d["existe"] else "tenue"))
        if d["existe"]:
            v.addWidget(_Elidido(f"{recientes.fecha_relativa(d['modificado'])} · {recientes.TIPOS[d['tipo']]}",
                                 rol="tenue"))
            t.setToolTip(d["ruta"])
            t.pulsada.connect(lambda: self.abrir_ruta.emit(d["ruta"]))
        else:
            v.addWidget(_Elidido("⚠ No está · Buscar…", rol="aviso"))
            t.setToolTip(f"No está en: {d['ruta']}")
            t.pulsada.connect(lambda: self.abrir.emit())
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(lambda pos: self._menu_reciente(t, d["ruta"]).popup(t.mapToGlobal(pos)))
        return t

    def _menu_reciente(self, tarjeta, ruta):
        menu = QMenu(tarjeta)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.addAction("Quitar de la lista", lambda: (self.prefs.quitar_reciente(ruta), self.recargar(self._en_uso),
                                                      self.recientes_cambiados.emit()))
        return menu

    def _elegir_filtro(self, clave):
        self.filtro = clave
        self.botones_filtro[clave].setChecked(True)
        self._filtrar()

    def _filtrar(self):
        texto = _plano(self.buscar.text().strip())
        visibles = [t for t in self.grilla_recientes.piezas
                    if (self.filtro == "todos" or t.datos["tipo"] == self.filtro) and texto in _plano(t.datos["nombre"])]
        self.grilla_recientes.mostrar(visibles)
        self.sin_recientes.setText("Nada coincide con lo que buscás." if self.grilla_recientes.piezas else
                                   "Todavía no hay recientes. Guardá o abrí un diseño.")
        self.sin_recientes.setVisible(not visibles)

    # ------------------------------------------------------------ columna derecha
    def _tarjeta_ejemplo(self, clave):
        nombre, linea, _crear = EJEMPLOS[clave]
        t = _Tarjeta(pulsable=True, nombre=nombre)
        t.setToolTip(f"Abrir el ejemplo «{nombre}»")
        t.pulsada.connect(lambda: self.abrir_ejemplo.emit(clave))
        h = QHBoxLayout(t)
        h.setContentsMargins(*[temas.ESPACIO_2] * 4)
        imagen = RECURSOS / "ejemplos" / f"{clave}.png"
        mini = _Miniatura(temas.ALTO_MINI_INICIO_EJEMPLO, imagen.read_bytes() if imagen.is_file() else None)
        mini.setMaximumWidth(temas.ANCHO_MINI_INICIO_EJEMPLO)
        h.addWidget(mini)
        v = QVBoxLayout()
        v.addStretch(1)
        v.addWidget(_etiqueta(nombre, "inicio_nombre"))
        v.addWidget(_etiqueta(linea, rol="tenue"))
        v.addStretch(1)
        h.addLayout(v, 1)
        return t

    # ------------------------------------------------------------ datos
    def recargar(self, en_uso=()):
        """Vuelve a leer recientes y recuperables. `en_uso`: copias de autoguardado de documentos abiertos (no se
        ofrecen para recuperar)."""
        self._en_uso = {Path(c) for c in en_uso}
        teclas = atajos.efectivos(atajos.leer(self.prefs["atajos/teclas"]))     # el usuario puede cambiarlas
        for tarjeta, titulo, comando in self._con_atajo:
            tecla = teclas.get(comando)
            tarjeta.setToolTip(f"{titulo} ({tecla})" if tecla else titulo)
        rutas = self.prefs.recientes()
        datos = [recientes.datos(r) for r in rutas]

        while self.caja_ultimo.count():
            viejo = self.caja_ultimo.takeAt(0).widget()
            viejo.hide()
            viejo.deleteLater()
        ultimo = next((d for d in datos if d["existe"]), None)
        if ultimo:
            self.caja_ultimo.addWidget(self._tarjeta_ultimo(ultimo))
        self.seccion_ultimo.setVisible(ultimo is not None)

        self.grilla_recientes.poner([self._tarjeta_reciente(d) for d in datos])
        self._filtrar()

        pendientes = [f for f in proyecto.pendientes_de_recuperacion(rutas) if Path(f["backup"]) not in self._en_uso]
        self.aviso_recuperar.setText("⚠ 1 documento sin guardar" if len(pendientes) == 1 else
                                     f"⚠ {len(pendientes)} documentos sin guardar")
        while self.nombres_recuperar.count():
            viejo = self.nombres_recuperar.takeAt(0).widget()
            viejo.hide()
            viejo.deleteLater()
        for f in pendientes[:3]:
            self.nombres_recuperar.addWidget(_Elidido(f"{f['name']} · {f['date']}", rol="tenue"))
        self.tarjeta_recuperar.setVisible(bool(pendientes))

    def hideEvent(self, e):
        self._vieja = True
        super().hideEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        if self._vieja:                  # fechas y archivos pudieron cambiar mientras no se veía
            self._vieja = False
            self.recargar(self._en_uso)
