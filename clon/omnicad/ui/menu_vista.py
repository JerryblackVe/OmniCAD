# -*- coding: utf-8 -*-
"""
P-645: los tres botones al lado del cubo de vistas. «Ver adentro» (análisis de sección), «Separar» (las piezas se
alejan) y «Solo esto» (aislar), cada uno con su tarjetita debajo. Los tres cambian SOLO la vista: no tocan el documento,
el historial, el archivo ni «cambios sin guardar». Se prende uno por vez; Esc, «Salir» u otro clic lo apagan, y
cualquier cambio de la pieza, del archivo o un comando también.
"""
from contextlib import contextmanager

import numpy as np
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSlider, QToolButton, QVBoxLayout

from ..nucleo.animacion import separar_piezas
from ..timeline.analisis_vista import pivote_seccion

# (modo, clave de la acción, nombre, globo)
BOTONES = (("adentro", "ver_adentro", "Ver adentro", "Corta la vista para mirar el interior. No cambia tu pieza."),
           ("separar", "separar_vista", "Separar", "Aleja las piezas entre sí para ver cómo encajan. No cambia tu pieza."),
           ("solo", "solo_esto", "Solo esto", "Muestra solo las piezas elegidas y esconde el resto. No cambia tu pieza."))
PLANOS = (("XZ", "De frente"), ("YZ", "De costado"), ("XY", "Desde arriba"))


