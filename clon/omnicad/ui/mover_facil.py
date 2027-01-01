# -*- coding: utf-8 -*-
"""
Lo que se ve y se arrastra de «Mover fácil»: la pieza entera, la flecha de subir y bajar, el punto verde de girar, la
medida escribible y los botones al lado. Arrastrar solo cambia el dibujo (`visor.transformaciones`); el modelo se
recalcula recién al aceptar (ver `comandos/mover_facil.py`). Los valores viven en los 4 campos de la tarjeta.
"""
import math

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QToolButton, QWidget

from ..nucleo import consultas
from ..nucleo import geometria as geo
from ..nucleo import mover_facil as mf
from ..nucleo import mover_facil_juntar as mj
from ..timeline.parametros import ANGULO, LONGITUD, ErrorExpresion
from . import colores_boceto, temas

TOPE_MM = 100000.0
ALTO_FLECHA, RADIO_PUNTO, IMAN_PX = 58, 11, 10
RASANTE = 0.2          # |componente Z del rayo| menor que esto: el plano se ve de canto y se arrastra por la pantalla
CLAVES = ("dx", "dy", "altura", "giro", "rx", "ry")
EJES = np.identity(3)
ARO = ((1, 2, 135), (2, 0, 45), (0, 1, -90))     # por eje X, Y, Z: los dos ejes del aro y dónde va su punto (grados)
NOMBRE_GIRO = ("Inclinar", "Ladear", "Giro")
LADO_GIRO = (("adelante", "atrás"), ("derecha", "izquierda"), ("izquierda", "derecha"))     # ángulo positivo, negativo
# sin números negativos: la etiqueta dice el lado. clave: (en cero, positivo, negativo)
LADOS = {"dx": ("Corrido a la derecha", "Corrido a la derecha", "Corrido a la izquierda"),
         "dy": ("Corrido hacia atrás", "Corrido hacia atrás", "Corrido hacia adelante"),
         "giro": ("Giro", "Giro a la izquierda", "Giro a la derecha"),
         "rx": ("Inclinada hacia adelante", "Inclinada hacia adelante", "Inclinada hacia atrás"),
         "ry": ("Inclinada a la derecha", "Inclinada a la derecha", "Inclinada a la izquierda")}
UNIDAD = {"dx": "mm", "dy": "mm", "altura": "mm", "giro": "deg", "rx": "deg", "ry": "deg"}
GUIA = ("1 de 2: tocá qué parte de tu pieza", "2 de 2: tocá adónde va (otra pieza o la cama)")
RADIO_PIVOTE, IMAN_PUNTO_PX, IMAN_LINEA_PX = 8, 12, 8
LADO_PARA_PIVOTE = 48


def signado(grados):
    """El mismo ángulo, de −180 a 180."""
    return 180 - (180 - grados) % 360


def numero(x, decimales=3):
    t = f"{round(float(x), decimales):.{decimales}f}".rstrip("0").rstrip(".")
    return "0" if t in ("-0", "") else t


