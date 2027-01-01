# -*- coding: utf-8 -*-
"""
Cinta de comandos al estilo de Fusion 360: selector de espacio de trabajo ("DISEÑO ▾"), pestañas
(SÓLIDO, SUPERFICIE, MALLA, PLÁSTICO, ADMINISTRAR, UTILIDADES) y, en cada pestaña, grupos
con botones grandes y un título desplegable ("CREAR ▾", "MODIFICAR ▾", …).

La estructura de los menús reproduce la que se ve en las capturas de Fusion que pasó el usuario; los
íconos fijos de cada grupo son los del video de Fusion 2026 (p. ej. SÓLIDO › CREAR: Extruir, Revolución,
Agujero, Patrón rectangular y Crear boceto).
Regla de honestidad: un comando que OmniCAD no implementa aparece GRISADO (igual que Fusion
muestra los que no están disponibles); nunca un botón activo que no hace nada. Los comandos
reales son QAction compartidas que crea la ventana y se buscan por clave.
"""
from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction, QDrag, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLayout, QMenu, QProxyStyle, QSizePolicy, QStackedWidget,
                               QStyle, QStyleOptionToolButton, QToolButton, QVBoxLayout, QWidget)

from .. import NOMBRE_APP, VERSION, deshabilitado, sdk_fabrica
from ..api import cinta_personal as cp
from . import menu_plugins
from .cinta_items import SEP, _i
from .iconos import icono

# Los grupos y las pestañas viven en cinta_datos.py (separado para que este archivo no pase las 1000 líneas);
# se re-exportan acá porque el resto de la app y las pruebas los leen como `cinta.*`.
from .cinta_datos import (ADMINISTRAR, ANCHO_SOLO_ICONO, BOCETO, COMPARTIDOS, CONFIGURAR, CONSTRUIR,  # noqa: F401
                         CONTEXTUALES, ENSAMBLAR, ESPACIOS, ESPACIO_GRUPOS, FAVORITAS, HOLGURA_CINTA, INSPECCIONAR,
                         INSERTAR, LARGO_RENGLON, MALLA, PESTANAS, PLASTICO, SELECCIONAR, SOLIDO, SUPERFICIE, UTILIDADES)


def etiqueta_boton(texto):
    """Texto bajo el ícono de un botón de la cinta (docs/diseno/referencia_oscuro_moderno.webp): sin el atajo ni
    los puntos suspensivos, partido en el espacio más cercano al medio si es largo («Crear boceto» → «Crear» /
    «boceto»), y siempre en DOS renglones (el segundo puede ir vacío) para que todos los íconos de la fila queden a
    la misma altura."""
    texto = texto.split("\t")[0].replace("…", "").replace("...", "").strip()
    if len(texto) > LARGO_RENGLON and " " in texto:
        corte = min((i for i, c in enumerate(texto) if c == " "), key=lambda i: abs(i - len(texto) / 2))
        return texto[:corte] + "\n" + texto[corte + 1:]
    return texto + "\n "


# ---------------------------------------------------------------- cintas secundarias (DIBUJO, RENDER/ANIMACIÓN)
def accion_secundaria(owner, acciones, no_disponibles, ref):
    """Acción de un ítem de cinta secundaria: la real por clave o, con (texto,), una grisada «no disponible»."""
    if isinstance(ref, str):
        return acciones[ref]
    a = QAction(ref[0], owner)
    a.setEnabled(False)
    a.setToolTip(f"<b>{ref[0]}</b><br>" + deshabilitado.motivo_sin_comando(ref[0], f"No disponible en {NOMBRE_APP} {VERSION}."))
    no_disponibles.append(a)
    return a


def _claves(items):
    """Las claves de comando que ofrece el menú de un grupo, con las de sus submenús."""
    return {c for it in items if it != SEP for c in (_claves(it[2]) if it[0] == "sub" else (it[2],))}


def _segun_sus_acciones(sub):
    """Un submenú sin nada activo adentro queda en gris."""
    sub.setEnabled(any(a.isEnabled() for a in sub.actions() if not a.isSeparator()))


class _EstiloMenuGrupo(QProxyStyle):
    """El menú largo se recorre con flechas y rueda sin cambiar de tamaño (si no, Qt lo estira sobre la cinta)."""
    def styleHint(self, pista, opcion=None, widget=None, dato=None):
        if pista == QStyle.SH_Menu_Scrollable:
            return 1
        return super().styleHint(pista, opcion, widget, dato)

    def pixelMetric(self, medida, opcion=None, widget=None):
        # QMenu agranda hacia arriba el menú que se recorre si es más bajo que la pantalla menos este marco, sin pista
        # de estilo que lo apague (qmenu.cpp, scrollMenu): ya abierto, se le declara un marco que no deja crecer.
        if medida == QStyle.PM_MenuDesktopFrameWidth and widget is not None and widget.isVisible():
            return widget.screen().geometry().height()
        return super().pixelMetric(medida, opcion, widget)


class _MenuGrupo(QMenu):
    """B-773/B-1104: el menú cuelga de su botón, alineado a la izquierda, y no sube a tapar la cinta: si no entra
    debajo, llega hasta el borde de la pantalla y se recorre."""
    MINIMO = 160        # con menos sitio abajo (ventana arrastrada al fondo de la pantalla) abre hacia arriba

    estilo = None       # uno para todos: Qt no se queda con el estilo que se le pone a un widget

    def __init__(self, boton):
        super().__init__(boton)
        _MenuGrupo.estilo = _MenuGrupo.estilo or _EstiloMenuGrupo("Fusion")      # el mismo que pone ui/temas.py
        self.setStyle(_MenuGrupo.estilo)

    def _sitio(self, alto):
        """Dónde va un menú de `alto` píxeles: (¿arriba del botón?, alto libre de ese lado)."""
        boton = self.parentWidget()
        area = boton.screen().availableGeometry()
        abajo = area.bottom() + 1 - boton.mapToGlobal(QPoint(0, boton.height())).y()
        if abajo >= min(self.MINIMO, alto):
            return False, abajo
        return True, boton.mapToGlobal(QPoint(0, 0)).y() - area.top() - 2      # Qt corre 2 px un menú pegado al borde

    def sizeHint(self):
        tam = super().sizeHint()
        if tam.height() > self._sitio(tam.height())[1]:
            # QMenu sube solo el menú que no entra, y solo activa el scroll si es más alto que la pantalla: se declara
            # así de alto y showEvent lo recorta al sitio que hay.
            tam.setHeight(self.parentWidget().screen().geometry().height() + 1)
        return tam

    def showEvent(self, evento):
        super().showEvent(evento)
        boton = self.parentWidget()
        area = boton.screen().availableGeometry()
        arriba, libre = self._sitio(self.height())
        # Nunca más alto que el contenido: con el alto declarado por sizeHint (pantalla entera) el excedente
        # se reparte entre las filas y deja huecos enormes entre herramientas (visto en Windows).
        alto = min(QMenu.sizeHint(self).height(), libre) if libre > 0 else QMenu.sizeHint(self).height()
        origen = boton.mapToGlobal(QPoint(0, 0 if arriba else boton.height()))
        x = max(area.left(), min(origen.x(), area.right() - self.width() + 1))
        self.setGeometry(x, origen.y() - alto if arriba else origen.y(), self.width(), alto)


FIJOS_AL_COMPACTAR = ("boceto", "sk_circulo", "sk_rectangulo", "sk_cota", "sk_simetria")   # B-2316, B-2340: ceden al final


