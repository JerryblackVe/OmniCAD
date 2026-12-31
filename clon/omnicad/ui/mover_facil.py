# -*- coding: utf-8 -*-
"""
Lo que se ve y se arrastra de «Mover fácil»: la pieza entera, la flecha de subir y bajar, el punto verde de girar, la
medida escribible y los botones al lado. Arrastrar solo cambia el dibujo (`visor.transformaciones`); el modelo se
recalcula recién al aceptar (ver `comandos/mover_facil.py`). Los valores viven en los 4 campos de la tarjeta.
"""
import math

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QToolButton, QWidget

from ..nucleo import consultas
from ..nucleo import geometria as geo
from ..nucleo import mover_facil as mf
from ..timeline.parametros import ANGULO, LONGITUD, ErrorExpresion
from . import temas

TOPE_MM = 100000.0
ALTO_FLECHA, RADIO_PUNTO, IMAN_PX = 58, 11, 10
RASANTE = 0.2          # |componente Z del rayo| menor que esto: el plano se ve de canto y se arrastra por la pantalla
CLAVES = ("dx", "dy", "altura", "giro")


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
        if c.asas:
            base, punta, punto, centro = c.asas
            if punto is not None:
                p.setPen(QPen(verde, 2, Qt.DashLine))
                p.drawLine(centro, punto)
                p.setPen(QPen(blanco, 2))
                p.setBrush(verde)
                p.drawEllipse(punto, RADIO_PUNTO, RADIO_PUNTO)
            d = punta - base
            largo = math.hypot(d.x(), d.y()) or 1.0
            u = QPointF(d.x() / largo, d.y() / largo)
            n = QPointF(-u.y(), u.x())
            forma = QPolygonF([base + n * 4, punta - u * 18 + n * 4, punta - u * 18 + n * 12, punta,
                               punta - u * 18 - n * 12, punta - u * 18 - n * 4, base - n * 4])
            p.setPen(QPen(blanco, 1.5))
            p.setBrush(verde)
            p.drawPolygon(forma)
        if c.cartel:
            fm = p.fontMetrics()
            ancho = fm.horizontalAdvance(c.cartel) + 20
            donde = c.donde_cartel
            caja = QRectF(c._libre_de_tarjeta(QRect(int(donde.x()), int(donde.y()), ancho, fm.height() + 10)))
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
        self.pos = np.zeros(4)                 # (dx, dy, dz, giro)
        self.direccion = np.array([1.0, 0.0])  # hacia dónde se corrió por última vez (la medida escrita va para ahí)
        self.modo = "plano"                    # qué muestra la medida: plano | altura | giro
        self.copiar, self._corrido_copia = False, None
        self.cartel, self.guias, self.asas, self.donde_cartel = "", [], None, QPointF(10, 10)
        self._drag = self._original = None
        self.dibujo = _Dibujo(self)
        self.dibujo.show()
        self._armar_medida()
        self._armar_barra()
        self.visor.installEventFilter(self)
        panel.installEventFilter(self)         # la tarjeta se acomoda después de abrir: los botones se corren con ella
        self.visor.camara_cambiada.connect(self.refrescar)
        self.visor.set_filtro(None)            # los clics son del control: sin resaltes en el lugar viejo
        self.cargar()
        if elegida in self.piezas:
            self.elegir(elegida)
        else:
            self.refrescar()

    # ------------------------------------------------------------ piezas
    def cargar(self):
        """Las piezas a la vista, con la malla que ya dibuja el visor (sin volver a teselar)."""
        self.estado, self.piezas = self.ctx.estado, {}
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

    def elegir(self, ident):
        self.pieza = self.preparar(ident)
        self.pos, self.direccion, self.modo = np.zeros(4), np.array([1.0, 0.0]), "plano"
        self.copiar, self._corrido_copia, self.cartel, self.guias = False, None, "", []
        self.boton_copiar.setChecked(False)
        self.escribir(self.pos)

    def pendiente(self):
        return self.pieza is not None and (self.copiar or bool(np.any(np.abs(self.pos) > 1e-6)))

    def altura0(self):
        return float(self.pieza.mn[2])

    # ------------------------------------------------------------ valores ↔ tarjeta
    def escribir(self, pos):
        """Pone la posición en los 4 campos de la tarjeta y redibuja."""
        self.pos = np.array(pos, float)
        self.pos[3] %= 360
        if self.pieza is None:
            return
        dx, dy, dz, giro = self.pos
        self.panel.set_valores({"dx": f"{numero(dx)} mm", "dy": f"{numero(dy)} mm",
                                "altura": f"{numero(self.altura0() + dz)} mm", "giro": f"{numero(giro)} deg"})
        self.refrescar()

    def leer(self, v):
        """Posición que dicen los campos. Lanza ErrorExpresion o ValueError con el motivo."""
        dx, dy, altura = (self.ctx.evaluar(v.get(k) or "", LONGITUD) for k in CLAVES[:3])
        giro = self.ctx.evaluar(v.get("giro") or "", ANGULO)
        if not all(math.isfinite(x) and abs(x) <= TOPE_MM for x in (dx, dy, altura, giro)):
            raise ValueError("Ese número es demasiado grande (hasta 100.000).")
        if altura < min(0.0, self.altura0()) - 1e-6:
            raise ValueError("La altura no puede ser negativa: quedaría debajo de la cama.")
        return np.array([dx, dy, altura - self.altura0(), giro % 360])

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
        frenada = []

        def libre(p):
            o = self.choca_con(p, ignorar)
            if o is not None:
                frenada.append(o)
            return o is None
        pos = mf.frenar(self.pos, meta, libre)
        return pos, (frenada[0] if frenada and np.linalg.norm(pos - meta) > 1e-3 else None)

    def mover_a(self, meta, ejes, iman=True, ignorar=()):
        """Lleva la pieza hacia `meta`, con imanes en `ejes` y freno al tocar."""
        meta, hallados = np.array(meta, float), []
        if iman:
            umbral = IMAN_PX / self.visor.px_por_mm()
            mn, mx = mf.caja(self.pieza, meta)
            corr, hallados = mf.imanes(mn, mx, [(o.nombre, o.mn, o.mx) for o in self.otras()], umbral, ejes)
            meta[:3] += corr
        piso = min(0.0, self.altura0()) - self.altura0()
        meta[2] = max(meta[2], piso)
        pos, freno = self._frenar(meta, ignorar)
        textos = [t for eje, _c, t, _n in hallados if abs(pos[eje] - meta[eje]) < 1e-3]
        if freno is not None and not any(freno.nombre in t for t in textos):
            textos.insert(0, f"cara de {freno.nombre}")
        self.cartel = "Pegada a: " + " y ".join(dict.fromkeys(textos)) if textos else ""
        self.guias = [(eje, c, n) for eje, c, _t, n in hallados if abs(pos[eje] - meta[eje]) < 1e-3]
        self.escribir(pos)

    # ------------------------------------------------------------ botones
    def girar(self, giro):
        meta = self.pos.copy()
        meta[3] = giro % 360
        ignorar = self._encimadas()
        otra = self.choca_con(meta, ignorar)
        self.modo = "giro"
        if otra is not None:
            self.cartel = f"No hay lugar para girar: chocaría con {otra.nombre}. Correla un poco."
            self.refrescar()
            return False
        self.cartel, self.guias = "", []
        self.escribir(meta)
        return True

    def apoyar(self):
        if self.pieza is None:
            return
        meta = self.pos.copy()
        meta[2] = -self.altura0()
        antes = self.altura0() + self.pos[2]
        pos, freno = self._frenar(meta, self._encimadas())
        self.modo, self.guias = "altura", []
        self.cartel = (f"Quedó apoyada sobre {freno.nombre}" if freno is not None
                       else "Ya estaba apoyada en la cama" if abs(antes) < 1e-6 else "Apoyada en la cama")
        self.escribir(pos)

    def poner_copia(self, si):
        if self.pieza is None or si == self.copiar:
            return
        self.copiar, self.cartel, self.guias, self.modo = si, "", [], "plano"
        self.boton_copiar.setChecked(si)
        if si and not np.any(np.abs(self.pos) > 1e-6):      # la copia sale al lado, no encima de la original
            ancho, fondo, _alto = self.pieza.mx - self.pieza.mn + 5
            lados = [(ancho, 0), (-ancho, 0), (0, fondo), (0, -fondo)]
            libre = next((p for p in (np.array([x, y, 0, 0.0]) for x, y in lados) if self.choca_con(p) is None),
                         np.array([ancho, 0, 0, 0.0]))
            self._corrido_copia = libre
            self.cartel = "Copia hecha: arrastrala"
            self.escribir(libre)
            return
        if not si and self._corrido_copia is not None and np.allclose(self.pos, self._corrido_copia):
            self.escribir(np.zeros(4))
        self.refrescar()

    def para_unir(self):
        """(id de la pieza que toca, "") o (None, motivo)."""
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

    # ------------------------------------------------------------ medida y barra
    def _armar_medida(self):
        self.medida = QFrame(self.visor, objectName="medida_facil")
        fila = QHBoxLayout(self.medida)
        fila.setContentsMargins(8, 3, 3, 3)
        self.nombre_medida = QLabel()
        self.caja_medida = QLineEdit(toolTip="Medida: escribí un número y apretá Enter")
        self.caja_medida.setFixedWidth(88)
        self.caja_medida.setAccessibleName("Medida")
        self.caja_medida.installEventFilter(self)
        fila.addWidget(self.nombre_medida)
        fila.addWidget(self.caja_medida)
        self.medida.hide()

    def _armar_barra(self):
        self.barra = QFrame(self.visor, objectName="barra_facil")
        fila = QHBoxLayout(self.barra)
        fila.setContentsMargins(5, 5, 5, 5)
        botones = []
        for texto, ayuda, hacer, marcable in (
                ("↻ Girar 90°", "Girar un cuarto de vuelta", lambda _=False: self.girar(self.pos[3] + 90), False),
                ("↓ Apoyar", "Apoyar: bajar hasta tocar la cama", lambda _=False: self.apoyar(), False),
                ("Copiar", "Copiar: deja la original y mueve una igual", self.poner_copia, True),
                ("+ Unir", "Unir con la pieza que toca", lambda _=False: self.unir(), False)):
            b = QToolButton(text=texto, toolTip=ayuda, checkable=marcable, focusPolicy=Qt.NoFocus)
            b.clicked.connect(hacer)
            fila.addWidget(b)
            botones.append(b)
        self.boton_girar, self.boton_apoyar, self.boton_copiar, self.boton_unir = botones
        self.barra.hide()

    def valor_medida(self):
        if self.modo == "giro":
            return "Giro", f"{numero(self.pos[3], 1)}°"
        if self.modo == "altura":
            return "Altura", f"{numero(self.altura0() + self.pos[2], 2)} mm"
        return "Corrido", f"{numero(math.hypot(*self.pos[:2]), 2)} mm"

    def escribir_medida(self, texto):
        """Lo tecleado en la medida: distancia corrida, altura o giro según lo último que se hizo."""
        if self.pieza is None:
            return False
        try:
            x = self.ctx.evaluar(texto.strip().replace("°", " deg"), ANGULO if self.modo == "giro" else LONGITUD)
            meta = self.pos.copy()
            if self.modo == "giro":
                meta[3] = x
            elif self.modo == "altura":
                meta[2] = x - self.altura0()
            else:
                meta[:2] = self.direccion * x
            if not math.isfinite(x) or abs(x) > TOPE_MM:
                raise ValueError("Ese número es demasiado grande (hasta 100.000).")
            if self.altura0() + meta[2] < min(0.0, self.altura0()) - 1e-6:
                raise ValueError("La altura no puede ser negativa: quedaría debajo de la cama.")
        except ErrorExpresion:
            self._medida_mal("Escribí un número, por ejemplo 20")
            return False
        except ValueError as e:
            self._medida_mal(str(e))
            return False
        self.caja_medida.setStyleSheet("")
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
    def refrescar(self):
        """Mueve la malla dibujada y acomoda flecha, punto, medida, botones y guías."""
        if self.visor is None:
            return
        v = self.visor
        self.dibujo.setGeometry(v.rect())
        self.dibujo.raise_()
        if self.pieza is None:
            self.asas = None
            self.medida.hide()
            self.barra.hide()
            self.cartel = self.cartel or "Tocá una pieza y arrastrala"
            self.donde_cartel = QPointF(v.width() / 2 - 100, 12)
            self.dibujo.update()
            return
        ident = self.pieza.id
        quieta = not np.any(np.abs(self.pos) > 1e-6)
        if quieta:
            v.transformaciones.pop(ident, None)
        else:
            v.transformaciones[ident] = mf.matriz(self.pieza, self.pos)
        original = ident if self.copiar and not quieta else None
        if original != self._original:          # no se mueve: se sube a la placa una sola vez (una malla pesada tarda)
            self._original = original
            v.set_capa("mover_facil_original", original and [("tris", self._mallas[ident],
                                                              temas.rgb_f(temas.color("texto_tenue")), 0.45)])
        self._poner_guias()
        m = mf.matriz(self.pieza, self.pos)
        aristas = self._aristas.get(ident)
        if self.pieza.es_caja:          # una malla pesada se marca con su caja: mover todas sus aristas trababa el arrastre
            t = self.pieza.tris
            aristas = t[:, [0, 1, 1, 2]].reshape(-1, 3)
        v.set_capa("mover_facil_elegida", None if aristas is None else
                   [("lineas", aristas @ m[:3, :3].T + m[:3, 3], temas.rgb_f(temas.color("acento")), 2.0)])
        v.update()
        mvp = v.matriz_mvp()
        mn, mx = mf.caja(self.pieza, self.pos)
        centro = (mn + mx) / 2
        esquinas = [v.proyectar((x, y, z), mvp) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
        esquinas = [q for q in esquinas if q is not None]
        if not esquinas:
            self.asas = None
            self.medida.hide()
            self.barra.hide()
            self.dibujo.update()
            return
        x0, x1 = min(q.x() for q in esquinas), max(q.x() for q in esquinas)
        y0, y1 = min(q.y() for q in esquinas), max(q.y() for q in esquinas)
        # la flecha va siempre por encima del dibujo de la pieza: agarrarla del medio nunca la confunde con la flecha
        base = QPointF((x0 + x1) / 2, max(y0 - 10, ALTO_FLECHA + 6))
        punta = base - QPointF(0, ALTO_FLECHA)
        radio = float(np.linalg.norm((self.pieza.mx - self.pieza.mn)[:2])) / 2 + 28 / v.px_por_mm()
        a = math.radians(self.pos[3] - 90)          # sin giro, el punto queda adelante (hacia quien mira)
        punto = v.proyectar((centro[0] + radio * math.cos(a), centro[1] + radio * math.sin(a), mn[2]), mvp)
        medio = v.proyectar((centro[0], centro[1], mn[2]), mvp) or QPointF((x0 + x1) / 2, y1)
        tapa = QRectF(x0 - 12, y0 - 12, x1 - x0 + 24, y1 - y0 + 24)
        if punto is None or tapa.contains(punto):            # caería sobre la pieza: se aleja en la misma dirección
            d = punto - medio if punto is not None else QPointF(0, 1)
            largo = math.hypot(d.x(), d.y())
            d = d / largo if largo > 2 else QPointF(0, 1)    # de frente no hay dirección: va abajo
            punto = medio + d * 4
            while tapa.contains(punto):
                punto += d * 6
        abajo = getattr(getattr(self.ctx.ventana, "area", None), "barra", None)
        tapado = abajo is not None and abajo.isVisible() and abajo.geometry().adjusted(-12, -30, 12, 12).contains(punto.toPoint())
        if tapado or not QRectF(14, 14, v.width() - 28, v.height() - 28).contains(punto):
            punto = QPointF(max(20.0, x0 - 30), min((y0 + y1) / 2, v.height() - 20))     # quedaría tapado: al costado
        self.asas = (base, punta, punto, medio)
        self._ubicar_widgets(x0, x1, y0, max(y1, punto.y() + RADIO_PUNTO), punta)
        self.dibujo.update()

    def _libre_de_tarjeta(self, r):
        """Corre `r` para que no quede bajo la tarjeta del comando ni fuera del visor."""
        v, p = self.visor, self.panel
        r.moveLeft(int(max(4, min(r.left(), v.width() - r.width() - 4))))
        r.moveTop(int(max(4, min(r.top(), v.height() - r.height() - 4))))
        if p.parentWidget() is not None and not p.isHidden():
            t = QRect(v.mapFromGlobal(p.mapToGlobal(p.rect().topLeft())), p.size())
            if r.intersects(t):
                r.moveLeft(max(4, t.left() - r.width() - 8))
        return r

    def _ubicar_widgets(self, x0, x1, y0, y1, punta):
        nombre, texto = self.valor_medida()
        self.nombre_medida.setText(nombre)
        if not self.caja_medida.hasFocus():
            self.caja_medida.setText(texto)
            self.caja_medida.setStyleSheet("")
        self.medida.adjustSize()
        rm = self._libre_de_tarjeta(QRect(int(x1) + 16, int(y0), self.medida.width(), self.medida.height()))
        if rm.intersects(QRect(int(x0), int(y0), int(x1 - x0), int(y1 - y0))):      # no hay lugar a la derecha
            rm = self._libre_de_tarjeta(QRect(int(x0) - rm.width() - 16, int(y0), rm.width(), rm.height()))
        self.medida.setGeometry(rm)
        self.donde_cartel = QPointF(rm.left(), rm.bottom() + 6)
        otra, motivo = self.para_unir() if self._drag is None else (None, "")
        if self._drag is None:
            self.boton_unir.setEnabled(otra is not None)
            self.boton_unir.setToolTip("Unir con la pieza que toca" if otra is not None else f"No disponible: {motivo}")
        self.barra.adjustSize()
        ancho, alto = self.barra.width(), self.barra.height()
        y = y1 + 14
        if y + alto > self.visor.height() - 70:          # abajo no entra: va arriba de la flecha
            y = min(y0, punta.y()) - alto - 14
        self.barra.setGeometry(self._libre_de_tarjeta(QRect(int((x0 + x1) / 2 - ancho / 2), int(y), ancho, alto)))
        for w in (self.medida, self.barra):
            w.show()
            w.raise_()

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
            base, punta, punto, _c = self.asas
            if punto is not None and math.dist((pos.x(), pos.y()), (punto.x(), punto.y())) <= RADIO_PUNTO + 5:
                return "giro", None
            a, b, q = (np.array([p.x(), p.y()]) for p in (base, punta, pos))
            t = np.clip((q - a) @ (b - a) / max(float((b - a) @ (b - a)), 1e-9), 0, 1)
            if np.linalg.norm(q - a - (b - a) * t) <= 13:
                return "flecha", None
        golpe = self.visor.cuerpo_bajo_cursor(pos)
        return ("pieza", golpe) if golpe is not None and golpe[0] in self.piezas else (None, None)

    def apretar(self, pos):
        tipo, golpe = self.que_hay(pos)
        if tipo is None:
            return False
        if tipo == "pieza" and (self.pieza is None or golpe[0] != self.pieza.id):
            if self.pendiente():
                self.cartel = "Apretá Enter (o Esc) antes de mover otra pieza"
                self.refrescar()
                return True
            self.elegir(golpe[0])
        self.caja_medida.clearFocus()
        self.visor.setFocus()
        d = {"tipo": tipo, "pos": pos, "inicio": self.pos.copy(), "ignorar": self._encimadas(), "movido": False}
        if tipo == "pieza":
            rayo = self.visor.rayo(pos)[1]
            d["z"] = float(golpe[1][2])
            d["rasante"] = abs(float(rayo[2])) < RASANTE
            d["punto"] = None if d["rasante"] else self._en_plano(pos, d["z"])
        elif tipo == "giro":
            _b, _p, punto, centro = self.asas
            d["centro"] = centro
            d["angulo"] = self._angulo(pos)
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

    def _angulo(self, pos):
        """Ángulo del cursor alrededor del centro de la pieza, medido sobre la cama; de canto, por pantalla."""
        mn, mx = mf.caja(self.pieza, self.pos)
        c = (mn + mx) / 2
        if abs(float(self.visor.rayo(pos)[1][2])) >= RASANTE:
            q = self._en_plano(pos, mn[2])
            return math.degrees(math.atan2(q[1] - c[1], q[0] - c[0]))
        return pos.x() * 0.5

    def arrastrar(self, pos, mods):
        d = self._drag
        if not d["movido"] and (pos - d["pos"]).manhattanLength() <= 3:
            return
        d["movido"] = True
        paso = 0.1 if mods & Qt.AltModifier else 1.0
        meta = self.pos.copy()
        if d["tipo"] == "pieza":
            self.modo = "plano"
            meta[:2] = np.round((d["inicio"][:2] + self._corrimiento(pos)) / paso) * paso
            self.mover_a(meta, (0, 1), iman=paso == 1.0, ignorar=d["ignorar"])     # con Alt, a mano: sin imán
            if np.linalg.norm(self.pos[:2]) > 1e-6:
                self.direccion = self.pos[:2] / np.linalg.norm(self.pos[:2])
                self.refrescar()
        elif d["tipo"] == "flecha":
            self.modo = "altura"
            mm = (d["pos"].y() - pos.y()) / self.visor.px_por_mm()
            # la altura (no el corrimiento) va de a pasos
            altura = round((self.altura0() + d["inicio"][2] + mm) / paso) * paso
            meta[2] = altura - self.altura0()
            self.mover_a(meta, (2,), iman=paso == 1.0, ignorar=d["ignorar"])
        else:
            a = self._angulo(pos) - d["angulo"]
            giro = d["inicio"][3] + a
            paso = 1.0 if mods & Qt.ShiftModifier else 15.0
            self.girar(round(giro / paso) * paso)

    def soltar(self):
        self._drag = None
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
            if t == QEvent.FocusIn:
                self.caja_medida.selectAll()
            return False
        if obj is self.panel:
            if t in (QEvent.Move, QEvent.Resize, QEvent.Show) and self.visor is not None:
                self.refrescar()
            return False
        if t == QEvent.Resize:
            self.refrescar()
        elif t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            return self.apretar(e.position())
        elif t == QEvent.MouseButtonDblClick and e.button() == Qt.LeftButton:
            return self.que_hay(e.position())[0] is not None
        elif t == QEvent.MouseMove:
            if self._drag is not None:
                if e.buttons() & Qt.LeftButton:
                    self.arrastrar(e.position(), e.modifiers())
                else:
                    self.soltar()
                return True
            if not e.buttons():
                if self.que_hay(e.position())[0] is not None:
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
        v.camara_cambiada.disconnect(self.refrescar)
        if self.pieza is not None:
            v.transformaciones.pop(self.pieza.id, None)
        v.set_capa("mover_facil_original", None)
        v.set_capa("mover_facil_elegida", None)
        v.set_capa("mover_facil_guias", None)
        v.unsetCursor()
        for w in (self.dibujo, self.medida, self.barra):
            w.hide()
            w.deleteLater()
        v.update()
