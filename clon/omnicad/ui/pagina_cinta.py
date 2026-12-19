# -*- coding: utf-8 -*-
"""Preferencias › Cinta (P-164): elegir qué botones grandes lleva cada sección de la cinta y en qué orden, arrastrando
con el mouse; la sección «FAVORITAS» de la pestaña SÓLIDO se llena soltando herramientas de la lista (como «Pin to
toolbar» de Fusion). Guarda la preferencia `cinta/personal` (ver `api/cinta_personal.py`), la misma que escriben las
herramientas `set_ribbon_section` / `reset_ribbon`.
"""
from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from ..api import cinta_personal as cp
from . import temas


class _Tira(QListWidget):
    """Los botones de la sección, en fila: se reordenan arrastrando y aceptan herramientas soltadas desde la lista."""
    cambio = Signal()
    soltada = Signal(str, int)        # clave de la herramienta soltada y la posición donde cayó

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("tira_cinta")
        self.setFlow(QListWidget.LeftToRight)
        self.setWrapping(False)
        self.setViewMode(QListWidget.IconMode)
        self.setMovement(QListWidget.Snap)
        self.setIconSize(QSize(32, 32))
        self.setGridSize(QSize(92, 66))
        self.setFixedHeight(92)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setDragDropMode(QListWidget.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setAcceptDrops(True)
        self.setSelectionMode(QListWidget.SingleSelection)

    def dragMoveEvent(self, e):
        super().dragMoveEvent(e)
        if e.source() is self:      # B-1105: sobre otro botón Qt lo rechaza, y es justo donde se suelta
            e.accept()

    def dropEvent(self, e):
        origen = e.source()
        if origen is self:
            # B-1105: en modo ícono Qt solo corre el dibujo del botón, no su lugar en la lista; se mueve acá.
            desde, x = self.currentRow(), e.position().x()
            hasta = sum(self.visualItemRect(self.item(i)).center().x() < x for i in range(self.count()))
            hasta -= hasta > desde
            e.setDropAction(Qt.CopyAction)      # con Move, el arrastre borraría el botón que se acaba de mover
            e.accept()
            if desde >= 0 and hasta != desde:
                self.insertItem(hasta, self.takeItem(desde))
                self.setCurrentRow(hasta)
                self.cambio.emit()
            return
        if origen is not None and origen is not self and origen.objectName() == "herramientas_cinta":
            for it in origen.selectedItems():
                fila = self.indexAt(e.position().toPoint()).row()
                self.soltada.emit(it.data(Qt.UserRole), fila if fila >= 0 else self.count())
            e.setDropAction(Qt.CopyAction)
            e.accept()
            return
        super().dropEvent(e)
        self.cambio.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.currentRow() >= 0:
            self.takeItem(self.currentRow())
            self.cambio.emit()
            return
        super().keyPressEvent(e)


_NOMBRES_CONTEXTO = {"cara_plana": "Una cara plana", "cara": "Una cara", "arista": "Una arista", "perfil": "Un perfil",
                     "cuerpo": "Un cuerpo"}


class CatalogoCinta:
    """El control de `cinta/catalogo` (P-394): la casilla de cada herramienta de la lista (marcada = se ve) y, con clic
    derecho, al elegir qué se la sugiere."""

    def __init__(self, pagina):
        self._pagina, self.datos = pagina, {}

    def value(self):
        return cp.a_texto(self.datos)

    def setValue(self, texto):
        self.datos = cp.leer_catalogo(texto)
        self.mostrar()

    def mostrar(self):
        lista, fuera = self._pagina.lista, cp.ocultas(self.datos)
        with QSignalBlocker(lista):
            for i in range(lista.count()):
                it = lista.item(i)
                if it.data(Qt.UserRole) not in cp.NO_OCULTABLES:      # sin casilla: se ven siempre
                    it.setCheckState(Qt.Unchecked if it.data(Qt.UserRole) in fuera else Qt.Checked)

    def poner(self, clave, dato, valor):
        """Anota `dato` («visible» o «contextos») de la herramienta; `valor` None lo devuelve a fábrica."""
        propio = {k: v for k, v in self.datos.get(clave, {}).items() if k != dato}
        if valor is not None:
            propio[dato] = valor
        self.datos = {**self.datos, clave: propio}
        if not propio:
            del self.datos[clave]
        self._pagina.cambiado.emit()


class PaginaCinta(QWidget):
    """Controla `cinta/personal`: `value()` es el JSON de lo que difiere de fábrica."""
    cambiado = Signal()

    def __init__(self, acciones=None, parent=None):
        super().__init__(parent)
        self._acciones = acciones or {}
        self._efectivo = cp.efectivas({})
        self.seccion = QComboBox(objectName="seccion_cinta")
        for s in cp.SECCIONES:
            pestana, grupo = s.split("/")
            self.seccion.addItem(f"{pestana} › {grupo}", s)
        self.tira = _Tira()
        self.cuenta = QLabel(objectName="cuenta_cinta")
        self.aviso = QLabel(wordWrap=True, objectName="aviso_cinta")
        temas.poner_rol(self.aviso, "tenue")
        self.aviso.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.b_quitar = QPushButton("Quitar")
        self.b_fabrica = QPushButton("Volver al de fábrica")
        self.b_restaurar = QPushButton("Restaurar toda la cinta")
        self.buscar = QLineEdit(placeholderText="Buscar una herramienta…", clearButtonEnabled=True)
        self.lista = QListWidget(objectName="herramientas_cinta")
        self.lista.setDragEnabled(True)
        self.lista.setDragDropMode(QListWidget.DragOnly)
        self.lista.setIconSize(QSize(24, 24))
        self.lista.setFixedHeight(180)
        self.lista.setContextMenuPolicy(Qt.CustomContextMenu)
        for clave in sorted(cp.COMANDOS.keys() - cp.OCULTOS_DE_FABRICA, key=lambda c: cp.titulo(c).lower()):
            it = QListWidgetItem(self._icono(clave), cp.titulo(clave).rstrip("…"))
            it.setData(Qt.UserRole, clave)
            if clave in cp.NO_OCULTABLES:
                it.setFlags(it.flags() & ~Qt.ItemIsUserCheckable)
            self.lista.addItem(it)
        self.catalogo = CatalogoCinta(self)
        self.catalogo.mostrar()
        fila = QHBoxLayout()
        for w in (QLabel("Sección:"), self.seccion):
            fila.addWidget(w)
        fila.addStretch(1)
        fila.addWidget(self.cuenta)
        acciones_fila = QHBoxLayout()
        acciones_fila.addWidget(self.b_quitar)
        acciones_fila.addWidget(self.b_fabrica)
        acciones_fila.addStretch(1)
        acciones_fila.addWidget(self.b_restaurar)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addLayout(fila)
        v.addWidget(self.tira)
        v.addLayout(acciones_fila)
        v.addWidget(self.aviso)
        v.addWidget(QLabel("Herramientas (✓ se ve; arrastrala arriba; clic derecho: sugerirla):"))
        v.addWidget(self.buscar)
        v.addWidget(self.lista)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.seccion.currentIndexChanged.connect(self._mostrar)
        self.tira.cambio.connect(self._de_la_tira)
        self.tira.soltada.connect(self._agregar)
        self.lista.itemDoubleClicked.connect(lambda it: self._agregar(it.data(Qt.UserRole), None))
        self.buscar.textChanged.connect(self._filtrar)
        self.b_quitar.clicked.connect(self._quitar)
        self.b_fabrica.clicked.connect(self._fabrica)
        self.b_restaurar.clicked.connect(self._restaurar)
        self.lista.itemChanged.connect(
            lambda it: self.catalogo.poner(it.data(Qt.UserRole), "visible",
                                           None if it.checkState() == Qt.Checked else False))
        self.lista.customContextMenuRequested.connect(self._menu_contextos)
        self._mostrar()

    # --- el control, para Preferencias
    def value(self):
        return cp.a_texto(cp.diferencias(self._efectivo))

    def setValue(self, texto):
        self._efectivo = cp.efectivas(cp.leer(texto))
        self._mostrar()

    def valido(self):
        return True

    # --- interno
    def _icono(self, clave):
        a = self._acciones.get(clave)
        if a is not None and not a.icon().isNull():
            return a.icon()
        hueco = QPixmap(24, 24)         # B-1298: sin ícono, el hueco transparente alinea el texto con el resto de la columna
        hueco.fill(Qt.transparent)
        return QIcon(hueco)

    def _actual(self):
        return self.seccion.currentData()

    def _mostrar(self, *_):
        with QSignalBlocker(self.tira):
            self.tira.clear()
            for clave in self._efectivo[self._actual()]:
                accion = self._acciones.get(clave)          # un plugin activo trae su título en la acción
                titulo = (accion and accion.property("titulo")) or cp.titulo(clave)
                it = QListWidgetItem(self._icono(clave), titulo.rstrip("…"))
                it.setData(Qt.UserRole, clave)
                it.setToolTip(titulo)
                self.tira.addItem(it)
        self._contar()

    def _contar(self, aviso=""):
        n = len(self._efectivo[self._actual()])
        self.cuenta.setText(f"{n} de {cp.maximo(self._actual())} botones")
        self.aviso.setText(aviso or ("Arrastrá para cambiar el orden. Suprimir quita el elegido."
                                     if n else "Sin botones: soltá aquí una herramienta de la lista."))
        self.b_fabrica.setEnabled(self._efectivo[self._actual()] != cp.SECCIONES[self._actual()])

    def _de_la_tira(self):
        self._efectivo[self._actual()] = [self.tira.item(i).data(Qt.UserRole) for i in range(self.tira.count())]
        self._contar()
        self.cambiado.emit()

    def _agregar(self, clave, posicion):
        actual = self._efectivo[self._actual()]
        if clave in actual:
            self._contar("Esa herramienta ya está en la sección.")
            return
        if len(actual) >= cp.maximo(self._actual()):
            self._contar(f"La sección ya tiene {cp.maximo(self._actual())} botones: quitá uno antes.")
            return
        actual.insert(len(actual) if posicion is None else posicion, clave)
        self._mostrar()
        self.cambiado.emit()

    def _quitar(self):
        if self.tira.currentRow() >= 0:
            self.tira.takeItem(self.tira.currentRow())
            self._de_la_tira()

    def _fabrica(self):
        self._efectivo[self._actual()] = list(cp.SECCIONES[self._actual()])
        self._mostrar()
        self.cambiado.emit()

    def _restaurar(self):
        """Secciones, ocultas y sugerencias como vienen de fábrica (Cancelar lo deshace)."""
        self._efectivo = cp.efectivas({})
        self.catalogo.datos = {}
        self.catalogo.mostrar()
        self._mostrar()
        self.cambiado.emit()

    def menu_de(self, clave):
        """«Sugerir al elegir…»: una casilla por contexto."""
        menu = QMenu(self)
        menu.addSection("Sugerirla al elegir")
        actuales = cp.contextos_de(clave, self.catalogo.datos)
        for contexto in cp.CONTEXTOS:
            a = menu.addAction(_NOMBRES_CONTEXTO[contexto])
            a.setCheckable(True)
            a.setChecked(contexto in actuales)
            a.toggled.connect(lambda si, c=contexto: self._sugerir(clave, c, si))
        return menu

    def _sugerir(self, clave, contexto, si):
        actuales = set(cp.contextos_de(clave, self.catalogo.datos)) ^ {contexto}
        self.catalogo.poner(clave, "contextos", [c for c in cp.CONTEXTOS if c in actuales])

    def _menu_contextos(self, punto):
        it = self.lista.itemAt(punto)
        if it is not None:
            self.menu_de(it.data(Qt.UserRole)).exec(self.lista.viewport().mapToGlobal(punto))

    def _filtrar(self, texto):
        t = texto.strip().lower()
        for i in range(self.lista.count()):
            it = self.lista.item(i)
            it.setHidden(bool(t) and t not in it.text().lower() and t not in it.data(Qt.UserRole).lower())
