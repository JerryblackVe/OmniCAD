# -*- coding: utf-8 -*-
"""
Pantalla de Inicio (P-256, rediseño 2026-12-15): cabecera de identidad, acciones principales, recuperar (si hay),
continuar el último proyecto, recientes con búsqueda/filtros/orden y vista de cuadrícula o lista, y accesos
secundarios. Sin sección de ejemplos (los ejemplos siguen en Archivo › Ejemplo y en la API).

El widget no abre ni crea nada: solo emite señales y quien lo muestra hace el trabajo. Colores, radios y tamaños salen
de `temas` (la hoja de estilo, regla «#tarjeta_inicio»…; lo que se pinta a mano lee `temas.color` al pintar).
`recargar(en_uso=…)` vuelve a leer recientes y recuperables; se llama solo al volver a mostrarse.
"""
import unicodedata
import zipfile
import zlib
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, Signal, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPushButton, QScrollArea, QSizePolicy, QToolButton, QToolTip, QVBoxLayout, QWidget)

from .. import RECURSOS, VERSION
from ..api import atajos
from ..io_archivos import abrir_externo, proyecto, recientes
from . import temas
from .iconos import icono

FILTROS = (("todos", "Todos"), ("diseno", "Diseños"), ("step", "STEP"),
           ("importado", "Importados"), ("favorito", "Favoritos"))
ORDENES = (("apertura", "Última apertura"), ("modificacion", "Última modificación"),
           ("nombre", "Nombre"), ("tipo", "Tipo"), ("tamano", "Tamaño"))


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


_CACHE_MINI = {}      # (ruta, mtime_ns, tamaño) → bytes o None: no releer el ZIP en cada recarga


def _miniatura_de(ruta):
    try:
        estado = Path(ruta).stat()
        clave = (str(ruta), estado.st_mtime_ns, estado.st_size)
    except (OSError, ValueError):
        return None
    if clave in _CACHE_MINI:
        return _CACHE_MINI[clave]
    try:
        datos = proyecto.leer_miniatura(ruta)
    # RuntimeError: ErrorProyecto (dañado o miniatura sobre el tope) o miembro cifrado: la tarjeta muestra el ícono.
    except (OSError, ValueError, KeyError, RuntimeError, zlib.error, zipfile.BadZipFile):
        datos = None
    _CACHE_MINI[clave] = datos
    if len(_CACHE_MINI) > 64:
        _CACHE_MINI.clear()
    return datos


def _tamano_texto(tamano):
    """Tamaño de archivo en criollo para la vista de lista; None se muestra «—» (nunca un número inventado)."""
    if tamano is None:
        return "—"
    if tamano < 1024 * 1024:
        return f"{max(1, round(tamano / 1024))} KB"
    return f"{tamano / 1048576:.1f} MB".replace(".", ",")


def _icono_grande(dibujo, lado):
    """Ícono grande y reconocible para las tarjetas de acción (sin la banda ancha que lo rodeaba)."""
    e = QLabel()
    e.setPixmap(icono(dibujo).pixmap(lado, lado))
    e.setAlignment(Qt.AlignCenter)
    e.setFixedSize(lado, lado)
    e.setAccessibleName(dibujo)
    return e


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

    def __init__(self, alto, png=None, dibujo="componente", rayada=False, ancho_max=0):
        super().__init__()
        self.rayada, self.dibujo = rayada, dibujo
        self.imagen = QPixmap()
        if png:
            self.imagen.loadFromData(png)
        self.setMinimumHeight(alto)
        self.setMaximumHeight(alto)
        self.setMinimumWidth(min(alto, ancho_max) if ancho_max else min(alto, temas.ANCHO_MINI_INICIO))
        if ancho_max:
            self.setMaximumWidth(ancho_max)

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

    def __init__(self, pulsable=False, nombre=""):
        super().__init__()
        self.setObjectName("tarjeta_inicio")
        self.setProperty("pulsable", pulsable)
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


