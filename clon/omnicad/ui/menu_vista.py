# -*- coding: utf-8 -*-
"""
P-645: los tres botones al lado del cubo de vistas. «Ver adentro» (análisis de sección), «Separar» (las piezas se
alejan) y «Solo esto» (aislar), cada uno con su tarjetita debajo. Los tres cambian SOLO la vista: no tocan el documento,
el historial, el archivo ni «cambios sin guardar». Se prende uno por vez; Esc, «Salir» u otro clic lo apagan, y
cualquier cambio de la pieza, del archivo o un comando también.
"""
import time
from contextlib import contextmanager
from types import SimpleNamespace

import numpy as np
from PySide6.QtCore import QPoint, QSize, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QToolButton, QVBoxLayout

from ..nucleo.animacion import separar_piezas
from ..timeline import entidades as ent
from ..timeline.analisis_vista import caja_seccion
from ..timeline.parametros import LONGITUD
from .campo_expresion import evaluador
from .campo_medida import en_pantalla, en_unidad
from .comando import ContextoComando
from .manipuladores import (
    APUNTA_A_CAMARA,
    Flecha,
    GestorManipuladores,
    _empezar_en_pantalla,
    dir_visible,
    fraccion_visible,
)

# (modo, clave de la acción, nombre, globo)
BOTONES = (("adentro", "ver_adentro", "Ver adentro", "Corta la vista para mirar el interior. No cambia tu pieza."),
           ("separar", "separar_vista", "Separar", "Aleja las piezas entre sí para ver cómo encajan. No cambia tu pieza."),
           ("solo", "solo_esto", "Solo esto", "Muestra solo las piezas elegidas y esconde el resto. No cambia tu pieza."))
PLANOS = (("XZ", "De frente"), ("YZ", "De costado"), ("XY", "Desde arriba"))


TAPA_LENTA_S = 0.04      # si la cara del corte tarda más, al correrlo se ve solo el corte y la cara llega al frenar


class _FlechaFija(Flecha):
    """P-653: quieta sobre la pieza al girar la vista. Las de los comandos se inclinan hacia un costado cuando apuntan a
    la cámara, y un corte se mira casi siempre de frente: parecía que la flecha daba vueltas sola."""
    inclinable = False

    def empezar(self, g, pos, sub):
        if fraccion_visible(g.visor, self.direccion) >= APUNTA_A_CAMARA:
            return super().empezar(g, pos, sub)
        base = self.puntos(g)[0]                    # de frente se la ve de punta: sigue al mouse por la pantalla
        est = _empezar_en_pantalla(g, pos, base, dir_visible(g.visor, self.direccion, base))
        return None if est is None else {**est, "v0": g.valor(self.clave), "signo": 1.0}


class _FlechaCorte(GestorManipuladores):
    """La flecha que corre el corte. No se queda con el teclado al soltarla: los atajos de la vista siguen andando."""

    def enfocar_caja(self, forzar=False):
        if forzar:                       # se tecleó un número
            super().enfocar_caja(True)


