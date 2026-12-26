# -*- coding: utf-8 -*-
"""
Barra de Boceto (B-2340), abajo al centro del visor: las 13 restricciones o, con una herramienta que tiene variantes
(rectángulo, círculo, arco…), esas variantes. Encima, una solapa con el nombre que la esconde o la muestra (se recuerda).
Cada botón dispara la MISMA acción de la cinta y los atajos (`ModoBoceto.acciones`); acá solo se dibuja.
La ubica `AreaVisor` (`superposiciones.py`), que le dice cuánto ancho tiene: si no entra, se achica sola y después pasa
a dos filas, sin perder nunca los nombres.
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QSizePolicy, QToolButton

# Las 13, en este orden: la clave de acción y el nombre corto que entra bajo el ícono.
RESTRICCIONES = [
    ("sk_autorestringir", "Automática"), ("sk_r_horizontal_vertical", "Horiz./Vert."),
    ("sk_r_coincidente", "Coincidente"), ("sk_r_tangente", "Tangente"), ("sk_r_igual", "Igual"),
    ("sk_r_paralela", "Paralela"), ("sk_r_perpendicular", "Perpendicular"), ("sk_r_fijo", "Fijar"),
    ("sk_r_punto_medio", "Punto medio"), ("sk_r_concentrica", "Concéntrica"), ("sk_r_colineal", "Colineal"),
    ("sk_r_simetria", "Simetría"), ("sk_r_curvatura", "Curvatura")]
NOMBRES_FAMILIA = {"rectangulo": "Rectángulo", "circulo": "Círculo", "arco": "Arco", "poligono": "Polígono",
                   "ranura": "Ranura", "spline": "Spline", "chaflan": "Chaflán", "proyectar": "Proyectar"}
ROTULOS_CORTOS = {"circulo": "Centro"}              # «Centro y diámetro» (el nombre de la tarjeta) no entra en un botón
# tamaño de Preferencias → píxeles del ícono (la letra de cada tamaño la pone la hoja de estilos, `temas_qss.py`)
TAMANOS = {"grande": 26, "mediana": 22, "chica": 18}


class BarraBoceto(QFrame):
    """La tarjeta de botones y su solapa (dos hijos del visor: la solapa sola no tapa el dibujo a los costados)."""

    def __init__(self, acciones, familias, prefs, parent):
        """`familias`: {familia: [(herramienta, rótulo), ...]}, el catálogo de variantes de `modo_boceto`."""
        super().__init__(parent)
        self.setObjectName("barra_boceto")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.acciones, self.familias, self.prefs = acciones, familias, prefs
        self.solapa = QToolButton(parent, objectName="solapa_boceto")
        self.solapa.setFocusPolicy(Qt.TabFocus)
        self.solapa.clicked.connect(self.alternar)
        self.rejilla = QGridLayout(self)
        self.rejilla.setContentsMargins(6, 3, 6, 3)
        self.rejilla.setSpacing(2)
        self.botones = []                   # [(botón, clave)] de lo que se muestra ahora
        self._hechos = {}                   # items → botones ya armados: cambiar de herramienta solo muestra y esconde
        self.titulo = "Restricciones"
        self._items = None
        self._armado = None                 # (tamaño, filas, items) de la rejilla puesta
        for a in acciones.values():
            a.changed.connect(self._reflejar)

    # ------------------------------------------------------------ contenido
    def poner(self, herramienta, hay_seleccion=False):
        """Variantes de la herramienta en la mano; con algo elegido, una restricción o sin variantes, las 13."""
        familia = next((f for f, tipos in self.familias.items() if any(h == herramienta for h, _ in tipos)), None)
        if familia is None or hay_seleccion:
            titulo, items = "Restricciones", RESTRICCIONES
        else:
            titulo = NOMBRES_FAMILIA.get(familia, familia.capitalize())
            items = [(f"sk_{h}", ROTULOS_CORTOS.get(h, rotulo)) for h, rotulo in self.familias[familia]]
        items = [(c, r) for c, r in items if c in self.acciones]
        if items == self._items:
            return False
        self._items, self.titulo = items, titulo
        for b, _ in self.botones:
            b.hide()
        self.botones = self._hechos.get(tuple(items)) or self._armar(items)
        self._hechos[tuple(items)] = self.botones
        self._armado = None
        self._reflejar()
        return True

    def _armar(self, items):
        botones = []
        for clave, rotulo in items:
            b = QToolButton(self)
            b.setText(rotulo)
            b.setAccessibleName(rotulo)
            b.setIcon(self.acciones[clave].icon())
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setCheckable(self.acciones[clave].isCheckable())
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)     # en dos filas, centrado en su celda
            b.setFocusPolicy(Qt.TabFocus)           # el clic no le saca el foco al dibujo; con Tab se llega igual
            b.clicked.connect(lambda _=False, c=clave: self._clic(c))
            b.hide()
            botones.append((b, clave))
        return botones

    def _clic(self, clave):
        self.acciones[clave].trigger()
        self._reflejar()                    # un botón marcable se marca solo al hacer clic: manda la acción

    def _reflejar(self):
        for b, clave in self.botones:
            a = self.acciones[clave]
            b.setEnabled(a.isEnabled())
            b.setChecked(a.isChecked())
            b.setToolTip(a.toolTip())

    # ------------------------------------------------------------ abrir y cerrar
    @property
    def abierta(self):
        return bool(self.prefs["boceto/barra_abierta"])

    def alternar(self):
        self.prefs["boceto/barra_abierta"] = not self.abierta
        area = self.parentWidget()
        if area is not None:
            area.reubicar()

    # ------------------------------------------------------------ tamaño
    def _vestir(self, tamano):
        px = TAMANOS[tamano]
        for b, _ in self.botones:
            if b.property("tamano") != tamano:
                b.setProperty("tamano", tamano)
                b.style().unpolish(b)
                b.style().polish(b)
            b.setIconSize(QSize(px, px))
            b.ensurePolished()

    def _ancho_de(self, filas):
        """Ancho que piden los botones repartidos en `filas` filas."""
        por_fila = -(-len(self.botones) // filas)
        margen = self.rejilla.contentsMargins()
        anchos = [b.sizeHint().width() for b, _ in self.botones]
        columnas = [max(anchos[i::por_fila]) for i in range(min(por_fila, len(anchos)))]
        return sum(columnas) + self.rejilla.spacing() * (len(columnas) - 1) + margen.left() + margen.right() + 2

    def acomodar(self, disponible):
        """Arma la rejilla para `disponible` px: el tamaño elegido; si no entra, más chico; después, dos filas."""
        elegido = self.prefs["boceto/barra_tamano"]
        orden = list(TAMANOS)[list(TAMANOS).index(elegido):] if elegido in TAMANOS else ["mediana", "chica"]
        pruebas = [(t, 1) for t in orden] + [(t, 2) for t in orden] + [(orden[-1], 3), (orden[-1], 4)]
        for tamano, filas in pruebas:
            self._vestir(tamano)
            if self._ancho_de(filas) <= disponible:
                break
        clave = (tamano, filas)
        if clave != self._armado:
            self._armado = clave
            while self.rejilla.count():
                self.rejilla.takeAt(0)
            por_fila = -(-len(self.botones) // filas)
            for i, (b, _) in enumerate(self.botones):
                self.rejilla.addWidget(b, i // por_fila, i % por_fila)
                b.show()
        self.rejilla.activate()
        self.resize(self.rejilla.totalSizeHint())
        return self.size()

    def rotular_solapa(self):
        flecha = "▼" if self.abierta else "▲"
        self.solapa.setText(f"{self.titulo} {flecha}")
        self.solapa.setToolTip(f"<b>{self.titulo}</b><br>{'Esconder' if self.abierta else 'Mostrar'} la barra.")
        self.solapa.adjustSize()
        self.solapa.resize(max(170, self.solapa.width()), max(22, self.solapa.sizeHint().height()))

    def quitar(self):
        for a in self.acciones.values():
            a.changed.disconnect(self._reflejar)
        for w in (self.solapa, self):
            w.hide()
            w.deleteLater()