class MenuVista:
    """El estado y los dos paneles flotantes (hijos del área del visor, que los acomoda en `reubicar`)."""

    def __init__(self, ventana):
        self.v = ventana
        self.modo = None                 # None, "adentro", "separar" o "solo"
        self.plano = "XZ"
        self.escondidos = frozenset()    # «Solo esto»: solo en la vista (lo que oculta la persona va aparte)
        self._corridas = {}              # «Separar»: id de cuerpo → corrimiento en mm con la barra al final
        self._firma = None
        self._extras_cortados = False
        area = ventana.area
        self.barra = QFrame(area, objectName="menu_vista")
        fila = QHBoxLayout(self.barra)
        fila.setContentsMargins(6, 6, 6, 6)
        fila.setSpacing(4)
        for _modo, clave, _nombre, _globo in BOTONES:
            b = QToolButton(self.barra)
            b.setDefaultAction(ventana.acciones[clave])
            b.setIconSize(QSize(28, 28))
            b.setFocusPolicy(Qt.NoFocus)          # el foco queda en el visor: Esc sigue saliendo
            fila.addWidget(b)
        self.tarjeta = QFrame(area, objectName="tarjeta_vista")
        col = QVBoxLayout(self.tarjeta)
        col.setContentsMargins(12, 10, 12, 10)
        col.setSpacing(8)
        self.opciones = QFrame(self.tarjeta)
        planos = QHBoxLayout(self.opciones)
        planos.setContentsMargins(0, 0, 0, 0)
        planos.setSpacing(6)
        self.chips = {}
        for ref, texto in PLANOS:
            c = QPushButton(texto, objectName="chip_vista", checkable=True, focusPolicy=Qt.NoFocus)
            c.clicked.connect(lambda _=False, r=ref: self.cortar_desde(r))
            planos.addWidget(c)
            self.chips[ref] = c
        self.separacion = QFrame(self.tarjeta)
        sep = QHBoxLayout(self.separacion)
        sep.setContentsMargins(0, 0, 0, 0)
        sep.setSpacing(6)
        self.cuanto = QSlider(Qt.Horizontal, minimum=0, maximum=100, value=100, focusPolicy=Qt.NoFocus,
                              accessibleName="Cuánto se separan las piezas")
        self.cuanto.valueChanged.connect(lambda _v: self._correr())
        for w in (QLabel("Juntas"), self.cuanto, QLabel("Separadas")):
            sep.addWidget(w)
        self.texto = QLabel()
        pie = QHBoxLayout()
        pie.setSpacing(4)
        for texto, nombre in (("No cambia tu pieza ·", "pista_vista"), ("Esc", "tecla_vista"), ("para salir", "pista_vista")):
            pie.addWidget(QLabel(texto, objectName=nombre), 0, Qt.AlignVCenter)
        pie.addStretch(1)
        salir = QPushButton("Salir", objectName="salir_vista", focusPolicy=Qt.NoFocus)
        salir.clicked.connect(lambda _=False: self.salir())
        pie.addSpacing(8)
        pie.addWidget(salir)
        for w in (self.opciones, self.separacion, self.texto):
            col.addWidget(w)
        col.addLayout(pie)
        self.barra.hide()
        self.tarjeta.hide()

    # ------------------------------------------------------------ qué se puede
    def _a_la_vista(self):
        return [m["id"] for m in self.v.visor._mallas]

    def elegidas(self):
        """Ids de las piezas con algo elegido (la pieza, una cara o una arista)."""
        ids = (h.get("cuerpo") or (h.get("ref") or {}).get("cuerpo") for h in self.v.seleccion)
        return set(ids) & set(self.v.doc.estado_final.cuerpos)

    def motivo(self, modo):
        """Por qué el botón está gris, o "" si se puede."""
        if self.v.panel is not None:
            return "terminá o cancelá el comando primero"
        if modo == self.modo:
            return ""
        visibles = self._a_la_vista()
        if not visibles and not self.escondidos:
            return "todavía no hay piezas a la vista"
        if modo == "separar":
            if self.v.visor.arrastre is not None and self.v.visor.arrastre.mostrado:
                return "capturá o revertí la posición primero"
            if len(visibles) + len(self.escondidos) < 2:
                return "hay una sola pieza"
        if modo == "solo" and not self.elegidas():
            return "elegí una pieza primero"
        return ""

    # ------------------------------------------------------------ prender y apagar
    def poner(self, modo):
        """Prende `modo` (apagando el que hubiera) o apaga todo con None. No hace nada si el botón está gris."""
        if modo == self.modo:
            return
        elegidas = self.elegidas()
        if modo is not None and (self.motivo(modo) or modo == "solo" and not elegidas):
            self.actualizar()
            return
        self._apagar()
        if modo == "solo":
            self.v._seleccionar([])                   # las piezas se ven como son, sin el resalte de la selección
        self.modo = modo
        if modo is not None:
            self._firma = self._leer_firma()
        if modo == "solo":
            self.escondidos = frozenset(set(self.v.doc.estado_final.cuerpos) - elegidas)
            n = len(elegidas)
            self.texto.setText("Se ve solo la pieza elegida." if n == 1 else f"Se ven solo las {n} piezas elegidas.")
        elif modo == "separar":
            self.cuanto.blockSignals(True)
            self.cuanto.setValue(100)
            self.cuanto.blockSignals(False)
        self._redibujar()

    def salir(self):
        self.poner(None)

    def cortar_desde(self, plano):
        self.plano = plano
        self._redibujar()

    def _apagar(self):
        self.modo, self.escondidos = None, frozenset()
        if self._corridas:
            self._corridas = {}
            for visor in self.v.area.visores:
                visor.transformaciones, visor.separado = {}, False
                visor.update()

    def _redibujar(self):
        v = self.v
        v._refrescar_visibilidad()
        v._seleccionar(v.seleccion, nueva=False)      # el resalte, donde se ve la pieza (y los botones al día)

    @contextmanager
    def sin_vista(self):
        """La pieza entera y en su lugar mientras se saca la miniatura que va dentro del archivo."""
        modo, cuanto = self.modo, self.cuanto.value()
        if modo is None:
            yield
            return
        escondidos, corridas = self.escondidos, self._corridas
        self._apagar()
        self._redibujar()
        try:
            yield
        finally:
            self.modo, self.escondidos, self._corridas = modo, escondidos, corridas     # sin recalcular
            self.cuanto.blockSignals(True)
            self.cuanto.setValue(cuanto)
            self.cuanto.blockSignals(False)
            self._redibujar()

    # ------------------------------------------------------------ enganches con la ventana
    def _leer_firma(self):
        d = self.v.doc
        cuerpos = d.estado_final.cuerpos
        self._formas_vistas = [x.forma for x in cuerpos.values()]      # vivas: un `id` no se recicla mientras tanto
        return d, d.marcador, tuple((c, id(x.forma)) for c, x in cuerpos.items())

    def revisar(self):
        """Antes de rehacer la vista: si cambió el archivo o la pieza (deshacer, un agente), se apaga."""
        if self.modo is not None and self._leer_firma() != self._firma:
            self._apagar()

    def analisis(self):
        """El corte de «Ver adentro», como un análisis de sección que no se guarda."""
        if self.modo != "adentro":
            return []
        v = self.v
        estado = v._estado_visible()
        p = {"plano": {"tipo": "plano", "id": self.plano}, "cuerpos": [], "color_modo": "personalizado", "rayado": True}
        p["pivote"] = [float(x) for x in pivote_seccion(p, estado, v.propiedades_analisis(estado))]
        return [("Ver adentro", {"tipo": "seccion", "params": p, "visible": True})]

    def pintar(self):
        """Después de rehacer la vista: el corte en las otras vistas (4 vistas) y las piezas corridas."""
        principal, extras = self.v.visor, self.v.area.visores[1:]
        if self.modo == "adentro" or self._extras_cortados:
            self._extras_cortados = self.modo == "adentro"
            for x in extras:
                x.cortes, x.cortes_de = (list(principal.cortes), list(principal.cortes_de)) if self._extras_cortados else ([], [])
                x.set_capa("analisis", principal._capas.get("analisis") if self._extras_cortados else None)
        if self.modo == "separar":
            visibles = principal._mallas
            if set(self._corridas) != {m["id"] for m in visibles}:
                mallas = [(m["v"], np.arange(len(m["v"])).reshape(-1, 3)) for m in visibles]
                self._corridas = dict(zip((m["id"] for m in visibles), separar_piezas(mallas), strict=True))
            self._correr()

    def _corrimiento(self, cid):
        return self._corridas[cid] * (self.cuanto.value() / 100)

    def _correr(self):
        if self.modo != "separar":
            return
        matrices = {}
        for cid in self._corridas:
            matrices[cid] = m = np.eye(4)
            m[:3, 3] = self._corrimiento(cid)
        for visor in self.v.area.visores:
            visor.transformaciones, visor.separado = matrices, True
            visor.update()
        if self.v.seleccion:
            self.v.visor.set_capa("preseleccion", [p for h in self.v.seleccion for p in self.dibujo(h)])

    def dibujo(self, hit):
        """El resalte de `hit`, corrido junto con su pieza."""
        cid = hit.get("cuerpo") or (hit.get("ref") or {}).get("cuerpo")
        prims = hit.get("dibujo") or []
        if cid not in self._corridas:
            return prims
        d = self._corrimiento(cid).astype(np.float32)
        if hit.get("tipo") == "cuerpo":
            return [("tris", self.v.visor.triangulos_cuerpo(cid) + d, None, 0.35)]
        return [(t, np.asarray(p, np.float32) + d, *resto) for t, p, *resto in prims]

    # ------------------------------------------------------------ lugar en la pantalla
    def actualizar(self):
        """Gris con su motivo en 1 renglón y el botón del modo, hundido."""
        for modo, clave, nombre, globo in BOTONES:
            a, motivo = self.v.acciones[clave], self.motivo(modo)
            a.setEnabled(not motivo)
            a.setChecked(modo == self.modo)
            a.setToolTip(f"No disponible: {motivo}" if motivo else f"<b>{nombre}</b><br>{globo}")

    def ubicar(self, g):
        """A la izquierda del cubo; sin lugar, sin nombres. En un boceto o eligiendo su plano no se muestra."""
        v = self.v
        area = v.area
        oculto = area.paleta is not None or v.modo_boceto.activo or v._eleccion is not None or v._limpia is not None
        if oculto and self.modo is not None:
            self._apagar()
            v._refrescar_visibilidad()
        self.barra.setVisible(not oculto)
        self.tarjeta.setVisible(not oculto and self.modo is not None)
        if oculto:
            return
        self.actualizar()
        cubo = area.viewcube.geometry()
        borde = max([g.left()] + [w.geometry().right() for w in area.arriba_izq if not w.isHidden()]) + 8
        derecha = cubo.left() - 6
        for estilo in (Qt.ToolButtonTextUnderIcon, Qt.ToolButtonIconOnly):
            for b in self.barra.findChildren(QToolButton):
                if b.toolButtonStyle() != estilo:
                    b.setToolButtonStyle(estilo)
            self.barra.layout().activate()
            self.barra.resize(self.barra.sizeHint())
            if derecha - self.barra.width() >= borde:
                break
        self.barra.move(derecha - self.barra.width(), cubo.top() + 4)
        self.barra.raise_()
        if self.modo is None:
            return
        self.opciones.setVisible(self.modo == "adentro")
        self.separacion.setVisible(self.modo == "separar")
        self.texto.setVisible(self.modo == "solo")
        for ref, chip in self.chips.items():
            chip.setChecked(ref == self.plano)
        self.tarjeta.layout().activate()
        self.tarjeta.resize(self.tarjeta.sizeHint())
        x = max(g.left() + 4, derecha - self.tarjeta.width())
        y = self.barra.geometry().bottom() + 8
        for w in area.arriba_izq:                # ventana angosta: la tarjeta pasa debajo del cubo antes que taparlo
            if not w.isHidden() and w.geometry().intersects(self.tarjeta.rect().translated(x, y)):
                x, y = max(g.left() + 4, g.right() - self.tarjeta.width() - 10), cubo.bottom() + 8
        self.tarjeta.move(x, y)
        self.tarjeta.raise_()

    def despejar(self, tarjetas):
        """Nunca encima de una tarjeta de comando (una que subió por falta de alto, o movida por la persona)."""
        for w in (self.barra, self.tarjeta):
            if not w.isHidden() and any(t is not None and not t.isHidden() and t.geometry().intersects(w.geometry())
                                        for t in tarjetas):
                w.hide()