def grupo_secundario(owner, acciones, no_disponibles, titulo, rapidos, items, nombres=False):
    """Grupo de cinta secundaria (CintaDibujo y CintaEspacio): botones rápidos con ícono y menú «Título ▾».
    `nombres`: cada botón lleva su nombre (`iconText`) debajo."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(2, 2, 2, 0)
    v.setSpacing(0)
    botones = QHBoxLayout()
    botones.setSpacing(2)
    for clave in rapidos:
        b = QToolButton()
        b.setDefaultAction(accion_secundaria(owner, acciones, no_disponibles, clave))
        if nombres:
            b.setIconSize(QSize(26, 26))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        else:
            b.setIconSize(QSize(30, 30))
            b.setFixedSize(38, 38)
            b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        botones.addWidget(b, 0, Qt.AlignHCenter)
    v.addLayout(botones)
    t = QToolButton(objectName="titulo_grupo", text=f"{titulo} ▾")
    t.setPopupMode(QToolButton.InstantPopup)
    m = _MenuGrupo(t)
    m.setToolTipsVisible(True)
    for it in items:
        if it == SEP:
            m.addSeparator()
        else:
            m.addAction(accion_secundaria(owner, acciones, no_disponibles, it))
    t.setMenu(m)
    v.addWidget(t, 0, Qt.AlignHCenter)
    return w




class _Pestana(QToolButton):
    """B-535: con la ventana angosta primero se achica el relleno (`Cinta._ajustar_pestanas`) para que todos los nombres
    entren enteros. Solo si ni así entran (`entera` falso) conserva al menos cuatro letras y recorta el final; el tooltip
    guarda siempre el nombre entero."""

    def __init__(self, nombre):
        super().__init__(objectName="pestana", text=nombre, checkable=True, autoExclusive=True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setToolTip(nombre)
        self.setAccessibleName(nombre)
        self.entera = True

    def _margen(self):
        opcion = QStyleOptionToolButton()
        self.initStyleOption(opcion)
        opcion.text = ""
        return self.style().sizeFromContents(QStyle.CT_ToolButton, opcion, QSize(0, 0), self).width()

    def ancho_entero(self):
        return self._margen() + self.fontMetrics().horizontalAdvance(self.toolTip()) + 2

    def ajustar(self):
        margen, medidas = self._margen(), self.fontMetrics()
        # el mínimo no obliga a la ventana: con él en el nombre entero, la ventana no bajaría de ~830 px
        self.setMinimumWidth(margen + medidas.horizontalAdvance(self.toolTip()[:4] + "…") + 2)
        if self.entera:
            self.setText(self.toolTip())
        else:
            self.setText(medidas.elidedText(self.toolTip(), Qt.ElideRight, max(0, self.width() - margen)))

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.ajustar()


MIME_COMANDO = "application/x-omnicad-comando"      # lo que arrastra el ⋮ de los menús (mas_comando.FiltroMas)
MIME_ORDEN = "application/x-omnicad-orden"          # un botón del grupo que se está reorganizando (P-421)


class _ZonaSoltar(QWidget):
    """Los botones grandes de un grupo: acepta una herramienta arrastrada desde un menú de la cinta (P-187) y, en modo
    reorganizar, un botón del mismo grupo (P-421). Ambos dicen en qué lugar de la fila se soltaron."""
    soltado = Signal(str, int)      # clave, lugar: viene de un menú
    movido = Signal(str, int)       # clave, lugar: es un botón del grupo

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setAttribute(Qt.WA_StyledBackground, True)      # `#zona_reorg` de temas.py: el borde del grupo que se reorganiza
        self.setMinimumWidth(24)      # con 0 botones igual hay dónde soltar
        self._marca = None

    def _lugar(self, x):
        """Cuántos botones visibles quedan a la izquierda de `x`: el lugar donde entra lo soltado."""
        botones = [b for b in self.findChildren(QToolButton, "boton_cinta") if not b.isHidden()]
        return sum(b.geometry().center().x() < x for b in botones)

    def _marcar(self, lugar):
        if lugar != self._marca:
            self._marca = lugar
            self.update()

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME_COMANDO) or e.mimeData().hasFormat(MIME_ORDEN):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(MIME_ORDEN):
            self._marcar(self._lugar(e.position().x()))
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._marcar(None)

    def dropEvent(self, e):
        datos, lugar = e.mimeData(), self._lugar(e.position().x())
        self._marcar(None)
        for mime, senal in ((MIME_COMANDO, self.soltado), (MIME_ORDEN, self.movido)):
            if datos.hasFormat(mime):
                senal.emit(bytes(datos.data(mime)).decode(), lugar)
                e.acceptProposedAction()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._marca is None:
            return
        botones = [b for b in self.findChildren(QToolButton, "boton_cinta") if not b.isHidden()]
        x = (botones[self._marca].geometry().left() - 1 if self._marca < len(botones)
             else botones[-1].geometry().right() + 1 if botones else 0)
        p = QPainter(self)
        p.fillRect(x - 1, 0, 3, self.height(), self.palette().highlight())


# B-1200b: palabra más corta del mismo sentido para el título de un grupo que no entra entero (el nombre entero va en el tooltip)
CORTOS = {"CONFIGURAR ▾": "AJUSTE ▾", "INSPECCIONAR ▾": "MEDIR ▾", "SELECCIONAR ▾": "ELEGIR ▾", "MODIFICAR ▾": "EDITAR ▾",
          "CONSTRUIR ▾": "ARMAR ▾", "INSERTAR ▾": "PONER ▾", "ENSAMBLAR ▾": "UNIR ▾",
          # B-1416: con la ventana chica estos grupos quedaban en «▾» solo
          "PREPARAR ▾": "LIMPIAR ▾", "EXPORTAR ▾": "SACAR ▾", "CONFIGURACIÓN ▾": "PERFIL ▾", "REVISAR ▾": "VER ▾",
          "RESTRICCIONES ▾": "REGLAS ▾", "TERMINAR BOCETO ▾": "LISTO ▾"}


class _AbreGrupo(QObject):
    """B-1201: con la ventana chica un grupo queda en UN botón (los demás se ocultan): ese botón abre la lista del grupo
    (como su título) y no ejecuta su herramienta; la lista tiene todas las del grupo, también la suya."""

    def __init__(self, boton):
        super().__init__(boton)
        boton.installEventFilter(self)

    def eventFilter(self, obj, e):
        if not obj.property("colapsado"):
            return False
        tipo = e.type()
        tecla = tipo == QEvent.KeyPress and e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter)
        if tipo == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton and obj.rect().contains(e.position().toPoint()) or tecla:
            t = obj.parentWidget().parentWidget().findChild(QToolButton, "titulo_grupo")
            if t is not None and t.isEnabled():
                t.click()
        return tipo in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick) or tecla


class _Arrastre(QObject):
    """P-421: en modo reorganizar los botones del grupo no ejecutan nada: se arrastran (o se mueven con ← →)."""

    def __init__(self, boton, clave, mover, al_terminar):
        super().__init__(boton)
        self.boton, self.clave, self.mover, self.al_terminar, self.origen = boton, clave, mover, al_terminar, None
        boton.installEventFilter(self)
        boton.setCursor(Qt.OpenHandCursor)
        boton.setFocusPolicy(Qt.StrongFocus)

    def eventFilter(self, _obj, e):
        tipo = e.type()
        if tipo == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self.origen = e.position().toPoint()
            return True
        if tipo == QEvent.MouseMove and self.origen is not None and e.buttons() & Qt.LeftButton:
            if (e.position().toPoint() - self.origen).manhattanLength() >= QApplication.startDragDistance():
                self.origen = None
                datos = QMimeData()
                datos.setData(MIME_ORDEN, self.clave.encode())
                arrastre = QDrag(self.boton)
                arrastre.setMimeData(datos)
                arrastre.setPixmap(self.boton.grab())
                arrastre.exec(Qt.MoveAction)
                self.al_terminar()      # recién ahora: rehacer la cinta con el arrastre andando borraría este botón
            return True
        if tipo == QEvent.MouseButtonRelease:
            self.origen = None
            return True
        if tipo == QEvent.KeyPress and e.key() in (Qt.Key_Left, Qt.Key_Right):
            self.mover(self.clave, -1 if e.key() == Qt.Key_Left else 1)
            return True
        return tipo in (QEvent.MouseButtonDblClick, QEvent.ContextMenu)


class _FilaMenu(QWidget):
    """Una fila del panel de grupo: dispara su acción (o abre su submenú); el ⋮ aparece al pasar el mouse
    o al llevar el foco a la fila, y la fila se puede arrastrar hasta un grupo, como en el menú anterior (P-187)."""

    def __init__(self, cinta, panel, accion, clave, submenu=None):
        super().__init__(objectName="fila_menu_grupo")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)   # la fila no se estira: el aire va al final de la columna
        self.cinta, self.panel, self.accion, self.clave, self.submenu = cinta, panel, accion, clave, submenu
        self._press = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 1, 2, 1)
        lay.setSpacing(4)
        self.boton = QToolButton(objectName="boton_fila_menu")
        self.boton.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.boton.setIconSize(QSize(20, 20))
        self.boton.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        texto = accion.text()
        titulo, _, atajo = texto.partition("\t")
        if submenu is None:
            self.boton.setDefaultAction(accion)
            accion.triggered.connect(panel.hide)
            if not atajo and not accion.shortcut().isEmpty():
                atajo = accion.shortcut().toString(QKeySequence.NativeText)
        else:
            self.boton.setIcon(accion.icon())
            self.boton.setToolTip(accion.toolTip())
            self.boton.setEnabled(submenu.isEnabled())
            self.boton.clicked.connect(self._abrir_submenu)
        self.boton.setText(titulo)
        lay.addWidget(self.boton, 1)
        if atajo:
            lay.addWidget(QLabel(atajo, objectName="atajo_menu_grupo"))
        if not self.boton.isEnabled():
            # LOOP V1: el gris dice por qué está gris sin hover; el motivo entero sigue en el tooltip.
            lay.addWidget(QLabel("No disponible", objectName="atajo_menu_grupo"))
        if submenu is not None:
            lay.addWidget(QLabel("▸", objectName="atajo_menu_grupo"))
        self.mas = QToolButton(text="⋮", objectName="mas_fila_grupo", toolTip="Más opciones de este comando")
        self.mas.setVisible(False)
        self.mas.clicked.connect(self._abrir_mas)
        if clave:
            lay.addWidget(self.mas)
        for w in (self, self.boton, self.mas):
            w.installEventFilter(self)

    def _filtro_mas(self):
        return getattr(self.cinta.window(), "_filtro_mas", None)   # self.window() sería el panel, no la ventana

    def _abrir_mas(self):
        fm = self._filtro_mas()
        if fm is None:
            return
        fm._origen = self.panel
        menu = fm.construir_menu(self.accion, self.panel)
        fm.menu_abierto = menu
        menu.aboutToHide.connect(self.panel.hide)
        menu.popup(self.mas.mapToGlobal(QPoint(self.mas.width(), self.mas.height())))

    def _abrir_submenu(self):
        cont = self.boton.rect()
        self.submenu.popup(self.boton.mapToGlobal(QPoint(cont.width(), 0)))

    def eventFilter(self, obj, e):
        tipo = e.type()
        if tipo == QEvent.Enter or (tipo == QEvent.FocusIn and obj in (self.boton, self.mas)):
            # IMPECABLE P2: el ⋮ también aparece con el teclado, no solo al pasar el mouse.
            self.mas.setVisible(bool(self.clave))
        elif tipo == QEvent.Leave and obj is self:
            if not (self.boton.hasFocus() or self.mas.hasFocus()):
                self.mas.setVisible(False)
        elif tipo == QEvent.FocusOut and obj is self.mas and not self.boton.hasFocus():
            self.mas.setVisible(False)
        elif obj is self.boton and tipo == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self._press = e.position().toPoint()
        elif obj is self.boton and tipo == QEvent.MouseMove and self._press is not None and e.buttons() & Qt.LeftButton:
            if self.clave and (e.position().toPoint() - self._press).manhattanLength() >= QApplication.startDragDistance():
                self._press = None
                clave, panel = self.clave, self.panel
                panel.hide()
                fm = self._filtro_mas()
                if fm is not None:
                    fm.arrastrar(panel, clave)            # el arrastre del menú anterior (P-187)
                return True
        return super().eventFilter(obj, e)


class _PanelMenuGrupo(QFrame):
    """UX-CINTA: el menú de un grupo como tarjeta flotante en dos columnas, separada por secciones
    (los `SEP` de los ítems), sin scroll. El `QMenu` del botón queda como modelo de acciones."""

    def __init__(self, cinta, boton, items, seccion):
        super().__init__(None, objectName="menu_grupo_flotante")
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.boton_titulo_widget = boton      # atributo Python (no property de Qt: puede morir al reconstruir la cinta)
        self.cinta, self.seccion = cinta, seccion
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(2)
        columnas = QHBoxLayout()
        columnas.setSpacing(10)
        lay.addLayout(columnas)
        cols = []
        for i in range(2):
            if i:
                sep_v = QFrame(objectName="sep_menu_grupo_v")   # división entre la lista izquierda y la derecha
                sep_v.setFixedWidth(1)
                columnas.addWidget(sep_v)
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            columnas.addLayout(col, 1)
            cols.append(col)
        secciones, actual = [], []
        for it in items:
            if it == SEP:
                secciones.append(actual)
                actual = []
            else:
                actual.append(it)
        secciones.append(actual)
        secciones = [s for s in secciones if s]
        filas = [0, 0]
        for chunk in secciones:                 # cada sección a la columna más corta (equilibrio por filas)
            col = 0 if filas[0] <= filas[1] else 1
            if filas[col]:
                sep = QFrame(objectName="sep_menu_grupo")
                sep.setFixedHeight(1)
                cols[col].addWidget(sep)
                filas[col] += 1
            for it in chunk:
                cols[col].addWidget(self._fila(it))
            filas[col] += len(chunk)
        for col in cols:
            col.addStretch(1)                   # el aire que sobra va al final, no entre filas
        if seccion in cp.SECCIONES:
            sep = QFrame(objectName="sep_menu_grupo")
            sep.setFixedHeight(1)
            lay.addWidget(sep)
            reorg = QToolButton(objectName="boton_fila_menu", text="↕  Reorganizar botones",
                                toolTip="Arrastrá los botones grandes de este grupo para cambiarles el orden.")
            reorg.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            reorg.clicked.connect(lambda _=False: (self.hide(), cinta.reorganizar(seccion)))
            lay.addWidget(reorg)

    def _fila(self, it):
        if it[0] == "sub":
            sub = QMenu(self)
            sub.setToolTipsVisible(True)
            sub.triggered.connect(self.hide)    # B-2000: el submenú se cierra solo; la tarjeta, si no, se come el clic siguiente
            for s in it[2]:
                if s != SEP:
                    sub.addAction(self.cinta._item(s))
            _segun_sus_acciones(sub)
            if it[2]:           # B-1336: con comandos adentro no es «no disponible»: su tooltip es el nombre
                accion = QAction(icono(it[3] or ""), it[1], self)
                motivos = {a.toolTip().partition("<br>")[2] for a in sub.actions()}
                if not sub.isEnabled() and len(motivos) == 1:       # todo en gris por lo mismo (Boceto 3D): se dice acá
                    accion.setToolTip(f"<b>{it[1]}</b><br>{motivos.pop()}")
            else:
                accion = self.cinta._accion((it[1], it[3]))
                accion.setToolTip(deshabilitado.motivo_sin_comando(it[1], ""))
            fila = _FilaMenu(self.cinta, self, accion, None, submenu=sub)
            fila.boton.setProperty("submenu", sub)
            return fila
        accion = self.cinta._item(it)
        return _FilaMenu(self.cinta, self, accion, accion.property("clave"))

    def mostrar(self, boton):
        """Debajo del botón, alineado a su izquierda; si no entra, arriba; si no entra en ningún lado,
        pegado al borde inferior (el panel no se recorta: se ve entero)."""
        self.adjustSize()
        area = boton.screen().availableGeometry()
        alto = self.height()
        y_abajo = boton.mapToGlobal(QPoint(0, boton.height())).y()
        y_arriba = boton.mapToGlobal(QPoint(0, 0)).y() - alto
        abajo = area.bottom() + 1 - y_abajo
        arriba = boton.mapToGlobal(QPoint(0, 0)).y() - area.top()
        if alto <= abajo:
            y = y_abajo
        elif alto <= arriba:
            y = y_arriba
        else:                                    # no entra en ningún lado: pegado al borde inferior, entero
            y = max(area.top(), area.bottom() - alto + 1)
        x = max(area.left(), min(boton.mapToGlobal(QPoint(0, 0)).x(), area.right() - self.width() + 1))
        self.move(x, y)
        self.show()
        self.activateWindow()


class Cinta(QWidget):
    cambio_personal = Signal(dict)      # {«PESTAÑA/GRUPO»: [claves]} tras soltar una herramienta (la ventana lo guarda)
    aviso = Signal(str)
    """Barra de comandos con pestañas. `acciones`: dict clave → QAction de la ventana."""

    def __init__(self, acciones, parent=None, simple=False):
        super().__init__(parent)
        self.setObjectName("cinta")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.acciones = acciones
        self.no_disponibles = []          # acciones grisadas (para pruebas y para la ayuda)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 0)
        lay.setSpacing(10)

        self.espacio = QToolButton(objectName="espacio_trabajo", text="DISEÑO  ▾")
        self.espacio.setFixedHeight(62)
        self.espacio.setMinimumWidth(108)           # crece con la letra grande (B-1375)
        self.espacio.setPopupMode(QToolButton.InstantPopup)
        self.espacio.setToolTip("<b>Espacio de trabajo</b><br>Cambia de pestaña según lo que vayas a hacer: "
                                "diseñar, dibujar planos, renderizar o animar.")
        menu = QMenu(self.espacio)
        self.acciones_espacio = {}
        AYUDAS = {"DISEÑO": "Modelado 3D: bocetos, operaciones y timeline.",
                  "DIBUJO": "Planos 2D con vistas, cotas y lista de piezas.",
                  "RENDERIZAR": "Render de la escena con materiales y entornos.",
                  "ANIMACIÓN": "Explosión y animación del ensamble."}
        for nombre in ESPACIOS:
            a = menu.addAction(nombre)
            self.acciones_espacio[nombre] = a
            a.setToolTip(f"<b>{nombre}</b><br>{AYUDAS.get(nombre, 'Espacio de trabajo.')}")
            if nombre == "DISEÑO":
                a.setCheckable(True)
                a.setChecked(True)
            else:
                a.setEnabled(False)     # la ventana habilita los espacios que existen (DIBUJO, RENDERIZAR…)
        menu.setToolTipsVisible(True)
        self.espacio.setMenu(menu)
        lay.addWidget(self.espacio, 0, Qt.AlignVCenter)

        derecha = QVBoxLayout()
        derecha.setSpacing(0)
        fila = self.fila_pestanas = QHBoxLayout()
        fila.setSpacing(6)
        self.pila = QStackedWidget()
        # Ancho «Ignored»: la ventana puede ser más angosta que la pestaña; ajustar_textos la compacta.
        self.pila.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.pestanas = []
        self._personal = {}               # P-164: «PESTAÑA/GRUPO» → botones elegidos en Preferencias › Cinta
        self._ocultas = set()             # P-394: herramientas que la persona ocultó
        self._movimiento = None           # P-421: (sección, clave, lugar) soltado, a aplicar cuando termina el arrastre
        self._reorg = None                # P-421: «PESTAÑA/GRUPO» que se está reorganizando desde su menú
        self._atajo_listo = QShortcut(QKeySequence(Qt.Key_Escape), self, self.terminar_reorganizar)
        self._atajo_listo.setEnabled(False)
        self.simple = simple              # UX-16: la cinta del modo simple muestra menos botones grandes
        self._paginas = [*PESTANAS, *CONTEXTUALES]       # (nombre, grupos) de cada página de la pila, en su orden
        for i, (nombre, grupos) in enumerate(PESTANAS):
            b = _Pestana(nombre)
            b.clicked.connect(lambda _=False, i=i: self.pila.setCurrentIndex(i))
            fila.addWidget(b, 1)
            self.pestanas.append(b)
            self.pila.addWidget(self._fila_grupos(self._efectivos(nombre, grupos), nombre))
        self.pestanas[0].setChecked(True)
        self.pila.currentChanged.connect(lambda _i: self.ajustar_textos())
        self.contextuales = {}
        for nombre, grupos in CONTEXTUALES:     # pestañas que aparecen solo en su entorno (BOCETO)
            b = _Pestana(nombre)
            indice = self.pila.count()
            b.clicked.connect(lambda _=False, i=indice: self.pila.setCurrentIndex(i))
            b.hide()
            fila.addWidget(b, 1)
            self.pila.addWidget(self._fila_grupos(self._efectivos(nombre, grupos), nombre))
            self.contextuales[nombre] = b
        fila.addStretch(1)
        derecha.addLayout(fila)
        derecha.addWidget(self.pila)
        lay.addLayout(derecha, 1)

    # ------------------------------------------------------------ construcción
    def _accion(self, ref):
        """`ref` es una clave de acción real, una acción ya armada o (texto, ícono) para un comando no disponible."""
        if isinstance(ref, QAction):
            return ref
        if isinstance(ref, str):
            return self.acciones[ref]
        texto, ico = ref
        a = QAction(icono(ico) if ico else icono(""), texto, self)
        a.setEnabled(False)
        a.setToolTip(f"<b>{texto}</b><br>" + deshabilitado.motivo_sin_comando(texto, f"No disponible en {NOMBRE_APP} {VERSION}."))
        self.no_disponibles.append(a)
        return a

    def _efectivos(self, pestana, grupos):
        """Los grupos de la pestaña con los botones que la persona eligió (P-164); «FAVORITAS» abre la pestaña SÓLIDO y
        no se ve mientras está vacía. Una clave que ya no existe se ignora."""
        salida = []
        favoritas = [c for c in self._personal.get(f"{FAVORITAS[0]}/{FAVORITAS[1]}", []) if c in self.acciones]
        if pestana == FAVORITAS[0] and favoritas:
            salida.append((FAVORITAS[1], favoritas, [_i(self.acciones[c].property("titulo") or c, c) for c in favoritas]))
        for titulo, rapidos, items in grupos:
            seccion = f"{pestana}/{titulo}"
            menus = [m for m in cp.menus_de_plugins().values() if m["seccion"] == seccion]
            en_menu = {t for m in menus for t in m["herramientas"]}      # SDK 1.38: van en su submenú, no sueltas
            if seccion == "UTILIDADES/COMPLEMENTOS":
                from ..sdk import COMANDOS_VISUALES
                rapidos = [c for c in cp.SECCIONES[seccion] if c in self.acciones]
                items = [_i(self.acciones[c].property("titulo"), c) for c in COMANDOS_VISUALES
                         if c in self.acciones and c not in en_menu] + items
            personal = elegidos = self._personal.get(seccion)
            if elegidos is None and self.simple and seccion in cp.SECCIONES:
                elegidos = cp.de_modo(seccion, True)
            if elegidos is not None:
                rapidos = [c for c in elegidos if c in self.acciones]
            if personal is None:       # P-570: un plugin de fábrica de esta sección ocupa un botón grande (también en modo Simple)
                fabrica = [c for c, (donde, _ctx) in cp.de_plugins().items() if donde == seccion and c in self.acciones
                           and sdk_fabrica.es_de_fabrica(c)]
                if seccion == "UTILIDADES/COMPLEMENTOS":     # P-580: una acción de fábrica no declara lugar: su botón va acá
                    fabrica += [c for c in self.acciones if sdk_fabrica.es_de_fabrica(c) and c not in cp.de_plugins()]
                fabrica = [c for c in fabrica if c not in rapidos]      # con plugins puestos la sección ya lo puede traer
                rapidos = [*rapidos[:-1], *fabrica, *rapidos[-1:]][:cp.maximo(seccion)] if fabrica else rapidos
            propias = [_i(self.acciones[c].property("titulo"), c) for c, (donde, _ctx) in cp.de_plugins().items()
                       if donde == seccion and c in self.acciones and c not in en_menu]
            for m in menus:
                if hijos := [_i(self.acciones[t].property("titulo"), t) for t in m["herramientas"] if t in self.acciones]:
                    propias.append(("sub", m["titulo"], hijos, None))
            if seccion == "BOCETO/CREAR":
                from ..sdk import BOCETOS
                propias += [_i(d.ETIQUETA, f"sk_{t}") for t, d in BOCETOS.items() if f"sk_{t}" in self.acciones]
            if propias:
                items = [*items, SEP, *propias]
            # B-2316: un botón fijado desde otra sección que no entre en la cinta tiene que seguir en el menú de esta
            if faltan := [c for c in rapidos if isinstance(c, str) and c not in _claves(items)]:
                items = [*items, SEP, *(_i(self.acciones[c].property("titulo") or c, c) for c in faltan)]
            salida.append((titulo, rapidos, items))
        return [(t, [c for c in r if c not in self._ocultas], self._sin_ocultas(i)) for t, r, i in salida]

    def _sin_ocultas(self, items):
        """El menú de un grupo sin lo oculto: tampoco quedan submenús vacíos ni separadores de más."""
        if not self._ocultas:
            return items
        salida = []
        for it in items:
            if it == SEP:
                if salida and salida[-1] != SEP:
                    salida.append(it)
            elif it[0] == "sub":
                dentro = self._sin_ocultas(it[2])
                if dentro or not it[2]:
                    salida.append((it[0], it[1], dentro, *it[3:]))
            elif it[2] not in self._ocultas:
                salida.append(it)
        return salida[:-1] if salida and salida[-1] == SEP else salida

    def botones(self, seccion):
        """Las claves que la sección muestra ahora: las elegidas por la persona o las de fábrica del modo."""
        return list(self._personal.get(seccion, cp.de_modo(seccion, self.simple)))

    def personalizar(self, personal, simple=None, ocultas=None, todas=False):
        """Pone los botones elegidos en Preferencias › Cinta ({«PESTAÑA/GRUPO»: [claves]}); rehace solo las pestañas que
        cambiaron (todas si cambia el modo o lo oculto, o con `todas`: se recargó un plugin)."""
        antes, self._personal = self._personal, dict(personal)
        cambio_modo = simple is not None and simple != self.simple
        rehacer = todas or cambio_modo or ocultas is not None and ocultas != self._ocultas
        if ocultas is not None:
            self._ocultas = set(ocultas)
        if cambio_modo:
            self.simple = simple
        actual = self.pila.currentIndex()
        for i, (nombre, grupos) in enumerate(self._paginas):
            claves = {k for k in {**antes, **self._personal} if k.startswith(nombre + "/")}
            if not rehacer and all(antes.get(k) == self._personal.get(k) for k in claves):
                continue
            viejo = self.pila.widget(i)
            self.pila.insertWidget(i, self._fila_grupos(self._efectivos(nombre, grupos), nombre))
            self.pila.removeWidget(viejo)
            viejo.deleteLater()
        self.pila.setCurrentIndex(actual)
        self.ajustar_textos()

    def _fila_grupos(self, grupos, pestana=None):
        w = QWidget()
        h = QHBoxLayout(w)
        # Un poco de aire alrededor de la fila de grupos (auditoría P9: toda la cinta iba pegada, con
        # margen 0 en los cuatro lados) y separación mayor entre grupos, como la cinta de Fusion.
        h.setContentsMargins(4, 3, 4, 3)
        h.setSpacing(ESPACIO_GRUPOS)
        # Pedido del usuario (2026-12-15): los grupos se acomodan a la izquierda, juntos y en orden,
        # con el Asistente pegado al grupo SELECCIONAR; el aire sobrante va solo al final de la fila.
        for n, (titulo, rapidos, items) in enumerate(grupos):
            h.addWidget(self._grupo(titulo, rapidos, items, pestana))
            if titulo == "SELECCIONAR":
                self._asistente(h)
        if not any(g[0] == "SELECCIONAR" for g in grupos):
            self._asistente(h)
        h.addStretch(1)
        return w

    @staticmethod
    def _separador(h):
        sep = QFrame(objectName="separador_grupo")
        sep.setFixedWidth(1)
        h.addWidget(sep)

    def _asistente(self, h):
        """Botón grande del Asistente IA (abre y cierra su panel), siempre a la derecha del grupo SELECCIONAR; la
        pestaña que no lo tiene (ADMINISTRAR) lo lleva al final. Al lado, «Plugins ▾» (P-614)."""
        h.addWidget(self._grupo(None, ["asistente"], []))
        h.addWidget(self._plugins())

    def _plugins(self):
        """La tarjeta «Plugins ▾»: su lista se arma al abrirla (ui/menu_plugins.py)."""
        accion = QAction(icono("plugins"), "Plugins ▾", self)
        accion.setProperty("clave", "menu_plugins")
        accion.setToolTip("<b>Plugins ▾</b><br>Tus plugins instalados: abrí sus herramientas desde acá.")
        tarjeta = self._grupo(None, [accion], [])
        tarjeta.setProperty("destacado", False)         # el destacado es solo del Asistente
        boton = tarjeta.findChild(QToolButton, "boton_cinta")
        menu = QMenu(boton)
        accion.triggered.connect(lambda _=False: menu.popup(boton.mapToGlobal(QPoint(0, boton.height()))))
        menu.aboutToShow.connect(lambda: self.llenar_plugins(menu))
        return tarjeta

    def llenar_plugins(self, menu):
        """Rehace la lista de «Plugins ▾» según la pestaña a la vista."""
        def tareas(nombre):     # un plugin nativo abre sus tareas, igual que «Correr tarea…» de su gestor
            from .dialogo_tarea_nativa import DialogoTareaNativa
            DialogoTareaNativa(nombre, self.window().doc, self.window()).exec()
        menu_plugins.llenar(menu, self.acciones, self.pestana_actual() == "BOCETO", tareas)

    def anclar(self, pestana, titulo, clave, lugar=None):
        """Suelta `clave` como botón grande del grupo, en `lugar` (P-187, como «Pin to toolbar» de Fusion; sin lugar,
        al final); lo guarda la ventana."""
        seccion = f"{pestana}/{titulo}"
        if seccion not in cp.SECCIONES or clave not in self.acciones:
            return
        actual = self.botones(seccion)
        if clave in actual:
            self.aviso.emit("Ya está en la barra.")
        elif len(actual) >= cp.maximo(seccion):
            self.aviso.emit(f"La barra ya tiene {len(actual)} botones: quitá uno en Preferencias › Cinta.")
        else:
            self._guardar(seccion, [*actual[:lugar], clave, *actual[lugar:]] if lugar is not None else [*actual, clave])

    def _guardar(self, seccion, claves):
        nuevo = {**self._personal, seccion: claves}
        self.personalizar(nuevo)
        self.cambio_personal.emit(nuevo)

    # ------------------------------------------------------------ reorganizar desde el menú del grupo (P-421)
    def reorganizar(self, seccion):
        """Los botones del grupo se arrastran para cambiar su orden hasta «Listo» o Esc; guarda lo mismo que Preferencias › Cinta."""
        self._reorg = seccion
        self._atajo_listo.setEnabled(True)
        self.personalizar(self._personal, todas=True)
        self.aviso.emit("Arrastrá los botones para cambiar su orden. Al terminar, tocá Listo o Esc.")

    def terminar_reorganizar(self):
        if self._reorg is not None:
            self._reorg = None
            self._atajo_listo.setEnabled(False)
            self.personalizar(self._personal, todas=True)

    def _aplicar_movimiento(self):
        """Lo que se soltó en la zona, ya terminado el arrastre."""
        movimiento, self._movimiento = self._movimiento, None
        if movimiento:
            self._mover(*movimiento)

    def _mover(self, seccion, clave, lugar):
        """Pone `clave` en `lugar` de la fila de `seccion` (arrastrado, `lugar` cuenta los botones a su izquierda)."""
        claves = self.botones(seccion)
        if clave not in claves:
            return
        desde = claves.index(clave)
        claves.insert(lugar - (lugar > desde), claves.pop(desde))
        if claves != self.botones(seccion):
            self._guardar(seccion, claves)

    def _mover_uno(self, seccion, clave, paso):
        """Con el teclado: ← y → mueven el botón enfocado un lugar."""
        claves = self.botones(seccion)
        if clave in claves and 0 <= claves.index(clave) + paso < len(claves):
            self._mover(seccion, clave, claves.index(clave) + (2 if paso > 0 else -1))
            for b in self.findChildren(QToolButton, "boton_cinta"):
                if b.property("clave") == clave and not b.isHidden():
                    b.setFocus()

    def _grupo(self, titulo, rapidos, items, pestana=None):
        w = QWidget(objectName="grupo_cinta")       # UX-CINTA: cada grupo es su tarjeta flotante
        w.setAttribute(Qt.WA_StyledBackground, True)
        if titulo is None:
            w.setProperty("destacado", True)        # el Asistente va destacado, como en la referencia
        v = QVBoxLayout(w)
        v.setContentsMargins(3, 3, 3, 1)
        v.setSpacing(0)
        zona = _ZonaSoltar()
        seccion = f"{pestana}/{titulo}" if pestana and titulo else None
        reorganizando = seccion is not None and seccion == self._reorg
        if seccion:
            zona.soltado.connect(lambda clave, lugar: self.anclar(pestana, titulo, clave, lugar))
            zona.movido.connect(lambda clave, lugar: setattr(self, "_movimiento", (seccion, clave, lugar)))
        botones = QHBoxLayout(zona)
        botones.setContentsMargins(0, 0, 0, 0)
        botones.setSpacing(2)
        for ref in rapidos:
            a = self._accion(ref)
            a.setIconText(etiqueta_boton(a.text()))     # solo lo usan los botones con texto; los menús usan text()
            b = QToolButton(objectName="boton_cinta")
            b.setDefaultAction(a)
            b.setIconSize(QSize(28, 28))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)     # el ancho lo pone ajustar_textos, ya con la fuente del tema
            if not reorganizando:
                _AbreGrupo(b)
            if reorganizando and isinstance(ref, str):
                b.setProperty("clave", ref)
                _Arrastre(b, ref, lambda clave, paso: self._mover_uno(seccion, clave, paso), self._aplicar_movimiento)
            botones.addWidget(b)
        v.addWidget(zona)
        t = QToolButton(objectName="titulo_grupo", text=f"{titulo} ▾" if titulo else " ")
        if reorganizando:
            zona.setObjectName("zona_reorg")
            t = QToolButton(objectName="listo_reorg", text="Listo")
            t.setToolTip("Terminar de reorganizar (Esc)")
            t.clicked.connect(self.terminar_reorganizar)
        elif titulo:
            t.setToolTip(titulo)
            t.setProperty("seccion_cinta", f"{pestana}/{titulo}")
            t.setProperty("titulo_completo", t.text())      # B-533: `ajustar_textos` lo pone entero o solo «▾», nunca recortado
            # sin PopupMode: la cara emite clicked (abre el panel); el menú queda solo como modelo de acciones
            menu = self._menu(items, t)
            if seccion in cp.SECCIONES:
                menu.addSeparator()
                menu.addAction("Reorganizar botones", lambda: self.reorganizar(seccion)).setToolTip(
                    "Arrastrá los botones grandes de este grupo para cambiarles el orden.")
            t.setMenu(menu)
            t.clicked.connect(lambda _=False: _PanelMenuGrupo(self, t, items, seccion).mostrar(t))
        else:
            t.setEnabled(False)         # sin título (botón del Asistente): fila vacía para quedar a la altura de sus vecinos
        v.addWidget(t, 0, Qt.AlignHCenter)
        return w

    def _menu(self, items, padre):
        m = _MenuGrupo(padre)
        m.setToolTipsVisible(True)
        for it in items:
            if it == SEP:
                m.addSeparator()
            elif it[0] == "sub":
                sub = m.addMenu(icono(it[3]), it[1]) if it[3] else m.addMenu(it[1])
                sub.setToolTipsVisible(True)
                if not it[2]:
                    sub.menuAction().setToolTip(deshabilitado.motivo_sin_comando(it[1], ""))
                for s in it[2]:
                    sub.addAction(self._item(s))
                # habilitado si tiene algún comando real (las acciones del boceto se activan después); al abrirse, si
                # alguno está activo (mantener apretado el título muestra este menú)
                sub.setEnabled(any(s[2] for s in it[2] if s != SEP))
                m.aboutToShow.connect(lambda sub=sub: _segun_sus_acciones(sub))
            else:
                m.addAction(self._item(it))
        return m

    def _item(self, it):
        _, texto, clave, atajo, ico = it
        if clave:
            return self.acciones[clave]
        a = self._accion((texto, ico))
        if atajo:
            a.setText(f"{texto}\t{atajo}")    # el atajo se muestra como en Fusion pero NO se registra
        return a

    # ------------------------------------------------------------ texto bajo los íconos
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._ajustar_pestanas()
        self.ajustar_textos()

    def showEvent(self, e):
        super().showEvent(e)
        self._ajustar_pestanas()
        self.ajustar_textos()

    def _ajustar_pestanas(self):
        """B-535: que cada nombre de pestaña se lea entero. Si no entran con el relleno de siempre, el relleno se achica
        (propiedad `compacta` del tema); solo si ni así entran, cada una recorta el final de su nombre."""
        visibles = [b for b in self.pestanas + list(self.contextuales.values()) if not b.isHidden()]
        libre = self.pila.width() - 6 * max(0, len(visibles) - 1)       # 6: separación de la fila de pestañas
        for compacta in (False, True):
            for b in visibles:
                if b.property("compacta") != compacta:
                    b.setProperty("compacta", compacta)
                    b.style().unpolish(b)
                    b.style().polish(b)
            entran = sum(b.ancho_entero() for b in visibles) <= libre
            if entran:
                break
        for b in visibles:
            b.entera = entran
            self.fila_pestanas.setStretchFactor(b, b.ancho_entero())   # cada una recibe lo que necesita su nombre
            b.ajustar()

    def ajustar_textos(self):
        """Con la pestaña visible, deja en la cinta lo que entra a lo ancho. B-2316: los botones llevan su nombre; lo que
        no entra va al menú del título de SU grupo, de a uno y del grupo más ancho. Solo ícono es el último recurso,
        cuando ni un botón con nombre por grupo entra junto a los nombres de los grupos (H64: letra grande a 1024).
        B-495: el ancho de cada modo se mide en cada ajuste sumando los grupos (el `sizeHint` de la página queda
        en caché y no cambia con el estilo de los botones, y el mínimo de un grupo ya compactado falseaba la medida)."""
        pagina = self.pila.currentWidget()
        botones = pagina.findChildren(QToolButton, "boton_cinta") if pagina is not None and self.isVisible() else []
        if not botones:
            return
        grupos = list(dict.fromkeys(b.parentWidget() for b in botones))     # B-1972: en orden; un set desempataba al azar
        titulos = [x for x in pagina.findChildren(QToolButton, "titulo_grupo") if x.property("titulo_completo")]
        self._apretar(pagina, grupos, titulos, False)
        for x in titulos:               # se mide con el nombre entero; el recorte (más abajo) se decide con el ancho final
            x.setMaximumWidth(16777215)     # sin el tope del último intento (`con_nombres(cortos=True)`)
            x.setText(x.property("titulo_completo"))

        def ancho_pagina():
            self._invalidar(pagina)
            lay = pagina.layout()
            m = lay.contentsMargins()
            return (m.left() + m.right() + lay.spacing() * max(0, lay.count() - 1) + HOLGURA_CINTA
                    + sum((it.widget() or it).sizeHint().width() for it in map(lay.itemAt, range(lay.count()))))

        def piso_titulo(grupo):
            """B-1416: el grupo nunca queda más angosto que su nombre más corto (entero o la palabra corta): sin «▾» solo."""
            tarjeta = grupo.parentWidget()
            t = tarjeta.findChild(QToolButton, "titulo_grupo") if tarjeta is not None else None
            if t is None or not t.property("titulo_completo"):
                return 0
            # apretado (H64): relleno del título (4) + borde y márgenes de la tarjeta (4)
            return ancho_nombre(t) + (8 if t.property("apretado") else 14)

        def ancho_nombre(t):
            completo = t.property("titulo_completo")
            return min(t.fontMetrics().horizontalAdvance(x) for x in (completo, CORTOS.get(completo, completo)))

        def preparar(con_texto, con_piso=False, mostrar=True):
            for grupo in grupos:
                grupo.setMinimumWidth(piso_titulo(grupo) if con_piso else 0)
                for b in grupo.findChildren(QToolButton, "boton_cinta"):
                    self._estilo_boton(b, con_texto)
                    b.setProperty("colapsado", False)
                    if mostrar:
                        b.show()
            return ancho_pagina() if mostrar else 0

        disponible = self.pila.width()
        if preparar(True) <= disponible:
            self._titulos_enteros(pagina, titulos)
            return
        # No entra todo: se compacta de a UN botón por vez (el último del grupo más ancho),
        # hasta que entre; antes se ocultaba el grupo entero menos su primer botón y a 1600 px
        # RESTRICCIONES caía de 13 botones a 1 de golpe, también los anclados por la persona.
        # B-495b: aquí se mide con el layout real (`totalSizeHint`), porque con la suma sola los botones se superponían.
        def entra():
            return max(ancho_pagina(), pagina.layout().totalSizeHint().width()) <= disponible

        def _seccion(grupo):
            tarjeta = grupo.parentWidget()
            t = tarjeta.findChild(QToolButton, "titulo_grupo") if tarjeta is not None else None
            return t.property("seccion_cinta") if t is not None else None

        def _anclados(grupo):
            """Botones que la persona ancló o eligió para esta sección: se ocultan los últimos."""
            personal = set(self._personal.get(_seccion(grupo) or "", ()))
            return {b for b in grupo.findChildren(QToolButton, "boton_cinta")
                    if b.defaultAction() is not None and b.defaultAction().property("clave") in personal}

        def _ocultables(grupo, exentos):
            """Los botones que se pueden sacar, en orden de salida. Nunca el primero: queda como acceso al menú."""
            if grupo.objectName() == "zona_reorg":
                return []     # P-421: el grupo que se reorganiza muestra todos sus botones
            return [b for b in grupo.findChildren(QToolButton, "boton_cinta")[:0:-1] if b not in exentos]

        # La zona del primer grupo (Crear) se compacta la última: es la zona del primer botón visible
        # del primer widget del layout, sea o no un stretch el primer ítem.
        primero = None
        for i in range(pagina.layout().count()):
            w = pagina.layout().itemAt(i).widget()
            if w is None:
                continue
            b = w.findChild(QToolButton, "boton_cinta")
            if b is not None:
                primero = b.parentWidget()
                break
        exentos = {g: _anclados(g) for g in grupos}
        # B-2316: las secciones de apoyo son las que comparten las pestañas; ceden antes que las propias
        compartidas = {g[0] for g in COMPARTIDOS}
        apoyo = {g for g in grupos if (_seccion(g) or "/").split("/", 1)[1] in compartidas}

        def orden_de_salida():
            """(orden, cuántos son de apoyo, cuántos sobran). Salen de a uno: los de plugins (ya están en «Plugins ▾»);
            apoyo; las propias hasta quedar en 3; las
            propias por debajo de 3 (el primer grupo, el último); «Crear boceto»; los anclados. En cada tanda, del grupo
            más ancho (a igual ancho, el de más a la derecha)."""
            zona, quedan = {}, {}
            for g in grupos:
                bs = g.findChildren(QToolButton, "boton_cinta")
                zona[g] = sum(b.width() for b in bs) + g.layout().spacing() * (len(bs) - 1)
                quedan[g] = len(bs)
            boceto = {b for g in grupos for b in g.findChildren(QToolButton, "boton_cinta")
                      if b.defaultAction().property("clave") in FIJOS_AL_COMPACTAR}
            propias = [g for g in grupos if g not in apoyo]
            propios = {b for g in grupos for b in g.findChildren(QToolButton, "boton_cinta")
                       if not str(b.defaultAction().property("clave")).startswith(("plugin_", "sk_plugin_"))}
            salida, marcas = [], []
            for de, exentos_de, piso, primero_al_final in (
                    (grupos, lambda g: exentos[g] | propios, 1, False), (apoyo, lambda g: exentos[g] | boceto, 1, False), (propias, lambda g: exentos[g] | boceto, 3, False),
                    (propias, lambda g: exentos[g] | boceto, 1, True), (grupos, lambda g: exentos[g], 1, True),
                    (grupos, lambda g: set(), 1, True)):
                cola = {g: [b for b in _ocultables(g, exentos_de(g)) if b not in salida] for g in grupos if g in de}
                while candidatos := [g for g in reversed(grupos) if cola.get(g) and quedan[g] > piso]:
                    g = max(candidatos, key=lambda g: (primero_al_final and g is not primero, zona[g], g is not primero))
                    b = cola[g].pop(0)
                    zona[g] -= b.width() + g.layout().spacing()
                    quedan[g] -= 1
                    salida.append(b)
                marcas.append(len(salida))
            return salida, marcas[1], marcas[2]

        def compactar(con_texto, con_piso, desde=None, hasta=None):
            """Saca los menos botones con los que entra, entre los tramos `desde` y `hasta` del orden de salida ("apoyo",
            "sobra" o todo): sacar uno nunca ensancha, así que se busca el corte partiendo al medio (unas 5 medidas en vez
            de una por botón)."""
            preparar(con_texto, con_piso, mostrar=False)     # qué se ve lo pone `sacar`: mostrar y esconder todo es lo caro
            orden, de_apoyo, de_sobra = orden_de_salida()
            tramo = {"apoyo": de_apoyo, "sobra": de_sobra}
            desde, hasta = tramo.get(desde, 0), tramo.get(hasta, len(orden))
            fijos = [b for g in grupos for b in g.findChildren(QToolButton, "boton_cinta") if b not in orden]
            for b in fijos:
                b.setVisible(True)

            def sacar(n):
                for i, b in enumerate(orden):
                    b.setVisible(i >= n)
                return entra()

            if not sacar(hasta):
                return False
            menos, mas = desde, hasta
            while menos < mas:
                medio = (menos + mas) // 2
                menos, mas = (menos, medio) if sacar(medio) else (medio + 1, mas)
            return sacar(mas)

        def cerrar(con_piso):
            for grupo in grupos:        # ni así: el título puede quedar más angosto que su ícono
                grupo.setMinimumWidth(max(grupo.layout().itemAt(0).minimumSize().width(),      # sin aire: desbordaba (B-2316)
                                          piso_titulo(grupo) if con_piso else 0))
            self._titulos_enteros(pagina, titulos)
            return all(x.text() != "▾" for x in titulos)

        def con_nombres(cortos=False):  # B-1416: primero cada grupo con su título; si así no entra ni compactado, como antes
            for x in titulos:   # se mide siempre con el nombre, no con el «▾» de una pasada anterior
                completo = x.property("titulo_completo")
                texto = CORTOS.get(completo, completo) if cortos else completo
                x.setText(texto)
                # Qt le suma ~13 px de aire al título: en el último intento el grupo mide lo que mide su nombre
                x.setMaximumWidth(x.fontMetrics().horizontalAdvance(texto) + 4 if cortos else 16777215)
            con_piso = compactar(False, True)
            if not con_piso:
                compactar(False, False)
            return cerrar(con_piso)

        def nombres_enteros():
            """Con los botones ya decididos, el nombre entero del grupo donde la fila todavía tiene lugar."""
            for x in titulos:
                corto, tope = x.text(), x.maximumWidth()
                x.setText(x.property("titulo_completo"))
                if x.property("apretado"):
                    x.setMaximumWidth(x.fontMetrics().horizontalAdvance(x.text()) + 4)
                else:
                    x.setMaximumWidth(16777215)
                self._invalidar(pagina)     # `entra` cuenta de más (sirve para botones): acá, el ancho del layout
                if pagina.layout().totalSizeHint().width() + HOLGURA_CINTA > disponible:
                    x.setText(corto)
                    x.setMaximumWidth(tope)

        def botones_con_nombre():
            """B-2316: primero ceden los botones de las secciones de apoyo y lo que las propias tienen de más de 3; si ni
            así entra, las tarjetas acortan su nombre y se aprietan, y recién después las propias bajan de 3. Cada paso
            saca lo mismo que el anterior o más: así achicar la ventana nunca hace reaparecer un botón."""
            for hasta in ("apoyo", "sobra"):
                if compactar(True, True, hasta=hasta):
                    cerrar(True)
                    return True
            # primero con las propias en 3; recién después, ya apretado, bajan (y por último el título puede quedar en «▾»)
            for apretado, hasta, pisos in ((False, "sobra", (True,)), (True, "sobra", (True,)), (True, None, (True, False))):
                self._apretar(pagina, grupos, titulos, apretado)
                for x in titulos:
                    x.setText(CORTOS.get(x.property("titulo_completo"), x.property("titulo_completo")))
                    # Qt le suma ~13 px al título: apretado, mide lo que su nombre
                    x.setMaximumWidth(x.fontMetrics().horizontalAdvance(x.text()) + 4 if apretado else 16777215)
                for con_piso in pisos:      # el piso suma unos px por grupo: sin él puede entrar el mínimo
                    if compactar(True, con_piso, "sobra", hasta):
                        nombres_enteros()
                        cerrar(con_piso)
                        return True
            self._apretar(pagina, grupos, titulos, False)
            return False

        if not botones_con_nombre():
            # Ni un botón con nombre por grupo: solo ícono.
            for x in titulos:
                x.setMaximumWidth(16777215)
                x.setText(x.property("titulo_completo"))
            if preparar(False) <= disponible:
                self._titulos_enteros(pagina, titulos)
            # H64: con letra grande se suelta el aire entre tarjetas y el relleno del título antes que los nombres (los
            # botones no cambian); si ni así entran todos, queda como siempre. Donde seguro no entran, ni se prueba.
            elif not con_nombres() and sum(max(ancho_nombre(t) + 8, ANCHO_SOLO_ICONO + 4) + 2 for t in titulos) <= disponible:
                self._apretar(pagina, grupos, titulos, True)
                # B-1416: el nombre entero ensancha el grupo aunque después se lea la palabra corta: último intento con ellas
                if not con_nombres() and not con_nombres(cortos=True):
                    pagina.layout().setSpacing(0)       # P-614: las tarjetas se tocan antes que perder los nombres
                    if not con_nombres(cortos=True):
                        self._apretar(pagina, grupos, titulos, False)
                        con_nombres()           # también quita el tope de ancho
        for grupo in grupos:        # B-1201: un grupo que quedó en un solo botón lo usa para abrir su lista
            bs = grupo.findChildren(QToolButton, "boton_cinta")
            vis = [b for b in bs if not b.isHidden()]
            # con nombre, el botón hace lo que dice; la lista se abre desde el título «▾»
            if (len(bs) > 1 and len(vis) == 1 and grupo.objectName() != "zona_reorg"
                    and vis[0].toolButtonStyle() == Qt.ToolButtonIconOnly):
                vis[0].setProperty("colapsado", True)

    @staticmethod
    def _apretar(pagina, grupos, titulos, si):
        pagina.layout().setSpacing(2 if si else ESPACIO_GRUPOS)
        for grupo in grupos:
            grupo.parentWidget().layout().setContentsMargins(1 if si else 3, 3, 1 if si else 3, 1)
        for x in titulos:
            if bool(x.property("apretado")) != si:
                x.setProperty("apretado", si)
                x.style().unpolish(x)
                x.style().polish(x)

    @staticmethod
    def _titulos_enteros(pagina, titulos):
        """B-533: un título que no entra en el ancho de su grupo se queda en «▾» (el nombre entero va en el tooltip); nunca
        un nombre partido al medio («INSP…AR»), que no se entiende."""
        pagina.layout().activate()
        for x in titulos:
            x.parentWidget().layout().activate()    # si la tarjeta no cambió de ancho, el título todavía tiene el de antes
            ancho = x.width()                   # el del botón, no el del grupo: el relleno del botón también cuenta
            for texto in (x.property("titulo_completo"), CORTOS.get(x.property("titulo_completo"))):
                if texto:
                    x.setText(texto)
                    # si no, Qt lo parte al medio («CONFI…RAR»)
                    if x.fontMetrics().horizontalAdvance(texto) + (4 if x.property("apretado") else 14) <= ancho:
                        break
            else:
                x.setText("▾")
            x.setMaximumWidth(ancho)    # B-2316: el nombre no ensancha la tarjeta ya medida (recortaba un botón)

    @staticmethod
    def _invalidar(pagina):
        for lay in pagina.findChildren(QLayout) + [pagina.layout()]:
            lay.invalidate()
            if lay.parentWidget() is not None:
                lay.parentWidget().updateGeometry()     # B-742: borra el tamaño en caché del grupo y de su zona de botones

    @staticmethod
    def _estilo_boton(b, con_texto):
        # El ancho lo fija el renglón más largo: el sizeHint de QToolButton con texto bajo el ícono sale mucho más
        # ancho que el texto (medido: 77 px para «Extruir», que ocupa 33) y la cinta no entraba en 1586 px.
        if con_texto:
            renglones = b.text().split("\n")
            b.setFixedWidth(max(ANCHO_SOLO_ICONO + 10, max(b.fontMetrics().horizontalAdvance(r) for r in renglones) + 14))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        else:
            b.setFixedWidth(ANCHO_SOLO_ICONO)
            b.setToolButtonStyle(Qt.ToolButtonIconOnly)

    def pestana_actual(self):
        todas = [n for n, _ in PESTANAS] + [n for n, _ in CONTEXTUALES]
        return todas[self.pila.currentIndex()]

    def mostrar_contextual(self, nombre):
        b = self.contextuales[nombre]
        b.show()
        self._ajustar_pestanas()
        b.click()

    def ocultar_contextual(self, nombre):
        b = self.contextuales[nombre]
        if b.isChecked():
            self.pestanas[0].click()
        b.hide()
        self._ajustar_pestanas()
