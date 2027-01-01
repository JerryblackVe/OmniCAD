# -*- coding: utf-8 -*-
"""
Navegador flotante sobre el lienzo (arriba a la izquierda), como el BROWSER de Fusion 360:
componente raíz → Configuración del documento (unidades) → Vistas guardadas → Origen (O, X, Y, Z,
XY, XZ, YZ) → Construcción (planos de desfase) → Cuerpos → Bocetos.
El árbol tiene un fondo uniforme según el tema y el entorno; el ojo a la izquierda muestra u oculta.
Doble clic sobre un boceto lo edita (como "Editar boceto" en Fusion); sobre una vista guardada, la
restaura. Clic derecho: nueva vista con nombre, renombrar o eliminar vistas, editar boceto o plano.
"""
import time

from shiboken6 import isValid
from PySide6.QtCore import QEvent, QItemSelectionModel, QPointF, QRectF, QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from . import formato, iconos, iconos_tema, temas
from .editor_boceto_comun import gdl_a_la_vista, maneras
from .iconos import icono
from .insignias import pixmap_con_insignia
from .sugerencias import agregar_filas
from .tipos_cuerpo import icono_cuerpo

ROL_ORIGEN = Qt.UserRole + 5          # «creo» | «modifico»: lo resalta en amarillo («De dónde viene esta cara»)
ROL_MUESTRA = Qt.UserRole + 6         # color del componente (Mostrar colores de componente y Muestra de color por componente)
ROL_CLAVE, ROL_OJO, ROL_ICONO, ROL_TIPO, ROL_ESTADO = (Qt.UserRole, Qt.UserRole + 1, Qt.UserRole + 2, Qt.UserRole + 3,
                                                      Qt.UserRole + 4)
ALTO_FILA = 24
OPACIDAD_FONDO = 128   # 50 %: el árbol deja ver el lienzo detrás (pedido de Gerardo, 2026-12-01)
EXPANDIDOS_INICIALES = {"__raiz__", "__config__", "__cuerpos__", "__bocetos__", "__planos__", "__analisis__",
                        "__uniones__", "__calcomanias__"}
ORIGEN = [("__o__", "O", "punto"), ("__x__", "X", "linea"), ("__y__", "Y", "linea"), ("__z__", "Z", "linea"),
          ("__xy__", "XY", "plano_desfase"), ("__xz__", "XZ", "plano_desfase"), ("__yz__", "YZ", "plano_desfase")]