class _Dibujo(QWidget):
    """Flecha, punto de giro y cartel, encima del visor; no recibe el mouse (lo atiende el control)."""

    def __init__(self, control):
        super().__init__(control.visor)
        self.control = control
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _e):
        c = self.control
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        verde, blanco = QColor(temas.color("acento")), QColor(temas.color("texto"))
        if c.juntando is not None:
            fm = p.fontMetrics()
            texto = GUIA[c.juntando["a"] is not None]
            ancho = fm.horizontalAdvance(texto) + 28
            caja = QRectF((self.width() - ancho) / 2, 12, ancho, fm.height() + 14)
            p.setPen(QPen(verde, 2))
            p.setBrush(QColor(temas.color("flotante")))
            p.drawRoundedRect(caja, temas.RADIO_MEDIANO, temas.RADIO_MEDIANO)
            p.setPen(blanco)
            p.drawText(caja, Qt.AlignCenter, texto)
        amarillo = QColor(temas.color("aviso"))
        for rasgo, fuerte in ((c.juntando["a"] if c.juntando else None, False), (c.resalte, True)):
            if rasgo is None:
                continue
            puntos = rasgo["dibujo"]
            if not fuerte and c.previa is not None:        # lo tocado en tu pieza viaja con la previa
                m = mf.matriz(c.pieza, c.previa) @ np.linalg.inv(mf.matriz(c.pieza, c.pos))
                puntos = puntos @ m[:3, :3].T + m[:3, 3]
            q = [c.visor.proyectar(x) for x in puntos]
            if not all(q):
                continue
            relleno = QColor(amarillo)
            relleno.setAlpha(120 if fuerte else 80)
            p.setBrush(relleno)
            if len(q) == 1:
                p.setPen(QPen(amarillo, 3))
                p.drawEllipse(q[0], 9, 9)
            elif rasgo["clase"] == "linea" and not rasgo["redondo"] or rasgo["texto"] == "Este círculo":
                p.setPen(QPen(amarillo, 6, Qt.SolidLine, Qt.RoundCap))
                p.drawPolyline(QPolygonF(q))
            else:
                p.setPen(Qt.NoPen)
                for i in range(0, len(q) - 2, 3):
                    p.drawPolygon(QPolygonF(q[i:i + 3]))
        if c.asas and c.asas["flecha"]:
            base, punta = c.asas["flecha"]
            largo = (punta - base) / ALTO_FLECHA                   # hacia dónde es arriba para la pieza, en pantalla
            for eje, aro in sorted(c.asas["aros"].items(), key=lambda a: a[0] == c.fuerte):     # el fuerte, encima
                linea, punto = aro
                fuerte = eje == c.fuerte
                col = QColor(*(int(x * 255) for x in colores_boceto.rgb(("triada_x", "triada_y", "triada_z")[eje])[:3]))
                suave = QColor(col)
                suave.setAlpha(255 if fuerte else 80)
                p.setPen(QPen(suave, 4 if fuerte else 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawPolyline(QPolygonF(linea))
                p.setPen(QPen(blanco, 2))
                p.setBrush(col)
                r = RADIO_PUNTO + 2 if fuerte else RADIO_PUNTO - 2
                p.drawEllipse(punto, r, r)
            dx = QPointF(-largo.y(), largo.x())
            p.setPen(QPen(blanco, 2))
            p.setBrush(verde)
            cuello = punta - largo * 18
            p.drawPolygon(QPolygonF([punta, cuello + dx * 12, cuello + dx * 4, base + dx * 4,
                                     base - dx * 4, cuello - dx * 4, cuello - dx * 12]))
            pivote = c.asas["pivote"]
            if pivote is not None:
                p.setPen(QPen(blanco, 2))
                p.setBrush(QColor(temas.color("flotante")))
                p.drawEllipse(pivote, RADIO_PIVOTE, RADIO_PIVOTE)
                p.drawLine(pivote - QPointF(RADIO_PIVOTE, 0), pivote + QPointF(RADIO_PIVOTE, 0))
                p.drawLine(pivote - QPointF(0, RADIO_PIVOTE), pivote + QPointF(0, RADIO_PIVOTE))
        if c.cartel:
            fm = p.fontMetrics()
            ancho = fm.horizontalAdvance(c.cartel) + 20
            donde = c.donde_cartel
            caja = QRectF(donde.x(), donde.y(), ancho, fm.height() + 10)
            p.setPen(QPen(QColor(temas.color("aviso")), 2))
            p.setBrush(QColor(temas.color("flotante")))
            p.drawRoundedRect(caja, 6, 6)
            p.setPen(blanco)
            p.drawText(caja, Qt.AlignCenter, c.cartel)


class ControlMoverFacil(QObject):
    def __init__(self, panel, elegida=None):
        super().__init__(panel)
        self.panel, self.visor, self.ctx = panel, panel.visor, panel.ctx
        self.estado = self.pieza = None
        self.piezas = {}
        self.pos = np.zeros(6)                 # (dx, dy, dz, rx, ry, rz)
        self.lados = dict.fromkeys(LADOS, 0)   # el lado que dice la etiqueta de cada campo: 1, −1 o 0 (en cero)
        self.eje_giro, self.girado = 2, [0.0] * 3   # el último eje con que se giró y lo girado en cada uno mientras solo se gira
        self.fuerte = None                     # el aro bajo el mouse
        self.pivote = None                     # punto de giro en coordenadas de la pieza; None = su centro
        self.juntando = self.previa = None     # el paso de «Juntar» y la posición que muestra antes del segundo clic
        self.union = None                      # (punto, eje, clase) de lo último que se juntó
        self._ancla = None                     # del último giro: (pose que quedó, pose sin ajustar, altura, apoyos)
        self.fija = None                       # al editar un paso, su pieza
        self.resalte = None                    # el rasgo que se va a tocar
        self._rasgos, self._indices = {}, {}
        self.direccion = np.array([1.0, 0.0])  # hacia dónde se corrió por última vez (la medida escrita va para ahí)
        self.modo = "plano"                    # qué muestra la medida: plano | altura | giro
        self.copiar, self._corrido_copia = False, None
        self.cartel, self.guias, self.asas, self.donde_cartel = "", [], None, QPointF(10, 10)
        self._drag = self._original = None
        self.dibujo = _Dibujo(self)
        self.dibujo.show()
        self.lugar_barra = None        # se elige al tomar la pieza y no se mueve entre clics ni al arrastrar
        self._armar_barra()
        self.visor.installEventFilter(self)
        panel.installEventFilter(self)         # la tarjeta se acomoda después de abrir: los botones se corren con ella
        self.visor.camara_cambiada.connect(self._reacomodar)
        self.visor.set_filtro(None)            # los clics son del control: sin resaltes en el lugar viejo
        for clave in CLAVES:
            panel.widgets[clave].editingFinished.connect(self.completar)
        self.cargar()
        if elegida in self.piezas:
            self.elegir(elegida)
        else:
            self.refrescar()

    # ------------------------------------------------------------ piezas
    def cargar(self):
        """Las piezas a la vista, con la malla que ya dibuja el visor (sin volver a teselar)."""
        self.estado, self.piezas, self._rasgos, self._indices = self.ctx.estado, {}, {}, {}
        self._mallas = {m["id"]: m["v"] for m in self.visor._mallas if len(m["v"])}
        self._aristas = {m["id"]: m["seg"] for m in self.visor._mallas if len(m["seg"])}
        if self.pieza and self.pieza.id not in self._mallas:
            self.pieza = None
        for ident in self._mallas:
            self.piezas[ident] = None          # se preparan cuando hacen falta
        if self.pieza:
            self.pieza = self.preparar(self.pieza.id)

    def preparar(self, ident):
        if self.piezas[ident] is None:
            c = self.estado.cuerpos[ident]
            caja = None
            if hasattr(c.forma, "TShape"):
                caja = geo.caja_envolvente(c.forma)
            elif hasattr(c.forma, "caja"):
                caja = c.forma.caja()
            self.piezas[ident] = mf.Pieza(ident, c.nombre, self._mallas[ident], caja,
                                          getattr(c, "tipo", "solido") != "superficie")
        return self.piezas[ident]

    def otras(self):
        """Contra qué se frena e imanta: las demás piezas y, al copiar, la original."""
        r = [self.preparar(i) for i in self.piezas if i != self.pieza.id]
        return [*r, self.pieza] if self.copiar else r

    def editar(self, op):
        """Doble clic en el historial: la pieza de ese paso, donde el paso la había dejado. No se cambia de pieza."""
        self.fija = op.p["cuerpos"][0]          # aunque esté oculta: el paso no pasa a ser de otra pieza
        if self.pieza is None:
            return
        pos = np.array([self.ctx.evaluar(op.p[k]) for k in ("dx", "dy", "dz")]
                       + [self.ctx.evaluar(op.p[k], ANGULO) % 360 for k in ("rx", "ry", "rz")], float)
        self.copiar = bool(op.p["copiar"])
        self.boton_copiar.setChecked(self.copiar)
        self.boton_copiar.setEnabled(False)
        self.escribir(pos)

    def elegir(self, ident):
        self.pieza = self.preparar(ident)
        self.pos, self.direccion, self.modo = np.zeros(6), np.array([1.0, 0.0]), "plano"
        self.eje_giro, self.girado, self.fuerte = 2, [0.0] * 3, None
        self.pivote = self.union = self.lugar_barra = self._ancla = None
        self.salir_de_juntar()
        self.copiar, self._corrido_copia, self.cartel, self.guias = False, None, "", []
        self.boton_copiar.setChecked(False)
        self.escribir(self.pos)

    def movida(self):
        return bool(np.any(np.abs(self.pos[:3]) > 1e-6) or np.any(np.abs((self.pos[3:] + 180) % 360 - 180) > 1e-6))

    def _reacomodar(self):
        """La vista o el tamaño cambiaron: la barra vuelve a elegir lugar."""
        self.lugar_barra = None
        self.refrescar()

    def pendiente(self):
        return self.pieza is not None and (self.copiar or self.movida())

    def altura(self, pos):
        """De la cama a lo más bajo de la pieza puesta en `pos`."""
        return float(mf.caja(self.pieza, pos)[0][2])

    def piso(self):
        """Lo más abajo que puede quedar: la cama, o donde ya estaba si venía más abajo."""
        return min(0.0, float(self.pieza.mn[2]))

    # ------------------------------------------------------------ valores ↔ tarjeta
    def escribir(self, pos):
        """Pone la posición en los campos de la tarjeta y redibuja."""
        self.caja_medida.setModified(False)
        self.pos = np.array(pos, float)
        self.pos[3:] %= 360
        if self.pieza is None:
            return
        self.panel.set_valores(self.textos(self.pos, CLAVES))
        self.refrescar()

    def textos(self, pos, claves):
        """Lo que va en esos campos para `pos`; de paso anota el lado de cada etiqueta."""
        rx, ry, rz = signado(pos[3:])
        valores = {"dx": pos[0], "dy": pos[1], "altura": self.altura(pos), "giro": rz, "rx": rx, "ry": ry}
        r = {}
        for k in claves:
            texto = numero(valores[k], 1 if UNIDAD[k] == "deg" else 3)
            if k in LADOS:
                self.lados[k] = 0 if texto == "0" else -1 if texto.startswith("-") else 1
                texto = texto.lstrip("-")
            r[k] = f"{texto} {UNIDAD[k]}"
        return r

    def etiqueta(self, clave):
        return LADOS[clave][self.lados[clave]]

    def leer(self, v):
        """Posición que dicen los campos. Lanza ErrorExpresion o ValueError con el motivo."""
        dx, dy, altura = (self.ctx.evaluar(v.get(k) or "", LONGITUD) for k in CLAVES[:3])
        rz, rx, ry = (self.ctx.evaluar(v.get(k) or "", ANGULO) for k in CLAVES[3:])
        lado = {k: self.lados[k] or 1 for k in LADOS}      # «29» con «a la izquierda» es −29
        dx, dy, rz, rx, ry = dx * lado["dx"], dy * lado["dy"], rz * lado["giro"], rx * lado["rx"], ry * lado["ry"]
        # la tarjeta muestra un decimal: si el texto es el que puso ella, vale el ángulo entero
        rz, rx, ry = (actual if v.get(k) == f"{numero(abs(signado(actual)), 1)} deg" else escrito
                      for k, escrito, actual in zip(CLAVES[3:], (rz, rx, ry), self.pos[[5, 3, 4]], strict=True))
        if not all(math.isfinite(x) and abs(x) <= TOPE_MM for x in (dx, dy, altura, rx, ry, rz)):
            raise ValueError("Ese número es demasiado grande (hasta 100.000).")
        if altura < self.piso() - 2e-3:
            raise ValueError("La altura no puede ser negativa: quedaría debajo de la cama.")
        pos = np.array([dx, dy, 0.0, rx % 360, ry % 360, rz % 360])
        pos[2] = altura - self.altura(pos)
        if self.pivote is not None and self.giro_cambiado(pos) is not None:
            return self.con_giro(pos)
        return pos

    def giro_cambiado(self, pos):
        """El eje cuyo giro difiere del actual, o None."""
        dif = np.abs((pos[3:] - self.pos[3:] + 180) % 360 - 180)
        return int(np.argmax(dif)) if dif.max() > 0.006 else None

    def con_giro(self, pos):
        """La pose actual con los giros de `pos`, sin que se mueva el punto de giro (salvo para arriba o abajo)."""
        libre, altura, apoyos = self._base_giro()
        local = self.pieza.centro if self.pivote is None else self.pivote
        m = mf.matriz(self.pieza, libre)
        punto = m[:3, :3] @ local + m[:3, 3]
        libre = np.concatenate([libre[:3], pos[3:] % 360])
        m = mf.matriz(self.pieza, libre)
        libre[:3] += punto - (m[:3, :3] @ local + m[:3, 3])
        meta = self._a_su_altura(libre, altura)
        self._ancla = (meta.copy(), libre, altura, apoyos)
        return meta

    def _base_giro(self):
        """(pose sin ajustar, altura a la que está apoyada o None, ids de las piezas que la sostienen). Vale la misma
        mientras solo se gire: así volver a 0° la deja exactamente donde estaba, y cada tecla («1», «18») parte igual."""
        if self._ancla is not None and np.allclose(self._ancla[0], self.pos, atol=1e-6):
            return self._ancla[1:]
        abajo = self.pos - (0, 0, 0.05, 0, 0, 0)
        apoyos = {o.id for o in self.otras()
                  if mf.chocan(self.pieza, abajo, o) and not mf.chocan(self.pieza, self.pos, o)}
        altura = self.altura(self.pos)
        return self.pos.copy(), altura if apoyos or abs(altura - self.piso()) < mf.CERCA else None, apoyos

    def _a_su_altura(self, libre, altura):
        """La apoyada sigue a su altura; la que estaba en el aire solo sube si atravesaría la cama."""
        # shortcut: la apoyada en otra pieza guarda la altura; si al girar su punto más bajo cae fuera de esa pieza,
        # queda al costado a esa altura. Para «caer» hasta tocar habría que bajarla con `frenar` en cada paso.
        meta = libre.copy()
        meta[2] += max(self.piso() - self.altura(meta), 0.0) if altura is None else altura - self.altura(meta)
        return meta

    def completar(self):
        """Al salir de un campo, lo escrito queda con su unidad («20» → «20 mm»). Si está mal, no se toca."""
        if self.pieza is None or self.visor is None:
            return
        try:
            pos = self.leer(self.panel.valores)
        except (ValueError, ErrorExpresion):
            return
        if np.allclose(pos, self.pos, atol=0.01):
            self.escribir(self.pos)

    # ------------------------------------------------------------ choques
    def choca_con(self, pos, ignorar=()):
        """La primera pieza en la que quedaría metida, o None."""
        for o in self.otras():
            if o.id not in ignorar and mf.chocan(self.pieza, pos, o):
                return o
        return None

    def _encimadas(self):
        """En las que ya está metida: de esas se puede salir sin que frenen."""
        return {o.id for o in self.otras() if mf.chocan(self.pieza, self.pos, o)}

    def _frenar(self, meta, ignorar):
        return mf.frenar(self.pieza, self.pos, meta, [o for o in self.otras() if o.id not in ignorar])

    def mover_a(self, meta, ejes, iman=True, ignorar=()):
        """Lleva la pieza hacia `meta`, con imanes en `ejes` y freno al tocar."""
        meta, hallados, self.union = np.array(meta, float), [], None
        if iman:
            umbral = IMAN_PX / self.visor.px_por_mm()
            mn, mx = mf.caja(self.pieza, meta)
            corr, hallados = mf.imanes(mn, mx, [(o.nombre, o.mn, o.mx) for o in self.otras()], umbral, ejes)
            meta[:3] += corr
        meta[2] += max(0.0, self.piso() - self.altura(meta))
        pos, freno = self._frenar(meta, ignorar)
        self.cartel = self._que_quedo(pos, [(t, n) for eje, _c, t, n in hallados if abs(pos[eje] - meta[eje]) < 1e-3], freno)
        self.guias = [(eje, c, n) for eje, c, _t, n in hallados if abs(pos[eje] - meta[eje]) < 1e-3]
        self.escribir(pos)

    def _que_quedo(self, pos, hallados, freno):
        """El cartel del imán: «Pegada a» es solo lo que de verdad toca; lo demás queda «Alineada con»."""
        toca = {o.nombre for o in self.otras() if mf.se_tocan(self.pieza, pos, o)}
        pegada = [t for t, n in hallados if t == "la cama" or n in toca and t.startswith("cara")]
        alineada = [t for t, n in hallados if t not in pegada]
        if freno is not None and not any(freno.nombre in t for t in pegada):
            pegada.insert(0, f"cara de {freno.nombre}")
        partes = [f"{verbo} {' y '.join(dict.fromkeys(t))}" for verbo, t in (("Pegada a:", pegada),
                                                                             ("Alineada con:", alineada)) if t]
        return " · ".join(partes)

    # ------------------------------------------------------------ botones
    def centro_giro(self):
        """El punto, en el mundo, alrededor del que gira."""
        m = mf.matriz(self.pieza, self.pos)
        return m[:3, :3] @ (self.pieza.centro if self.pivote is None else self.pivote) + m[:3, 3]

    def poner_pivote(self, punto=None):
        """Lleva el punto de giro a `punto` del mundo; None lo devuelve al centro."""
        m = mf.matriz(self.pieza, self.pos)
        self.pivote = None if punto is None else m[:3, :3].T @ (np.asarray(punto, float) - m[:3, 3])
        self.union = None
        self.refrescar()

    def girar(self, grados, eje=None, ignorar=None, frenar=True):
        """Gira `grados` sobre el eje 0, 1 o 2 (X, Y, Z del mundo) que pasa por el punto de giro. Sin `eje`, recién
        juntada gira sobre la unión; si no, con el último eje usado. False si no hay lugar en el recorrido."""
        if self.pieza is None:
            return False
        union = self.union if eje is None else None
        if eje is not None:
            self.union = None
        eje = self.eje_giro if eje is None else eje
        self.empezar_giro(eje)
        punto, u = union[:2] if union else (self.centro_giro(), EJES[eje])
        self.eje_giro = int(np.argmax(np.abs(u)))       # sobre una unión, la barra muestra el eje que de verdad gira
        libre, altura, apoyos = self._base_giro()
        corrida = (0, 0, self.pos[2] - libre[2])           # cuánto hubo que subirla o bajarla en los pasos de antes
        libre = mf.girar_sobre(self.pieza, libre, punto - corrida, u, grados)
        meta = self._a_su_altura(libre, altura)
        ajuste = meta[2] - libre[2]
        ignorar = self._encimadas() if ignorar is None else ignorar
        otras = [o for o in self.otras() if o.id not in ignorar]
        # lo que la sostiene no frena el recorrido: girar parada sobre ello es «cruzarlo», y se compensa con la altura
        otra = mf.giro_libre(self.pieza, self.pos, punto, u, grados, [o for o in otras if o.id not in apoyos])
        if otra is None:
            otra = next((o for o in otras if mf.chocan(self.pieza, meta, o)), None)
        levantada = False
        if otra is not None:
            lo_justo = self._subir_para_girar(punto, u, grados, meta, otras)
            if lo_justo is not None:
                meta, otra, levantada = lo_justo, None, True
        if otra is not None and frenar:
            self.cartel = f"No hay lugar para girar: chocaría con {otra.nombre}. Correla un poco."
            self.refrescar()
            return False
        self.girado[self.eje_giro] += grados if u[self.eje_giro] > 0 else -grados
        self.cartel = (f"Quedó metida en {otra.nombre}" if otra is not None
                       else "La subí para que entre el giro" if levantada
                       else "" if abs(ajuste) < 1e-6
                       else "Sigue apoyada" if altura is not None else "La subí para que no atraviese la cama")
        self._ancla = (meta.copy(), libre, altura, apoyos)
        self.guias = []
        self.escribir(meta)
        return True

    def empezar_giro(self, eje):
        """La barra pasa a contar lo girado en `eje`; después de otra cosa (arrastrar, subir…) la cuenta empieza de cero."""
        if self.modo != "giro":
            self.girado = [0.0] * 3
        self.modo, self.eje_giro = "giro", eje

    def _subir_para_girar(self, punto, u, grados, meta, otras):
        """`meta` subida lo justo para que el giro no choque con lo que tiene debajo, o None si no es cuestión de subir
        (lo que estorba está al costado o arriba)."""
        abajo = float(mf.caja(self.pieza, self.pos)[0][2]) + mf.CERCA
        subir = np.array([0, 0, 1.0, 0, 0, 0])

        def libre(dz):
            desde = self.pos + subir * dz
            alto = meta + subir * dz
            return (mf.giro_libre(self.pieza, desde, np.asarray(punto) + (0, 0, dz), u, grados, otras) is None
                    and not any(mf.chocan(self.pieza, alto, o) for o in otras))

        mn, mx = mf.caja(self.pieza, self.pos)
        lo, hi = 0.0, float(np.linalg.norm(mx - mn))        # nunca salta más que su propio tamaño
        estorba = [o for o in otras if mf.chocan(self.pieza, meta, o)
                   or mf.giro_libre(self.pieza, self.pos, punto, u, grados, [o]) is not None]
        if not estorba or any(o.mx[2] > abajo for o in estorba) or not libre(hi):
            return None
        for _ in range(12):
            medio = (lo + hi) / 2
            lo, hi = (lo, medio) if libre(medio) else (medio, hi)
        alto = float(mf.caja(self.pieza, meta)[0][2])
        dz = math.ceil((alto + hi) * 100 - 0.5) / 100 - alto      # que la altura quede en un número redondo
        return meta + subir * (dz if libre(dz) else hi)

    def apoyar(self):
        if self.pieza is None:
            return
        meta = self.pos.copy()
        antes = self.altura(self.pos)
        meta[2] -= antes
        pos, freno = self._frenar(meta, self._encimadas())
        self.modo, self.guias, self.union = "altura", [], None
        self.cartel = (f"Quedó apoyada sobre {freno.nombre}" if freno is not None
                       else "Ya estaba apoyada en la cama" if abs(antes) < 1e-6 else "Apoyada en la cama")
        self.escribir(pos)

    def poner_copia(self, si):
        if self.pieza is None or si == self.copiar:
            return
        self.copiar, self.cartel, self.guias, self.modo = si, "", [], "plano"
        self.boton_copiar.setChecked(si)
        if si and (not self.movida() or mf.chocan(self.pieza, self.pos, self.pieza, -mf.CERCA)):
            # la copia sale al lado, a 5 mm: nunca encima de la original ni pegada
            mn, mx = mf.caja(self.pieza, self.pos)
            lados = [(0, self.pieza.mx[0] + 5 - mn[0]), (0, self.pieza.mn[0] - 5 - mx[0]),
                     (1, self.pieza.mx[1] + 5 - mn[1]), (1, self.pieza.mn[1] - 5 - mx[1])]
            metas = []
            for eje, corre in lados:
                meta = self.pos.copy()
                meta[eje] += corre
                metas.append(meta)
            libre = next((p for p in metas if self.choca_con(p) is None), metas[0])
            self._corrido_copia = (libre, self.pos.copy())
            self.cartel = "Copia hecha: arrastrala"
            self.escribir(libre)
            return
        if not si and self._corrido_copia is not None and np.allclose(self.pos, self._corrido_copia[0]):
            self.escribir(self._corrido_copia[1])
        self.refrescar()

    def para_unir(self):
        """(id de la pieza que toca, "") o (None, motivo)."""
        if self.fija is not None:
            return None, "estás editando un paso"
        if self.pieza is None:
            return None, "tocá una pieza primero"
        solido = lambda i: getattr(self.estado.cuerpos[i], "tipo", "solido") == "solido"  # noqa: E731
        for o in self.otras():
            if mf.se_tocan(self.pieza, self.pos, o):
                if not (solido(o.id) and solido(self.pieza.id)):
                    return None, "solo se unen piezas sólidas"
                return o.id, ""
        return None, "no toca ninguna otra pieza"

    def unir(self):
        otra, _motivo = self.para_unir()
        if otra is None:
            return
        if self.pieza.es_caja or self.piezas[otra].es_caja:      # las cajas se tocan; las formas de verdad, quizá no
            forma = geo.transformar(self.estado.cuerpos[self.pieza.id].forma, mf.matriz(self.pieza, self.pos))
            if consultas.distancia(forma, self.estado.cuerpos[otra].forma) > mf.CERCA:
                self.cartel = "No se pueden unir: no llegan a tocarse"
                self.refrescar()
                return
        self.panel.valores["unir"] = otra
        self.panel.aceptar()
        if not self.panel.cerrando:
            self.panel.valores.pop("unir", None)

    # ------------------------------------------------------------ juntar
    def juntar(self, si=True):
        """Entra (o sale) de «Juntar»: dos toques, primero en la pieza y después en el destino."""
        if not si or self.pieza is None:
            return self.salir_de_juntar()
        self.juntando, self.previa, self.resalte = {"a": None}, None, None
        self.cartel, self.guias = "", []
        self.boton_juntar.setChecked(True)
        self.visor.setFocus()
        self.refrescar()

    def salir_de_juntar(self):
        activo, self.juntando, self.previa, self.resalte = self.juntando, None, None, None
        if hasattr(self, "boton_juntar"):
            self.boton_juntar.setChecked(False)
        if activo is not None:
            self.cartel = ""
            self.refrescar()

    def rasgos_de(self, ident):
        """(puntos, [(línea)], caras) de una pieza donde está en el modelo; de una malla, los de su caja."""
        if ident not in self._rasgos:
            forma = self.estado.cuerpos[ident].forma
            if not hasattr(forma, "TShape"):
                p = self.preparar(ident)
                self._rasgos[ident] = mj.de_caja(p.mn, p.mx)
            else:
                aristas, polis, _vertices, pts = self.visor._datos_aristas(ident)
                puntos, lineas = [mj.de_vertice(p) for p in pts], []
                for arista, poli in zip(aristas, polis, strict=True):
                    if len(poli) < 2:
                        continue
                    nuevos, linea = mj.de_arista(arista, poli)
                    puntos += nuevos
                    lineas += [linea] if linea else []
                caras, tris, indice = self.visor._datos_pick(ident)
                planas = [mj.de_cara(c, tris[indice == i]) for i, c in enumerate(caras)]
                puntos += [mj.rasgo("punto", c["p"], c["d"], "El centro de esta cara") | {"cara": c["dibujo"]} for c in planas
                           if c["clase"] == "plano"]
                huecos = mj.centros_de_agujeros(caras)
                for r in [*puntos, *lineas]:
                    if ((r["texto"] == "El centro de este círculo" or r["texto"] == "Este círculo")
                            and any(np.linalg.norm(r["p"] - h) < 1e-3 for h in huecos)):
                        r["agujero"] = True
                        if r["clase"] == "punto":
                            r["texto"] = "El centro del agujero"
                self._rasgos[ident] = (puntos, lineas, planas)
        return self._rasgos[ident]

    def _agujero_bajo(self, pos, pieza):
        """El centro del agujero dentro de cuyo borde está el cursor (aunque ahí no haya pieza que tocar), o None."""
        ident, m = pieza
        for r in self.rasgos_de(ident)[1]:
            if not r.get("agujero"):
                continue
            borde = [self.visor.proyectar(x) for x in r["dibujo"] @ m[:3, :3].T + m[:3, 3]]
            if all(borde) and QPolygonF(borde).containsPoint(pos, Qt.OddEvenFill):
                return mj.rasgo("punto", m[:3, :3] @ r["p"] + m[:3, 3], None, "El centro del agujero")
        return None

    def rasgo_bajo(self, pos, piezas, cama=False, solo_puntos=False):
        """La parte de `piezas` [(id, matriz o None)] bajo el cursor, ya puesta en el mundo: primero esquinas y centros,
        después bordes, después la cara y, si se admite, la cama. None si no hay nada."""
        v, q = self.visor, np.array([pos.x(), pos.y()])
        mvp = v.matriz_mvp()
        o, d = v.rayo(pos)
        tol = 14 / v.px_por_mm()

        def puesta(r, m):
            if m is None:
                return r
            mover = lambda x: x @ m[:3, :3].T + m[:3, 3]  # noqa: E731
            r = r | {"p": mover(r["p"]), "d": None if r["d"] is None else m[:3, :3] @ r["d"], "dibujo": mover(r["dibujo"])}
            return r | {"cara": mover(r["cara"])} if "cara" in r else r

        # la cara que tapa: lo que está detrás de ella no se puede tocar
        hondo, cara = math.inf, None
        for ident, m in piezas:
            inv = np.identity(4) if m is None else np.linalg.inv(m)
            golpe = v._choque_dibujado(ident, inv[:3, :3] @ o + inv[:3, 3], inv[:3, :3] @ d, hondo, [], 0.0)
            if golpe is not None and golpe[0] < hondo:
                hondo = golpe[0]
                cara = (ident, m, golpe[1])

        def en_pantalla(pts):
            h = np.c_[pts, np.ones(len(pts))] @ mvp.T
            w = np.where(np.abs(h[:, 3]) < 1e-9, 1e-9, h[:, 3])
            return np.c_[(h[:, 0] / w + 1) / 2 * v.width(), (1 - h[:, 1] / w) / 2 * v.height()]

        for grupo, limite in ((0, IMAN_PUNTO_PX), (1, IMAN_LINEA_PX)):
            if grupo and solo_puntos:
                break
            mejor, hallado = limite, None
            for ident, m in piezas:
                for r in self.rasgos_de(ident)[grupo]:
                    r = puesta(r, m)
                    pts = r["dibujo"]
                    s = en_pantalla(pts)
                    if len(s) == 1:
                        dist, donde = float(np.linalg.norm(s[0] - q)), pts[0]
                    else:
                        a, b = s[:-1], s[1:]
                        t = np.clip(((q - a) * (b - a)).sum(1) / np.maximum(((b - a) ** 2).sum(1), 1e-9), 0, 1)
                        dists = np.linalg.norm(a + (b - a) * t[:, None] - q, axis=1)
                        k = int(np.argmin(dists))
                        dist, donde = float(dists[k]), pts[k] + (pts[k + 1] - pts[k]) * t[k]
                    if dist <= mejor and float((donde - o) @ d) <= hondo + tol:
                        mejor, hallado = dist, r
            if hallado is not None:
                return hallado
        if solo_puntos:
            return None
        if cara is not None:
            ident, m, triangulo = cara
            forma = self.estado.cuerpos[ident].forma
            if hasattr(forma, "TShape"):
                _caras, _tris, indice = self.visor._datos_pick(ident)
                return puesta(self.rasgos_de(ident)[2][int(indice[triangulo])], m) | {"toque": o + d * hondo}
            punto = o + d * hondo                       # malla: la cara de su caja más cercana al punto tocado
            r = min((puesta(r, m) for r in self.rasgos_de(ident)[2]), key=lambda r: abs(float((punto - r["p"]) @ r["d"])))
            return r | {"toque": punto + r["d"] * float((r["p"] - punto) @ r["d"])}       # sobre la cara de la caja
        if cama and abs(d[2]) > 1e-6 and -o[2] / d[2] > 0:
            x = o + d * (-o[2] / d[2])
            lado = 12 / v.px_por_mm()
            cama = x + lado * np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, -1, 0), (1, 1, 0), (-1, 1, 0)])
            return mj.rasgo("plano", x, (0, 0, 1), "La cama", cama) | {"toque": x}
        return None

    def destino(self, pos):
        """Lo que hay bajo el cursor para el paso en que está «Juntar»."""
        propia = (self.pieza.id, mf.matriz(self.pieza, self.pos))
        if self.juntando["a"] is None:
            return self.rasgo_bajo(pos, [propia])
        otras = [(i, None) for i in self.piezas if i != self.pieza.id or self.copiar]
        return self.rasgo_bajo(pos, otras, cama=True)

    def resultado_de_juntar(self, a, b):
        """(posición, unión, aviso o "") o (None, None, motivo)."""
        b = mj.como_destino(b)
        try:
            matrices, eje = mj.juntar(a, b)
        except ValueError as e:
            return None, None, str(e)
        base = mf.matriz(self.pieza, self.pos)
        holgura = 0.15 if a["redondo"] and b["redondo"] else mf.HOLGURA       # un perno en su agujero entra justo
        otras, libre, choque, buenas, bajas = self.otras(), None, None, [], []
        sobre_cara = b["clase"] == "plano" and b["texto"] != "La cama"
        for m in matrices:
            union = (m[:3, :3] @ a["p"] + m[:3, 3], eje, b["clase"])
            pos = mf.posicion(self.pieza, m @ base)
            if b["clase"] == "plano":              # una esquina o un borde pueden dejar media pieza del otro lado: se saca
                pos = self._afuera(pos, eje, float(b.get("toque", b["p"]) @ eje), otras, holgura)
            if self.altura(pos) < self.piso() - 1e-3:
                if eje[2] > -0.5 and b["p"][2] >= -mf.CERCA:       # debajo de la cama no hay lugar; al costado, subida
                    pos = pos.copy()
                    pos[2] += self.piso() - self.altura(pos)
                    bajas.append((pos, union))
                continue
            buenas.append((pos, union))
            metida = next((o for o in otras if mf.chocan(self.pieza, pos, o, holgura)), None)
            if metida is not None:
                choque = choque or metida
                continue
            if self.tocando(pos, otras) or b["texto"] == "La cama":
                return pos, union, ""
            libre = (pos, union) if libre is None else libre
        for pos, union in bajas:                    # ninguna entraba sin levantarla de la cama
            if (not any(mf.chocan(self.pieza, pos, o, holgura) for o in otras)
                    and (self.tocando(pos, otras) or b["texto"] == "La cama")):
                return pos, union, ""
        buenas += bajas
        if b["clase"] == "plano":                   # el lugar está ocupado: el libre más cercano sobre esa misma cara
            hallado = self._lugar_libre(buenas or [(mf.posicion(self.pieza, matrices[0] @ base), union)], eje, b, otras,
                                        holgura)
            if hallado is not None:
                return *hallado, ""
            if sobre_cara:
                return None, None, "No hay lugar libre en esa cara: no la moví"
        if libre is not None:
            return *libre, ""
        hallado = self._apartar(buenas, otras)
        if hallado is not None:
            return *hallado, "La corrí lo justo para que no se metan"
        return None, None, (f"No entra ahí: chocaría con {choque.nombre}" if choque is not None
                            else "Ahí quedaría debajo de la cama")

    def _apartar(self, buenas, otras):
        """Una esquina o un borde sin lado libre (la pieza quedaría metida): se corre derecho lo menos posible hasta
        que no se meta. (posición, unión) o None."""
        mejor, corto = None, math.inf
        for pos, union in buenas[:4]:
            mn, mx = mf.caja(self.pieza, pos)
            for eje, signo in ((2, 1), (0, 1), (0, -1), (1, 1), (1, -1), (2, -1)):
                pasos = {float(o.mx[eje] - mn[eje] if signo > 0 else mx[eje] - o.mn[eje]) for o in otras}
                for t in sorted(p for p in pasos if 0 < p < corto):
                    meta = pos.copy()
                    meta[eje] += signo * t
                    if self.altura(meta) >= self.piso() - 1e-3 and not any(mf.chocan(self.pieza, meta, o) for o in otras):
                        corre = np.zeros(3)
                        corre[eje] = signo * t
                        mejor, corto = (meta, (union[0] + corre, union[1], union[2])), t
                        break
        return mejor

    def tocando(self, pos, otras=None):
        """¿Toca alguna pieza de verdad (medido sobre las mallas, a 0,05 mm)?"""
        return any(mf.chocan(self.pieza, pos, o, -mf.CERCA) for o in (self.otras() if otras is None else otras))

    def _vertices(self, pos):
        m = mf.matriz(self.pieza, pos)
        return self.pieza.v @ m[:3, :3].T + m[:3, 3]

    def _afuera(self, pos, eje, nivel, otras, holgura):
        """Si quedó metida del otro lado de la cara tocada, la saca hacia afuera lo justo."""
        falta = nivel - float((self._vertices(pos) @ eje).min())
        if falta > 1e-3 and any(mf.chocan(self.pieza, pos, o, holgura) for o in otras):
            pos = pos.copy()
            pos[:3] += eje * falta
        return pos

    def _lugar_libre(self, buenas, eje, b, otras, holgura):
        """(posición, unión) en el lugar libre más cercano donde toca, sin salirse de la cara; None si no hay."""
        cara = None if b["texto"] == "La cama" else b["dibujo"]
        nivel = float(b.get("toque", b["p"]) @ eje)
        for pos, union in buenas[:4]:                   # la preferida y, si no, girada
            pos = pos.copy()
            pos[:3] += eje * (nivel - float((self._vertices(pos) @ eje).min()))       # apoyada en la cara
            if (self.altura(pos) >= self.piso() - 1e-3 and self.tocando(pos, otras)       # ahí mismo, ya apoyada
                    and not any(mf.chocan(self.pieza, pos, o, holgura) for o in otras)):
                return pos, union
            for corre in mj.lugares(eje, self._vertices(pos), [o.v for o in otras], cara):
                meta = pos.copy()
                meta[:3] += corre
                if (self.altura(meta) >= self.piso() - 1e-3
                        and not any(mf.chocan(self.pieza, meta, o, holgura) for o in otras)
                        and (cara is None or self.tocando(meta, otras))):
                    return meta, (union[0] + corre, union[1], union[2])
        return None

    def sobre(self, pos):
        """«Juntar» con el mouse encima: resalta lo que se va a tocar y, en el paso 2, muestra cómo queda."""
        r = self.destino(pos)
        self.resalte, self.previa, self.cartel = r, None, "" if r is None else r["texto"]
        if r is not None and self.juntando["a"] is not None:
            previa, _union, motivo = self.resultado_de_juntar(self.juntando["a"], r)
            self.previa, self.cartel = previa, motivo or r["texto"]
        self.refrescar()

    def tocar(self, pos):
        """Un clic de «Juntar»."""
        r = self.destino(pos)
        if r is None:
            return
        if self.juntando["a"] is None:
            self.juntando["a"], self.resalte, self.cartel = r, None, ""
            self.refrescar()
            return
        meta, union, motivo = self.resultado_de_juntar(self.juntando["a"], r)
        if meta is None:
            self.previa, self.resalte, self.cartel = None, r, motivo
            self.refrescar()
            return
        self.salir_de_juntar()
        toca = self.tocando(meta) or (r["texto"] == "La cama" and abs(self.altura(meta)) < mf.CERCA)
        self.union, self.modo = union, "plano"
        self.cartel = motivo or ("¡Juntas!" if toca else "Quedaron alineadas, sin tocarse")
        self.escribir(meta)

    def dar_vuelta(self):
        if self.union is None:
            return
        punto, u, clase = self.union
        m = mf.matriz(self.pieza, self.pos)
        meta = mf.posicion(self.pieza, mj.dar_vuelta((punto, u), clase, self.pieza.v @ m[:3, :3].T + m[:3, 3]) @ m)
        ignorar = self._encimadas()
        otra = self.choca_con(meta, ignorar)
        if otra is not None or self.altura(meta) < self.piso() - 1e-3:
            self.cartel = f"No hay lugar para darla vuelta: chocaría con {otra.nombre if otra else 'la cama'}"
            self.refrescar()
            return
        self.cartel, self.modo = "", "plano"
        self.escribir(meta)

    # ------------------------------------------------------------ medida y barra
    def _armar_barra(self):
        """El único flotante: la medida y, al lado, los botones."""
        self.barra = QFrame(self.visor, objectName="barra_facil")
        fila = QHBoxLayout(self.barra)
        fila.setContentsMargins(6, 5, 5, 5)
        fila.setSpacing(4)
        self.nombre_medida = QLabel(objectName="nombre_medida")
        self.caja_medida = QLineEdit(toolTip="Medida: escribí un número y apretá Enter")
        self.caja_medida.setAccessibleName("Medida")
        self.caja_medida.installEventFilter(self)
        fila.addWidget(self.nombre_medida)
        fila.addWidget(self.caja_medida)
        botones = []
        for texto, ayuda, hacer, marcable in (
                ("Juntar", "Juntar: tocá una parte de tu pieza y después adónde va", self.juntar, True),
                ("Dar vuelta", "Dar vuelta sobre la unión", lambda _=False: self.dar_vuelta(), False),
                ("Girar 90°", "Girar un cuarto de vuelta", lambda _=False: self.girar(90), False),
                ("Apoyar", "Apoyar: bajar hasta tocar la cama", lambda _=False: self.apoyar(), False),
                ("Copiar", "Copiar: deja la original y mueve una igual", self.poner_copia, True),
                ("Unir", "Unir con la pieza que toca", lambda _=False: self.unir(), False)):
            b = QToolButton(text=texto, toolTip=ayuda, checkable=marcable, focusPolicy=Qt.NoFocus)
            b.clicked.connect(hacer)
            fila.addWidget(b)
            botones.append(b)
        (self.boton_juntar, self.boton_vuelta, self.boton_girar, self.boton_apoyar, self.boton_copiar,
         self.boton_unir) = botones
        self.barra.hide()

    def valor_medida(self):
        if self.modo == "giro":
            grados = numero(signado(self.girado[self.eje_giro]), 1)
            lado = "" if grados == "0" else " " + LADO_GIRO[self.eje_giro][grados.startswith("-")]
            return NOMBRE_GIRO[self.eje_giro], f"{grados.lstrip('-')}°{lado}"
        if self.modo == "altura":
            return "Altura", f"{numero(self.altura(self.pos), 2)} mm"
        return "Corrido", f"{numero(math.hypot(*self.pos[:2]), 2)} mm"

    def escribir_medida(self, texto):
        """Lo tecleado en la medida: distancia corrida, altura o giro según lo último que se hizo."""
        if self.pieza is None:
            return False
        texto, signo = texto.strip(), 1
        if self.modo == "giro":          # el lado: el que está escrito detrás del número o, si no, el que muestra la barra
            positivo, negativo = LADO_GIRO[self.eje_giro]
            signo = -1 if numero(signado(self.girado[self.eje_giro]), 1).startswith("-") else 1
            for palabra, suyo in ((positivo, 1), (negativo, -1)):
                if texto.endswith(palabra):
                    texto, signo = texto.removesuffix(palabra).strip(), suyo
        try:
            x = self.ctx.evaluar(texto.replace("°", " deg"), ANGULO if self.modo == "giro" else LONGITUD)
            if not math.isfinite(x) or abs(x) > TOPE_MM:
                raise ValueError("Ese número es demasiado grande (hasta 100.000).")
            meta = self.pos.copy()
            if self.modo == "altura":
                meta[2] += x - self.altura(self.pos)
            elif self.modo != "giro":
                meta[:2] = self.direccion * x
            if self.modo != "giro" and self.altura(meta) < self.piso() - 1e-6:
                raise ValueError("La altura no puede ser negativa: quedaría debajo de la cama.")
        except ErrorExpresion:
            self._medida_mal("Escribí un número, por ejemplo 20")
            return False
        except ValueError as e:
            self._medida_mal(str(e))
            return False
        self.caja_medida.setStyleSheet("")
        if self.modo == "giro":          # el número dice cuánto girar para el lado que muestra la barra
            self.girar(signo * x - signado(self.girado[self.eje_giro]), self.eje_giro, frenar=False)
            return True
        self.avisar_metida(meta)
        self.escribir(meta)
        return True

    def avisar_metida(self, meta):
        """Un número escrito se respeta aunque deje la pieza metida en otra; se avisa."""
        otra = self.choca_con(meta, self._encimadas())
        self.cartel, self.guias = (f"Quedó metida en {otra.nombre}" if otra is not None else ""), []

    def _medida_mal(self, motivo):
        self.caja_medida.setStyleSheet(f"background: {temas.color('campo_error')};")
        self.cartel = motivo
        self.refrescar()

    # ------------------------------------------------------------ dibujo
    def _resaltar(self, m):
        """La pieza elegida se ve sólida: teñida por las caras que miran a la cámara y con el borde de esas caras."""
        v, pieza = self.visor, self.pieza
        verde = temas.rgb_f(temas.color("acento"))
        vertices = pieza.v @ m[:3, :3].T + m[:3, 3]
        tris = vertices[pieza.t]
        mirada = v.rayo(QPointF(v.width() / 2, v.height() / 2))[1]
        de_frente = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]) @ mirada < -1e-9
        if not pieza.cerrada:                        # una superficie se ve de los dos lados
            de_frente[:] = True
        v.set_capa("mover_facil_tinte", [("tris", tris[de_frente].reshape(-1, 3), verde, 0.35)])
        if pieza.es_caja:          # una malla pesada se marca con su caja: mover todas sus aristas trababa el arrastre
            segmentos = pieza.tris[:, [0, 1, 1, 2]].reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        else:
            if pieza.id not in self._indices:      # qué vértice de la malla es cada punta de arista (se busca una vez)
                donde = {tuple(p): i for i, p in enumerate(np.round(pieza.v, 3))}
                crudas = np.asarray(self._aristas.get(pieza.id, np.zeros((0, 3))), float).reshape(-1, 3)
                puntas = np.round(crudas, 3)
                self._indices[pieza.id] = np.array([donde.get(tuple(p), -1) for p in puntas], int).reshape(-1, 2)
            par = self._indices[pieza.id]
            visto = np.zeros(len(vertices) + 1, bool)
            visto[pieza.t[de_frente]] = True
            visto[-1] = True                        # una punta que no está en la malla no esconde su arista
            crudas = np.asarray(self._aristas.get(pieza.id, np.zeros((0, 3))), float).reshape(-1, 3)
            segmentos = crudas.reshape(-1, 2, 3)[visto[par].all(1)].reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        v.set_capa("mover_facil_elegida", [("lineas", segmentos, verde, 2.5)])

    def refrescar(self):
        """Mueve la malla dibujada y acomoda flecha, punto, medida, botones y guías."""
        if self.visor is None:
            return
        v = self.visor
        self.dibujo.setGeometry(v.rect())
        self.dibujo.raise_()
        if self.pieza is None:
            self.asas = None
            self.barra.hide()
            self.cartel = self.cartel or "Tocá una pieza y arrastrala"
            self.donde_cartel = QPointF(v.width() / 2 - 100, 12)
            self.dibujo.update()
            return
        ident = self.pieza.id
        # «Juntar» muestra cómo quedaría antes del segundo clic: solo en el dibujo, sin tocar la tarjeta
        visto = self.pos if self.previa is None else self.previa
        quieta = not self.movida() and self.previa is None
        if quieta:
            v.transformaciones.pop(ident, None)
        else:
            v.transformaciones[ident] = mf.matriz(self.pieza, visto)
        original = ident if self.copiar and not quieta else None
        if original != self._original:          # no se mueve: se sube a la placa una sola vez (una malla pesada tarda)
            self._original = original
            v.set_capa("mover_facil_original", original and [("tris", self._mallas[ident],
                                                              temas.rgb_f(temas.color("texto_tenue")), 0.45)])
        self._poner_guias()
        m = mf.matriz(self.pieza, visto)
        self._resaltar(m)
        v.update()
        mvp = v.matriz_mvp()
        mn, mx = mf.caja(self.pieza, self.pos)
        esquinas = [v.proyectar((x, y, z), mvp) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
        esquinas = [q for q in esquinas if q is not None]
        if not esquinas:
            self.asas = None
            self.barra.hide()
            self.dibujo.update()
            return
        x0, x1 = min(q.x() for q in esquinas), max(q.x() for q in esquinas)
        y0, y1 = min(q.y() for q in esquinas), max(q.y() for q in esquinas)
        base, punta = self._flecha(mvp, (mn + mx) / 2, x0, y0, x1, y1)
        dibujo = QRect(int(x0), int(y0), int(x1 - x0) + 1, int(y1 - y0) + 1)
        if self.juntando is None:
            self.asas = {"flecha": (base, punta), "aros": self._aros(mvp, dibujo),
                         "pivote": None}
            # en una pieza chica en pantalla la cruz taparía el medio y al querer arrastrarla se correría el punto de giro
            if self.pivote is not None or min(dibujo.width(), dibujo.height()) >= LADO_PARA_PIVOTE:
                self.asas["pivote"] = v.proyectar(self.centro_giro(), mvp)
        else:                       # juntando no hay nada que agarrar: solo las partes que se tocan
            self.asas = {"flecha": None, "aros": {}, "pivote": None}
        self._ubicar_widgets(dibujo)
        self.dibujo.update()

    def _flecha(self, mvp, centro, x0, y0, x1, y1):
        """(base, punta) de la flecha de altura: sigue la vertical de la pieza en pantalla (con la vista ladeada no es el
        «arriba» de la pantalla) y sale fuera de su dibujo, así agarrar la pieza del medio nunca la confunde con la flecha."""
        v = self.visor
        a, b = v.proyectar(centro, mvp), v.proyectar(centro + 10 * EJES[2], mvp)
        arriba = QPointF(0, -1)
        if a is not None and b is not None:
            d = b - a
            largo = math.hypot(d.x(), d.y())
            if largo > 2 * v.px_por_mm():      # vista casi desde arriba: la vertical es un punto, queda la de la pantalla
                arriba = d / largo
        medio = QPointF((x0 + x1) / 2, (y0 + y1) / 2)
        salida = min((mitad / abs(c) for mitad, c in (((x1 - x0) / 2, arriba.x()), ((y1 - y0) / 2, arriba.y()))
                      if abs(c) > 1e-6), default=0)
        base = medio + arriba * (salida + 10)
        punta = base + arriba * ALTO_FLECHA
        # que no se salga del visor
        corre = QPointF(*(max(0.0, 6 - min(p, q)) - max(0.0, max(p, q) - (tope - 6))
                          for p, q, tope in ((base.x(), punta.x(), v.width()), (base.y(), punta.y(), v.height()))))
        return base + corre, punta + corre

    def _aros(self, mvp, dibujo):
        """{eje: (puntos del aro en pantalla, dónde va su punto)}; los que se ven de canto no salen."""
        v, pivote = self.visor, self.centro_giro()
        radio = float(np.linalg.norm(self.pieza.mx - self.pieza.mn)) / 2 + 26 / v.px_por_mm()
        mirada = v.rayo(QPointF(v.width() / 2, v.height() / 2))[1]
        aros = {}
        for eje, (i, j, donde) in enumerate(ARO):
            if eje != 2 and abs(float(mirada[eje])) < 0.3:
                continue
            def en(grados, i=i, j=j):
                a = math.radians(grados)
                return v.proyectar(pivote + radio * (math.cos(a) * EJES[i] + math.sin(a) * EJES[j]), mvp)
            linea = [q for q in (en(g) for g in range(0, 361, 6)) if q is not None]
            giro = self.pos[5] if eje == 2 else 0
            otros = [p for _l, p in aros.values()]
            candidatos = [q for q in (en(donde + giro + k) for k in (0, 40, -40, 90, -90, 180)) if q is not None]
            punto = next((q for q in candidatos if all((q - p).manhattanLength() > 30 for p in otros)),
                         candidatos[0] if candidatos else None)
            if punto is None:
                continue
            tapado = any(r.contains(punto.toPoint()) for r in self._cubierto())
            if tapado or not QRectF(14, 14, v.width() - 28, v.height() - 28).contains(punto):     # al costado
                punto = QPointF(max(20.0, dibujo.left() - 30 - 26 * eje), min(dibujo.center().y(), v.height() - 20))
            aros[eje] = (linea, punto)
        return aros

    def _cubierto(self):
        """Lo que flota sobre el dibujo (tarjeta, barra de vista, paneles), en coordenadas del visor."""
        v, area = self.visor, getattr(self.ctx.ventana, "area", None)
        flotantes = [self.panel]
        if area is not None:
            flotantes += [w for w in area.findChildren(QWidget, options=Qt.FindDirectChildrenOnly) if w is not v]
        r = []
        for w in flotantes:
            if w.isVisible() and w.width() * w.height() < v.width() * v.height() / 2:
                r.append(QRect(v.mapFromGlobal(w.mapToGlobal(QPointF(0, 0).toPoint())), w.size()))
        return r

    def _colocar(self, ancho, alto, junto, zonas):
        """El lugar de un cartel de `ancho`×`alto` lo más pegado posible a `junto`, sin salirse del visor y tapando lo
        menos posible de `zonas` [(rectángulo, peso)]."""
        v = self.visor
        cx, cy = junto.center().x() - ancho // 2, junto.center().y() - alto // 2
        lugares = []
        for sep in (10, 40, 80, 130):
            der, izq = junto.right() + sep, junto.left() - sep - ancho
            arr, aba = junto.top() - sep - alto, junto.bottom() + sep
            lugares += [(der, cy), (izq, cy), (cx, aba), (cx, arr), (der, arr), (der, aba), (izq, arr), (izq, aba),
                        (der, junto.top()), (izq, junto.top())]
        r = np.clip(np.array(lugares, float), 4, np.maximum((v.width() - ancho - 4, v.height() - alto - 4), 4))
        z = np.array([(q.x(), q.y(), q.x() + q.width(), q.y() + q.height(), peso)
                      for q, peso in (*zonas, (junto, 20))], float)
        tapa = np.clip(np.minimum(r[:, None] + (ancho, alto), z[None, :, 2:4]) - np.maximum(r[:, None], z[None, :, :2]),
                       0, None).prod(2) @ z[:, 4]
        lejos = np.hypot(*(r + (ancho / 2, alto / 2) - (junto.center().x(), junto.center().y())).T)
        x, y = r[int(np.argmin(tapa + 4 * lejos))]
        return QRect(int(x), int(y), ancho, alto)

    def _lugar_de_la_barra(self, ancho, alto, pieza):
        """Siempre el mismo: abajo al medio, sobre la barra de vista. Si ahí taparía la pieza elegida, arriba al medio."""
        v, cubierto = self.visor, self._cubierto()

        def en(arriba):
            x = max((v.width() - ancho) // 2, 4)
            y = 60 if arriba else v.height() - alto - 8
            for r in sorted(cubierto, key=lambda r: r.top(), reverse=not arriba):
                caja = QRect(x, y, ancho, alto)
                if r.intersects(caja):
                    if (r.center().y() > v.height() / 2) != arriba:       # la barra de vista o la de explorar
                        y = r.bottom() + 8 if arriba else r.top() - alto - 8
                    else:                                                 # la tarjeta, al costado
                        x = max(r.left() - ancho - 8, 4)
            return QRect(x, y, ancho, alto)

        sitios = [en(False), en(True)]
        con_asas = pieza.adjusted(-14, -14, 14, 14)

        def tapa(r):
            c = r.intersected(con_asas)
            return 0 if c.isEmpty() else c.width() * c.height()

        return min(sitios, key=tapa)                    # a igual tapado, el primero: abajo

    def _ubicar_widgets(self, dibujo):
        nombre, texto = self.valor_medida()
        self.nombre_medida.setText(nombre)
        # el ancho sale de la letra puesta (crece al 150 %) y no cambia con el nombre: la barra no se estira y encoge.
        # Más ancha que esto no entra a 1280 entre el navegador y la tarjeta.
        for w, ejemplo, margen in ((self.nombre_medida, "Inclinar", 12), (self.caja_medida, "180° izquierda", 12)):
            w.ensurePolished()
            w.setFixedWidth(w.fontMetrics().horizontalAdvance(ejemplo) + margen)
        if not (self.caja_medida.hasFocus() and self.caja_medida.isModified()):      # lo a medio escribir se respeta
            if texto != self.caja_medida.text():
                self.caja_medida.setText(texto)
                if self.caja_medida.hasFocus():       # lo que se escriba reemplaza el número, no se le pega atrás
                    self.caja_medida.selectAll()
            self.caja_medida.setStyleSheet("")
        self.boton_vuelta.setEnabled(self.union is not None)
        self.boton_vuelta.setToolTip("Dar vuelta sobre la unión" if self.union is not None
                                     else "No disponible: primero usá «Juntar»")
        if self._drag is None:
            otra, motivo = self.para_unir()
            self.boton_unir.setEnabled(otra is not None)
            self.boton_unir.setToolTip("Unir con la pieza que toca" if otra is not None else f"No disponible: {motivo}")
        v = self.visor
        mvp = v.matriz_mvp()
        zonas = [(r, 100) for r in self._cubierto()]
        for o in self.otras():
            r = self._en_pantalla([(x, y, z) for x in (o.mn[0], o.mx[0]) for y in (o.mn[1], o.mx[1])
                                   for z in (o.mn[2], o.mx[2])], mvp)
            if o.id != self.pieza.id and r is not None:
                zonas.append((r, 6))
        for _linea, p in self.asas["aros"].values():
            zonas.append((QRect(int(p.x()) - 14, int(p.y()) - 14, 28, 28), 40))
        if self.asas["flecha"]:
            caja = QRectF(*self.asas["flecha"]).normalized().adjusted(-14, 0, 14, 0)
            zonas.append((caja.toRect(), 40))
        self.barra.adjustSize()
        if self.lugar_barra is None or self._drag is None:             # mientras se arrastra no se mueve
            self.lugar_barra = self._lugar_de_la_barra(self.barra.width(), self.barra.height(), dibujo)
        self.barra.setGeometry(QRect(self.lugar_barra.topLeft(), self.barra.size()))
        self.barra.show()
        self.barra.raise_()
        fm = self.dibujo.fontMetrics()
        junto = dibujo                              # el cartel, pegado a la pieza
        if self.resalte is not None:               # «Juntar»: el nombre, al lado de lo que se va a tocar
            junto = self._en_pantalla(self.resalte["dibujo"], mvp) or junto
        r = self._colocar(fm.horizontalAdvance(self.cartel) + 20, fm.height() + 10, junto,
                          [*zonas, (dibujo, 20), (self.barra.geometry(), 100)])
        self.donde_cartel = QPointF(r.topLeft())

    def _en_pantalla(self, puntos, mvp):
        """El rectángulo de pantalla que ocupan esos puntos del mundo, o None si alguno queda detrás de la cámara."""
        q = [self.visor.proyectar(x, mvp) for x in puntos]
        if not all(q):
            return None
        xs, ys = [p.x() for p in q], [p.y() for p in q]
        return QRect(int(min(xs)), int(min(ys)), int(max(xs) - min(xs)) + 1, int(max(ys) - min(ys)) + 1)

    def _poner_guias(self):
        """Las líneas amarillas del imán: a lo largo de la coordenada pegada, abarcando las dos piezas."""
        if not self.guias:
            self.visor.set_capa("mover_facil_guias", None)
            return
        mn, mx = mf.caja(self.pieza, self.pos)
        segmentos = []
        for eje, c, nombre in self.guias:
            otra = next((o for o in self.otras() if o.nombre == nombre), None)
            a, b = (mn, mx) if otra is None else (np.minimum(mn, otra.mn), np.maximum(mx, otra.mx))
            largo = 1 if eje == 0 else 0
            p, q = np.array([0.0, 0.0, mn[2]]), np.array([0.0, 0.0, mn[2]])
            p[eje] = q[eje] = c
            if eje == 2:
                p[1] = q[1] = (mn[1] + mx[1]) / 2
            p[largo], q[largo] = a[largo] - 10, b[largo] + 10
            segmentos += [p, q]
        self.visor.set_capa("mover_facil_guias",
                            [("lineas", np.array(segmentos), temas.rgb_f(temas.color("aviso")), 2.5)])

    # ------------------------------------------------------------ mouse y teclado
    def que_hay(self, pos):
        """("flecha" | "giro", None), ("pieza", (id, punto)) o (None, None) bajo el cursor."""
        if self.asas:
            for eje, (_linea, punto) in sorted(self.asas["aros"].items(), key=lambda a: -a[0]):
                if math.dist((pos.x(), pos.y()), (punto.x(), punto.y())) <= RADIO_PUNTO + 4:
                    return "giro", eje
            if self.asas["flecha"]:
                a, b, q = (np.array([p.x(), p.y()]) for p in (*self.asas["flecha"], pos))
                t = np.clip((q - a) @ (b - a) / max(float((b - a) @ (b - a)), 1e-9), 0, 1)
                if np.linalg.norm(q - a - (b - a) * t) <= 13:
                    return "flecha", None
            pivote = self.asas["pivote"]
            if pivote is not None and math.dist((pos.x(), pos.y()), (pivote.x(), pivote.y())) <= RADIO_PIVOTE + 1:
                return "pivote", None
        golpe = self.visor.cuerpo_bajo_cursor(pos)
        return ("pieza", golpe) if golpe is not None and golpe[0] in self.piezas else (None, None)

    def apretar(self, pos):
        if self.juntando is not None:
            self.tocar(pos)
            return True
        tipo, golpe = self.que_hay(pos)
        if tipo is None:
            return False
        if tipo == "pieza" and (self.pieza is None or golpe[0] != self.pieza.id):
            if self.pendiente():
                self.cartel = "Apretá Enter (o Esc) antes de mover otra pieza"
                self.refrescar()
                return True
            if self.fija is not None:
                self.cartel = "Estás editando un paso: es para esta pieza"
                self.refrescar()
                return True
            self.elegir(golpe[0])
        self.caja_medida.clearFocus()
        self.visor.setFocus()
        d = {"tipo": tipo, "pos": pos, "inicio": self.pos.copy(), "ignorar": self._encimadas(), "movido": False,
             "pivote": self.pivote}
        if tipo == "pieza":
            rayo = self.visor.rayo(pos)[1]
            d["z"] = float(golpe[1][2])
            d["rasante"] = abs(float(rayo[2])) < RASANTE
            d["punto"] = None if d["rasante"] else self._en_plano(pos, d["z"])
        elif tipo == "giro":
            self.empezar_giro(golpe)
            self.fuerte, self.union = golpe, None
            d["angulo"], d["girado"] = self._angulo(pos, golpe), self.girado[golpe]
        elif tipo == "flecha":
            base, punta = self.asas["flecha"]
            d["arriba"] = (punta - base) / ALTO_FLECHA
        self._drag = d
        return True

    def _en_plano(self, pos, z):
        o, r = self.visor.rayo(pos)
        if abs(r[2]) < 1e-9:
            return None
        return o + r * ((z - o[2]) / r[2])

    def _corrimiento(self, pos):
        """(x, y) que corresponde a mover el cursor desde donde se apretó, con tope: nunca sale disparada."""
        d, v = self._drag, self.visor
        px = v.px_por_mm()
        dx, dy = pos.x() - d["pos"].x(), pos.y() - d["pos"].y()
        tope = 1.5 * max(v.width(), v.height()) / px
        if not d["rasante"]:
            q = self._en_plano(pos, d["z"])
            if q is not None and d["punto"] is not None:
                corr = (q - d["punto"])[:2]
                if np.linalg.norm(corr) <= tope and abs(float(v.rayo(pos)[1][2])) >= RASANTE / 2:
                    return corr
        derecha = v.R[0][:2] / (np.linalg.norm(v.R[0][:2]) or 1.0)
        atras = -v.R[2][:2]          # hacia donde mira la cámara, sobre la cama
        atras = atras / np.linalg.norm(atras) if np.linalg.norm(atras) > 1e-6 else v.R[1][:2]
        return np.clip((derecha * dx - atras * dy) / px, -tope, tope)

    def _angulo(self, pos, eje):
        """Ángulo del cursor alrededor del punto de giro, medido en el plano del aro; de canto, por pantalla."""
        c, rayo = self.centro_giro(), self.visor.rayo(pos)
        if abs(float(rayo[1][eje])) < RASANTE:
            return pos.x() * 0.5
        q = rayo[0] + rayo[1] * ((c[eje] - rayo[0][eje]) / rayo[1][eje]) - c
        i, j, _donde = ARO[eje]
        return math.degrees(math.atan2(q[j], q[i]))

    def arrastrar(self, pos, mods):
        d = self._drag
        if not d["movido"] and (pos - d["pos"]).manhattanLength() <= 3:
            return
        d["movido"] = True
        paso = 0.1 if mods & Qt.AltModifier else 1.0
        meta = self.pos.copy()
        if d["tipo"] == "pivote":
            propia = (self.pieza.id, mf.matriz(self.pieza, self.pos))
            r = self._agujero_bajo(pos, propia) or self.rasgo_bajo(pos, [propia], solo_puntos=True)
            d["sobre"] = r is not None
            if r is None:
                self.cartel = ""
                self.refrescar()
            else:
                self.cartel = r["texto"]
                self.poner_pivote(r["p"])
        elif d["tipo"] == "pieza":
            self.modo = "plano"
            meta[:2] = np.round((d["inicio"][:2] + self._corrimiento(pos)) / paso) * paso
            self.mover_a(meta, (0, 1), iman=paso == 1.0, ignorar=d["ignorar"])     # con Alt, a mano: sin imán
            if np.linalg.norm(self.pos[:2]) > 1e-6:
                self.direccion = self.pos[:2] / np.linalg.norm(self.pos[:2])
                self.refrescar()
        elif d["tipo"] == "flecha":
            self.modo = "altura"
            mm = QPointF.dotProduct(pos - d["pos"], d["arriba"]) / self.visor.px_por_mm()
            # la altura (no el corrimiento) va de a pasos
            antes = self.altura(d["inicio"])
            meta[2] = d["inicio"][2] + round((antes + mm) / paso) * paso - antes
            self.mover_a(meta, (2,), iman=paso == 1.0, ignorar=d["ignorar"])
        else:
            eje = self.eje_giro
            a = (self._angulo(pos, eje) - d["angulo"] + 180) % 360 - 180
            paso = 1.0 if mods & Qt.ShiftModifier else 15.0
            falta = signado(round(a / paso) * paso - (self.girado[eje] - d["girado"]))
            if falta:
                self.girar(falta, eje, d["ignorar"])

    def soltar(self):
        d, self._drag, self.fuerte = self._drag, None, None
        if d and d["tipo"] == "pivote" and d["movido"] and not d.get("sobre"):
            self.pivote = d["pivote"]
            self.cartel = "Volvió: va en esquina, medio de borde o centro de cara"
        self.refrescar()

    def subir(self, mm):
        if self.pieza is None:
            return
        meta = self.pos.copy()
        meta[2] += mm
        self.modo = "altura"
        self.mover_a(meta, (2,), iman=False, ignorar=self._encimadas())

    def eventFilter(self, obj, e):
        t = e.type()
        if obj is self.caja_medida:
            if t in (QEvent.KeyPress, QEvent.ShortcutOverride) and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Escape):
                if t == QEvent.ShortcutOverride:
                    e.accept()
                elif e.key() == Qt.Key_Escape:
                    self.panel.cancelar()
                elif self.escribir_medida(self.caja_medida.text()):
                    self.visor.setFocus()
                    self.refrescar()
                return True                 # Enter en la medida aplica el número; no sigue hasta la tarjeta
            if t in (QEvent.FocusIn, QEvent.MouseButtonRelease):
                # después del clic, que si no deja el cursor en el medio y lo escrito se pega al número que había
                QTimer.singleShot(0, self.caja_medida.selectAll)
            return False
        if obj is self.panel:
            if t in (QEvent.Move, QEvent.Resize, QEvent.Show) and self.visor is not None:
                self.refrescar()
            return False
        if (t in (QEvent.KeyPress, QEvent.ShortcutOverride) and self.pieza is not None and self.juntando is None
                and e.text() and e.text() in "0123456789-.," and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            if t == QEvent.KeyPress:           # un número tecleado sobre el dibujo va a la medida, no se pierde
                self.caja_medida.setFocus(Qt.ShortcutFocusReason)
                self.caja_medida.setText(e.text())
                self.caja_medida.setModified(True)
                self.caja_medida.deselect()
                QTimer.singleShot(0, self.caja_medida.deselect)
            e.accept()
            return True
        if t == QEvent.Resize:
            self._reacomodar()
        elif t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            return self.apretar(e.position())
        elif t == QEvent.MouseButtonDblClick and e.button() == Qt.LeftButton:
            if self.juntando is not None:
                return True
            tipo = self.que_hay(e.position())[0]
            if tipo == "pivote":
                self.cartel = "Gira desde el centro"
                self.poner_pivote(None)
            return tipo is not None
        elif t in (QEvent.KeyPress, QEvent.ShortcutOverride) and e.key() == Qt.Key_Escape and self.juntando is not None:
            if t == QEvent.KeyPress:
                self.salir_de_juntar()         # Esc sale de «Juntar»; otro Esc deshace todo
            e.accept()
            return True
        elif t == QEvent.MouseMove:
            if self.juntando is not None:
                if not e.buttons():
                    self.sobre(e.position())
                    self.visor.setCursor(Qt.PointingHandCursor)
                    return True
                return False
            if self._drag is not None:
                if e.buttons() & Qt.LeftButton:
                    self.arrastrar(e.position(), e.modifiers())
                else:
                    self.soltar()
                return True
            if not e.buttons():
                tipo, golpe = self.que_hay(e.position())
                if (golpe if tipo == "giro" else None) != self.fuerte:
                    self.fuerte = golpe if tipo == "giro" else None
                    self.dibujo.update()
                if (tipo == "pivote") != (self.cartel == "Punto de giro: arrastralo") and self.cartel in ("", "Punto de giro: arrastralo"):
                    self.cartel = "Punto de giro: arrastralo" if tipo == "pivote" else ""
                    self.refrescar()
                if tipo is not None:
                    self.visor.setCursor(Qt.OpenHandCursor)
                else:
                    self.visor.unsetCursor()
        elif t == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton and self._drag is not None:
            self.soltar()
            return True
        elif (t in (QEvent.KeyPress, QEvent.ShortcutOverride) and e.key() in (Qt.Key_Up, Qt.Key_Down)
              and e.modifiers() & Qt.ControlModifier):
            if t == QEvent.KeyPress:
                paso = 0.1 if e.modifiers() & Qt.AltModifier else 1.0
                self.subir(paso if e.key() == Qt.Key_Up else -paso)
            e.accept()
            return True
        return False

    def cerrar(self):
        v, self.visor = self.visor, None
        v.removeEventFilter(self)
        self.panel.removeEventFilter(self)
        v.camara_cambiada.disconnect(self._reacomodar)
        if self.pieza is not None:
            v.transformaciones.pop(self.pieza.id, None)
        v.set_capa("mover_facil_original", None)
        v.set_capa("mover_facil_elegida", None)
        v.set_capa("mover_facil_tinte", None)
        v.set_capa("mover_facil_guias", None)
        v.unsetCursor()
        for w in (self.dibujo, self.barra):
            w.hide()
            w.deleteLater()
        v.update()
