# -*- coding: utf-8 -*-
"""
P-644 · Calibrar lienzo sobre el visor: la marca fina de A y B, la línea con su medida, la guía de línea recta y la lupa,
y los clics que ponen y corrigen los dos puntos. Es un hijo transparente del visor: escribe en los campos ax, ay, bx, by
de la tarjeta (en mm sobre el plano del lienzo) y la escala la sigue calculando el comando.
"""
import base64
import math

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget

from ..timeline.ops_insertar import enderezar_en_imagen
from ..timeline.parametros import ANGULO, ESCALAR
from . import estilo_asas, formato, temas

AGARRE_PX = 15          # a esta distancia del punto el clic lo toma para arrastrarlo
RADIO_LUPA, AUMENTO = 64, 8     # lupa de 128 px; 8 px de pantalla por píxel de la imagen
BRAZO_DESDE, BRAZO_LARGO = 3, 6     # la marca: brazos de 3 a 8 px del centro (17 px de punta a punta, 5 libres)
HALO = QColor(0, 0, 0, 170)     # borde oscuro bajo cada línea: se ve sobre imagen clara y sobre oscura


def _color(clave):
    """Los colores de la muestra aprobada son los del tema de fábrica: no cambian con el tema (van sobre la imagen)."""
    return QColor(temas.INCLUIDOS["graphite_emerald"]["colores"][clave])


def marca(p, x, y, color):
    """Cuatro brazos de 1 px con borde alrededor del píxel (x, y), que queda a la vista."""
    fin = BRAZO_DESDE + BRAZO_LARGO - 1
    for dx, dy, w, h in ((-fin, 0, BRAZO_LARGO, 1), (BRAZO_DESDE, 0, BRAZO_LARGO, 1),
                         (0, -fin, 1, BRAZO_LARGO), (0, BRAZO_DESDE, 1, BRAZO_LARGO)):
        borde = (0, 1) if h == 1 else (1, 0)
        p.fillRect(QRect(x + dx - borde[0], y + dy - borde[1], w + 2 * borde[0], h + 2 * borde[1]), HALO)
        p.fillRect(QRect(x + dx, y + dy, w, h), color)


def linea(p, puntos, color, raya=False):
    """Segmentos (de a dos puntos) de 1 px con borde oscuro."""
    for tinta, ancho in ((HALO, 3), (color, 1)):
        pluma = QPen(tinta, ancho)
        pluma.setCapStyle(Qt.FlatCap)
        if raya:
            pluma.setDashPattern([5 / ancho, 5 / ancho])
        p.setPen(pluma)
        for a, b in zip(puntos[::2], puntos[1::2], strict=True):
            p.drawLine(a, b)