class PantallaInicio(QWidget):
    nuevo = Signal(str)             # unidad de longitud: "mm" o "in"
    abrir = Signal()                # elegir un proyecto (también «Buscar…» de un reciente que no está)
    importar = Signal()
    abrir_ruta = Signal(str)        # un reciente (o un archivo soltado)
    continuar = Signal(str)         # el último documento
    recuperar = Signal()            # ver los documentos sin guardar
    secundario = Signal(str)        # preferencias | plugins | atajos | acerca
    aviso = Signal(str)             # mensaje breve para la ventana (p. ej. formato no admitido al soltar)
    recientes_cambiados = Signal()  # se quitó uno de la lista

    def __init__(self, prefs, parent=None, en_uso=()):
        super().__init__(parent)
        self.setObjectName("pantalla_inicio")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAcceptDrops(True)
        self.prefs = prefs
        self.unidad = "mm"
        self.filtro = "todos"
        self._en_uso = set()
        self._vieja = False
        self._datos = []
        self._piezas = []
        self.vista = prefs["inicio/vista"] if prefs["inicio/vista"] in ("cuadricula", "lista") else "cuadricula"
        self.orden = prefs["inicio/orden"] if prefs["inicio/orden"] in dict(ORDENES) else "apertura"
        self.orden_desc = bool(prefs["inicio/orden_desc"])

        contenido = QWidget(objectName="inicio_contenido")
        self.contenido = contenido
        izq = QVBoxLayout(contenido)
        izq.setContentsMargins(*[temas.ESPACIO_4] * 4)
        izq.setSpacing(temas.ESPACIO_3)

        izq.addLayout(self._cabecera())
        izq.addWidget(_etiqueta("Empezá", "inicio_titulo"))
        self.grilla_empezar = _Grilla(14, columnas_max=3)
        self.grilla_empezar.poner(self._tarjetas_empezar())
        izq.addWidget(self.grilla_empezar)

        self.tarjeta_recuperar = QWidget(objectName="inicio_banner")
        fila_rec = QHBoxLayout(self.tarjeta_recuperar)
        fila_rec.setContentsMargins(*[temas.ESPACIO_3] * 4)
        fila_rec.setSpacing(temas.ESPACIO_3)
        col_rec = QVBoxLayout()
        col_rec.setSpacing(0)
        self.aviso_recuperar = _etiqueta("", rol="aviso")
        col_rec.addWidget(self.aviso_recuperar)
        self.nombres_recuperar = _etiqueta("", rol="tenue")
        col_rec.addWidget(self.nombres_recuperar)
        fila_rec.addLayout(col_rec, 1)
        self.boton_recuperar = QPushButton("Recuperar…", objectName="boton_primario")
        self.boton_recuperar.setToolTip("Ver los documentos que quedaron sin guardar")
        self.boton_recuperar.clicked.connect(lambda: self.recuperar.emit())
        fila_rec.addWidget(self.boton_recuperar)
        izq.addWidget(self.tarjeta_recuperar)

        self.seccion_ultimo = QWidget()
        caja = QVBoxLayout(self.seccion_ultimo)
        caja.setContentsMargins(0, temas.ESPACIO_2, 0, 0)
        caja.setSpacing(temas.ESPACIO_2)
        caja.addWidget(_etiqueta("Continuá tu trabajo", "inicio_titulo"))
        self.caja_ultimo = QVBoxLayout()
        caja.addLayout(self.caja_ultimo)
        izq.addWidget(self.seccion_ultimo)

        izq.addSpacing(temas.ESPACIO_2)
        cabecera = QHBoxLayout()
        cabecera.setSpacing(temas.ESPACIO_2)
        cabecera.addWidget(_etiqueta("Recientes", "inicio_titulo", ajustar=False))
        self.buscar = QLineEdit(placeholderText="Buscar…", clearButtonEnabled=True, objectName="inicio_buscar")
        self.buscar.setAccessibleName("Buscar en recientes")
        self.buscar.setToolTip("Buscar por nombre, ruta o tipo de archivo")
        self.buscar.textChanged.connect(self._filtrar)
        cabecera.addWidget(self.buscar, 1)
        izq.addLayout(cabecera)

        barra = QHBoxLayout()
        barra.setSpacing(temas.ESPACIO_2)
        grupo = QButtonGroup(self)
        self.botones_filtro = {}
        for clave, texto in FILTROS:
            b = QToolButton(text=texto, checkable=True, objectName="inicio_filtro")
            b.setToolTip(f"Mostrar: {texto}")
            b.setAccessibleName(f"Filtro: {texto}")
            b.clicked.connect(lambda _=False, c=clave: self._elegir_filtro(c))
            grupo.addButton(b)
            barra.addWidget(b)
            self.botones_filtro[clave] = b
        self.botones_filtro["todos"].setChecked(True)
        barra.addStretch(1)
        izq.addLayout(barra)       # segunda fila: orden y vista (una sola fila no entra en ventana angosta)
        barra = QHBoxLayout()
        barra.setSpacing(temas.ESPACIO_2)
        barra.addStretch(1)
        self.combo_orden = QComboBox(objectName="inicio_orden", accessibleName="Ordenar proyectos por",
                                     sizeAdjustPolicy=QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_orden.setMinimumContentsLength(10)
        for clave, texto in ORDENES:
            self.combo_orden.addItem(texto, clave)
        self.combo_orden.setCurrentIndex(self.combo_orden.findData(self.orden))
        self.combo_orden.currentIndexChanged.connect(lambda _i: self._elegir_orden(self.combo_orden.currentData()))
        barra.addWidget(self.combo_orden)
        self.boton_orden_desc = QToolButton(objectName="inicio_filtro", text="↓", checkable=True,
                                            checked=self.orden_desc, accessibleName="Orden descendente")
        self.boton_orden_desc.clicked.connect(lambda _=False: self._alternar_orden_desc())
        barra.addWidget(self.boton_orden_desc)
        self._refrescar_boton_orden()
        grupo_vista = QButtonGroup(self)
        self.botones_vista = {}
        for clave, texto in (("cuadricula", "Cuadrícula"), ("lista", "Lista")):
            b = QToolButton(text=texto, checkable=True, objectName="inicio_filtro",
                            checked=clave == self.vista, accessibleName=f"Vista de {texto.lower()}")
            b.setToolTip(f"Ver los proyectos en {texto.lower()}")
            b.clicked.connect(lambda _=False, c=clave: self._elegir_vista(c))
            grupo_vista.addButton(b)
            barra.addWidget(b)
            self.botones_vista[clave] = b
        izq.addLayout(barra)

        self.sin_recientes = _etiqueta("", rol="tenue")
        izq.addWidget(self.sin_recientes)
        self.grilla_recientes = _Grilla(12)
        izq.addWidget(self.grilla_recientes)
        self.lista_recientes = QWidget()
        self.caja_lista = QVBoxLayout(self.lista_recientes)
        self.caja_lista.setContentsMargins(0, 0, 0, 0)
        self.caja_lista.setSpacing(temas.ESPACIO_2)
        izq.addWidget(self.lista_recientes)
        izq.addStretch(1)
        izq.addLayout(self._accesos_secundarios())

        self.scroll = QScrollArea(objectName="inicio_scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(contenido)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.addWidget(self.scroll)
        self.recargar(en_uso)

    def _cabecera(self):
        """Identidad compacta: logotipo oficial, nombre, frase y versión real (`omnicad.VERSION`)."""
        fila = QHBoxLayout()
        fila.setSpacing(temas.ESPACIO_3)
        logo = QLabel()
        ruta_logo = RECURSOS / "omnicad_256.png"
        if ruta_logo.is_file():
            logo.setPixmap(QPixmap(str(ruta_logo)).scaledToHeight(temas.LADO_LOGO_INICIO, Qt.SmoothTransformation))
        logo.setAccessibleName("Logotipo de OmniCAD")
        fila.addWidget(logo)
        titulos = QVBoxLayout()
        titulos.setSpacing(0)
        titulos.addWidget(_etiqueta("OmniCAD", "inicio_titulo", ajustar=False))
        titulos.addWidget(_etiqueta("Diseñá, creá. Dale vida a tus ideas.", rol="tenue", ajustar=False))
        fila.addLayout(titulos)
        fila.addStretch(1)
        desc = _etiqueta(f"Versión {VERSION}", rol="tenue", ajustar=False)
        desc.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        fila.addWidget(desc)
        ayuda = QToolButton(text="?", objectName="inicio_filtro", accessibleName="Ayuda de la pantalla de Inicio",
                            toolTip="Qué se puede hacer acá")
        ayuda.clicked.connect(lambda _=False, b=ayuda: QToolTip.showText(
            b.mapToGlobal(b.rect().bottomLeft()),
            "Desde acá creás un diseño nuevo, abrís uno guardado o importás un archivo. "
            "Abajo están tu último proyecto y los recientes: la estrella los marca como favoritos."))
        fila.addWidget(ayuda)
        return fila

    def _accesos_secundarios(self):
        """Accesos discretos a destinos reales de la ventana (no compiten con las acciones principales)."""
        fila = QHBoxLayout()
        fila.addStretch(1)
        self.botones_secundario = {}
        for clave, texto, ayuda in (
                ("preferencias", "Preferencias", "Abrir las preferencias de la aplicación"),
                ("atajos", "Atajos de teclado", "Ver y cambiar los atajos de teclado"),
                ("plugins", "Administrar plugins…", "Gestionar los plugins instalados"),
                ("acerca", "Acerca de OmniCAD", "Información de la aplicación")):
            b = QToolButton(text=texto, objectName="inicio_secundario", toolTip=ayuda,
                            accessibleName=texto.rstrip("…"))
            b.setAutoRaise(True)
            b.clicked.connect(lambda _=False, c=clave: self.secundario.emit(c))
            if clave == "plugins":
                b.setIcon(icono("plugins"))
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            fila.addWidget(b)
            self.botones_secundario[clave] = b
        return fila

    # ------------------------------------------------------------ Empezá
    def _tarjetas_empezar(self):
        self._con_atajo = []
        salida = []
        for titulo, linea, dibujo, comando, atributo, accion in (
                ("Nuevo diseño", "Un diseño en blanco, listo para dibujar.", "archivo", "nuevo", "tarjeta_nuevo",
                 lambda: self.nuevo.emit(self.unidad)),
                ("Abrir proyecto", "Un diseño guardado (.omnicad).", "carpeta", "abrir", "tarjeta_abrir",
                 lambda: self.abrir.emit()),
                ("Importar archivo", "STEP · STL · DXF · IGES · 3MF", "importar", "", "tarjeta_importar",
                 lambda: self.importar.emit())):
            es_nuevo = comando == "nuevo"       # la primera manda por orden e ícono, sin teñir toda la tarjeta
            t = _Tarjeta(pulsable=True, nombre=titulo)
            self._con_atajo.append((t, titulo, comando))
            h = QHBoxLayout(t)
            h.setContentsMargins(*[temas.ESPACIO_3] * 4)
            h.setSpacing(temas.ESPACIO_3)
            h.addWidget(_icono_grande(dibujo, temas.LADO_ICONO_ACCION_INICIO), 0, Qt.AlignVCenter)
            v = QVBoxLayout()
            v.setSpacing(temas.ESPACIO_1)
            v.addWidget(_etiqueta(titulo, "inicio_nombre_grande", ajustar=False))
            v.addWidget(_etiqueta(linea, rol="tenue"))
            t.pulsada.connect(accion)
            setattr(self, atributo, t)
            if es_nuevo:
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
            h.addLayout(v, 1)
            salida.append(t)
        return salida

    # ------------------------------------------------------------ último y recientes
    def _boton_favorito(self, d):
        fav = bool(d.get("favorito"))
        b = QToolButton(text="★" if fav else "☆", checkable=True, checked=fav, objectName="inicio_fav",
                        toolTip="Quitar de favoritos" if fav else "Marcar como favorito",
                        accessibleName=("Quitar de favoritos: " if fav else "Marcar como favorito: ") + d["nombre"])
        b.setProperty("favorito", "true" if fav else "false")
        b.clicked.connect(lambda _=False, r=d["ruta"]: (self.prefs.alternar_favorito(r), self.recargar(self._en_uso)))
        return b

    def _boton_opciones(self, d):
        b = QToolButton(text="⋮", objectName="inicio_fav", toolTip="Opciones del proyecto",
                        accessibleName=f"Opciones de {d['nombre']}")
        b.clicked.connect(lambda _=False, b=b: self._menu_reciente(d, b).popup(b.mapToGlobal(b.rect().bottomLeft())))
        return b

    def _abrir_datos(self, t, d):
        """Clic en una tarjeta/fila: existe → abrirlo; no está → buscar el archivo con el selector."""
        if d["existe"]:
            t.pulsada.connect(lambda: self.abrir_ruta.emit(d["ruta"]))
            t.setToolTip(d["ruta"])
        else:
            t.pulsada.connect(lambda: self.abrir.emit())
            t.setToolTip(f"No está en: {d['ruta']}")
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(lambda pos, t=t: self._menu_reciente(d, t).popup(t.mapToGlobal(pos)))

    def _tarjeta_ultimo(self, d):
        t = _Tarjeta()
        h = QHBoxLayout(t)
        h.setContentsMargins(*[temas.ESPACIO_3] * 4)
        h.setSpacing(temas.ESPACIO_4)
        alto = temas.ALTO_MINI_INICIO_ULTIMO
        h.addWidget(_Miniatura(alto, _miniatura_de(d["ruta"]), ancho_max=round(alto * 1.45)), 0, Qt.AlignVCenter)
        v = QVBoxLayout()
        v.setSpacing(temas.ESPACIO_1)
        fila_tit = QHBoxLayout()
        fila_tit.addWidget(_Elidido(d["nombre"], "inicio_nombre_grande"), 1)
        fila_tit.addWidget(self._boton_favorito(d))
        fila_tit.addWidget(self._boton_opciones(d))
        v.addLayout(fila_tit)
        v.addWidget(_Elidido(f"{recientes.fecha_relativa(d['modificado'])} · {recientes.TIPOS[d['tipo']]}", rol="tenue"))
        n = recientes.cuerpos(d["ruta"])
        if n is not None:
            v.addWidget(_Elidido(f"{n} cuerpo" if n == 1 else f"{n} cuerpos", rol="tenue"))
        v.addSpacing(temas.ESPACIO_2)
        self.boton_continuar = QPushButton("Continuar diseño", objectName="boton_primario")
        self.boton_continuar.setToolTip(f"Continuar con {d['nombre']}")
        self.boton_continuar.clicked.connect(lambda: self.continuar.emit(d["ruta"]))
        v.addWidget(self.boton_continuar, 0, Qt.AlignLeft)
        v.addStretch(1)
        h.addLayout(v, 1)
        t.setToolTip(d["ruta"])
        return t

    def _tarjeta_reciente(self, d):
        t = _Tarjeta(pulsable=True, nombre=d["nombre"])
        t.datos = d
        v = QVBoxLayout(t)
        v.setContentsMargins(*[temas.ESPACIO_2] * 4)
        v.setSpacing(temas.ESPACIO_2)
        v.addWidget(_Miniatura(temas.ALTO_MINI_INICIO_RECIENTE,
                               _miniatura_de(d["ruta"]) if d["existe"] and d["tipo"] == "diseno" else None,
                               rayada=not d["existe"]))
        fila_tit = QHBoxLayout()
        fila_tit.setSpacing(temas.ESPACIO_1)
        fila_tit.addWidget(_Elidido(d["nombre"], "inicio_nombre", "" if d["existe"] else "tenue"), 1)
        fila_tit.addWidget(self._boton_favorito(d))
        fila_tit.addWidget(self._boton_opciones(d))
        v.addLayout(fila_tit)
        if d["existe"]:
            v.addWidget(_Elidido(f"{recientes.fecha_relativa(d['modificado'])} · {recientes.TIPOS[d['tipo']]}",
                                 rol="tenue"))
        else:
            v.addWidget(_Elidido("⚠ No está · Buscar…", rol="tenue"))
        self._abrir_datos(t, d)
        return t

    def _fila_reciente(self, d):
        """Vista de lista: lo mismo que la tarjeta, compacto y en columnas."""
        t = _Tarjeta(pulsable=True, nombre=d["nombre"])
        t.datos = d
        h = QHBoxLayout(t)
        h.setContentsMargins(*[temas.ESPACIO_2] * 4)
        h.setSpacing(temas.ESPACIO_3)
        h.addWidget(_Miniatura(48, _miniatura_de(d["ruta"]) if d["existe"] and d["tipo"] == "diseno" else None,
                               rayada=not d["existe"], ancho_max=64), 0, Qt.AlignVCenter)
        v = QVBoxLayout()
        v.setSpacing(0)
        v.addWidget(_Elidido(d["nombre"], "inicio_nombre", "" if d["existe"] else "tenue"))
        texto2 = ("⚠ No está · Buscar…" if not d["existe"] else
                  f"{recientes.fecha_relativa(d['modificado'])} · {recientes.TIPOS[d['tipo']]}")
        v.addWidget(_Elidido(texto2, rol="tenue"))
        h.addLayout(v, 1)
        tam = QLabel(_tamano_texto(d.get("tamano")), objectName="inicio_nombre")
        temas.poner_rol(tam, "tenue")
        tam.setToolTip("Tamaño del archivo" if d.get("tamano") is not None else "Tamaño no disponible")
        h.addWidget(tam, 0, Qt.AlignVCenter)
        h.addWidget(self._boton_favorito(d), 0, Qt.AlignVCenter)
        h.addWidget(self._boton_opciones(d), 0, Qt.AlignVCenter)
        self._abrir_datos(t, d)
        return t

    def _menu_reciente(self, d, origen):
        """Menú de un proyecto: abrirlo, favorito, carpeta, ruta y quitarlo de recientes (nunca borra el archivo)."""
        ruta = d["ruta"]
        menu = QMenu(origen)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        if d["existe"]:
            menu.addAction("Abrir", lambda: self.abrir_ruta.emit(ruta))
            menu.addAction("Abrir ubicación del archivo",
                           lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(ruta).parent))))
        else:
            menu.addAction("Buscar el archivo…", lambda: self.abrir.emit())
        menu.addAction("Quitar de favoritos" if d.get("favorito") else "Marcar como favorito",
                       lambda: (self.prefs.alternar_favorito(ruta), self.recargar(self._en_uso)))
        menu.addAction("Copiar ruta", lambda: (QApplication.clipboard().setText(ruta),
                                                self.aviso.emit(f"Ruta copiada: {ruta}")))
        menu.addAction("Quitar de recientes", lambda: (self.prefs.quitar_reciente(ruta), self.recargar(self._en_uso),
                                                       self.recientes_cambiados.emit()))
        return menu

    def _elegir_vista(self, vista):
        if vista == self.vista:
            self.botones_vista[vista].setChecked(True)
            return
        self.vista = vista
        self.prefs["inicio/vista"] = vista
        self.botones_vista[vista].setChecked(True)
        self._construir_recientes(self._datos)

    def _elegir_orden(self, clave):
        if clave and clave != self.orden:
            self.orden = clave
            self.prefs["inicio/orden"] = clave
            self._construir_recientes(self._datos)

    def _refrescar_boton_orden(self):
        self.boton_orden_desc.setText("↓" if self.orden_desc else "↑")
        self.boton_orden_desc.setChecked(self.orden_desc)
        self.boton_orden_desc.setToolTip("De más nuevo a más viejo" if self.orden_desc else "De más viejo a más nuevo")
        self.boton_orden_desc.setAccessibleName("Orden descendente" if self.orden_desc else "Orden ascendente")

    def _alternar_orden_desc(self):
        self.orden_desc = not self.orden_desc
        self.prefs["inicio/orden_desc"] = self.orden_desc
        self._refrescar_boton_orden()
        self._construir_recientes(self._datos)

    def _ordenar(self, datos):
        """Orden elegido. «Apertura» es el orden de la lista de recientes (el más nuevo va primero)."""
        if self.orden == "apertura":
            return datos if self.orden_desc else datos[::-1]
        claves = {"modificacion": lambda d: d["modificado"] or 0,
                  "nombre": lambda d: _plano(d["nombre"]),
                  "tipo": lambda d: _plano(recientes.TIPOS[d["tipo"]]),
                  "tamano": lambda d: d["tamano"] if d.get("tamano") is not None else -1}
        return sorted(datos, key=claves[self.orden], reverse=self.orden_desc)

    def _construir_recientes(self, datos):
        """Arma las tarjetas (cuadrícula) o las filas (lista) según la vista elegida y vuelve a filtrar."""
        self._datos = list(datos)
        ordenados = self._ordenar(self._datos)
        self.grilla_recientes.setVisible(self.vista == "cuadricula")
        self.lista_recientes.setVisible(self.vista == "lista")
        if self.vista == "lista":
            while self.caja_lista.count():
                viejo = self.caja_lista.takeAt(0).widget()
                viejo.hide()
                viejo.deleteLater()
            self._piezas = [self._fila_reciente(d) for d in ordenados]
            for p in self._piezas:
                p.setParent(self.lista_recientes)
                self.caja_lista.addWidget(p)
        else:
            self._piezas = [self._tarjeta_reciente(d) for d in ordenados]
            self.grilla_recientes.poner(self._piezas)
        self._filtrar()

    def _elegir_filtro(self, clave):
        self.filtro = clave
        self.botones_filtro[clave].setChecked(True)
        self._filtrar()

    def _filtrar(self):
        texto = _plano(self.buscar.text().strip())
        filtro = self.filtro

        def coincide(d):
            if filtro == "favorito":
                if not d.get("favorito"):
                    return False
            elif filtro != "todos" and d["tipo"] != filtro:
                return False
            return not texto or texto in _plano(f"{d['nombre']} {d['ruta']} {recientes.TIPOS[d['tipo']]}")

        visibles = [t for t in self._piezas if coincide(t.datos)]
        if self.vista == "lista":
            for p in self._piezas:
                p.setVisible(p in visibles)
        else:
            self.grilla_recientes.mostrar(visibles)
        if not visibles:
            if not self._datos:
                mensaje = "Todavía no hay proyectos. Creá un diseño nuevo, abrí uno o importá un archivo."
            elif texto:
                mensaje = "Nada coincide con lo que buscás."
            elif filtro == "favorito":
                mensaje = "Todavía no marcaste ningún favorito. Tocá la estrella de un proyecto para guardarlo acá."
            else:
                mensaje = "No hay proyectos con este filtro."
            self.sin_recientes.setText(mensaje)
        self.sin_recientes.setVisible(not visibles)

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
        for d in datos:
            d["favorito"] = self.prefs.es_favorito(d["ruta"])

        while self.caja_ultimo.count():
            viejo = self.caja_ultimo.takeAt(0).widget()
            viejo.hide()
            viejo.deleteLater()
        ultimo = next((d for d in datos if d["existe"]), None)
        if ultimo:
            self.caja_ultimo.addWidget(self._tarjeta_ultimo(ultimo))
        self.seccion_ultimo.setVisible(ultimo is not None)

        self._construir_recientes(datos)

        pendientes = [f for f in proyecto.pendientes_de_recuperacion(rutas) if Path(f["backup"]) not in self._en_uso]
        self.aviso_recuperar.setText("⚠ 1 documento sin guardar" if len(pendientes) == 1 else
                                     f"⚠ {len(pendientes)} documentos sin guardar")
        self.nombres_recuperar.setText(" · ".join(f"{f['name']} · {f['date']}" for f in pendientes[:3]))
        self.tarjeta_recuperar.setVisible(bool(pendientes))

    # ------------------------------------------------------------ arrastrar y soltar
    @staticmethod
    def _rutas_soltadas(mime):
        return [u.toLocalFile() for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]

    @staticmethod
    def _es_abrible(ruta):
        return Path(ruta).suffix.lower() in proyecto.EXTENSIONES or abrir_externo.es_externo(ruta)

    def _soltando(self, si):
        self.setProperty("arrastrando", "true" if si else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if self._rutas_soltadas(e.mimeData()):
            e.acceptProposedAction()
            self._soltando(True)
        else:
            super().dragEnterEvent(e)

    def dragLeaveEvent(self, e):
        self._soltando(False)
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        self._soltando(False)
        rutas = self._rutas_soltadas(e.mimeData())
        if not rutas:
            return
        e.acceptProposedAction()
        validas = [r for r in rutas if self._es_abrible(r)]
        for r in rutas:
            if r not in validas:
                self.aviso.emit(f"«{Path(r).name}» no se puede abrir: el formato no está admitido.")
        if validas:
            self.abrir_ruta.emit(validas[0])

    def hideEvent(self, e):
        self._vieja = True
        super().hideEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        if self._vieja:                  # fechas y archivos pudieron cambiar mientras no se veía
            self._vieja = False
            self.recargar(self._en_uso)