class _Delegado(QStyledItemDelegate):
    ojo_clic = Signal(str)

    def _medidas(self, option, index):
        f = option.font
        f.setBold(index.data(ROL_TIPO) == "raiz" or bool(option.state & QStyle.State_Selected))   # elegida: negrita, sin color
        texto = index.data(Qt.DisplayRole) or ""
        con_ojo = index.data(ROL_OJO) is not None
        ancho = (20 if con_ojo else 0) + 22 + QFontMetricsF(f).horizontalAdvance(texto) + 14
        return f, texto, con_ojo, ancho

    def paint(self, p, option, index):
        f, texto, con_ojo, _ancho = self._medidas(option, index)
        r = option.rect
        caja = QRectF(r.left() + 1, r.top() + 2, max(0, r.width() - 2), r.height() - 4)
        p.save()
        p.setClipRect(r, Qt.IntersectClip)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        c = temas.colores_navegador(self.parent().entorno_oscuro())
        origen = index.data(ROL_ORIGEN)
        elegido = bool(option.state & QStyle.State_Selected)
        sobre = bool(option.state & QStyle.State_MouseOver)
        if not elegido and (origen or sobre):   # la fila elegida no lleva relleno de color (pedido de Gerardo)
            p.setBrush(QColor(temas.ORIGEN[origen] if origen else c["hover"]))
            p.drawRect(caja)
        if index.data(ROL_MUESTRA):
            p.fillRect(QRectF(caja.left(), caja.top(), 3, caja.height()), QColor(index.data(ROL_MUESTRA)))
        if origen:
            p.setPen(QPen(QColor(temas.ORIGEN["borde"]), 1.5 if origen == "creo" else 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(caja)
            p.setPen(Qt.NoPen)
        if index.data(ROL_CLAVE) == getattr(self.parent(), "destino", None):    # P-230: dónde caería lo arrastrado
            p.setPen(QPen(QColor(c["texto"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRect(caja)
            p.setPen(Qt.NoPen)
        if origen and not elegido:
            color_texto = QColor(temas.ORIGEN["texto"])
        else:
            color_texto = QColor(c["texto"] if sobre or index.data(ROL_OJO) is not False else c["nav_oculto"])
        x = caja.left() + 4
        y = caja.center().y() - 8
        tam, dpr = QSize(16, 16), p.device().devicePixelRatioF()       # el vector se dibuja a 16 px reales, no se achica el de 32
        if con_ojo:
            visible = bool(index.data(ROL_OJO))
            # El ícono del ojo es monocromo: usar el contraste de esta fila, no el de la cinta.
            pm = icono("ojo" if visible else "ojo_no").pixmap(tam, dpr).copy()
            tinte = QPainter(pm)
            tinte.setCompositionMode(QPainter.CompositionMode_SourceIn)
            tinte.fillRect(pm.rect(), color_texto)
            tinte.end()
            p.drawPixmap(QPointF(x, y), pm)
            x += 20
        nombre, estado = index.data(ROL_ICONO) or "", index.data(ROL_ESTADO)
        lado = max(1, round(16 * dpr))
        if estado:
            clave, dibujar = ("insignia", nombre, estado), lambda n: pixmap_con_insignia(nombre, estado, n, 1)
        else:
            clave, dibujar = ("icono", nombre), lambda n: iconos.pixmap(nombre, n, 1)
        pm = iconos_tema.pixmap_en_paleta(clave, dibujar, lado, c)     # B-1166: los grises siguen la paleta de la fila
        pm.setDevicePixelRatio(dpr)
        p.drawPixmap(QPointF(x, y), pm)
        x += 22
        p.setFont(f)
        p.setPen(color_texto)
        ancho_texto = max(0, int(caja.right() - x - 4))
        texto = QFontMetricsF(f).elidedText(texto, Qt.ElideRight, ancho_texto)
        p.drawText(QRectF(x, caja.top(), ancho_texto, caja.height()), Qt.AlignVCenter | Qt.AlignLeft, texto)
        p.restore()

    def sizeHint(self, option, index):
        return QSize(int(self._medidas(option, index)[3]) + 4, ALTO_FILA)

    def updateEditorGeometry(self, editor, option, index):
        """Renombrar en el lugar: la caja de texto va donde está el nombre (después del ojo y del ícono)."""
        _f, _t, con_ojo, ancho = self._medidas(option, index)
        x = option.rect.left() + 1 + 4 + (20 if con_ojo else 0) + 22
        editor.setGeometry(int(x), option.rect.top() + 1, max(140, int(ancho) - int(x) + option.rect.left() + 30),
                           option.rect.height() - 2)

    def editorEvent(self, evento, modelo, option, index):
        if (evento.type() == QEvent.MouseButtonPress and evento.button() == Qt.LeftButton
                and index.data(ROL_OJO) is not None):
            ojo = QRectF(option.rect.left() + 3, option.rect.center().y() - 9, 20, 18)
            if ojo.contains(evento.position()):
                self.ojo_clic.emit(index.data(ROL_CLAVE))
                return True
        return False


class _Arbol(QTreeWidget):
    """Árbol del navegador. Los cuerpos elegidos se arrastran a un grupo, o a «Cuerpos» para sacarlos (P-230).
    En edición de boceto permite arrastrar una fila de objeto sobre un grupo para
    moverla a ese grupo (un paso de deshacer del boceto) y recibe el foco del teclado para navegar con flechas
    y renombrar con F2 (H-71)."""

    entorno_oscuro = staticmethod(lambda: None)  # la ventana consulta el entorno vigente del visor
    on_dejar_en_grupo = None   # callable(origen_clave, destino_clave) -> bool; lo pone modo_boceto al editar
    on_dejar_cuerpos = None    # callable(ids, grupo o None) -> bool; lo pone la ventana (P-230)
    destino = None             # clave de la fila resaltada mientras se arrastran cuerpos
    previa = ()                # las claves elegidas si el último clic simple cayó sobre una selección múltiple (P-231)

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.setFocusPolicy(Qt.StrongFocus)              # H-71: el árbol toma el foco del teclado
        self.setMouseTracking(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.CopyAction)        # el modelo no reordena solo: lo resuelve el callback
        self.setDropIndicatorShown(False)               # el destino lo resalta el delegado (P-230)
        self._arrastre = None

    def paintEvent(self, evento):
        """Fondo continuo antes de pintar las filas; respeta el entorno del visor (B-756)."""
        fondo = QColor(temas.colores_navegador(self.entorno_oscuro())["nav_fila"])
        fondo.setAlpha(OPACIDAD_FONDO)
        p = QPainter(self.viewport())
        p.setCompositionMode(QPainter.CompositionMode_Source)     # reemplaza lo anterior: no se acumula la transparencia
        p.fillRect(evento.rect(), fondo)
        p.end()
        super().paintEvent(evento)

    def scrollContentsBy(self, dx, dy):
        """Con fondo translúcido, desplazar los píxeles ya pintados los mezclaría dos veces: se repinta todo."""
        self.viewport().update()

    @staticmethod
    def _clave(it):
        return it.data(0, ROL_CLAVE) if it is not None else None

    @staticmethod
    def _es_objeto(clave):
        return isinstance(clave, str) and (clave.startswith("bo:") or clave.startswith("bg:"))

    @staticmethod
    def _grupo_de(clave):
        """Id del grupo destino si `clave` es una fila de grupo (`bo:<gid>` o miembro `bg:<gid>:<oid>`); si no, None."""
        if not isinstance(clave, str):
            return None
        if clave.startswith("bg:"):
            return int(clave.split(":", 2)[1])
        if clave.startswith("bo:"):
            return int(clave[3:])
        return None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            it = self.itemAt(e.position().toPoint())
            c = self._clave(it)
            self._arrastre = c if self._es_objeto(c) or self._es_cuerpo(it) else None
            elegidos = [self._clave(i) for i in self.selectedItems()]
            self.previa = elegidos if not e.modifiers() and len(elegidos) > 1 and c in elegidos else ()
        super().mousePressEvent(e)

    def startDrag(self, acciones):
        super().startDrag(acciones)             # vuelve al soltar o cancelar (Esc): ahí no llega el soltar del mouse
        self._arrastre = None
        self._resaltar_destino(None)

    def mouseReleaseEvent(self, e):
        self._arrastre = None                   # fue un clic: lo que llegue arrastrado de afuera no se acepta
        super().mouseReleaseEvent(e)

    @staticmethod
    def _es_cuerpo(it):
        return it is not None and it.data(0, ROL_TIPO) == "cuerpo"

    def _soltar_cuerpos(self, pos):
        """(fila destino, id del grupo o None, ids) si lo arrastrado son cuerpos y ahí se pueden soltar; si no, None.
        Destino: un grupo (o un cuerpo que ya está dentro) o la carpeta «Cuerpos», siempre del mismo componente."""
        if self.on_dejar_cuerpos is None or self._arrastre is None or self._es_objeto(self._arrastre):
            return None
        elegidos = [i for i in self.selectedItems() if self._es_cuerpo(i)]
        if self._arrastre not in map(self._clave, elegidos):
            return None
        it = self.itemAt(pos)
        if self._es_cuerpo(it) and it.parent().data(0, ROL_TIPO) == "grupo":
            it = it.parent()
        if it is None:
            return None
        clave = self._clave(it)
        if it.data(0, ROL_TIPO) == "grupo":
            grupo, carpeta = clave, it.parent()
        elif clave == "__cuerpos__" or clave.endswith(":cuerpos"):
            grupo, carpeta = None, it
        else:
            return None
        for i in elegidos:
            origen = i.parent().parent() if i.parent().data(0, ROL_TIPO) == "grupo" else i.parent()
            if self._clave(origen) != self._clave(carpeta):
                return None
        if all(self._clave(i.parent()) == clave for i in elegidos):
            return None                         # ya están ahí: no hay nada que mover
        return it, grupo, [self._clave(i) for i in elegidos]

    def _resaltar_destino(self, clave):
        if clave != self.destino:
            self.destino = clave
            self.viewport().update()

    def dragEnterEvent(self, e):
        if self._arrastre is None:
            e.ignore()
        elif self.on_dejar_en_grupo is not None if self._es_objeto(self._arrastre) else self.on_dejar_cuerpos is not None:
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        super().dragMoveEvent(e)                # desplaza solo cuando se arrastra contra el borde
        pos = e.position().toPoint()
        cuerpos = self._soltar_cuerpos(pos)
        self._resaltar_destino(self._clave(cuerpos[0]) if cuerpos else None)
        objeto = (self._es_objeto(self._arrastre) and self.on_dejar_en_grupo is not None
                  and self._grupo_de(self._clave(self.itemAt(pos))) is not None)
        if cuerpos or objeto:
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._resaltar_destino(None)
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        origen = self._arrastre
        pos = e.position().toPoint()
        dest = self._clave(self.itemAt(pos))
        cuerpos = self._soltar_cuerpos(pos)
        self._resaltar_destino(None)
        hecho = False
        if cuerpos:
            hecho = bool(self.on_dejar_cuerpos(cuerpos[2], cuerpos[1]))
        elif self._es_objeto(origen) and dest is not None and self.on_dejar_en_grupo is not None:
            if self._grupo_de(dest) is not None:
                hecho = bool(self.on_dejar_en_grupo(origen, dest))
        if hecho:
            e.acceptProposedAction()
        else:
            e.ignore()
        self._arrastre = None

    def drawRow(self, p, option, index):
        # B-1583: Qt rellenaba con el color de selección la zona de la flecha (un bloque suelto a la izquierda)
        sin_relleno = QStyleOptionViewItem(option)
        sin_relleno.palette.setColor(QPalette.Highlight, Qt.transparent)
        super().drawRow(p, sin_relleno, index)

    def drawBranches(self, p, rect, index):
        item = self.itemFromIndex(index)
        if item is None or not item.childCount():
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(temas.colores_navegador(self.entorno_oscuro())["nav_flecha"]), 1.6))
        cx, cy = rect.right() - 9, rect.center().y()
        if item.isExpanded():
            p.drawPolyline(QPolygonF([QPointF(cx - 4, cy - 2), QPointF(cx, cy + 2), QPointF(cx + 4, cy - 2)]))
        else:
            p.drawPolyline(QPolygonF([QPointF(cx - 2, cy - 4), QPointF(cx + 2, cy), QPointF(cx - 2, cy + 4)]))
        p.restore()


def _refrescar_lienzo():
    """Repintar el navegador cuando cambia el fondo, aunque el tema no cambie."""
    if isinstance(app := QApplication.instance(), QApplication):
        for widget in app.allWidgets():
            if isinstance(widget, _Arbol):
                widget.viewport().update()


temas.observar_lienzo(_refrescar_lienzo)


RENOMBRABLES = {"cuerpo", "boceto", "plano", "eje", "punto", "calcomania", "objeto_boceto", "union"}  # B-1151
TIPOS_BOCETO = {"categoria_boceto", "objeto_boceto", "curva_boceto"}   # filas del boceto que se está editando
TOPE_SUELTAS = 200     # filas de curvas sueltas por boceto: más que eso no se lee y rearmarlas frena cada cambio


def estado_boceto(resultado, boceto=None):
    """(ícono, tooltip) de un boceto en el navegador según su solver (BOC-7, como Fusion): candado si está
    totalmente restringido, marca roja si está en conflicto. `resultado` None = boceto vacío o sin resolver.
    `boceto`: el resuelto, para no contar los polos ocultos (B-1672)."""
    if resultado is None:
        return "boceto", ""
    if not resultado.ok:
        return "boceto_conflicto", "Boceto en conflicto: hay restricciones o cotas que chocan (F5 dentro del boceto las lista)."
    if resultado.gdl == 0:
        return "boceto_bloqueado", "Boceto todo fijo."
    gdl = resultado.gdl if boceto is None else gdl_a_la_vista(boceto, dict, resultado.gdl)   # sin valores: a una spline no se la acota
    return "boceto", f"Boceto sin terminar de fijar: se puede mover de {maneras(gdl)}."


class Navegador(QFrame):
    ojo = Signal(str)            # clave de lo que se mostró/ocultó
    seleccionado = Signal(str)   # id de cuerpo o de boceto
    seleccion_cambiada = Signal(list)  # selección completa, incluidos Ctrl y Mayús
    editar = Signal(str)         # id de la operación de boceto o de plano (doble clic / menú)
    vista_nueva = Signal()
    vista_ir = Signal(str)
    vista_renombrar = Signal(str)
    vista_borrar = Signal(str)
    accion = Signal(str, str)    # (acción del menú contextual, clave del elemento): renombrar, opacidad:50…
    renombrado = Signal(str, str, str)  # (tipo, clave, nombre nuevo): renombrar en el lugar

    def __init__(self, parent=None):
        super().__init__(parent)
        self.analisis = []           # [(clave "analisis:Nombre", nombre, visible, ícono)] (los pasa la ventana)
        self.muestras = {}           # id de componente → color «#rrggbb» de su muestra (vacío: sin muestras)
        self.componente_activo = ""  # id del componente activo ("" = el predeterminado)
        self.componentes = []        # [(id, nombre, fijo, filas de cuerpos, id del padre o "")]
        self.uniones = []            # [(id de la operación, nombre)]
        self.lienzos = []            # [(id, nombre, visible)] (Lienzos)
        self.calcomanias = []        # [(id, nombre)] (INSERTAR › Calcomanía), cada una con el cuerpo al que está pegada
        self._origen = {}            # {clave: «creo» | «modifico»} resaltadas en amarillo (`resaltar_origen`)
        self.estados = {}            # {clave de cuerpo o boceto: «aviso» | «error»} del paso que lo creó (insignia del ícono)
        self.organizacion = {"grupos": {}, "conjuntos": {}}
        self.boceto_edicion = None   # (id del boceto, organización de get_sketch_organization) mientras se edita
        self.menu_elemento = None
        self.partes_boceto = None    # fn(id de objeto) → partes del objeto en el boceto en edición (H-70)
        self._reabrir = set()        # claves que estaban abiertas al rearmar la rama del boceto
        self.menu_boceto = None      # fn(ítem o None) → QMenu de la organización del boceto en edición
        self.filas_plugins = None    # fn(lugar) → [(título, función)] del clic derecho de plugins (P-513)
        self.setObjectName("navegador")      # UX-TARJETAS: tarjeta flotante con esquinas redondeadas
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.ajustar_ancho()
        cabecera = QFrame(objectName="cabecera_navegador")
        h = QHBoxLayout(cabecera)
        h.setContentsMargins(8, 1, 2, 1)
        h.addWidget(QLabel("NAVEGADOR"))
        h.addStretch(1)
        self.b_plegar = QToolButton(text="–")
        self.b_plegar.setToolTip("Plegar / desplegar el navegador")
        self.b_plegar.clicked.connect(self._plegar)
        h.addWidget(self.b_plegar)
        self.cabecera = cabecera

        self.arbol = _Arbol(objectName="arbol_navegador")
        self.arbol.setHeaderHidden(True)
        self.arbol.setIndentation(18)
        self.arbol.setRootIsDecorated(True)
        self.arbol.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.arbol.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.arbol.viewport().setAutoFillBackground(False)
        self.delegado = _Delegado(self.arbol)
        self.delegado.ojo_clic.connect(self.ojo)
        self.arbol.setItemDelegate(self.delegado)
        self.arbol.itemClicked.connect(self._clic)
        self.arbol.itemSelectionChanged.connect(self._seleccion_cambiada)
        self.arbol.itemDoubleClicked.connect(self._doble_clic)
        self.arbol.itemChanged.connect(self._cambio_nombre)
        self._renombrando = None            # (ítem, nombre anterior) mientras se edita el nombre en el lugar
        self._ultimo_clic, self._clic_lento = (None, 0.0), None   # B-540: clic lento para renombrar
        self.arbol.itemExpanded.connect(self.ajustar_alto)
        self.arbol.itemExpanded.connect(self._abrir_partes)
        self.arbol.itemCollapsed.connect(self.ajustar_alto)
        self.arbol.setContextMenuPolicy(Qt.CustomContextMenu)
        self.arbol.customContextMenuRequested.connect(self._menu)

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        v.addWidget(cabecera)
        self.filtro = QLineEdit(objectName="filtro_navegador", placeholderText="Buscar…",
                                 clearButtonEnabled=True)
        self.filtro.textChanged.connect(self._filtrar)
        v.addWidget(self.filtro)
        v.addWidget(self.arbol)
        self._expandidos = set(EXPANDIDOS_INICIALES)
        self._items = {}
        self._orden_seleccion = []

    def ajustar_ancho(self):
        """B-915: con la letra agrandada el navegador se ensancha, para no cortar «Configuración del documento»."""
        self.setFixedWidth(max(300, round(250 * temas.tipografia()["tamano_pct"] / 100)))

    def _filtrar(self, texto):
        """PL11 (Plasticity: buscador en el Outliner): lo que no contiene el texto (ni tiene un hijo
        que lo tenga) queda oculto; con el filtro vacío vuelve todo. Los que coinciden se expanden
        para que se vea el hallazgo."""
        t = texto.strip().lower()

        def aplicar(item, por_padre):
            """Queda a la vista lo que coincide, sus ramas de arriba (abiertas) y lo que cuelga de un hallazgo."""
            propio = t in item.text(0).lower()
            debajo = [aplicar(item.child(i), por_padre or propio) for i in range(item.childCount())]
            item.setHidden(bool(t) and not (propio or any(debajo) or por_padre))
            if t and any(debajo):
                item.setExpanded(True)
            return propio or any(debajo)

        raiz = self.arbol.invisibleRootItem()
        for i in range(raiz.childCount()):
            aplicar(raiz.child(i), False)
        self.ajustar_alto()

    # ------------------------------------------------------------ contenido
    def _item(self, padre, clave, texto, ico, tipo, ojo=None):
        it = QTreeWidgetItem([texto])
        it.setData(0, ROL_CLAVE, clave)
        it.setData(0, ROL_ICONO, ico)
        it.setData(0, ROL_TIPO, tipo)
        it.setData(0, ROL_OJO, ojo)
        it.setData(0, ROL_ESTADO, self.estados.get(clave))
        it.setData(0, ROL_ORIGEN, self._origen.get(clave))
        it.setData(0, ROL_MUESTRA, self.muestras.get(clave))
        (padre.addChild(it) if padre else self.arbol.addTopLevelItem(it))
        self._items[clave] = it
        return it

    def _item_cuerpo(self, padre, elemento, ocultos):
        ident, nombre, tipo, detalle = elemento
        it = self._item(padre, ident, nombre, icono_cuerpo(tipo), "cuerpo", ident not in ocultos)
        it.setToolTip(0, detalle)
        return it

    def actualizar(self, titulo, cuerpos, bocetos, ocultos, vis, planos=(), vistas=()):
        """cuerpos: [(id, nombre, tipo, detalle)]; bocetos / planos: [(id, nombre, ...)]; vistas: [nombre];
        vis: dict con 'todo', 'origen', 'planos', 'cuerpos', 'bocetos'.
        Si no cambió nada de lo que se muestra, no se reconstruye (la ventana lo llama en cada aviso del documento)."""
        firma = repr((titulo, cuerpos, bocetos, sorted(ocultos), vis, planos, vistas, self.calcomanias,
                      self.componentes, self.lienzos, self.uniones, self.analisis, self.organizacion, self.estados, self.muestras,
                      self.boceto_edicion,
                      formato.unidad_longitud(), formato.unidad_masa()))
        if self._items and firma == getattr(self, "_firma", None):
            return
        self._firma = firma
        if self._items:     # lo que estaba abierto sigue abierto; una carpeta que aparece recién (Calcomanías) se abre
            self._expandidos = {k for k, it in self._items.items() if it.isExpanded()} | (EXPANDIDOS_INICIALES
                                                                                         - set(self._items))
        actual = self.arbol.currentItem()
        clave_actual = actual.data(0, ROL_CLAVE) if actual else None
        elegidos = {it.data(0, ROL_CLAVE) for it in self.arbol.selectedItems()}
        bloqueo = QSignalBlocker(self.arbol)
        self.arbol.clear()
        self._items = {}
        raiz = self._item(None, "__raiz__", titulo, "componente", "raiz", vis["todo"])
        config = self._item(raiz, "__config__", "Configuración del documento", "engranaje", "info")
        self._item(config, "__unidades__", f"Unidades: {formato.unidad_longitud()}, {formato.unidad_masa()}", "unidades", "info")
        self._item(config, "__tipo_diseno__", "Diseño de piezas", "unidades", "info")   # como Fusion 2026
        carpeta = self._item(raiz, "__vistas__", "Vistas guardadas", "carpeta", "vistas")
        for nombre in vistas:
            self._item(carpeta, f"vista:{nombre}", nombre, "visualizacion", "vista")
        origen = self._item(raiz, "__origen__", "Origen", "carpeta", "carpeta", vis["origen"])
        for clave, texto, ico in ORIGEN:
            self._item(origen, clave, texto, ico, "origen", clave not in ocultos)
        for clave, titulo_c, ico, elementos in (("__planos__", "Construcción", "plano_desfase", planos),
                                                ("__cuerpos__", "Cuerpos", "cuerpo", cuerpos),
                                                ("__calcomanias__", "Calcomanías", "calcomania", self.calcomanias),
                                                ("__bocetos__", "Bocetos", "boceto", bocetos)):
            if not elementos:
                continue
            carpeta = self._item(raiz, clave, titulo_c, "carpeta", "carpeta", vis[clave.strip("_")])
            tipo = {"plano_desfase": "plano"}.get(ico, ico)
            for elemento in elementos:
                if tipo == "cuerpo":
                    self._item_cuerpo(carpeta, elemento, ocultos)
                    continue
                ident, nombre = elemento[0], elemento[1]
                ico_e = elemento[2] if len(elemento) > 2 else ico
                tipo_e = {"plano_desfase": "plano", "eje_arista": "eje", "punto_vertice": "punto"}.get(ico_e, tipo)
                it = self._item(carpeta, ident, nombre, ico_e, tipo_e, ident not in ocultos)
                if len(elemento) > 3:
                    it.setToolTip(0, elemento[3])
        if self.boceto_edicion is not None and self.boceto_edicion[0] in self._items:
            self._ramas_boceto(self._items[self.boceto_edicion[0]], self.boceto_edicion[1])
        for ident, nombre, fijo, cuerpos_c, padre in self.componentes:     # componentes con sus cuerpos, en árbol (ASM-9)
            arriba = self._items[padre] if padre and padre in self._items else raiz
            comp = self._item(arriba, ident, nombre + ("  (fijo)" if fijo else ""), "componente", "componente",
                              ident not in ocultos)
            if cuerpos_c:
                carpeta_c = self._item(comp, f"{ident}:cuerpos", "Cuerpos", "carpeta", "carpeta")
                for elemento in cuerpos_c:
                    self._item_cuerpo(carpeta_c, elemento, ocultos)
        if self.lienzos:                    # carpeta «Lienzos»
            carpeta = self._item(raiz, "__lienzos__", "Lienzos", "carpeta", "carpeta")
            for ident, nombre, visible in self.lienzos:
                self._item(carpeta, ident, nombre, "lienzo", "plano", visible)
        if self.uniones:                    # carpeta «Uniones»
            carpeta = self._item(raiz, "__uniones__", "Uniones", "carpeta", "carpeta")
            for ident, nombre in self.uniones:
                self._item(carpeta, ident, nombre, "union", "union")
        if self.analisis:                   # carpeta «Análisis» (sección, cebra, curvatura…)
            carpeta = self._item(raiz, "__analisis__", "Análisis", "carpeta", "carpeta")
            for ident, nombre, visible, ico in self.analisis:
                self._item(carpeta, ident, nombre, ico, "analisis", visible)
        grupos = []
        for gid, fila in self.organizacion["grupos"].items():
            miembros = [it for cid in fila["miembros"] if (it := self.item(cid)) is not None
                        and it.data(0, ROL_TIPO) in ("cuerpo", "boceto")]
            # un grupo vaciado se queda en «Cuerpos»: se le puede volver a soltar encima (P-230)
            carpeta = miembros[0].parent() if miembros else self._items.get("__cuerpos__", raiz)
            visible = any(it.data(0, ROL_OJO) for it in miembros) if miembros else None
            grupo = self._item(carpeta, gid, fila["nombre"], "carpeta", "grupo", visible)
            grupos.append((grupo, miembros))
        # Primero se decide la carpeta original de todos; todavía no se movió ningún miembro.
        for grupo, miembros in grupos:
            for it in miembros:
                padre = it.parent()
                grupo.addChild(padre.takeChild(padre.indexOfChild(it)))
        if self.organizacion["conjuntos"]:
            carpeta = self._item(raiz, "__conjuntos__", "Conjuntos de selección", "carpeta", "carpeta")
            for cid, fila in self.organizacion["conjuntos"].items():
                self._item(carpeta, cid, fila["nombre"], "seleccionar", "conjunto")
        for clave, it in self._items.items():
            it.setExpanded(clave in self._expandidos)
            it.setSelected(clave in elegidos)
        if clave_actual in self._items:
            self.arbol.setCurrentItem(self._items[clave_actual], 0, QItemSelectionModel.NoUpdate)
        self.claves_seleccionadas()
        bloqueo.unblock()
        self.ajustar_alto()

    def _ramas_boceto(self, it_boceto, org):
        """Organización del boceto que se edita: Geometrías, Textos, SVG / DXF y Grupos personalizados (las categorías
        salen del dato; los grupos son objetos reales del boceto). Al salir del boceto la ventana pasa None."""
        it_boceto.setText(0, it_boceto.text(0) + " — En edición")
        filas = {o["id"]: o for c in org["categories"].values() for o in c["objects"]}

        def objeto(padre, o, clave):
            it = self._fila_objeto_boceto(padre, o, clave)
            for h in o["children"]:
                if h in filas:
                    objeto(it, filas[h], f"bg:{o['id']}:{h}")
            return it
        for cat, datos in org["categories"].items():
            carpeta = self._item(it_boceto, f"bk:{cat}", f"{datos['title']} ({datos['count']})", "carpeta",
                                 "categoria_boceto")
            for o in datos["objects"]:
                objeto(carpeta, o, f"bo:{o['id']}")
            for c in datos["curves"][:TOPE_SUELTAS]:     # un boceto viejo puede tener miles de curvas sueltas
                marcas = ((["construcción"] if c["construction"] else []) + (["bloqueado"] if c["locked"] else [])
                          + ([] if c["in_profiles"] else ["sin perfiles"]))
                self._item(carpeta, f"bc:{c['id']}", c["name"] + "".join(f"  [{m}]" for m in marcas),
                           c["type"] if c["type"] in ("linea", "circulo", "arco", "spline", "texto") else "spline",
                           "curva_boceto", c["visible"])
            if len(datos["curves"]) > TOPE_SUELTAS:
                self._item(carpeta, f"bk:{cat}:mas", f"… y {len(datos['curves']) - TOPE_SUELTAS} curvas más "
                           "(elegilas en el visor)", "spline", "info")

    def _fila_objeto_boceto(self, padre, o, clave):
        """Fila de un objeto del boceto. Si tiene objetos adentro (capas y formas de un SVG o DXF) que no se listan
        todavía, deja una fila «…» y las demás se piden al abrirla (H-70): un SVG puede traer miles."""
        marcas = (["bloqueado"] if o["locked"] else []) + ([] if o["in_profiles"] else ["sin perfiles"])
        ico = {"textos": "texto", "vectores": "insertar_dxf" if o.get("source") == "DXF" else "insertar_svg",
               "grupos": "componente"}.get(o.get("category"), "spline")
        it = self._item(padre, clave, o["name"] + "".join(f"  [{m}]" for m in marcas), ico, "objeto_boceto",
                        o["visible"])
        it.setToolTip(0, f"{o['name']} · {'visible' if o['visible'] else 'oculto'} · "
                         f"{'bloqueado' if o['locked'] else 'editable'} · "
                         f"{'forma perfiles' if o['in_profiles'] else 'fuera de los perfiles CAD'}")
        if o.get("parts") and not o.get("children"):
            self._item(it, f"bp:{o['id']}", "…", "spline", "info")
        return it

    def _abrir_partes(self, it):
        """Al abrir un objeto con partes sin listar: las pide a `partes_boceto` (hasta TOPE_SUELTAS) y arma sus filas."""
        clave = it.data(0, ROL_CLAVE)
        if self.partes_boceto is None or it.childCount() != 1 or not str(it.child(0).data(0, ROL_CLAVE)).startswith("bp:"):
            return
        oid = int(clave.rsplit(":", 1)[1])
        with QSignalBlocker(self.arbol):
            self._items.pop(it.child(0).data(0, ROL_CLAVE), None)
            it.takeChild(0)
            partes = self.partes_boceto(oid)
            for o in partes[:TOPE_SUELTAS]:
                hijo = self._fila_objeto_boceto(it, o, f"bg:{oid}:{o['id']}")
                hijo.setExpanded(hijo.data(0, ROL_CLAVE) in self._reabrir)
            if len(partes) > TOPE_SUELTAS:
                self._item(it, f"bp:{oid}:mas", f"… y {len(partes) - TOPE_SUELTAS} partes más (elegilas en el visor)",
                           "spline", "info")
        for i in range(it.childCount()):        # los hijos que se reabren piden sus partes con el árbol ya desbloqueado
            if it.child(i).isExpanded():
                self._abrir_partes(it.child(i))
        self.ajustar_alto()

    def actualizar_boceto(self, ident, org):
        """Rearma en el lugar solo la rama del boceto en edición (org None la saca): el resto del árbol no se toca."""
        self.boceto_edicion = None if org is None else (ident, org)
        self._firma = None                      # el próximo `actualizar` completo vuelve a armar todo
        it = self._items.get(ident)
        if it is None:
            return
        primera = "bk:geometrias" not in self._items
        abiertos = self._reabrir = {k for k, i in self._items.items() if i.isExpanded()}
        elegidos = {i.data(0, ROL_CLAVE) for i in self.arbol.selectedItems()}
        with QSignalBlocker(self.arbol):
            for k in [k for k in self._items if k.startswith(("bk:", "bo:", "bc:", "bg:", "bp:"))]:
                del self._items[k]
            for i in reversed(range(it.childCount())):
                if str(it.child(i).data(0, ROL_CLAVE)).startswith("bk:"):
                    it.takeChild(i)
            it.setText(0, it.text(0).removesuffix(" — En edición"))
            if org is not None:
                self._ramas_boceto(it, org)
                for k, i in list(self._items.items()):
                    if k.startswith(("bk:", "bo:", "bg:")):
                        i.setExpanded(k in abiertos or (primera and k.startswith("bk:")))
                        i.setSelected(k in elegidos)
                        if i.isExpanded():
                            self._abrir_partes(i)
                if primera:
                    padre = it
                    while padre is not None:
                        padre.setExpanded(True)
                        padre = padre.parent()
        self.ajustar_alto()

    def item(self, clave):
        it = self._items.get(clave)
        return it if it is not None and isValid(it) else None    # la fila pudo borrarse al rehacer el árbol

    def _fila_visible(self, it):
        """¿La fila se ve? Lo está si no la oculta el filtro y todas sus ramas de arriba están abiertas."""
        while it is not None:
            if it.isHidden():
                return False
            padre = it.parent()
            if padre is not None and not padre.isExpanded():
                return False
            it = padre
        return True

    def revelar(self, clave):
        """Despliega las carpetas hasta la fila `clave` y la trae a la vista, sin elegirla. False si no está."""
        it = self.item(clave)
        if it is None:
            return False
        padre = it.parent()
        while padre is not None:
            padre.setExpanded(True)
            padre = padre.parent()
        self.arbol.scrollToItem(it)
        return True

    def resaltar_origen(self, creo=(), modifico=(), ubicacion=()):
        """Pinta en amarillo las filas de `creo` (fuerte) y de `modifico` (suave); `ubicacion` agrega el cuerpo
        elegido y, si está dentro de una rama cerrada, la fila visible más cercana de arriba. Sin nada, saca el
        resaltado. No cambia la selección ni el plegado del árbol. Lo que no está en el árbol se ignora."""
        nuevo = {**dict.fromkeys(modifico, "modifico"), **dict.fromkeys(creo, "creo")}
        for clave in ubicacion:
            it = self.item(clave)
            if it is None:
                continue
            nuevo[clave] = "creo"
            if not self._fila_visible(it):
                padre = it.parent()
                while padre is not None and not self._fila_visible(padre):
                    padre = padre.parent()
                if padre is not None:
                    nuevo[padre.data(0, ROL_CLAVE)] = "creo"
        if nuevo == self._origen:
            return
        self._origen = nuevo
        for clave, it in self._items.items():
            it.setData(0, ROL_ORIGEN, nuevo.get(clave))
        self.arbol.viewport().update()

    def marcar_boceto(self, ident, resultado):
        """Actualiza en el lugar el ícono y el tooltip del boceto mientras se lo edita (sin rearmar el árbol)."""
        it = self.item(ident)
        if it is not None:
            ico, tip = estado_boceto(resultado)
            it.setData(0, ROL_ICONO, ico)
            it.setToolTip(0, tip)

    def seleccionar(self, claves, revelar=True):
        """Refleja la selección de la vista. Con `revelar` despliega hasta las filas y las trae a la vista, sin
        emitir otro clic; sin él no toca el plegado, el filtro ni la posición del árbol."""
        claves = list(dict.fromkeys(k for k in claves if k in self._items))
        cambia = set(claves) != {it.data(0, ROL_CLAVE) for it in self.arbol.selectedItems()}
        with QSignalBlocker(self.arbol):
            if cambia:
                self.arbol.clearSelection()
            ultimo = None
            for clave in dict.fromkeys(claves):
                it = self.item(clave)
                if it is None:
                    continue
                if not revelar and not self._fila_visible(it):
                    continue
                if revelar:
                    if self.filtro.text():
                        self.filtro.clear()
                    padre = it.parent()
                    while padre is not None:
                        padre.setExpanded(True)
                        padre = padre.parent()
                it.setSelected(True)
                ultimo = it
            if ultimo is not None and revelar:
                self.arbol.show()
                self.b_plegar.setText("–")
                if cambia:
                    self.arbol.setCurrentItem(ultimo, 0, QItemSelectionModel.NoUpdate)
                self.ajustar_alto()
                self.arbol.scrollToItem(ultimo)
            if cambia:
                self._orden_seleccion = claves
                self.claves_seleccionadas()

    # ------------------------------------------------------------ interacción
    def claves_seleccionadas(self):
        """Conserva el orden de elección aunque Qt devuelva las filas en otro orden."""
        elegidos = dict.fromkeys(it.data(0, ROL_CLAVE) for it in self.arbol.selectedItems())
        anteriores = [k for k in self._orden_seleccion if k in elegidos]
        self._orden_seleccion = list(dict.fromkeys(anteriores + list(elegidos)))
        return self._orden_seleccion

    def _seleccion_cambiada(self):
        # la vista solo refleja cuerpos y bocetos: planos, ejes, puntos y calcomanías elegidos no se sueltan (P-231)
        solo_aca = [k for k in self.claves_seleccionadas()
                    if self.item(k).data(0, ROL_TIPO) in ("plano", "eje", "punto", "calcomania")]
        self.seleccion_cambiada.emit([k for k in self.claves_seleccionadas()
                                     if self.item(k).data(0, ROL_TIPO) in RENOMBRABLES | TIPOS_BOCETO])
        with QSignalBlocker(self.arbol):
            for clave in solo_aca:
                if (it := self.item(clave)) is not None:
                    it.setSelected(True)

    def _clic(self, item, _col):
        # B-540: clic lento (otro clic sobre el mismo nombre, más pausado que un doble clic) renombra, como Fusion
        clave, ahora, intervalo = item.data(0, ROL_CLAVE), time.monotonic(), QApplication.doubleClickInterval()
        previo, self._ultimo_clic = self._ultimo_clic, (clave, ahora)
        # Auditoría de Mover X1: un cuerpo o componente ya elegido no (se tocaba para moverlo y la «M» lo rebautizaba)
        if (item.data(0, ROL_TIPO) in RENOMBRABLES and item.data(0, ROL_TIPO) not in ("cuerpo", "componente")
                and previo[0] == clave and ahora - previo[1] > intervalo / 1000):
            self._clic_lento = clave
            QTimer.singleShot(intervalo, lambda: self._clic_lento == clave and (it := self.item(clave)) is not None
                              and self.renombrar_en_linea(it))
        if item.data(0, ROL_TIPO) == "conjunto":
            self.accion.emit("elegir_conjunto", item.data(0, ROL_CLAVE))
            return
        if item.data(0, ROL_TIPO) in ("cuerpo", "componente", "boceto", "plano", "eje", "punto", "origen"):   # B-600
            self.seleccionado.emit(item.data(0, ROL_CLAVE))

    def _doble_clic(self, item, _col):
        """Como el navegador de Fusion: doble clic sobre un boceto lo edita (B-540); sobre otro nombre lo renombra en
        el lugar (el boceto, con clic lento, F2 o «Cambiar nombre»; editar un plano queda en el clic derecho)."""
        tipo, clave = item.data(0, ROL_TIPO), item.data(0, ROL_CLAVE)
        self._clic_lento = None                    # un doble clic no es un clic lento
        if tipo in ("calcomania", "boceto"):
            self.editar.emit(clave)              # como «Editar boceto» / «Editar calcomanía» del menú
        elif tipo in RENOMBRABLES:
            if clave in self.arbol.previa:          # P-231: el primer clic del doble clic había dejado uno solo
                with QSignalBlocker(self.arbol):
                    for k in self.arbol.previa:
                        if (it := self.item(k)) is not None:
                            it.setSelected(True)
                self._seleccion_cambiada()
            self.renombrar_en_linea(item)
        elif tipo == "vista":
            self.vista_ir.emit(clave.split(":", 1)[1])

    def renombrar_en_linea(self, item=None):
        """F2 o doble clic: caja de texto sobre el nombre; Enter confirma, Esc cancela."""
        item = item or self.arbol.currentItem()
        if item is None or item.data(0, ROL_TIPO) not in RENOMBRABLES:
            return False
        self._renombrando = (item, item.text(0))
        self._firma = None                  # la fila queda editable: el próximo `actualizar` la rehace limpia
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        self.arbol.editItem(item, 0)
        return True

    def _cambio_nombre(self, item, _col):
        if self._renombrando is None or item is not self._renombrando[0]:
            return
        _item, anterior = self._renombrando
        nuevo = item.text(0).strip()
        if nuevo == anterior:
            return                          # cambio de banderas al abrir la caja: todavía no se escribió nada
        self._renombrando = None
        if not nuevo:
            self.arbol.blockSignals(True)
            item.setText(0, anterior)
            self.arbol.blockSignals(False)
            return
        self.renombrado.emit(item.data(0, ROL_TIPO), item.data(0, ROL_CLAVE), nuevo)

    def _menu(self, pos):
        item = self.arbol.itemAt(pos)
        en_boceto = self.boceto_edicion is not None and self.menu_boceto is not None
        if en_boceto and (item is None or item.data(0, ROL_TIPO) in TIPOS_BOCETO):
            menu = self.menu_boceto(item)          # objeto, grupo, categoría o área vacía del boceto en edición
            if menu is not None and not menu.isEmpty():
                self._con_plugins(menu, "boceto")
                menu.exec(self.arbol.viewport().mapToGlobal(pos))
            return
        if item is None:
            return
        tipo, clave = item.data(0, ROL_TIPO), item.data(0, ROL_CLAVE)
        es_lienzo = tipo == "plano" and item.data(0, ROL_ICONO) == "lienzo"      # sus filas son del tipo «plano»
        if (tipo in ("raiz", "cuerpo", "grupo", "boceto", "calcomania") or es_lienzo) and self.menu_elemento is not None:
            menu = self.menu_elemento(item)
            self._con_plugins(menu, "navegador")
            menu.exec(self.arbol.viewport().mapToGlobal(pos))
            return
        m = QMenu(self)
        if tipo == "vistas":
            m.addAction("Nueva vista con nombre", self.vista_nueva.emit)
        elif tipo == "vista":
            nombre = clave.split(":", 1)[1]
            m.addAction("Ir a la vista", lambda: self.vista_ir.emit(nombre))
            m.addAction("Renombrar…", lambda: self.vista_renombrar.emit(nombre))
            m.addAction("Eliminar", lambda: self.vista_borrar.emit(nombre))
        elif tipo in ("plano", "eje", "punto"):
            m.addAction("Editar…", lambda: self.editar.emit(clave.split("_")[0]))
            m.addAction("Buscar en el timeline", lambda: self.accion.emit("buscar_timeline", clave.split("_")[0]))
            m.addSeparator()
            m.addAction("Suprimir", lambda: self.accion.emit("borrar_paso", clave.split("_")[0]))
        elif tipo == "union":
            m.addAction("Editar unión…", lambda: self.editar.emit(clave))
            m.addAction("Renombrar…", lambda: self.renombrar_en_linea(item))     # B-1151
            m.addAction("Animar unión", lambda: self.accion.emit("animar_union", clave))
            m.addAction("Accionar unión…", lambda: self.accion.emit("accionar_union", clave))
            m.addSeparator()
            m.addAction("Suprimir", lambda: self.accion.emit("borrar_paso", clave))
        elif tipo == "componente":
            activo = self.componente_activo == clave      # ASM-9: el activo se desactiva con «predeterminado»
            m.addAction("Volver al componente predeterminado" if activo else "Activar componente",
                        lambda: self.accion.emit("activar_componente", "" if activo else clave))
            m.addAction("Propiedades", lambda: self.accion.emit("propiedades", clave))
            m.addAction("Guardar como malla", lambda: self.accion.emit("exportar_malla", clave))   # B-946
            m.addAction("Fijar / liberar", lambda: self.accion.emit("fijar_componente", clave))
            m.addAction("Anclar / desanclar", lambda: self.accion.emit("anclar_componente", clave))
            m.addAction("Editar posición inicial…", lambda: self.accion.emit("posicion_inicial_componente", clave))
            m.addAction("Aislar", lambda: self.accion.emit("aislar_componente", clave))
            m.addAction("Desaislar", lambda: self.accion.emit("desaislar", clave))
            m.addAction("Color del componente de ciclo", lambda: self.accion.emit("ciclar_color", clave))
            m.addAction("Renombrar…", lambda: self.accion.emit("renombrar_paso", clave))
            m.addAction("Buscar en el timeline", lambda: self.accion.emit("buscar_timeline", clave))
        elif tipo == "conjunto" and clave.startswith("sel:"):         # SELECCIONAR › Crear conjunto de selección
            m.addAction("Elegir", lambda: self.accion.emit("elegir_conjunto", clave))
            m.addAction("Actualizar con la selección", lambda: self.accion.emit("actualizar_conjunto", clave))
        elif tipo == "analisis":
            m.addAction("Editar", lambda: self.accion.emit("analisis_editar", clave))
            m.addAction("Mostrar u ocultar", lambda: self.accion.emit("analisis_ojo", clave))
            m.addAction("Suprimir", lambda: self.accion.emit("analisis_borrar", clave))
        if not m.isEmpty():
            self._con_plugins(m, "navegador")
            m.exec(self.arbol.viewport().mapToGlobal(pos))

    def _con_plugins(self, menu, lugar):
        if self.filas_plugins is not None:
            agregar_filas(menu, self.filas_plugins(lugar))

    def _plegar(self):
        self.arbol.setVisible(self.arbol.isHidden())
        self.b_plegar.setText("+" if self.arbol.isHidden() else "–")
        self.ajustar_alto()

    def plegar_por_ventana(self, plegar):
        """B-666: en una ventana chica el navegador se pliega solo (queda la cabecera). True si cambió algo."""
        if self.arbol.isHidden() == plegar:
            return False
        self._plegar()
        return True

    def ajustar_alto(self, *_):
        filas = 0
        pila = [self.arbol.topLevelItem(i) for i in range(self.arbol.topLevelItemCount())]
        while pila:
            it = pila.pop()
            filas += 1
            if it.isExpanded():
                pila.extend(it.child(i) for i in range(it.childCount()))
        # cabecera + buscador (y los 4 px entre cada widget) + las filas: sin contar el buscador, la última fila quedaba
        # tapada (la última carpeta, con lo que tuviera adentro, parecía no estar)
        fijo = self.cabecera.sizeHint().height() + (self.filtro.sizeHint().height() + 4 if self.filtro.isVisibleTo(self)
                                                    else 0)
        alto = fijo + (filas * ALTO_FILA + 12 if not self.arbol.isHidden() else 0)
        limite = (self.parentWidget().height() - 150) if self.parentWidget() else alto
        self.setFixedHeight(max(fijo, min(alto, max(limite, 120))))