class _PanelCorte:
    """Lo mínimo de un panel de comando que pide `GestorManipuladores`, sobre «Ver adentro»."""

    def __init__(self, menu):
        self.menu, self.visor, self.comando = menu, menu.v.visor, self
        self.ctx = ContextoComando(menu.v.doc)
        self.campos = [SimpleNamespace(clave="corrido", tipo=LONGITUD)]

    CLAVE = "ver_adentro"

    def manipuladores(self, _ctx, _valores):
        t = self.menu.tramo
        return [_FlechaFija("corrido", t.inicio, t.normal, minimo=t.minimo, maximo=t.maximo,
                            estricto=False)] if t else []

    @property
    def valores(self):
        return {"corrido": self.menu.texto_corrido()}

    def set_valor(self, _clave, texto):
        self.menu.correr_corte(float(self.ctx.evaluar(str(texto), LONGITUD)))

    def avisar_choque(self):
        """Al soltar un asa el gestor lo llama (P-460); acá no hay cuerpos que chocar."""

    def cancelar(self):
        self.menu.salir()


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
        self.tramo = None                # «Ver adentro»: por dónde se corre el corte (inicio, normal, largo y topes)
        self.corrido = None              # mm desde el inicio de la pieza; None = al medio
        self.invertido = False           # se ve la otra mitad
        self.asa = None                  # la flecha, solo con «Ver adentro» prendido
        self._costo_tapa = 0.0           # s que tardó el último corte
        self._tapa = QTimer(ventana, singleShot=True, interval=120)
        self._tapa.timeout.connect(self._cortar)
        area = ventana.area
        self.barra = QFrame(area, objectName="menu_cubo")
        fila = QHBoxLayout(self.barra)
        fila.setContentsMargins(6, 6, 6, 6)
        fila.setSpacing(4)
        for _modo, clave, _nombre, _globo in BOTONES:
            b = QToolButton(self.barra)
            b.setDefaultAction(ventana.acciones[clave])
            b.setIconSize(QSize(28, 28))
            b.setFocusPolicy(Qt.NoFocus)          # el foco queda en el visor: Esc sigue saliendo
            fila.addWidget(b)
        self.solapa = QToolButton(area, objectName="solapa_boceto")     # P-659: la misma que la de la barra «Vista»
        self.solapa.setFocusPolicy(Qt.TabFocus)
        self.solapa.clicked.connect(self.alternar)
        self.tarjeta = QFrame(area, objectName="tarjeta_cubo")
        col = QVBoxLayout(self.tarjeta)
        col.setContentsMargins(12, 10, 12, 10)
        col.setSpacing(8)
        self.opciones = QFrame(self.tarjeta)
        planos = QHBoxLayout(self.opciones)
        planos.setContentsMargins(0, 0, 0, 0)
        planos.setSpacing(6)
        self.chips = {}
        for ref, texto in PLANOS:
            c = QPushButton(texto, objectName="chip_cubo", checkable=True, focusPolicy=Qt.NoFocus)
            c.clicked.connect(lambda _=False, r=ref: self.cortar_desde(r))
            planos.addWidget(c)
            self.chips[ref] = c
        self.correr = QFrame(self.tarjeta)
        cor = QHBoxLayout(self.correr)
        cor.setContentsMargins(0, 0, 0, 0)
        cor.setSpacing(6)
        self.donde = QSlider(Qt.Horizontal, minimum=0, maximum=1000, focusPolicy=Qt.NoFocus,
                             accessibleName="Por dónde pasa el corte")
        self.donde.valueChanged.connect(
            lambda n: self.correr_corte(self.tramo.minimo + (self.tramo.maximo - self.tramo.minimo) * n / 1000))
        self.medida = QLineEdit(objectName="medida_cubo", accessibleName="Medida del corte", focusPolicy=Qt.ClickFocus,
                                toolTip="A cuánto del borde de la pieza pasa el corte")
        self.medida.setFixedWidth(self.medida.fontMetrics().horizontalAdvance("1234,56 mm") + 16)
        self.medida.editingFinished.connect(self._leer_medida)
        medio = QPushButton("Al medio", focusPolicy=Qt.NoFocus, toolTip="Vuelve el corte al medio de la pieza")
        medio.clicked.connect(lambda _=False: self.cortar_desde(self.plano))
        for w in (QLabel("Correr"), self.donde, self.medida):
            cor.addWidget(w)
        self.lados = QFrame(self.tarjeta)
        lad = QHBoxLayout(self.lados)
        lad.setContentsMargins(0, 0, 0, 0)
        lad.setSpacing(6)
        self.b_invertir = QPushButton("Invertir", objectName="chip_cubo", checkable=True, focusPolicy=Qt.NoFocus,
                                      toolTip="Muestra la otra mitad de la pieza")
        self.b_invertir.clicked.connect(lambda _=False: self.invertir_corte())
        lad.addWidget(self.b_invertir, 1)
        lad.addWidget(medio, 1)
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
        for texto, nombre in (("No cambia tu pieza ·", "pista_cubo"), ("Esc", "tecla_cubo"), ("para salir", "pista_cubo")):
            pie.addWidget(QLabel(texto, objectName=nombre), 0, Qt.AlignVCenter)
        pie.addStretch(1)
        salir = QPushButton("Salir", objectName="salir_cubo", focusPolicy=Qt.NoFocus)
        salir.clicked.connect(lambda _=False: self.salir())
        pie.addSpacing(8)
        pie.addWidget(salir)
        for w in (self.opciones, self.correr, self.lados, self.separacion, self.texto):
            col.addWidget(w)
        col.addLayout(pie)
        self.barra.hide()
        self.solapa.hide()
        self.tarjeta.hide()

    # ------------------------------------------------------------ replegar (P-659)
    @property
    def abierta(self):
        return bool(self.v.prefs["vista/barra_explorar_abierta"])

    def alternar(self):
        """Replegada queda solo la solapa; la herramienta prendida y su tarjeta siguen."""
        self.v.prefs["vista/barra_explorar_abierta"] = not self.abierta
        self.v.area.reubicar()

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
        self.modo, self.corrido, self.invertido = modo, None, False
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
        """Elige el lado del corte, que vuelve al medio de la pieza."""
        self.plano, self.corrido = plano, None
        self._redibujar()

    def invertir_corte(self):
        """La otra mitad de la pieza, con el corte en el mismo lugar."""
        self.invertido = not self.invertido
        self.b_invertir.setChecked(self.invertido)
        self._cortar()

    def texto_corrido(self):
        return f"{round(self.corrido or 0.0, 3):g} mm"

    def correr_corte(self, mm):
        """Corre el corte a `mm` del borde de la pieza (la flecha, la barra o la medida), sin pasarse de la pieza."""
        t = self.tramo
        if self.modo != "adentro" or t is None:
            return
        self.corrido = min(max(mm, t.minimo), t.maximo)
        if self._costo_tapa <= TAPA_LENTA_S:
            self._cortar()
            return
        corte = (-t.normal if self.invertido else t.normal, t.inicio + t.normal * self.corrido)      # pieza pesada: el corte ya, su cara al frenar
        for visor in self.v.area.visores:
            visor.cortes = [corte, *visor.cortes[1:]]
            visor.set_capa("analisis", None)
            visor.update()
        self._mostrar_corrido()
        self._tapa.start()

    def _cortar(self):
        """El corte con su cara pintada. Solo rehace los análisis: el resto de la ventana no cambió."""
        if self.modo != "adentro":
            return
        antes = time.perf_counter()
        self.v.aplicar_analisis()
        self._costo_tapa = time.perf_counter() - antes
        self.pintar()
        for visor in self.v.area.visores:
            visor.update()

    def _leer_medida(self):
        texto = self.medida.text().strip()
        if texto and texto != en_pantalla(self.texto_corrido()):
            ctx = ContextoComando(self.v.doc)
            try:
                self.correr_corte(float(ctx.evaluar(en_unidad(texto, evaluador(ctx)), LONGITUD)))
            except Exception:  # noqa: BLE001 — lo que no se entiende no mueve el corte: vuelve la medida de antes
                pass
        self._mostrar_corrido()
        if self.medida.hasFocus():
            self.v.visor.setFocus()

    def _mostrar_corrido(self):
        """La barra, la medida y la flecha, donde está el corte."""
        t = self.tramo
        if t is None:
            return
        self.donde.blockSignals(True)
        self.donde.setValue(round(1000 * (self.corrido - t.minimo) / max(t.maximo - t.minimo, 1e-9)))
        self.donde.blockSignals(False)
        self.medida.setText(en_pantalla(self.texto_corrido()))
        self.medida.setCursorPosition(0)
        if self.asa is not None:
            self.asa.actualizar()

    def _apagar(self):
        self._tapa.stop()
        if self.asa is not None:
            self.asa.cerrar()
            self.asa = None
        self.tramo = None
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
        modo, cuanto = self.modo, self.cuanto.value()     # `corrido` no se toca: el corte vuelve donde estaba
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
        self.tramo = None                             # pudo cambiar lo que está a la vista: se vuelve a medir
        if self.modo is not None and self._leer_firma() != self._firma:
            self._apagar()

    def analisis(self):
        """El corte de «Ver adentro», como un análisis de sección que no se guarda."""
        if self.modo != "adentro":
            return []
        v = self.v
        estado = v._estado_visible()
        p = {"plano": {"tipo": "plano", "id": self.plano}, "cuerpos": [], "color_modo": "personalizado", "rayado": True}
        if self.tramo is None:
            self.tramo = self._medir_tramo(p, estado, v.propiedades_analisis(estado))
        t = self.tramo
        if t is None:
            return []
        self.corrido = min(max(t.largo / 2 if self.corrido is None else self.corrido, t.minimo), t.maximo)
        p["pivote"] = [float(x) for x in t.inicio + t.normal * (t.largo / 2)]
        p["desfase_mm"], p["invertir"] = t.desde + self.corrido, self.invertido
        return [("Ver adentro", {"tipo": "seccion", "params": p, "visible": True})]

    @staticmethod
    def _medir_tramo(p, estado, propiedades):
        caja = caja_seccion(p, estado, propiedades)
        if caja is None:
            return None
        plano = ent.como_plano(ent.resolver(p["plano"], estado))
        n = np.asarray(plano.normal, float)
        largo = float(np.abs(n) @ (caja[1] - caja[0]))
        margen = min(0.1, largo / 100)             # justo en el borde no queda nada para ver
        inicio = (caja[0] + caja[1]) / 2 - n * largo / 2
        return SimpleNamespace(inicio=inicio, desde=float((inicio - plano.origen) @ n), normal=n, largo=largo,
                               minimo=margen, maximo=largo - margen)

    def pintar(self):
        """Después de rehacer la vista: el corte en las otras vistas (4 vistas) y las piezas corridas."""
        principal, extras = self.v.visor, self.v.area.visores[1:]
        if self.modo == "adentro" or self._extras_cortados:
            self._extras_cortados = self.modo == "adentro"
            for x in extras:
                x.cortes, x.cortes_de = (list(principal.cortes), list(principal.cortes_de)) if self._extras_cortados else ([], [])
                x.set_capa("analisis", principal._capas.get("analisis") if self._extras_cortados else None)
        if self.modo == "adentro":
            if self.asa is None:
                self.asa = _FlechaCorte(_PanelCorte(self))
            self._mostrar_corrido()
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
        self.barra.setVisible(not oculto and self.abierta)
        self.solapa.setVisible(not oculto)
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
        self.solapa.setText(f"Explorar {'▲' if self.abierta else '▼'}")
        self.solapa.setToolTip(f"<b>Explorar</b><br>{'Esconder' if self.abierta else 'Mostrar'} la barra.")
        self.solapa.resize(self.solapa.sizeHint().expandedTo(QSize(90, 0)))
        b = self.barra.geometry()
        if self.abierta:
            self.solapa.move(b.center().x() - self.solapa.width() // 2, b.bottom() + 1)
        else:
            self.solapa.move(derecha - self.solapa.width(), b.top())
        self.solapa.raise_()
        if self.modo is None:
            return
        self.opciones.setVisible(self.modo == "adentro")
        self.correr.setVisible(self.modo == "adentro")
        self.lados.setVisible(self.modo == "adentro")
        self.b_invertir.setChecked(self.invertido)
        self.separacion.setVisible(self.modo == "separar")
        self.texto.setVisible(self.modo == "solo")
        for ref, chip in self.chips.items():
            chip.setChecked(ref == self.plano)
        self.tarjeta.layout().activate()
        self.tarjeta.resize(self.tarjeta.sizeHint())
        x = max(g.left() + 4, derecha - self.tarjeta.width())
        y = self.solapa.geometry().bottom() + 8
        for w in area.arriba_izq:                # ventana angosta: la tarjeta pasa debajo del cubo antes que taparlo
            if not w.isHidden() and w.geometry().intersects(self.tarjeta.rect().translated(x, y)):
                x, y = max(g.left() + 4, g.right() - self.tarjeta.width() - 10), cubo.bottom() + 8
        self.tarjeta.move(self._sin_asistente(x, y, g), y)
        self.tarjeta.raise_()

    def _sin_asistente(self, x, y, g):
        """P-652: con el Asistente suelto encima, la tarjeta se corre a su izquierda (si ahí entra)."""
        a = getattr(self.v, "asistente", None)
        if a is None or not a.isFloating() or not a.isVisible():
            return x
        encima = a.geometry().translated(-self.v.area.mapToGlobal(QPoint(0, 0)))
        if not encima.intersects(self.tarjeta.rect().translated(x, y)):
            return x
        libre = encima.left() - 8 - self.tarjeta.width()
        tapa = any(not w.isHidden() and w.geometry().intersects(self.tarjeta.rect().translated(libre, y))
                   for w in self.v.area.arriba_izq)
        return x if libre < g.left() + 4 or tapa else libre

    def despejar(self, tarjetas):
        """Nunca encima de una tarjeta de comando (una que subió por falta de alto, o movida por la persona)."""
        def tapada(w):
            return not w.isHidden() and any(t is not None and not t.isHidden() and t.geometry().intersects(w.geometry())
                                            for t in tarjetas)
        if tapada(self.barra) or tapada(self.solapa):
            self.barra.hide()
            self.solapa.hide()
        if tapada(self.tarjeta):
            self.tarjeta.hide()