class CapaCalibrar(QWidget):
    def __init__(self, panel, comando):
        super().__init__(panel.visor)
        self.panel, self.comando, self.visor = panel, comando, panel.visor
        self.cursor_uv = self.arrastra = None
        self.mayus = self._tomado = False
        self._imagen = None             # (b64, QImage) de la lupa: se decodifica una vez
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(self.visor.rect())
        self.visor.installEventFilter(self)
        self.visor.camara_cambiada.connect(self.update)
        self.visor.setCursor(Qt.CrossCursor)
        self.show()

    def cerrar(self):
        self.visor.removeEventFilter(self)
        self.visor.camara_cambiada.disconnect(self.update)
        self.visor.unsetCursor()
        self.hide()
        self.deleteLater()

    # ------------------------------------------------------------ puntos
    def plano(self):
        v = self.panel.valores
        if not v.get("plano"):
            return None
        try:
            return self.comando.plano_gizmo(v, self.panel.ctx)
        except Exception:  # noqa: BLE001 — sin plano no se dibuja ni se marca
            return None

    def punto(self, n):
        """(u, v) del punto «a» o «b» en el plano, o None si no está puesto."""
        v = self.panel.valores
        if not v.get(n + "x") or not v.get(n + "y"):
            return None
        try:
            return self.panel.ctx.evaluar(v[n + "x"]), self.panel.ctx.evaluar(v[n + "y"])
        except ValueError:
            return None

    def _poner(self, n, uv):
        self.panel.set_valores({n + "x": f"{uv[0]:.9g} mm", n + "y": f"{uv[1]:.9g} mm"})
        self.update()

    def recta(self):
        return self.mayus or bool(self.panel.valores.get("recta"))

    def _trabar(self, uv, otro):
        if uv is None or otro is None or not self.recta():
            return uv
        try:
            angulo = self.panel.ctx.evaluar(self.panel.valores["angulo"], ANGULO)
        except ValueError:
            return uv
        return enderezar_en_imagen(otro, uv, angulo)

    def al_recta(self):
        """Se marcó «Línea recta» con los dos puntos puestos: B se endereza respecto de A."""
        a, b = self.punto("a"), self.punto("b")
        if a is not None and b is not None and self.panel.valores.get("recta"):
            self._poner("b", self._trabar(b, a))
        self.update()

    def marcar_de_nuevo(self):
        self.arrastra = None
        self.panel.set_valores({"ax": "", "ay": "", "bx": "", "by": "", "distancia_real": ""})
        self.visor.setFocus()
        self.update()

    # ------------------------------------------------------------ pantalla
    def pantalla(self, uv, plano=None):
        plano = plano or self.plano()
        return None if plano is None or uv is None else self.visor.proyectar(plano.a_3d(*uv))

    def _en_plano(self, pos):
        plano = self.plano()
        q = None if plano is None else self.visor.interseccion_plano(pos, plano)
        return None if q is None else (float((q - plano.origen) @ plano.u), float((q - plano.origen) @ plano.v))

    def _cerca(self, pos):
        for n in "ba":
            q = self.pantalla(self.punto(n))
            if q is not None and math.hypot(q.x() - pos.x(), q.y() - pos.y()) <= AGARRE_PX:
                return n
        return None

    # ------------------------------------------------------------ mouse y teclado
    def eventFilter(self, obj, e):
        t = e.type()
        if t in (QEvent.KeyPress, QEvent.KeyRelease):
            if e.key() == Qt.Key_Shift:
                self.mayus = t == QEvent.KeyPress
                if self.arrastra:
                    self._arrastrar()
                self.update()
            return False
        if obj is not self.visor:
            return False
        if t == QEvent.Resize:
            self.setGeometry(self.visor.rect())
        elif t == QEvent.Leave and not self.arrastra:
            self.cursor_uv = None
            self.update()
        if getattr(self.visor, "modo", None) is not None:       # orbitar o desplazar con la herramienta activa
            return False
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):     # A y B muy seguidos llegan como doble clic
            if e.button() != Qt.LeftButton or e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
                return False
            return self._apretar(e)
        if t == QEvent.MouseMove:
            if e.buttons() & (Qt.MiddleButton | Qt.RightButton):
                return False
            self.mayus = bool(e.modifiers() & Qt.ShiftModifier)
            self.cursor_uv = self._en_plano(e.position())
            if self.arrastra and e.buttons() & Qt.LeftButton:
                self._arrastrar()
            self.update()
            return True
        if t == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton and self._tomado:
            self.arrastra, self._tomado = None, False
            self.update()
            return True
        return False

    def _apretar(self, e):
        self.mayus = bool(e.modifiers() & Qt.ShiftModifier)
        uv = self._en_plano(e.position())
        if uv is None:
            return False
        self._tomado, self.cursor_uv = True, uv
        self.visor.setFocus()                   # Mayús apretada sin mover el mouse llega acá
        cerca = self._cerca(e.position())
        a, b = self.punto("a"), self.punto("b")
        if cerca:
            self.arrastra = cerca
        elif a is None:
            self._poner("a", uv)
        elif b is None:
            self._poner("b", self._trabar(uv, a))
            campo = self.panel.widgets["distancia_real"]
            campo.installEventFilter(self)
            campo.setFocus()
            campo.selectAll()
        self.update()
        return True

    def _arrastrar(self):
        if self.cursor_uv is not None:
            otro = self.punto("b" if self.arrastra == "a" else "a")
            self._poner(self.arrastra, self._trabar(self.cursor_uv, otro))

    # ------------------------------------------------------------ dibujo
    def geometria_imagen(self):
        """(ancho, alto, dx, dy, ángulo en radianes) de la imagen como está en el visor; None si un campo no se lee."""
        v, ev = self.panel.valores, self.panel.ctx.evaluar
        try:
            escala = ev(v["escala"], ESCALAR)
            ancho = ev(v["ancho"])
            alto = ancho * self.comando._prop if v.get("mantener_proporcion") else ev(v["alto"])
            giro = math.radians(ev(v["angulo"], ANGULO))
            geo = ancho * escala, alto * escala, ev(v["dx"]), ev(v["dy"]), giro
        except (ValueError, AttributeError, KeyError):
            return None
        return geo if geo[0] > 0 and geo[1] > 0 else None

    def medida(self, a, b):
        """El rótulo de la línea: lo escrito si sirve; si no, lo que mide hoy."""
        texto = str(self.panel.valores.get("distancia_real") or "").strip()
        unidad = formato.unidad_longitud()
        if texto and self.punto("b") is not None:
            try:
                real = self.panel.ctx.evaluar(texto)
                if real > 0 and math.isfinite(real):
                    return f"{formato.longitud(real):.6g} {unidad}"
            except ValueError:
                pass
        return f"hoy: {formato.longitud(math.dist(a, b)):.1f} {unidad}"

    def _cartel(self, p, texto, x, y, negrita=False):
        letra = self.font()
        letra.setBold(negrita)
        p.setFont(letra)
        ancho, alto = p.fontMetrics().horizontalAdvance(texto) + 14, p.fontMetrics().height() + 6
        caja = QRectF(x - ancho / 2, y - alto / 2, ancho, alto)
        p.setPen(Qt.NoPen)
        fondo = _color("tooltip_fondo")
        fondo.setAlpha(232)
        p.setBrush(fondo)
        p.drawRoundedRect(caja, 4, 4)
        p.setPen(_color("tooltip_texto"))
        p.drawText(caja, Qt.AlignCenter, texto)

    def paintEvent(self, _e):
        plano = self.plano()
        if plano is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ambar = QColor.fromRgbF(*estilo_asas.rgb("flechas"))
        a, b = self.punto("a"), self.punto("b")
        if a is not None and b is None:         # B sigue al mouse hasta el segundo clic
            b = self._trabar(self.cursor_uv, a)
        qa, qb = self.pantalla(a, plano), self.pantalla(b, plano)
        if qa is not None and qb is not None:
            if self.recta():
                self._guia(p, plano, a, b)
            linea(p, [qa, qb], ambar)
            self._cartel(p, self.medida(a, b), (qa.x() + qb.x()) / 2, (qa.y() + qb.y()) / 2 - self.fontMetrics().height(), True)
        for nombre, q in (("A", qa), ("B", qb if a is not None else None)):
            if q is not None:
                p.setRenderHint(QPainter.Antialiasing, False)
                marca(p, math.floor(q.x()), math.floor(q.y()), ambar)
                p.setRenderHint(QPainter.Antialiasing)
                self._cartel(p, nombre, q.x() - 18, q.y() + 18, True)
        foco = self.punto(self.arrastra) if self.arrastra else (
            None if self.punto("b") is not None else (b if a is not None else self.cursor_uv))
        if foco is not None and (self.cursor_uv is not None or self.arrastra):
            self._lupa(p, plano, foco, ambar)
        p.end()

    def _guia(self, p, plano, a, b):
        """Punteada de borde a borde de la imagen, por A, en el eje de la imagen en que quedó la línea."""
        geo = self.geometria_imagen()
        if geo is None or math.dist(a, b) <= 1e-9:
            return
        ancho, alto, dx, dy, giro = geo
        c, s = math.cos(giro), math.sin(giro)

        def local(q):
            u, v = q[0] - dx, q[1] - dy
            return c * u + s * v, -s * u + c * v

        def mundo(x, y):
            return self.pantalla((dx + c * x - s * y, dy + s * x + c * y), plano)
        la, lb = local(a), local(b)
        if abs(lb[0] - la[0]) >= abs(lb[1] - la[1]):
            extremos = [mundo(min(-ancho / 2, la[0], lb[0]), la[1]), mundo(max(ancho / 2, la[0], lb[0]), la[1])]
        else:
            extremos = [mundo(la[0], min(-alto / 2, la[1], lb[1])), mundo(la[0], max(alto / 2, la[1], lb[1]))]
        if None not in extremos:
            linea(p, extremos, _color("enlace"), raya=True)

    def imagen(self):
        b64 = getattr(self.comando, "_b64", None)
        if b64 and (self._imagen is None or self._imagen[0] is not b64):
            self._imagen = b64, QImage.fromData(base64.b64decode(b64))
        img = self._imagen[1] if b64 else None
        return None if img is None or img.isNull() else img

    def pixel(self, uv, img):
        """(x, y) en píxeles de la imagen guardada del punto (u, v) del plano."""
        ancho, alto, dx, dy, giro = self.geometria_imagen()
        u, v = uv[0] - dx, uv[1] - dy
        tu = (math.cos(giro) * u + math.sin(giro) * v) / ancho + 0.5
        tv = (-math.sin(giro) * u + math.cos(giro) * v) / alto + 0.5
        if self.panel.valores.get("voltear"):
            tu = 1 - tu
        if self.panel.valores.get("voltear_v"):
            tv = 1 - tv
        return tu * img.width(), (1 - tv) * img.height()

    def centro_lupa(self, q):
        """Arriba a la derecha del punto; salta de lado contra los bordes y para no quedar bajo la tarjeta."""
        r, sep = RADIO_LUPA, 24
        x, y = q.x() + sep + r, q.y() - sep - r
        tarjeta = QRect(self.mapFromGlobal(self.panel.mapToGlobal(self.panel.rect().topLeft())), self.panel.size())
        if x + r > self.width() or tarjeta.intersects(QRect(int(x) - r, int(y) - r, 2 * r, 2 * r)):
            x = q.x() - sep - r
        if y - r < 0:
            y = q.y() + sep + r
        return QPointF(x, y)

    def _lupa(self, p, plano, uv, ambar):
        img, geo, q = self.imagen(), self.geometria_imagen(), self.pantalla(uv, plano)
        if img is None or geo is None or q is None:
            return
        ancho, alto, _dx, _dy, giro = geo
        c, s, paso = math.cos(giro), math.sin(giro), 100.0      # 100 píxeles de la imagen: proyección sin redondeo
        der = paso * ancho / img.width() * (-1 if self.panel.valores.get("voltear") else 1)
        abajo = -paso * alto / img.height() * (-1 if self.panel.valores.get("voltear_v") else 1)
        qx = self.pantalla((uv[0] + c * der, uv[1] + s * der), plano)
        qy = self.pantalla((uv[0] - s * abajo, uv[1] + c * abajo), plano)
        if qx is None or qy is None:
            return
        sx, sy = (qx - q) / paso, (qy - q) / paso          # un píxel de la imagen a la derecha y abajo, en pantalla
        lx, ly = math.hypot(sx.x(), sx.y()), math.hypot(sy.x(), sy.y())
        if lx < 1e-12 or ly < 1e-12:
            return
        k = AUMENTO / lx
        r, centro = RADIO_LUPA, self.centro_lupa(q)
        px, py = self.pixel(uv, img)
        ix, iy = math.floor(px), math.floor(py)
        n = min(int(r / (k * min(lx, ly))) + 2, 400)
        circulo = QPainterPath()
        circulo.addEllipse(centro, r, r)
        p.save()
        p.setClipPath(circulo)
        p.fillPath(circulo, Qt.black)
        p.setTransform(QTransform(sx.x() * k, sx.y() * k, sy.x() * k, sy.y() * k, centro.x(), centro.y()), True)
        p.translate(-(ix + 0.5), -(iy + 0.5))              # el píxel marcado queda en el centro
        trozo = QRectF(ix - n, iy - n, 2 * n + 1, 2 * n + 1)
        p.drawImage(trozo, img, trozo)
        p.restore()
        p.save()
        p.setClipPath(circulo)
        ex, ey = sx / lx, sy / ly                           # la cruz sigue los ejes de la imagen
        h = AUMENTO / 2 + 1
        linea(p, [centro + d * t for d in (ex, ey) for t in (-r, -h, h, r)], ambar)
        lado = h - 0.5
        p.setPen(QPen(ambar, 1))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(QPolygonF([centro + ex * i * lado + ey * j * lado for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]))
        p.restore()
        p.setPen(QPen(_color("tooltip_texto"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(centro, r, r)
