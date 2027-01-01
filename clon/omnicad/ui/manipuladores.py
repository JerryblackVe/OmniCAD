# -*- coding: utf-8 -*-
"""
Manipuladores en la vista 3D, como los de Fusion 360.

Mientras un diálogo de comando está abierto, Fusion dibuja sobre el modelo asas que se arrastran con
el ratón y escriben en los campos del diálogo:
  - `Flecha`: flecha azul de distancia (Extruir, Agujero, Empalme, Chaflán, Pulsar/tirar, Vaciado,
    Plano de desfase). Arrastrarla mueve su punta sobre la recta y cambia el valor.
  - `Angulo`: arco con un asa (conicidad de Extruir, ángulo de Revolución, Girar de Mover/copiar).
  - `Triada`: la tríada de Mover/copiar: 3 flechas X/Y/Z (rojo, verde, azul), 3 arcos de giro,
    3 cuadraditos de plano y una esfera central (mover libre en el plano de la vista).
Cada flecha o arco lleva una caja de valor (`CajaValor`, un QLineEdit flotante sobre el visor) que
muestra el valor del campo, sigue al manipulador al mover la cámara y se puede editar (Enter aplica).

Los comandos los declaran con `Comando.manipuladores(ctx, valores)` → lista de manipuladores; el
`GestorManipuladores` (lo crea `PanelComando`) los dibuja con `visor.set_capa`, intercepta el ratón
con un eventFilter instalado en el visor (si el clic cae sobre un asa la toma; si no, el visor sigue
como siempre) y escribe los valores con `panel.set_valor`, así la vista previa se actualiza sola.
Todo el dibujo es en coordenadas del mundo, recalculado para que el tamaño en pantalla sea constante.
"""
import logging
import math
import re

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QKeyEvent, QPolygonF
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QLineEdit, QMenu, QSpinBox, QToolTip, QWidget
from shiboken6 import isValid

from ..timeline.parametros import ANGULO, ESCALAR, LONGITUD
from . import colores_boceto, estilo_asas, temas
from .campo_expresion import autocompletar, evaluador, nombres_sugeridos
from .campo_medida import en_pantalla, en_unidad
from .iconos import icono

log = logging.getLogger(__name__)


def _rgb(hexa):
    hexa = hexa.lstrip("#")
    return tuple(int(hexa[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _aclarar(color, k=0.45):
    return tuple(c + (1 - c) * k for c in color)


AMARILLO = estilo_asas.fabrica("flechas")     # P-137: contrasta con la selección (celeste), el modelo (gris) y el fondo; con contorno oscuro
AMARILLO_ACTIVO = _aclarar(AMARILLO)           # al pasar el ratón / arrastrando
AZUL_ASA = _rgb("#1e8fe6")             # P-143: la flecha-puntero del empalme de Fusion
COLORES_EJE = (_rgb("#e0302a"), _rgb("#2fa335"), _rgb("#2b6fe0"))   # X rojo, Y verde, Z azul (de fábrica = colores_boceto triada_*)
GRIS_ESFERA = (0.93, 0.93, 0.93)
BORDE_ESFERA = (0.35, 0.35, 0.37)
ROJO_PREVIA = estilo_asas.fabrica("previa_corte")       # vista previa de lo que se corta (agujero), el de fábrica

TOL_PX = 9.0                           # distancia del cursor a un asa para tomarla
MARGEN_TRIADA_PX = 3.0                 # P-708: lo que la tríada perdona de más
ENGANCHE_PX = 14.0                     # distancia del cursor a un punto de enganche (snap) para engancharse
LARGO_FLECHA, LARGO_PUNTA, RADIO_PUNTA = 70.0, 18.0, 6.5     # píxeles
LARGO_TRIADA = 120.0
RADIO_ANGULO = 60.0
CAPA, CAPA_PREVIA = "manipuladores", "previa_comando"
CAPA_DE_PLUGIN = "plugin_tarjeta"      # B-1257: los dibujos de la tarjeta de un plugin (sus copias fantasma)
VISIBLE_MIN = 0.7                      # fracción mínima del largo de un eje que se ve en pantalla (el resto, inclinado)
GIRO_MIN = 0.2                         # la tríada compacta da vuelta un eje solo si mira al ojo más que esto (coseno; B-1301)
APUNTA_A_CAMARA = 0.35                # por debajo, la recta real casi no se mueve en pantalla: se arrastra siguiendo la flecha dibujada
CONTORNO = (0.07, 0.07, 0.09)          # contorno oscuro bajo toda línea del asa: la separa del fondo y del modelo
GROSOR_CONTORNO = 3.0
MARGEN_CAJA_PX = 3.0                   # aire entre una caja de valor y cualquier asa
AIRE_CAJAS_PX = 6.0                    # aire entre dos cajas de valor: sin él quedan a 1 px o encima (B-207)


# ---------------------------------------------------------------- geometría
def unitario(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v * 0.0


def perpendiculares(d):
    """Dos vectores unitarios perpendiculares a `d` y entre sí."""
    d = unitario(d)
    a = np.array([1.0, 0.0, 0.0]) if abs(d[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = unitario(np.cross(d, a))
    return u, np.cross(d, u)


def mm_por_px(visor, p):
    """Milímetros que mide un píxel de pantalla en el punto `p` (sirve en perspectiva y ortográfica)."""
    p = np.asarray(p, float)
    R = getattr(visor, "R", None)
    paso = max(float(getattr(visor, "distancia", 100.0)) * 0.01, 1e-6)
    if R is not None:
        try:
            s, ok = visor.puntos_pantalla(np.array([p, p + np.asarray(R[0], float) * paso]))
            px = float(np.linalg.norm(s[1] - s[0]))
            if ok.all() and px > 1e-9:
                return paso / px
        except Exception:  # noqa: BLE001 — sin cámara utilizable se usa la escala general
            pass
    try:
        return 1.0 / visor.px_por_mm()
    except Exception:  # noqa: BLE001
        return 0.5


def fraccion_visible(visor, d):
    """Parte del largo de un eje de dirección `d` que se ve en pantalla (0 si apunta justo a la cámara)."""
    R = getattr(visor, "R", None)
    if R is None:
        return 1.0
    return math.hypot(float(d @ np.asarray(R[0], float)), float(d @ np.asarray(R[1], float)))


def dir_visible(visor, d, base=None):
    """Dirección con la que se DIBUJA un eje: la propia, o inclinada hacia un costado de la pantalla si apunta casi a la
    cámara (así la flecha nunca se reduce a una mancha: siempre se ve al menos VISIBLE_MIN de su largo). Con `base`, la
    inclinación en profundidad va hacia el lado donde la perspectiva la agranda."""
    d = unitario(d)
    p = fraccion_visible(visor, d)
    if p >= VISIBLE_MIN:
        return d
    r0, r1, r2 = (np.asarray(visor.R[i], float) for i in range(3))
    plano = r0 * float(d @ r0) + r1 * float(d @ r1)
    plano = plano / p if p > 1e-6 else unitario(r0 + r1)
    hondo = math.sqrt(1 - VISIBLE_MIN ** 2)
    a, b = (plano * VISIBLE_MIN + r2 * hondo * s for s in (1.0, -1.0))
    if base is None:
        return b if float(d @ r2) >= 0 else a
    p0 = np.asarray(base, float)
    try:
        sp, ok = visor.puntos_pantalla(np.array([p0, p0 + a, p0 + b]) )
        if ok.all():
            return a if np.linalg.norm(sp[1] - sp[0]) >= np.linalg.norm(sp[2] - sp[0]) else b
    except Exception:  # noqa: BLE001 — sin cámara utilizable se usa el lado de siempre
        pass
    return b if float(d @ r2) >= 0 else a


def _empezar_en_pantalla(g, pos, base, dibujada):
    """Arrastre de un eje que apunta a la cámara: sigue al cursor a lo largo de la flecha dibujada (1 mm de valor por mm
    de pantalla), porque la recta real casi no se mueve en pantalla."""
    k = g.escala(base)
    s, ok = g.pantalla([base, base + dibujada * k * 40])
    e = s[1] - s[0]
    n = float(np.linalg.norm(e))
    if not ok.all() or n < 1e-9:
        return None
    return {"pantalla": True, "q0": np.array([pos.x(), pos.y()], float), "e": e / n, "mm": k}


def _mover_en_pantalla(estado, pos):
    """Milímetros que avanzó el cursor sobre la flecha dibujada desde que se la tomó."""
    return float((np.array([pos.x(), pos.y()], float) - estado["q0"]) @ estado["e"]) * estado["mm"]


def _arco_pantalla(g, asa, tangente, radio, pos):
    """Estado de arrastre de un arco visto de canto (H-61): el asa sigue al cursor a lo largo de la tangente del
    arco en pantalla (el arco proyectado es casi una línea). None si la tangente no se ve en pantalla."""
    s, ok = g.pantalla(np.array([asa, asa + tangente * radio]))
    e = s[1] - s[0]
    px = float(np.linalg.norm(e))
    if not ok.all() or px < 1e-9:
        return None
    return {"pantalla": True, "q0": np.array([pos.x(), pos.y()], float), "e": e / px, "px_rad": px}


def _mover_arco_pantalla(estado, pos):
    """Radián que avanzó el cursor sobre la tangente en pantalla del arco visto de canto."""
    return float((np.array([pos.x(), pos.y()], float) - estado["q0"]) @ estado["e"]) / estado["px_rad"]


def recta_rayo(o, r, p0, d):
    """Parámetro s del punto de la recta p0 + s·d más cercano al rayo o + t·r (None si son paralelos)."""
    d, r = unitario(d), unitario(r)
    w0 = np.asarray(p0, float) - np.asarray(o, float)
    b = float(d @ r)
    den = 1.0 - b * b
    if den < 1e-6:
        return None
    return (b * float(r @ w0) - float(d @ w0)) / den


def plano_rayo(o, r, p0, n):
    den = float(np.asarray(r, float) @ np.asarray(n, float))
    if abs(den) < 1e-9:
        return None
    t = float((np.asarray(p0, float) - o) @ n) / den
    return None if t < 0 else np.asarray(o, float) + np.asarray(r, float) * t


def _dist_segmentos_px(q, s, ok):
    """Distancia en píxeles de q a la polilínea proyectada s (Nx2), ignorando tramos detrás de la cámara."""
    mejor = math.inf
    for i in range(len(s) - 1):
        if not (ok[i] and ok[i + 1]):
            continue
        a, b = s[i], s[i + 1]
        ab = b - a
        L = float(ab @ ab)
        t = 0.0 if L < 1e-12 else max(0.0, min(1.0, float((q - a) @ ab) / L))
        mejor = min(mejor, float(np.linalg.norm(a + ab * t - q)))
    if len(s) == 1 and ok[0]:
        mejor = float(np.linalg.norm(s[0] - q))
    return mejor


def _segs(poli):
    """Polilínea → segmentos sueltos para ("lineas", …)."""
    poli = np.asarray(poli, float)
    return np.repeat(poli, 2, axis=0)[1:-1] if len(poli) >= 2 else np.zeros((0, 3))


def _cono(base, eje, largo, radio, color, n=20):
    """Punta de flecha: triángulos (se ven si no los tapa el modelo) + generatrices densas en líneas
    (las líneas se dibujan siempre encima: el asa nunca queda escondida dentro del cuerpo)."""
    eje = unitario(eje)
    u, v = perpendiculares(eje)
    punta = base + eje * largo
    angs = np.linspace(0, 2 * math.pi, n + 1)
    anillo = base + (np.cos(angs)[:, None] * u + np.sin(angs)[:, None] * v) * radio
    a, b = anillo[:-1], anillo[1:]
    P, B = np.broadcast_to(punta, a.shape), np.broadcast_to(base, a.shape)
    tris = np.stack([P, a, b, B, b, a], axis=1).reshape(-1, 3)
    # por generatriz: la arista y dos intermedias que rellenan la silueta vista de costado
    lineas = np.stack([P, a, P, a + (b - a) * 0.33, P, a + (b - a) * 0.66], axis=1).reshape(-1, 3)
    return [("tris", tris, color, 1.0), ("lineas", lineas, color, 1.6), ("lineas", _segs(anillo), color, 1.6)]


def _disco(visor, centro, radio, color, borde=None):
    """Disco de cara a la cámara relleno con líneas (siempre visible)."""
    R = getattr(visor, "R", np.identity(3))
    u, v = np.asarray(R[0], float), np.asarray(R[1], float)
    n = 9
    y = radio * np.arange(-n, n + 1) / n
    x = np.sqrt(np.maximum(radio * radio - y * y, 0.0))
    fila = centro + v * y[:, None]
    lineas = np.stack([fila - u * x[:, None], fila + u * x[:, None]], axis=1).reshape(-1, 3)
    prims = [("lineas", lineas, color, 2.0)]
    if borde is not None:
        angs = np.linspace(0, 2 * math.pi, 25)
        prims.append(("lineas", _segs(centro + (np.cos(angs)[:, None] * u + np.sin(angs)[:, None] * v) * radio), borde,
                      1.5))
    return prims


def eje_de_frente(g, ejes):
    """P-486: índice del eje de `ejes` (filas) hacia el que mira la cámara (vista superior, frontal…), o None si está inclinada."""
    R = getattr(g.visor, "R", None)
    if R is None:
        return None
    return next((i for i in range(3) if abs(float(np.asarray(ejes[i], float) @ np.asarray(R[2], float))) > 0.985), None)


def _anillo(visor, centro, radio, color):
    """Circunferencia de cara a la cámara (el marcador azul del enganche de Fusion)."""
    R = getattr(visor, "R", np.identity(3))
    return [("lineas", _segs(_arco(centro, np.asarray(R[0], float), np.asarray(R[1], float), radio, 0, 2 * math.pi, 32)), color, 3.5)]


def _arco(centro, u, v, radio, a0, a1, n=None):
    if abs(a1 - a0) > 2 * math.pi:                  # más de una vuelta se ve igual: con 1e9 deg eran millones de puntos
        a0 = a1 - math.copysign(2 * math.pi, a1 - a0)
    n = n or max(6, int(abs(a1 - a0) / math.radians(4)) + 1)
    return np.array([centro + (u * math.cos(a) + v * math.sin(a)) * radio for a in np.linspace(a0, a1, n + 1)])


def _desenvolver(angulo, previo):
    """Ángulo equivalente (±2πk) más cercano al anterior: arrastrar más de media vuelta no salta."""
    return angulo + 2 * math.pi * round((previo - angulo) / (2 * math.pi))


# ---------------------------------------------------------------- manipuladores
def _tope(limite, paso, estricto, lado):
    """Hasta dónde llega un asa con ese tope (`lado` 1 = mínimo, -1 = máximo). Un tope estricto da error justo ahí (0 en una
    medida, la conicidad que cierra el perfil, ±89°): se frena un paso de lo que se escribe (`paso`) hacia adentro, así el
    texto redondeado del campo nunca lo toca (B-267, B-343)."""
    if not estricto:
        return limite
    if lado > 0:
        return (math.floor(limite / paso + 1e-9) + 1) * paso
    return (math.ceil(limite / paso - 1e-9) - 1) * paso

def _firma_elegidas(hits):
    """Referencia y punto del clic de cada elegido, en texto. B-2588: el `repr` del punto (un array de numpy) de 218
    aristas costaba más que todo lo demás de elegirlas."""
    return repr([(h["ref"], None if (p := h.get("punto")) is None else [float(x) for x in p]) for h in hits or []])


class Manipulador:
    """Base. `ident` identifica al manipulador entre recálculos (hover, arrastre, cajas)."""
    ident = ""
    GRUPO = "flechas"       # P-149: grupo de `estilo_asas` cuyo color, tamaño y opacidad lleva (flechas, anillo, puntos)
    EN_HUELLA = True        # las cajas de valor no se ponen encima de su dibujo

    def esc(self, g, p):
        """Milímetros por píxel en `p` con el tamaño que la persona eligió para el grupo del asa."""
        return g.escala(p) * estilo_asas.tamano(self.GRUPO)

    def dibujar(self, g, activo):
        """Primitivas para `visor.set_capa`. `activo`: sub-asa resaltada (o None)."""
        return []

    def tocar(self, g, q):
        """(distancia en píxeles del cursor q al asa más cercana, sub-asa)."""
        return math.inf, None

    def empezar(self, g, pos, sub):
        """Estado del arrastre (dict) o None si no se puede arrastrar desde ahí."""
        return None

    def mover(self, g, estado, pos):
        """Nuevos valores numéricos {clave: valor} para la posición del cursor."""
        return {}

    def cajas(self, g, arrastre):
        """[(clave, punto 3D)] de las cajas de valor a mostrar."""
        return []

    def etiqueta(self, g):
        """(texto, punto 3D) del rótulo que va sobre la línea del asa, o None."""
        return None


class Trazo:
    """Segundo punto de un dibujo (diámetro del cilindro, esquina opuesta del prisma): sigue al mouse sobre el plano hasta el
    próximo clic. `valores(q)` da lo que se escribe en el panel para el punto q del plano."""

    def __init__(self, origen, normal, valores):
        self.origen, self.normal, self.valores = np.asarray(origen, float), np.asarray(normal, float), valores
        self.movido = False

    def mover(self, g, pos):
        o, r = g.rayo(pos)
        d = float(r @ self.normal)
        if abs(d) < 1e-9:
            return {}
        self.movido = True
        return self.valores(o + r * float((self.origen - o) @ self.normal) / d)


class Flecha(Manipulador):
    """Flecha de distancia: su cola está en `origen + direccion·valor·factor` y apunta hacia afuera
    (si el valor es negativo, hacia el otro lado). Arrastrarla corre el valor lo mismo que el cursor
    sobre la recta (dividido por `factor`, p. ej. 0,5 en la extrusión simétrica de longitud total)."""

    def __init__(self, clave, origen, direccion, factor=1.0, minimo=None, maximo=None, caja=True, color=AMARILLO,
                 hacia_afuera=False, estricto=None):
        self.clave, self.origen, self.direccion = clave, np.asarray(origen, float), unitario(direccion)
        self.factor, self.minimo, self.maximo, self.caja, self.color = factor, minimo, maximo, caja, color
        self.hacia_afuera = hacia_afuera   # cara movida: la flecha sigue la normal de la cara, también con valor negativo (P-137)
        self.estricto = estricto           # los topes dan error justo ahí (`_tope`); None = solo un tope en 0 (B-267)
        self.ident = f"flecha:{clave}"
        self.cede_a = None                 # P-139: ident del asa que, activa, deja esta flecha como un fantasma gris sin caja

    inclinable = True                  # si apunta a la cámara se dibuja (y se arrastra) inclinada hacia un costado

    def _geom(self, g):
        v = g.valor(self.clave) * self.factor
        base = self.origen + self.direccion * v
        sentido = self.direccion * (-1.0 if v < 0 and not self.hacia_afuera else 1.0)
        if self.inclinable:
            sentido = dir_visible(g.visor, sentido, base)
        k = self.esc(g, base)
        return base, sentido, k

    def _de_frente(self, g):
        return self.inclinable and fraccion_visible(g.visor, self.direccion) < APUNTA_A_CAMARA

    def puntos(self, g):
        base, sentido, k = self._geom(g)
        return base, base + sentido * LARGO_FLECHA * k

    def dibujar(self, g, activo):
        base, sentido, k = self._geom(g)
        if self.cede_a is not None and _activo(g) == self.cede_a:      # como Fusion: el anillo del ángulo manda
            cuello = base + sentido * (LARGO_FLECHA - LARGO_PUNTA) * k
            return [("lineas", np.array([base, cuello]), AnilloAngulo.FANTASMA, 1.0)] + [
                p for p in _cono(cuello, sentido, LARGO_PUNTA * k, RADIO_PUNTA * k, AnilloAngulo.FANTASMA) if p[0] != "tris"]
        color = AMARILLO_ACTIVO if activo is not None else self.color
        cuello = base + sentido * (LARGO_FLECHA - LARGO_PUNTA) * k
        return [("lineas", np.array([base, cuello]), color, 3.0)] + _cono(
            cuello, sentido, LARGO_PUNTA * k, RADIO_PUNTA * k, color)

    def tocar(self, g, q):
        a, b = self.puntos(g)
        s, ok = g.pantalla([a, b])
        return _dist_segmentos_px(q, s, ok), "flecha"

    def _sobre_eje(self, o, r, origen, direccion):
        return recta_rayo(o, r, origen, direccion)

    def empezar(self, g, pos, sub):
        v0 = g.valor(self.clave)
        if self._de_frente(g):
            est = _empezar_en_pantalla(g, pos, self._geom(g)[0], self._geom(g)[1])
            return None if est is None else {**est, "v0": v0, "signo": -1.0 if v0 < 0 and not self.hacia_afuera else 1.0}
        o, r = g.rayo(pos)
        s0 = self._sobre_eje(o, r, self.origen, self.direccion)
        if s0 is None:
            return None
        return {"s0": s0, "v0": v0, "origen": self.origen, "dir": self.direccion}

    def mover(self, g, estado, pos):
        if abs(self.factor) < 1e-12:
            return {}
        if estado.get("pantalla"):
            s = estado["signo"] * _mover_en_pantalla(estado, pos)
            v = estado["v0"] + s / self.factor
            return {self.clave: self._acotar(v, g)}
        o, r = g.rayo(pos)
        s = self._sobre_eje(o, r, estado["origen"], estado["dir"])
        if s is None:
            return {}
        return {self.clave: self._acotar(estado["v0"] + (s - estado["s0"]) / self.factor, g)}

    def _acotar(self, v, g):
        # B-267: un tope en 0 es «no cruza el cero», y 0 no es una medida válida: también es estricto
        paso = 10.0 ** -g._decimales
        if self.minimo is not None:
            v = max(_tope(self.minimo, paso, self.minimo == 0 if self.estricto is None else self.estricto, 1), v)
        if self.maximo is not None:
            v = min(_tope(self.maximo, paso, self.maximo == 0 if self.estricto is None else self.estricto, -1), v)
        return v

    def cajas(self, g, arrastre):
        if self.cede_a is not None and _activo(g) == self.cede_a:
            return []
        if self.caja is True or (self.caja == "arrastre" and arrastre is not None):
            return [(self.clave, self.puntos(g)[1])]
        return []


class AsaRadial(Flecha):
    """Asa redonda sobre el borde de algo (el diámetro de un agujero): se arrastra como una flecha de distancia,
    pero se ve como el círculo con flechitas de Fusion y no como una flecha larga."""
    GRUPO = "puntos"
    inclinable = False

    def puntos(self, g):
        base, _sentido, _k = self._geom(g)
        return base, base

    def dibujar(self, g, activo):
        base, _sentido, k = self._geom(g)
        color = AMARILLO_ACTIVO if activo is not None else (1.0, 1.0, 1.0)
        return _disco(g.visor, base, 7.0 * k, color, borde=BORDE_ESFERA)

    def tocar(self, g, q):
        base, _ = self.puntos(g)
        s, ok = g.pantalla([base])
        if not ok[0]:
            return math.inf, None
        return max(0.0, float(np.linalg.norm(s[0] - q)) - 6.0), "asa"


class AsaRadialEje(AsaRadial):
    """Asa de un radio alrededor de `eje`: se pone siempre hacia un costado de la pantalla."""

    def __init__(self, clave, origen, eje, **kw):
        super().__init__(clave, origen, perpendiculares(eje)[0], **kw)
        self.eje = unitario(eje)

    def _al_costado(self, g):
        # Hacia un costado de la pantalla: no queda detrás de las flechas axiales ni alineada con el rayo.
        radial = np.asarray(g.visor.R[0], float)
        radial = radial - self.eje * float(radial @ self.eje)
        if np.linalg.norm(radial) < 1e-6:
            radial = np.asarray(g.visor.R[1], float)
            radial = radial - self.eje * float(radial @ self.eje)
        self.direccion = unitario(radial)

    def _geom(self, g):
        self._al_costado(g)
        return super()._geom(g)


class FlechaPuntero(Flecha):
    """Asa del radio del empalme y del chaflán como la de Fusion (P-143): una flecha azul chata con forma de puntero,
    de cara a la cámara, que con la punta señala el punto del empalme sobre la cara del extremo y apunta hacia donde
    crece. Se arrastra como una `Flecha` (el valor corre sobre su eje)."""
    TAMANO = 18.0                      # píxeles de la punta a la cola
    # contorno en unidades de TAMANO: x = 0 en la punta y crece hacia la cola; y, a lo ancho
    _CONTORNO = np.array([(0, 0), (0.5, 0.45), (0.45, 0.16), (0.85, 0.16), (0.85, -0.16), (0.45, -0.16), (0.5, -0.45), (0, 0)])

    def __init__(self, *a, **kw):
        super().__init__(*a, **{"color": AZUL_ASA, **kw})

    def _ejes(self, g):
        """(punta, eje hacia la cola, eje a lo ancho, mm por unidad de contorno), en el plano de la pantalla."""
        base, sentido, k = self._geom(g)
        R = getattr(g.visor, "R", np.identity(3))
        w = np.asarray(R[2], float)
        x = -(sentido - w * float(sentido @ w))
        x = unitario(x) if np.linalg.norm(x) > 1e-6 else np.asarray(R[0], float)
        return base, x, np.cross(w, x), self.TAMANO * k

    def puntos(self, g):
        """De la cola a la punta, como `Flecha`: en el sentido en que crece el valor."""
        base, x, _y, t = self._ejes(g)
        return base + x * t * 0.85, base

    def dibujar(self, g, activo):
        base, x, y, t = self._ejes(g)
        color = _aclarar(self.color) if activo is not None else self.color
        borde = [base + (x * cx + y * cy) * t for cx, cy in self._CONTORNO]
        # relleno con rayas a lo largo (las líneas se ven siempre, aunque el asa quede detrás de una cara)
        rayas = []
        for cy in np.linspace(-0.44, 0.44, 15):
            ini = abs(cy) / 0.45 * 0.5                                   # el filo de la punta
            fin = 0.85 if abs(cy) <= 0.16 else 0.45 + (abs(cy) - 0.16) / 0.29 * 0.05     # la cola o la barba
            rayas += [base + (x * ini + y * cy) * t, base + (x * fin + y * cy) * t]
        return [("lineas", np.array(rayas), color, 2.2), ("lineas", _segs(borde), (1.0, 1.0, 1.0), 1.6)]

    def tocar(self, g, q):
        a, b = self.puntos(g)
        s, ok = g.pantalla([a, b])
        return max(0.0, _dist_segmentos_px(q, s, ok) - 5.0), "flecha"

    def cajas(self, g, arrastre):
        return [(self.clave, self.puntos(g)[0])] if self.caja else []      # la caja junto a la cola


class AsaTamanoRosca(FlechaPuntero):
    """Tamaño de Rosca como Thread de Fusion (B-2453): la flecha azul en el borde de la boca de la cara, apuntando
    hacia afuera, una línea desde el centro con el tamaño escrito y, al pasar o arrastrar, la guía punteada del
    recorrido. Salta entre los tamaños de la familia."""
    TAMANO = 22.0
    GUIA_PX = 90.0                     # cuánto sigue la guía punteada más allá de la flecha
    inclinable = False

    def __init__(self, familia, bocas, eje, radio_auto, radio_de=None, tam_auto=None):
        """`bocas`: centros de los extremos de la cara donde puede ir la flecha (se usa el que se ve arriba).
        `radio_de(designacion)` = radio de ese tamaño (sin él, el diámetro mayor nominal / 2). `tam_auto`: el tamaño
        que elige «Automático» para esta cara."""
        from ..nucleo import solidos_crear as sc
        super().__init__(f"tam_{familia}", bocas[0], perpendiculares(eje)[0], caja=False)
        self.bocas, self.eje = [np.asarray(b, float) for b in bocas], unitario(eje)
        self.radio_auto, self.tam_auto = radio_auto, tam_auto
        radio_de = radio_de or (lambda des: sc.datos_rosca(des)["diametro"] / 2)
        self.radios = {tam: radio_de(sc.designaciones_rosca(familia, tam)[0]) for tam in sc.tamanos_rosca(familia)}

    def _tam(self, g):
        """El tamaño que se ve: el elegido o, en «Automático», el que sale para la cara."""
        tam = g.panel.valores.get(self.clave)
        return tam if tam in self.radios else self.tam_auto

    def _radio(self, g):
        return self.radios.get(self._tam(g), self.radio_auto)

    def _geom(self, g):
        hacia = np.asarray(g.visor.R[2], float) + np.asarray(g.visor.R[1], float) * 1e-3     # de frente: la de arriba
        self.origen = max(self.bocas, key=lambda p: float(p @ hacia))
        AsaRadialEje._al_costado(self, g)
        base = self.origen + self.direccion * self._radio(g)
        return base, self.direccion, self.esc(g, base)

    def dibujar(self, g, activo):
        base, x, _y, t = self._ejes(g)
        prims = [("lineas", np.array([self.origen, base + x * t * 0.85]), CONTORNO, 1.5)]
        if activo is not None:          # la guía del recorrido, punteada en azul y blanco como la de Fusion
            k = g.escala(base)
            s = np.arange(0.0, self._radio(g) + self.GUIA_PX * k, 6.0 * k)
            puntos = self.origen + self.direccion * s[:len(s) // 2 * 2, None]
            for desde, color in ((0, self.color), (1, (1.0, 1.0, 1.0))):
                tramo = puntos[desde:]
                prims.append(("lineas", tramo[:len(tramo) // 2 * 2], color, 2.0))
        return prims + super().dibujar(g, activo)

    def etiqueta(self, g):
        tam, base = self._tam(g), self._geom(g)[0]        # `_geom` primero: elige el centro (`origen`)
        return None if tam is None else (tam, (self.origen + base) / 2)

    def empezar(self, g, pos, sub):
        self._geom(g)
        estado = super().empezar(g, pos, sub)
        if estado is not None:
            estado.update(v0=self._radio(g), tam0=self._tam(g), antes=g.panel.valores.get(self.clave),
                          des=g.panel.valores.get("des_tipo_rosca"))
        return estado

    def mover(self, g, estado, pos):
        nuevos = super().mover(g, estado, pos)
        if not nuevos:
            return {}
        radio = nuevos[self.clave]
        tam = min(self.radios, key=lambda t: abs(self.radios[t] - radio))
        # B-2454: en el tamaño de partida no cambia nada: sigue «Automático» (o la designación que había)
        if tam == estado["tam0"] or abs(self.radios[tam] - estado["v0"]) < 1e-9:
            return {self.clave: estado["antes"]} | ({"des_tipo_rosca": estado["des"]} if estado["des"] else {})
        return {self.clave: tam}


class FlechaCilindro(Flecha):
    """Flecha que corre a lo largo de una cara cilíndrica, apoyada en la pared que se ve (las de Desfase y Longitud de
    la Rosca, P-135, como Fusion). `origen` es un punto del eje; `radio` < 0 = agujero: se apoya en la pared de atrás.
    `giro` (grados) la corre hacia la derecha de la pantalla, para que dos flechas del mismo eje no se pisen."""

    def __init__(self, clave, origen, direccion, radio, giro=0.0, **kw):
        super().__init__(clave, origen, direccion, **kw)
        self.eje_punto, self.radio, self.giro = self.origen, float(radio), math.radians(giro)

    def _apoyar(self, g):
        hacia_ojo, derecha = (np.asarray(g.visor.R[i], float) for i in (2, 0))
        lado = hacia_ojo * math.cos(self.giro) + derecha * math.sin(self.giro)
        lado = lado - self.direccion * float(lado @ self.direccion)
        if float(np.linalg.norm(lado)) < 1e-6:          # mirando a lo largo del eje: a la derecha de la pantalla
            lado = derecha - self.direccion * float(derecha @ self.direccion)
        n = float(np.linalg.norm(lado))
        self.origen = self.eje_punto + (lado * (self.radio / n) if n > 1e-9 else 0.0)

    def _geom(self, g):
        self._apoyar(g)
        return super()._geom(g)

    def empezar(self, g, pos, sub):
        self._apoyar(g)
        return super().empezar(g, pos, sub)


class FlechaSentido(Flecha):
    """P-160: flecha que solo muestra un sentido (Extruir con «Todo»): no se arrastra ni lleva caja de valor."""

    def __init__(self, origen, direccion, color=AMARILLO):
        super().__init__("distancia", origen, direccion, factor=0.0, caja=False, color=color)
        self.ident = "flecha:sentido"

    def empezar(self, g, pos, sub):
        return None


class Posicion(Manipulador):
    """Asa de posición: un punto sobre un plano que se arrastra con el ratón (el agujero sobre una cara, el
    desplazamiento de un dibujo insertado). Es un aro con cruz de ~15 px de radio de agarre.
    `al_mover(punto3d)` devuelve los valores a escribir en el diálogo ({clave: número o lista})."""

    def __init__(self, ident, punto, normal, al_mover, radio_px=9.0, color=AMARILLO, candidatos=(), normales=None):
        self.punto, self.normal = np.asarray(punto, float), unitario(normal)
        self.al_mover, self.radio_px, self.color = al_mover, radio_px, color
        self.candidatos = [(np.asarray(p, float), t) for p, t in candidatos]   # puntos de enganche (snap)
        self.ident = f"posicion:{ident}"
        self.normales = normales        # B-1190: por candidato, las normales de sus caras (None = siempre se ofrece)

    def _ofrecidos(self, g):
        """B-1190: los candidatos visibles desde la vista actual: los que tienen alguna cara mirando a la cámara. Sin
        normales, todos. Se calcula al dibujar y al agarrar, así que girar la vista cambia cuáles hay."""
        if self.normales is None:
            return self.candidatos
        v = g.visor
        ojo = None if getattr(v, "ortografica", True) else np.asarray(v.ojo(), float)
        salida = []
        for (p, t), ns in zip(self.candidatos, self.normales, strict=True):
            hacia = np.asarray(v.R[2], float) if ojo is None else ojo - p
            if ns is None or any(float(n @ hacia) > 1e-9 for n in ns):
                salida.append((p, t))
        return salida

    def _enganchado(self):
        """Candidato donde está el punto ahora (o None): se marca en azul, como Fusion."""
        for p, t in self.candidatos:
            if float(np.linalg.norm(p - self.punto)) < 1e-4:
                return p
        return None

    def dibujar(self, g, activo):
        # como Fusion: punto blanco con borde oscuro y una cruz fina sobre el plano
        color = AMARILLO_ACTIVO if activo is not None else self.color
        k = self.esc(g, self.punto)
        u, v = perpendiculares(self.normal)
        r = self.radio_px * k
        cruz = np.array([self.punto - u * r * 1.6, self.punto + u * r * 1.6,
                         self.punto - v * r * 1.6, self.punto + v * r * 1.6])
        relleno = AMARILLO_ACTIVO if activo is not None else (1.0, 1.0, 1.0)
        prims = [("lineas", cruz, color, 1.8)]
        enganche = self._enganchado()
        prims += marcas_enganche(self, g, self._ofrecidos(g), enganche)
        return prims + _disco(g.visor, self.punto, 5.5 * k, relleno, borde=BORDE_ESFERA)

    def tocar(self, g, q):
        s, ok = g.pantalla([self.punto])
        if not ok[0]:
            return math.inf, None
        return max(0.0, float(np.linalg.norm(s[0] - q)) - 6.0), "mover"      # ~15 px de radio de agarre

    def empezar(self, g, pos, sub):
        o, r = g.rayo(pos)
        p = plano_rayo(o, r, self.punto, self.normal)
        if p is None:
            return None
        return {"desde": self.punto - p, "origen": self.punto, "normal": self.normal}

    def mover(self, g, estado, pos):
        o, r = g.rayo(pos)
        p = plano_rayo(o, r, estado["origen"], estado["normal"])
        if p is None:
            return {}
        p = p + estado["desde"]
        enganche = self._candidato_cerca(g, pos)
        return self.al_mover(enganche if enganche is not None else p)

    def _candidato_cerca(self, g, pos):
        """Punto de enganche a menos de ENGANCHE_PX del cursor (el más cercano), o None."""
        cands = self._ofrecidos(g)
        if not cands:
            return None
        s, ok = g.pantalla([p for p, _t in cands])
        q = np.array([pos.x(), pos.y()], float)
        d = np.linalg.norm(s - q, axis=1)
        d[~ok] = np.inf
        i = int(np.argmin(d))
        return cands[i][0] if d[i] <= ENGANCHE_PX else None


def marcas_enganche(asa, g, candidatos, enganche):
    """Marcas de enganche (el centro de la cara, esquinas, puntos medios); la enganchada, azul y más grande."""
    prims = []
    for p, tipo in candidatos:
        if enganche is None or p is not enganche:
            prims += _disco(g.visor, p, (4.5 if tipo == "centro" else 3.2) * asa.esc(g, p), (1.0, 1.0, 1.0),
                            borde=BORDE_ESFERA)
    if enganche is not None:
        prims += _disco(g.visor, enganche, 6.5 * asa.esc(g, enganche), AMARILLO_ACTIVO, borde=BORDE_ESFERA)
    return prims


class Angulo(Manipulador):
    """Arco con asa: gira alrededor de `eje` (regla de la mano derecha) desde la dirección `inicio`.
    El asa está a `valor·factor` grados. `radio` en mm (p. ej. el radio del perfil que gira) o None
    para un radio constante en pantalla. `limites`: función que da {"minimo", "maximo"} y se llama al mover el asa
    por primera vez, para un tope caro de medir. `ver`: función que pasa el valor del campo al ángulo que se dibuja
    (P-147: el Ángulo de despegue sin signo)."""
    limites = None
    ver = None

    def __init__(self, clave, centro, eje, inicio, radio=None, factor=1.0, minimo=-360.0, maximo=360.0,
                 caja=True, color=AMARILLO, estricto=False):
        self.clave, self.centro, self.eje = clave, np.asarray(centro, float), unitario(eje)
        ini = np.asarray(inicio, float)
        ini = ini - self.eje * float(ini @ self.eje)
        self.u = unitario(ini) if np.linalg.norm(ini) > 1e-9 else perpendiculares(self.eje)[0]
        self.v = np.cross(self.eje, self.u)
        self.radio, self.factor, self.minimo, self.maximo = radio, factor, minimo, maximo
        self.caja, self.color, self.estricto = caja, color, estricto
        self.ident = f"angulo:{clave}"

    def _r(self, g):
        if self.radio and self.radio > 1e-6:
            return float(self.radio)
        return RADIO_ANGULO * self.esc(g, self.centro)

    def _theta(self, g):
        valor = g.valor(self.clave)
        return math.radians((self.ver(valor) if self.ver else valor) * self.factor)

    def _acotar(self, v):
        if self.limites is not None:
            tope, self.limites = self.limites(), None
            self.minimo, self.maximo = tope["minimo"], tope["maximo"]
        return max(_tope(self.minimo, 0.1, self.estricto, 1), min(_tope(self.maximo, 0.1, self.estricto, -1), v))

    def asa(self, g):
        t = self._theta(g)
        return self.centro + (self.u * math.cos(t) + self.v * math.sin(t)) * self._r(g)

    def dibujar(self, g, activo):
        color = AMARILLO_ACTIVO if activo is not None else self.color
        r, t = self._r(g), self._theta(g)
        asa = self.asa(g)
        k = self.esc(g, asa)
        prims = [("lineas", np.array([self.centro, self.centro + self.u * r, self.centro, asa]), color, 1.2)]
        if abs(t) > 1e-6:
            prims.append(("lineas", _segs(_arco(self.centro, self.u, self.v, r, 0.0, t)), color, 2.5))
        tangente = (-self.u * math.sin(t) + self.v * math.cos(t)) * (1.0 if t >= 0 else -1.0)
        prims += _cono(asa, tangente, LARGO_PUNTA * 0.8 * k, RADIO_PUNTA * k, color)
        prims += _disco(g.visor, asa, 4.5 * k, color)
        return prims

    def tocar(self, g, q):
        s, ok = g.pantalla([self.asa(g)])
        d = float(np.linalg.norm(s[0] - q)) - TOL_PX * 0.6 if ok[0] else math.inf
        t = self._theta(g)
        if abs(t) > 1e-6:
            sa, oka = g.pantalla(_arco(self.centro, self.u, self.v, self._r(g), 0.0, t, 24))
            d = min(d, _dist_segmentos_px(q, sa, oka))
        return d, "asa"

    def _angulo_en(self, g, pos, previo):
        o, r = g.rayo(pos)
        if abs(float(unitario(r) @ self.eje)) < 0.08:      # el plano del arco se ve de canto
            return None
        p = plano_rayo(o, r, self.centro, self.eje)
        if p is None:
            return None
        w = p - self.centro
        a = math.atan2(float(w @ self.v), float(w @ self.u))
        return _desenvolver(a, previo)

    def empezar(self, g, pos, sub):
        t0 = self._theta(g)
        a0 = self._angulo_en(g, pos, t0)
        if a0 is None:
            if abs(float(unitario(g.rayo(pos)[1]) @ self.eje)) >= 0.08:
                return None                      # el cursor cayó fuera del plano del arco
            # H-61: el plano del arco se ve de canto: se arrastra a lo largo de la tangente del asa en pantalla.
            tangente = -self.u * math.sin(t0) + self.v * math.cos(t0)
            est = _arco_pantalla(g, self.asa(g), tangente, self._r(g), pos)
            return None if est is None else {**est, "v0": g.valor(self.clave)}
        return {"a0": a0, "ultimo": a0, "v0": g.valor(self.clave)}

    def mover(self, g, estado, pos):
        if estado.get("pantalla"):
            if abs(self.factor) < 1e-12:
                return {}
            v = estado["v0"] + math.degrees(_mover_arco_pantalla(estado, pos)) / self.factor
            return {self.clave: self._acotar(v)}
        a = self._angulo_en(g, pos, estado["ultimo"])
        if a is None or abs(self.factor) < 1e-12:
            return {}
        estado["ultimo"] = a
        v = estado["v0"] + math.degrees(a - estado["a0"]) / self.factor
        return {self.clave: self._acotar(v)}

    def cajas(self, g, arrastre):
        if self.caja is True or (self.caja == "arrastre" and arrastre is not None):
            return [(self.clave, self.asa(g))]
        return []


class AnilloAngulo(Angulo):
    """P-139: el asa de la conicidad de Extruir dibujada como la de Fusion. Un anillo de 360° alrededor de `eje`, centrado
    en el pie de la flecha de distancia (`sigue`: (clave, dirección, solo magnitud) que corre el centro con ese valor, también
    mientras se arrastra la flecha). La mitad de adelante va llena y la de atrás punteada, con el eje punteado y marcas
    cortas cada 90°. El asa es un punto sobre el anillo. En reposo se ve solo un arco corto junto al asa (por eso cerca
    de −90° parece de canto); el anillo entero y la caja de valor salen al pasar el ratón o al arrastrar."""

    ayuda = "Especificar la distancia y el ángulo de inclinación"      # el cartel de Fusion al pasar el ratón
    ARCO_REPOSO = math.radians(28)
    GRUPO = "anillo"
    AZUL = estilo_asas.fabrica("anillo")     # el anillo de Fusion (medido en su captura); sobre un fondo oscuro no se vería:
    AZUL_EN_OSCURO = _rgb("#8fb3dc")    # ahí va el mismo azul, más claro
    AZUL_ASA, BORDE_ASA, HALO_ASA = _rgb("#1e98c8"), _rgb("#e6f6fc"), _rgb("#9fd3e8")
    FANTASMA = _rgb("#c8ced6")          # la flecha de distancia mientras se usa el anillo, y el eje
    RADIO = LARGO_FLECHA + 8.0          # px: como Fusion, a 0° el asa queda más allá de la punta de la flecha, no encima

    def _r(self, g):
        return self.RADIO * self.esc(g, self.centro)

    def __init__(self, clave, centro, eje, inicio, sigue=None, hacia_camara=False, caja_siempre=False, giro=None,
                 de_frente=None, **kw):
        self.de_frente = de_frente      # P-486: (ejes, i): sin dibujo ni asa si la vista mira de frente a otro eje que el i
        self.giro = giro      # B-1117: función g → matriz 3×3 que lleva el anillo al eje en que su ángulo gira de verdad
        self.caja_siempre = caja_siempre        # B-468: el asa principal (Revolución) deja su caja abierta, como Fusion
        super().__init__(clave, centro, eje, inicio, caja="arrastre", **kw)
        self.base, self.sigue = self.centro.copy(), sigue
        self.u0 = self.u if hacia_camara else None    # P-151: el 0° del lado de la cámara, como la flecha de la tríada
        self._eje_u = (self.eje.copy(), self.u.copy(), None if self.u0 is None else self.u0.copy())

    def _seguir(self, g):
        R = getattr(g.visor, "R", None)
        if self.giro is not None:
            M = np.asarray(self.giro(g), float)
            eje0, u_0, u00 = self._eje_u
            self.eje = M @ eje0
            self.u, self.v = M @ u_0, np.cross(self.eje, M @ u_0)
            self.u0 = None if u00 is None else M @ u00
        if self.u0 is not None and R is not None:
            self.u = -self.u0 if float(self.u0 @ np.asarray(R[2], float)) < 0 else self.u0
            self.v = np.cross(self.eje, self.u)
        if self.sigue is not None:
            clave, direccion, magnitud = self.sigue
            v = g.valor(clave)
            self.centro = self.base + np.asarray(direccion, float) * (abs(v) if magnitud else v)

    def asa(self, g):
        self._seguir(g)
        return super().asa(g)

    def _oculto(self, g):
        frente = None if self.de_frente is None else eje_de_frente(g, self.de_frente[0])
        return frente is not None and frente != self.de_frente[1]

    def dibujar(self, g, activo):
        self._seguir(g)
        if self._oculto(g):
            return []
        oscuro = getattr(getattr(g.visor, "config", None), "oscuro", lambda: False)()
        color = self.AZUL_EN_OSCURO if oscuro else self.AZUL
        r, t, c = self._r(g), self._theta(g), self.centro
        if activo is None:
            prims = [("lineas", _segs(_arco(c, self.u, self.v, r, t - self.ARCO_REPOSO, t + self.ARCO_REPOSO)), color, 2.0)]
        else:
            atras = np.asarray(getattr(g.visor, "R", np.identity(3))[2], float)     # hacia el ojo
            pts = _arco(c, self.u, self.v, r, 0.0, 2 * math.pi, 120)
            segs = list(zip(pts[:-1], pts[1:], strict=True))
            delante = [s for s in segs if float(((s[0] + s[1]) / 2 - c) @ atras) >= 0]
            detras = [s for i, s in enumerate(segs) if float(((s[0] + s[1]) / 2 - c) @ atras) < 0 and i % 2 == 0]
            k = self.esc(g, c)
            eje = [c + self.eje * r * a for a in np.linspace(-0.6, 0.6, 10)]          # punteado: un tramo sí y otro no
            marcas = [c + (self.u * math.cos(a) + self.v * math.sin(a)) * (r + d * k)
                      for a in np.arange(4) * math.pi / 2 for d in (6.0, 13.0)]
            prims = [("lineas", np.array(delante).reshape(-1, 3), color, 2.0),
                     ("lineas", np.array(detras).reshape(-1, 3), color, 1.4),
                     ("lineas", np.array(eje), self.FANTASMA, 1.4),
                     ("lineas", np.array(marcas), color, 2.5)]
        asa = self.asa(g)
        k = self.esc(g, asa)
        # como en Fusion: un disco celeste acostado en el plano del anillo, con halo pálido y el centro claro
        prims.append(("lineas", _segs(_arco(asa, self.u, self.v, 9.0 * k, 0.0, 2 * math.pi, 24)), self.HALO_ASA, 1.6))
        for radio, tono in ((7.5, self.AZUL_ASA), (2.5, self.BORDE_ASA)):
            y = radio * k * np.linspace(-1, 1, 15)
            x = np.sqrt(np.maximum((radio * k) ** 2 - y * y, 0.0))
            fila = asa + self.v * y[:, None]
            prims.append(("lineas", np.stack([fila - self.u * x[:, None], fila + self.u * x[:, None]], axis=1).reshape(-1, 3),
                          tono, 2.0))
        return prims

    def tocar(self, g, q):
        self._seguir(g)
        if self._oculto(g):
            return math.inf, "asa"
        s, ok = g.pantalla([self.asa(g)])
        return (float(np.linalg.norm(s[0] - q)) - TOL_PX * 0.6 if ok[0] else math.inf), "asa"

    def empezar(self, g, pos, sub):
        self._seguir(g)
        return super().empezar(g, pos, sub)

    def mover(self, g, estado, pos):
        self._seguir(g)
        return super().mover(g, estado, pos)

    def cajas(self, g, arrastre):
        if self._oculto(g):
            return []
        if self.caja_siempre or _activo(g) == self.ident:
            return [(self.clave, self.asa(g))]
        return []


_SIN_CONTORNO = {CONTORNO, AnilloAngulo.AZUL, AnilloAngulo.AZUL_EN_OSCURO, AnilloAngulo.AZUL_ASA, AnilloAngulo.BORDE_ASA,
                 AnilloAngulo.HALO_ASA, AnilloAngulo.FANTASMA}


def _activo(g):
    """Ident del asa que se arrastra o, si no, de la que tiene el ratón encima (None si ninguna)."""
    arrastre, encima = getattr(g, "_arrastre", None), getattr(g, "_hover", None)
    return arrastre["m"].ident if arrastre else (encima[0] if encima else None)


AYUDA_CALCOMANIA = "Modificar el tamaño de la imagen o la colocación"
CON_ESCALA = ("lienzo", "calcomania", "insertar_svg", "insertar_dxf")      # comandos con la caja «Factor de escala» del codo
GRIS_CALCOMANIA = _rgb("#c9c9c9")
BORDE_CALCOMANIA = _rgb("#444444")
AZUL_CALCOMANIA = _rgb("#289acb")


def _figura_calcomania(g, centro, u, v, puntos, color, activo, borde=BORDE_CALCOMANIA):
    """Silueta propia sobre el plano, rellena con líneas para que el modelo no tape el asa."""
    puntos = np.asarray(puntos, float)
    k = g.escala(centro)
    mundo = lambda xy: centro + (xy[:, :1] * u + xy[:, 1:] * v) * k  # noqa: E731
    relleno = []
    for y in np.arange(puntos[:, 1].min() + 0.3, puntos[:, 1].max(), 0.6):
        cortes = []
        for a, b in zip(puntos, np.roll(puntos, -1, axis=0), strict=True):
            if min(a[1], b[1]) <= y < max(a[1], b[1]):
                cortes.append(a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]))
        cortes.sort()
        for i in range(0, len(cortes) - 1, 2):
            relleno.extend(((cortes[i], y), (cortes[i + 1], y)))
    contorno = mundo(np.vstack((puntos, puntos[0])))
    return [("lineas", mundo(np.asarray(relleno)), _aclarar(color, 0.4) if activo else color, 1.4),
            ("lineas", _segs(contorno), AZUL_CALCOMANIA if activo else borde, 2.0)]


def _tocar_figura(g, centro, u, v, puntos, q):
    k = g.escala(centro)
    puntos = np.asarray(puntos, float)
    s, ok = g.pantalla(centro + (puntos[:, :1] * u + puntos[:, 1:] * v) * k)
    if not ok.all():
        return math.inf
    if QPolygonF([QPointF(*p) for p in s]).containsPoint(QPointF(*q), Qt.OddEvenFill):
        return 0.0
    return _dist_segmentos_px(q, np.vstack((s, s[0])), np.ones(len(s) + 1, bool))


class FlechaCalcomania(Flecha):
    """Traslación axial con flecha plana gris, separada del cuadrado central."""
    ayuda = AYUDA_CALCOMANIA
    inclinable = False
    _contorno = ((22, -31), (40, -31), (40, -38), (54, -28), (40, -18), (40, -25), (22, -25))

    def __init__(self, clave, centro, u, v):
        super().__init__(clave, centro, u if clave == "dx" else v, caja="arrastre")
        self.u, self.v = np.asarray(u), np.asarray(v)

    def _sobre_eje(self, o, r, origen, direccion):
        # La flecha se agarra lejos del eje: en perspectiva, la recta más cercana al rayo se corre; el plano no.
        n = np.cross(self.u, self.v)
        den = float(r @ n)
        if abs(den) < 1e-9:
            return recta_rayo(o, r, origen, direccion)
        return float((o + r * (float((origen - o) @ n) / den) - origen) @ direccion)

    def _ejes(self):
        return (self.u, self.v) if self.clave == "dx" else (self.v, self.u)

    def puntos(self, g):
        u, v = self._ejes()
        k = self.esc(g, self.origen)
        return self.origen + (u * 22 - v * 28) * k, self.origen + (u * 54 - v * 28) * k

    def dibujar(self, g, activo):
        return _figura_calcomania(g, self.origen, *self._ejes(), self._contorno, GRIS_CALCOMANIA, activo is not None)

    def tocar(self, g, q):
        return _tocar_figura(g, self.origen, *self._ejes(), self._contorno, q), "flecha"


class PosicionCalcomania(Posicion):
    """Cuadrado central de traslación libre en las dos direcciones del plano."""
    ayuda = AYUDA_CALCOMANIA
    _contorno = ((-10, -10), (10, -10), (10, 10), (-10, 10))

    def __init__(self, centro, plano):
        super().__init__("calcomania", centro, plano.normal,
                         lambda q: {"dx": float((q - plano.origen) @ plano.u),
                                    "dy": float((q - plano.origen) @ plano.v)})
        self.u, self.v = np.asarray(plano.u), np.asarray(plano.v)

    def dibujar(self, g, activo):
        return _figura_calcomania(g, self.punto, self.u, self.v, self._contorno, GRIS_CALCOMANIA, activo is not None)

    def tocar(self, g, q):
        return _tocar_figura(g, self.punto, self.u, self.v, self._contorno, q), "mover"


class GiroCalcomania(Angulo):
    """Arco gris superior con círculo y punto, sin radios ni círculo completo."""
    ayuda = "Girar la imagen sobre su centro"

    def _r(self, g):
        return 96 * self.esc(g, self.centro)

    def _origen_arco(self, g):
        return self.centro + (self.v * 28 - self.u * 10) * self.esc(g, self.centro)

    def asa(self, g):
        t = self._theta(g)
        return self._origen_arco(g) + (self.u * math.cos(t) + self.v * math.sin(t)) * self._r(g)

    def _angulo_en(self, g, pos, previo):
        o, r = g.rayo(pos)
        if abs(float(unitario(r) @ self.eje)) < 0.08:
            return None
        origen = self._origen_arco(g)
        p = plano_rayo(o, r, origen, self.eje)
        if p is None:
            return None
        w = p - origen
        return _desenvolver(math.atan2(float(w @ self.v), float(w @ self.u)), previo)

    def dibujar(self, g, activo):
        t = (self._theta(g) + math.pi) % (2 * math.pi) - math.pi
        # Conserva el tramo aprobado y lo prolonga si la manija lo supera.
        arco = _arco(self._origen_arco(g), -self.v, self.u, self._r(g),
                     min(math.pi / 6, math.pi / 2 + t), max(5 * math.pi / 6, math.pi / 2 + t))
        color = AZUL_CALCOMANIA if activo is not None else BORDE_CALCOMANIA
        asa = self.asa(g)
        circulo = [(10 * math.cos(t), 10 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 40)[:-1]]
        punto = [(2 * math.cos(t), 2 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 20)[:-1]]
        tramos = [("lineas", np.array([a, b]),
                   color if activo is not None else _aclarar(color, abs(2 * (i + 0.5) / (len(arco) - 1) - 1) ** 2), 1.6)
                  for i, (a, b) in enumerate(zip(arco[:-1], arco[1:], strict=True))]
        return (tramos
                + _figura_calcomania(g, asa, -self.v, self.u, circulo, GRIS_CALCOMANIA, activo is not None)
                + _figura_calcomania(g, asa, -self.v, self.u, punto, BORDE_CALCOMANIA, False))

    def tocar(self, g, q):
        s, ok = g.pantalla([self.asa(g)])
        return (max(0.0, float(np.linalg.norm(s[0] - q)) - 10) if ok[0] else math.inf), "asa"


class EscalaCalcomania(AsaRadial):
    """Codo azul y factor uniforme; conserva también las proporciones personalizadas."""
    ayuda = AYUDA_CALCOMANIA
    _contorno = ((-18, 25), (10, 25), (10, 31), (-18, 31))
    _vertical = ((25, -18), (31, -18), (31, 10), (25, 10))
    _codo = ([(12 + 19 * math.cos(t), 12 + 19 * math.sin(t)) for t in np.linspace(0, math.pi / 2, 17)]
             + [(12 + 13 * math.cos(t), 12 + 13 * math.sin(t)) for t in np.linspace(math.pi / 2, 0, 17)])

    def __init__(self, centro, u, v):
        super().__init__("ancho", centro, u, caja=False)
        self.u, self.v = np.asarray(u), np.asarray(v)
        self.ident = "escala:calcomania"
        self.en_medidas = False             # True en Calcomanía: el asa escribe las medidas

    def puntos(self, g):
        asa = self.origen + (self.u + self.v) * 24 * self.esc(g, self.origen)
        return self.origen, asa

    def dibujar(self, g, activo):
        prims = []
        for contorno, color in ((self._contorno, GRIS_CALCOMANIA), (self._vertical, GRIS_CALCOMANIA),
                                (self._codo, AZUL_CALCOMANIA)):
            prims += _figura_calcomania(g, self.origen, self.u, self.v, contorno, color, activo is not None,
                                       (1.0, 1.0, 1.0) if contorno is self._codo else BORDE_CALCOMANIA)
        k = self.esc(g, self.origen)
        centro = self.origen + (self.u + self.v) * 12 * k
        prims.append(("lineas", _segs(_arco(centro, self.u, self.v, 16 * k, 0, math.pi / 2)), (1.0, 1.0, 1.0), 1.0))
        return prims

    def tocar(self, g, q):
        return _tocar_figura(g, self.origen, self.u, self.v, self._codo, q), "escala"

    def empezar(self, g, pos, sub):
        normal = np.cross(self.u, self.v)
        p = plano_rayo(*g.rayo(pos), self.origen, normal)
        if p is None or np.linalg.norm(p - self.origen) < 1e-9:
            return None
        v0 = g.valor("escala")
        # B-2370: lo que se mueve el mouse es lo que se mueve la esquina (media diagonal); sin medidas, lo que mide el asa
        media = v0 * math.hypot(g.valor("ancho"), g.valor("alto")) / 2
        radio = float(np.linalg.norm(p - self.origen))
        return {"radio": radio, "v0": v0, "normal": normal, "media": media or radio,
                "ancho": g.valor("ancho"), "alto": g.valor("alto")}

    def mover(self, g, estado, pos):
        p = plano_rayo(*g.rayo(pos), self.origen, estado["normal"])
        if p is None:
            return {}
        factor = 1 + (float(np.linalg.norm(p - self.origen)) - estado["radio"]) / estado["media"]
        escala = max(0.001, estado["v0"] * factor)
        if not self.en_medidas:
            return {"escala": escala}
        medidas = {"ancho": max(0.001, estado["ancho"] * escala), "escala": 1.0}
        if not g.panel.valores.get("mantener_proporcion"):
            medidas["alto"] = max(0.001, estado["alto"] * escala)
        return medidas

    def cajas(self, g, arrastre):
        return [("escala", self.puntos(g)[1])]


class Volteo(AsaRadial):
    """Moño o reloj de arena con flecha curva; un clic alterna el volteo."""
    ayuda = AYUDA_CALCOMANIA
    _triangulos = (((-9, -8), (-9, 8), (0, 0)), ((9, -8), (0, 0), (9, 8)))

    def __init__(self, clave, centro, u, v):
        super().__init__(clave, centro, u, caja=False)
        self.u, self.v = np.asarray(u), np.asarray(v)
        self.horizontal = clave in ("voltear", "voltear_h")

    def _geom(self, g):
        k = self.esc(g, self.origen)
        x, y = (-58, -28) if self.horizontal else (-28, -58)
        return self.origen + (self.u * x + self.v * y) * k, self.direccion, k

    def dibujar(self, g, activo):
        centro, _, k = self._geom(g)
        u, v = (self.u, self.v) if self.horizontal else (self.v, -self.u)
        invertida = bool(g.panel.valores.get(self.clave))
        prims = []
        for i, triangulo in enumerate(self._triangulos):
            color = AZUL_CALCOMANIA if (i == 1) != invertida else GRIS_CALCOMANIA
            prims += _figura_calcomania(g, centro, u, v, triangulo, color, activo is not None)
        arco = _arco(centro + v * 7 * k, u, v, 10 * k, math.radians(25), math.radians(165))
        prims += [("lineas", _segs(arco), AZUL_CALCOMANIA if activo is not None else BORDE_CALCOMANIA, 1.5)]
        prims += _figura_calcomania(g, centro, u, v, ((7, 9), (12, 12), (7, 15)), BORDE_CALCOMANIA, activo is not None)
        return [("lineas", puntos, (1.0, 1.0, 1.0), grosor + 2) for _, puntos, _, grosor in prims] + prims

    def tocar(self, g, q):
        centro, _, _ = self._geom(g)
        return _tocar_figura(g, centro, self.u, self.v, ((-11, -11), (11, -11), (11, 18), (-11, 18)), q), "volteo"

    def empezar(self, g, pos, sub):
        g.escribir({self.clave: not bool(g.panel.valores.get(self.clave))})
        return {}

    def mover(self, g, estado, pos):
        return {}


class FlechaNormal(Manipulador):
    """Flecha fija sobre una superficie: muestra su lado positivo (hacia donde van Desfase y Engrosar), no se arrastra."""

    def __init__(self, ident, origen, direccion):
        self.ident, self.origen, self.direccion = f"normal:{ident}", np.asarray(origen, float), unitario(direccion)

    def dibujar(self, g, activo):
        k = self.esc(g, self.origen)
        d = dir_visible(g.visor, self.direccion, self.origen)
        cuello = self.origen + d * (LARGO_FLECHA - LARGO_PUNTA) * k
        return [("lineas", np.array([self.origen, cuello]), AMARILLO, 3.0)] + _cono(
            cuello, d, LARGO_PUNTA * k, RADIO_PUNTA * k, AMARILLO)


class AsaCantidad(Manipulador):
    """Asa de cantidad de copias de un patrón: un disco junto a la última copia que se tira a lo largo del patrón y
    suma o quita copias de a una cada `paso` mm. `posicion(n)` da (punto, tangente) de la última copia si hay `n`."""
    GRUPO = "puntos"
    ayuda = "Cantidad de copias"

    def __init__(self, clave, posicion, paso, minimo=1, maximo=500):
        self.clave, self.posicion, self.paso, self.minimo, self.maximo = clave, posicion, max(float(paso), 1e-3), minimo, maximo
        self.ident = f"cantidad:{clave}"

    def _n(self, g):
        return max(self.minimo, int(round(g.valor(self.clave))))

    def _asa(self, g):
        p, t = self.posicion(self._n(g))
        return p + perpendiculares(t)[0] * 16 * self.esc(g, p), p, t

    def dibujar(self, g, activo):
        asa, p, _t = self._asa(g)
        color = AMARILLO_ACTIVO if activo is not None else AMARILLO
        return ([("lineas", np.array([p, asa]), color, 1.4)]
                + _disco(g.visor, asa, 7.0 * self.esc(g, asa), color if activo is not None else (1.0, 1.0, 1.0), borde=BORDE_ESFERA))

    def tocar(self, g, q):
        s, ok = g.pantalla([self._asa(g)[0]])
        return (max(0.0, float(np.linalg.norm(s[0] - q)) - 6.0) if ok[0] else math.inf), "asa"

    def empezar(self, g, pos, sub):
        asa, _p, t = self._asa(g)
        s0 = recta_rayo(*g.rayo(pos), asa, t)
        return None if s0 is None else {"s0": s0, "n0": self._n(g), "asa": asa, "t": t}

    def mover(self, g, estado, pos):
        s = recta_rayo(*g.rayo(pos), estado["asa"], estado["t"])
        if s is None:
            return {}
        return {self.clave: int(min(self.maximo, max(self.minimo, estado["n0"] + round((s - estado["s0"]) / self.paso))))}

    def cajas(self, g, arrastre):
        return [(self.clave, self._asa(g)[0])]


class AsaLista(Manipulador):
    """Asa de un campo de lista (tamaño o largo de una fijación): un disco que se tira a lo largo de una dirección y salta
    a la opción más cercana. `opciones`: [(texto, número)]; el disco está en `origen + direccion * número * factor`."""
    GRUPO = "puntos"
    ayuda = "Valor de la lista"

    def __init__(self, clave, opciones, actual, origen, direccion, factor=1.0):
        self.clave, self.opciones, self.actual, self.factor = clave, list(opciones), float(actual), float(factor)
        self.origen, self.direccion = np.asarray(origen, float), unitario(direccion)
        self.ident = f"lista:{clave}"

    def _asa(self):
        return self.origen + self.direccion * self.actual * self.factor

    def dibujar(self, g, activo):
        asa = self._asa()
        color = AMARILLO_ACTIVO if activo is not None else AMARILLO
        return ([("lineas", np.array([self.origen, asa]), color, 1.4)]
                + _disco(g.visor, asa, 7.0 * self.esc(g, asa), color if activo is not None else (1.0, 1.0, 1.0), borde=BORDE_ESFERA))

    def tocar(self, g, q):
        s, ok = g.pantalla([self._asa()])
        return (max(0.0, float(np.linalg.norm(s[0] - q)) - 6.0) if ok[0] else math.inf), "asa"

    def empezar(self, g, pos, sub):
        s0 = recta_rayo(*g.rayo(pos), self.origen, self.direccion)
        return None if s0 is None else {"s0": s0}

    def mover(self, g, estado, pos):
        s = recta_rayo(*g.rayo(pos), self.origen, self.direccion)
        if s is None:
            return {}
        numero = self.actual + (s - estado["s0"]) / self.factor
        return {self.clave: min(self.opciones, key=lambda o: abs(o[1] - numero))[0]}

    def cajas(self, g, arrastre):
        return []


class AsaRuta(Manipulador):
    """Asa que se desliza por una ruta (Plano en ruta, Punto a lo largo de la ruta): el campo `clave` es la fracción
    del largo; se puede pasar de los extremos, donde la ruta sigue recta. `ts` y `puntos` (N, 3) son una muestra
    de la ruta; al arrastrar se toma el punto de la muestra más cercano al cursor en pantalla."""
    GRUPO = "puntos"
    ayuda = "Deslizar por la ruta"

    def __init__(self, clave, ts, puntos, factor=1.0):
        self.clave, self.ts, self.puntos_ruta = clave, np.asarray(ts, float), np.asarray(puntos, float)
        self.factor = float(factor)                 # el campo guarda fracción × factor (100 = porcentaje)
        self.ident = f"ruta:{clave}"

    def asa(self, g):
        t = min(max(g.valor(self.clave) / self.factor, self.ts[0]), self.ts[-1])
        return np.array([np.interp(t, self.ts, self.puntos_ruta[:, i]) for i in range(3)])

    def dibujar(self, g, activo):
        color = AMARILLO_ACTIVO if activo is not None else AMARILLO
        asa = self.asa(g)
        return ([("lineas", _segs(self.puntos_ruta), color, 1.4)]
                + _disco(g.visor, asa, 7.0 * self.esc(g, asa), color if activo is not None else (1.0, 1.0, 1.0), borde=BORDE_ESFERA))

    def tocar(self, g, q):
        s, ok = g.pantalla([self.asa(g)])
        return (max(0.0, float(np.linalg.norm(s[0] - q)) - 6.0) if ok[0] else math.inf), "asa"

    def empezar(self, g, pos, sub):
        return {}

    def mover(self, g, estado, pos):
        s, ok = g.pantalla(self.puntos_ruta)
        q = np.array([pos.x(), pos.y()], float)
        mejor = (math.inf, None)
        for i in range(len(s) - 1):
            if not (ok[i] and ok[i + 1]):
                continue
            ab = s[i + 1] - s[i]
            u = min(1.0, max(0.0, float((q - s[i]) @ ab) / (float(ab @ ab) or 1.0)))
            d = float(np.linalg.norm(s[i] + ab * u - q))
            if d < mejor[0]:
                mejor = (d, self.ts[i] + u * (self.ts[i + 1] - self.ts[i]))
        return {} if mejor[1] is None else {self.clave: float(mejor[1]) * self.factor}

    def cajas(self, g, arrastre):
        return [(self.clave, self.asa(g))]


class RecorridoRuta:
    """Muestra de una ruta (la cadena de aristas que recorre un patrón en trayectoria): puntos y longitudes de arco.
    `punto(s)` y `tangente(s)` dan la posición sobre la ruta a esa longitud de arco: las rutas cerradas dan la vuelta y
    las abiertas se detienen en sus extremos (nada se extrapola)."""

    def __init__(self, puntos, arco, cerrada):
        self.puntos, self.arco, self.cerrada = np.asarray(puntos, float), np.asarray(arco, float), bool(cerrada)
        self.largo = float(self.arco[-1])

    def _s(self, s):
        return s % self.largo if self.cerrada else min(max(float(s), 0.0), self.largo)

    def punto(self, s):
        s = self._s(s)
        return np.array([np.interp(s, self.arco, self.puntos[:, i]) for i in range(3)])

    def tangente(self, s):
        s = self._s(s)
        i = int(min(max(np.searchsorted(self.arco, s) - 1, 0), len(self.arco) - 2))
        return unitario(self.puntos[i + 1] - self.puntos[i])

    def arco_mas_cercano(self, g, pos, previo=None):
        """Longitud de arco del punto de la ruta más cercano al cursor `pos` en pantalla; en rutas cerradas, la
        equivalente (± una vuelta) más cercana a `previo`, para que arrastrar más de una vuelta no salte."""
        s, ok = g.pantalla(self.puntos)
        q = np.array([pos.x(), pos.y()], float)
        mejor = (math.inf, None)
        for i in range(len(s) - 1):
            if not (ok[i] and ok[i + 1]):
                continue
            ab = s[i + 1] - s[i]
            u = min(1.0, max(0.0, float((q - s[i]) @ ab) / (float(ab @ ab) or 1.0)))
            d = float(np.linalg.norm(s[i] + ab * u - q))
            if d < mejor[0]:
                mejor = (d, self.arco[i] + u * (self.arco[i + 1] - self.arco[i]))
        if mejor[1] is None:
            return None
        a = float(mejor[1])
        if self.cerrada and previo is not None:
            a += self.largo * round((previo - a) / self.largo)
        return a


class AsaRecorrido(Manipulador):
    """Asa de la distancia de un patrón en trayectoria SOBRE el recorrido real: un disco donde termina el tramo repartido
    (de `s0` a `s0 + valor · factor` de longitud de arco, con signo) que se desliza por la ruta; arrastrarlo cambia la
    distancia por la longitud realmente recorrida. `factor` es n − 1 si el campo es la separación entre copias y 1 si
    es la extensión total. En una ruta abierta no pasa de sus extremos."""
    GRUPO = "puntos"
    ayuda = "Distancia sobre la trayectoria"

    def __init__(self, clave, recorrido, s0, factor=1.0):
        self.clave, self.recorrido, self.s0, self.factor = clave, recorrido, float(s0), max(float(factor), 1e-9)
        self.ident = f"recorrido:{clave}"

    def _fin(self, g):
        return self.s0 + g.valor(self.clave) * self.factor

    def asa(self, g):
        return self.recorrido.punto(self._fin(g))

    def dibujar(self, g, activo):
        color = AMARILLO_ACTIVO if activo is not None else AMARILLO
        fin = self._fin(g)
        tramo = np.array([self.recorrido.punto(s) for s in np.linspace(self.s0, fin, 48)])
        asa = self.asa(g)
        return ([("lineas", _segs(tramo), color, 3.0)]
                + _disco(g.visor, asa, 7.0 * self.esc(g, asa), color if activo is not None else (1.0, 1.0, 1.0),
                         borde=BORDE_ESFERA))

    def tocar(self, g, q):
        s, ok = g.pantalla([self.asa(g)])
        return (max(0.0, float(np.linalg.norm(s[0] - q)) - 6.0) if ok[0] else math.inf), "asa"

    def empezar(self, g, pos, sub):
        return {"previo": self._fin(g)}

    def mover(self, g, estado, pos):
        a = self.recorrido.arco_mas_cercano(g, pos, estado["previo"])
        if a is None:
            return {}
        estado["previo"] = a
        valor = (a - self.s0) / self.factor
        if abs(valor) < 0.01:
            valor = math.copysign(0.01, g.valor(self.clave) or 1.0)
        return {self.clave: valor}

    def cajas(self, g, arrastre):
        return [(self.clave, self.asa(g))]


class CasillasCopias(Manipulador):
    """Una casilla sobre cada instancia de un patrón (la «Suppression» de Fusion): tocarla suprime esa copia o la
    restaura. `items`: [(identificador, punto 3D, estado)] con estado "ok" (casilla marcada), "suprimida" (vacía, en
    rojo) o cualquier otro ("fuera", "repetida": la copia no se crea y no se puede cambiar). Los `originales` (el
    identificador del original) se dibujan pero no se pueden tocar. `alternar(identificador)` devuelve los valores
    que escribir en el diálogo."""
    ayuda = "Tocá una copia para suprimirla o restaurarla"
    LADO_PX = 7.0

    def __init__(self, items, alternar, originales=()):
        self.items, self.alternar, self.originales = list(items), alternar, set(originales)
        self.ident = "casillas"

    def _tocable(self, i):
        ident, _p, estado = self.items[i]
        return estado in ("ok", "suprimida") and ident not in self.originales

    def dibujar(self, g, activo):
        R = getattr(g.visor, "R", np.identity(3))
        u, v = np.asarray(R[0], float), np.asarray(R[1], float)
        prims = []
        for i, (ident, p, estado) in enumerate(self.items):
            h = self.LADO_PX * self.esc(g, p)
            if estado == "ok":
                color = AMARILLO_ACTIVO if activo == i else (AMARILLO if ident not in self.originales else (0.55, 0.55, 0.6))
            elif estado == "suprimida":
                color = (0.95, 0.4, 0.35) if activo == i else (0.88, 0.18, 0.15)
            else:
                color = (0.6, 0.6, 0.6)
            esq = np.array([p + h * (-u - v), p + h * (u - v), p + h * (u + v), p + h * (-u + v), p + h * (-u - v)])
            prims.append(("lineas", _segs(esq), color, 2.0))
            if estado == "ok":
                filas = np.linspace(-1.0, 1.0, 7)
                izq = np.array([p + h * (-u + f * v) for f in filas])
                der = np.array([p + h * (u + f * v) for f in filas])
                prims.append(("lineas", np.stack([izq, der], axis=1).reshape(-1, 3), color, 2.0))
                marca = np.array([p + h * (-0.55 * u - 0.05 * v), p + h * (-0.15 * u - 0.5 * v),
                                  p + h * (0.6 * u + 0.55 * v)])
                prims.append(("lineas", _segs(marca), (1.0, 1.0, 1.0), 2.2))
            else:
                cruz = np.array([p + h * (-0.6 * u - 0.6 * v), p + h * (0.6 * u + 0.6 * v),
                                 p + h * (-0.6 * u + 0.6 * v), p + h * (0.6 * u - 0.6 * v)])
                prims.append(("lineas", cruz, color, 2.2))
        return prims

    def tocar(self, g, q):
        mejor = (math.inf, None)
        for i, (_ident, p, _estado) in enumerate(self.items):
            if not self._tocable(i):
                continue
            s, ok = g.pantalla([p])
            if ok[0]:
                d = max(0.0, float(np.linalg.norm(s[0] - q)) - self.LADO_PX * 1.3)
                if d < mejor[0]:
                    mejor = (d, i)
        return mejor

    def empezar(self, g, pos, sub):
        g.escribir(self.alternar(self.items[sub][0]))
        return {}

    def cajas(self, g, arrastre):
        return []


def asas_imagen(pl, dx, dy, escala=True, volteo=("voltear", "voltear_v")):
    """Gizmo de Fusion para una imagen o un dibujo sobre el plano `pl` (Lienzo, Calcomanía, Insertar SVG y DXF):
    cuadrado central (mover), flechas X/Y, arco (girar), codo (escala) y moños (voltear H y V)."""
    o = pl.a_3d(dx, dy)
    asas = [PosicionCalcomania(o, pl), FlechaCalcomania("dx", o, pl.u, pl.v), FlechaCalcomania("dy", o, pl.u, pl.v),
            GiroCalcomania("angulo", o, pl.normal, pl.v, caja=True)]
    if escala:
        asas.append(EscalaCalcomania(o, pl.u, pl.v))
    return asas + [Volteo(volteo[0], o, pl.u, pl.v), Volteo(volteo[1], o, pl.u, pl.v)]


class Triada(Manipulador):
    """Tríada de Mover/copiar en `centro`, alineada con los ejes del diseño. `claves`: campos de
    traslación X/Y/Z; `giros`: campos de giro alrededor de X/Y/Z (None = sin arcos). `compacta`: la de Mover/copiar de
    Fusion (P-151): flechas chicas, para que los anillos de giro queden por afuera; con color por eje (P-708)."""
    ident = "triada"

    def __init__(self, centro, claves=("dx", "dy", "dz"), giros=("rx", "ry", "rz"), planos=True, esfera=True, ejes=None, solo_giros=False,
                 compacta=False, imanes=()):
        self.centro, self.claves, self.giros = np.asarray(centro, float), tuple(claves), giros
        self.imanes = [np.asarray(p, float) for p in imanes]      # P-453: puntos de otros cuerpos a los que se engancha el centro
        self._iman_actual = None
        self.freno = None          # P-706: (caja de lo que se mueve sin correr, cajas de los demás); lo pone Mover
        self.frenados = ()         # campos que quedaron justo en un contacto o un imán: los saltos no los redondean
        self.compacta = compacta
        # largo, desde dónde arranca la flecha y dónde van los cuadraditos (fracciones del largo), punta, radio de la esfera
        self.largo, self.desde, self.cuadro, self.punta, self.r_esfera = (
            (64.0, 0.55, (0.22, 0.48), (15.0, 7.0), 6.0) if compacta else
            (LARGO_TRIADA, 0.2, (0.24, 0.40), (LARGO_PUNTA, RADIO_PUNTA), 7.0))
        self.planos, self.esfera, self.solo_giros = planos and not solo_giros, esfera, solo_giros
        self.ejes = np.identity(3) if ejes is None else np.asarray(ejes, float)      # filas: X, Y, Z de la tríada

    def _signo(self, g, i):
        """La compacta apunta cada flecha hacia la cámara, como Fusion (la Y de la vista isométrica sale hacia adelante).
        Un eje casi perpendicular a la vista (la Y en la vista superior, 0,1° hacia el ojo) no se da vuelta: queda en +Y (B-1301)."""
        R = getattr(g.visor, "R", None)
        return -1.0 if self.compacta and R is not None and float(self.ejes[i] @ np.asarray(R[2], float)) < -GIRO_MIN else 1.0

    def _dir(self, g, i):
        return dir_visible(g.visor, self.ejes[i] * self._signo(g, i), self.centro)

    def _base(self, i):
        e = self.ejes
        return e[i], e[(i + 1) % 3], e[(i + 2) % 3]

    def _eje_de_frente(self, g):
        """P-486: la compacta, vista de frente a uno de sus ejes (vista superior, frontal…), deja solo los otros dos, el
        plano entre ellos y el arco de giro de ese eje, como Fusion. None en una vista inclinada."""
        return eje_de_frente(g, self.ejes) if self.compacta else None

    def _partes(self, g):
        """[(sub, polilínea 3D para tocar)] de cada asa."""
        k = self.esc(g, self.centro)
        L, c = self.largo * k, self.centro
        frente = self._eje_de_frente(g)
        partes = []
        for i in () if self.solo_giros else range(3):
            if self.claves[i] is None or i == frente:
                continue
            e = self._dir(g, i)
            partes.append((("eje", i), np.array([c + e * L * self.desde, c + e * L])))
        if self.giros:
            for i in range(3):
                if self.giros[i] is None or (frente is not None and i != frente):
                    continue
                _, a, b = self._base(i)
                partes.append((("giro", i), _arco(c, a, b, L * 0.7, math.radians(15), math.radians(75), 14)))
        if self.planos:
            for i in range(3) if frente is None else (frente,):
                _, a, b = self._base(i)
                a, b = a * self._signo(g, (i + 1) % 3), b * self._signo(g, (i + 2) % 3)     # entre las flechas dibujadas
                lo, hi = L * self.cuadro[0], L * self.cuadro[1]
                partes.append((("plano", i), np.array([c + a * lo + b * lo, c + a * hi + b * lo, c + a * hi + b * hi,
                                                       c + a * lo + b * hi, c + a * lo + b * lo])))
        return partes, k

    def dibujar(self, g, activo):
        partes, k = self._partes(g)
        c, L = self.centro, self.largo * k
        largo_punta, radio_punta = self.punta
        prims = []
        for sub, poli in partes:
            tipo, i = sub
            color = colores_boceto.rgb(("triada_x", "triada_y", "triada_z")[i])      # P-708: un color por eje
            if activo == sub:
                color = _aclarar(color, 0.5)
            if tipo == "eje":
                e = self._dir(g, i)
                cuello = c + e * (L - largo_punta * k)
                prims.append(("lineas", np.array([poli[0], cuello]), color, 3.0))
                prims += _cono(cuello, e, largo_punta * k, radio_punta * k, color)
            elif tipo == "giro":
                prims.append(("lineas", _segs(poli), color, 3.5))
                prims += _disco(g.visor, poli[len(poli) // 2], 4.0 * k, color)
            else:
                _, a, b = self._base(i)
                lineas = []
                for t in np.linspace(0, 1, 9):          # relleno con líneas: siempre visible
                    p0 = poli[0] + (poli[3] - poli[0]) * t
                    lineas += [p0, p0 + (poli[1] - poli[0])]
                prims.append(("tris", np.array([poli[0], poli[1], poli[2], poli[0], poli[2], poli[3]]), color, 0.55))
                prims.append(("lineas", np.array(lineas), _aclarar(color, 0.35), 2.0))
                prims.append(("lineas", _segs(poli), BORDE_ESFERA if self.compacta else color, 1.5))
        if self.esfera:
            color = _aclarar(GRIS_ESFERA, 0.5) if activo == ("esfera", 0) else GRIS_ESFERA
            prims += _disco(g.visor, c, self.r_esfera * k, color, BORDE_ESFERA)
        if self._iman_actual is not None and activo is not None:
            prims += _anillo(g.visor, self._iman_actual, 9.0 * self.esc(g, self._iman_actual), AZUL_ASA)    # P-490: como Fusion
        return prims

    def _iman(self, g, punto):
        """Punto de otro cuerpo a ENGANCHE_PX píxeles de `punto` en pantalla (el más cercano), o None; con Ctrl, el más
        cercano esté donde esté (lo fija)."""
        if not self.imanes:
            return None
        s, ok = g.pantalla(self.imanes)
        q, ok_q = g.pantalla([punto])
        if not ok_q[0]:
            return None
        d = np.linalg.norm(s - q[0], axis=1)
        d[~ok] = np.inf
        i = int(np.argmin(d))
        ctrl = bool(QApplication.keyboardModifiers() & Qt.ControlModifier)
        return self.imanes[i] if d[i] <= (math.inf if ctrl else ENGANCHE_PX) and math.isfinite(d[i]) else None

    def _mete(self, corrido):
        """¿La caja de lo que se mueve, corrida `corrido` (mm), se mete en la de otro cuerpo? Tocarse no cuenta."""
        (lo, hi), otras = self.freno
        return any(np.all(np.minimum(hi + corrido, b[1]) - np.maximum(lo + corrido, b[0]) > 1e-6) for b in otras)

    def _contacto(self, g, c, antes, corrido, ejes):
        """P-706: `corrido` con cada eje de `ejes` frenado donde las cajas se tocan. Se frena al llegar y sigue frenado
        3 enganches más; tirando más allá, pasa (para encimar a propósito). shortcut: cajas envolventes; con piezas
        curvas o en L el contacto es el de su caja, distancia exacta entre formas si no alcanza."""
        (lo, hi), otras = self.freno
        tol = ENGANCHE_PX * self.esc(g, c)
        corrido, frenados = corrido.copy(), []
        for k in ejes:
            lados = [j for j in range(3) if j != k]
            cerca = []
            for b in otras:
                if not all(min(hi[j] + corrido[j], b[1][j]) - max(lo[j] + corrido[j], b[0][j]) > 1e-6 for j in lados):
                    continue
                for t, signo in ((b[0][k] - hi[k], 1.0), (b[1][k] - lo[k], -1.0)):
                    pasa = (corrido[k] - t) * signo                    # > 0: ya se metió por ese lado
                    venia_de_afuera = (antes[k] - t) * signo <= 1e-6
                    if -tol <= pasa <= (3 * tol if venia_de_afuera else tol):
                        cerca.append(t)
            if cerca:
                corrido[k] = min(cerca, key=lambda t: abs(t - corrido[k]))
                frenados.append(k)
        return corrido, frenados

    def _enganchar(self, g, c, v0, delta, ejes):
        """El movimiento del arrastre con sus imanes: contacto entre piezas (P-706), después puntos de otros cuerpos
        (P-453) siempre que no entierren la pieza. Con Ctrl, el punto más cercano, entierre o no."""
        self._iman_actual, self.frenados = None, ()
        ctrl = bool(QApplication.keyboardModifiers() & Qt.ControlModifier)
        if self.freno is not None and not ctrl:
            antes = self.ejes.T @ v0
            corrido, frenados = self._contacto(g, c, antes, self.ejes.T @ (v0 + delta), ejes)
            if frenados:
                self.frenados = tuple(self.claves[k] for k in frenados)
                delta = self.ejes @ corrido - v0
                self._iman_actual = c + self.ejes.T @ delta
                return delta
        if self.imanes and (cerca := self._iman(g, c + self.ejes.T @ delta)) is not None:
            con_iman = self.ejes @ (cerca - c)
            con_iman = np.where(np.isin(np.arange(3), ejes), con_iman, delta)
            if ctrl or self.freno is None or not self._mete(self.ejes.T @ (v0 + con_iman)):
                self._iman_actual = c + self.ejes.T @ con_iman
                self.frenados = tuple(self.claves[k] for k in ejes)      # lo enganchado es exacto: sin saltos encima
                return con_iman
        return delta

    def tocar(self, g, q):
        partes, k = self._partes(g)
        mejor = (math.inf, None)
        for sub, poli in partes:
            s, ok = g.pantalla(poli)
            if sub[0] == "plano":                       # dentro del cuadradito también vale
                if ok.all():
                    xs, ys = s[:4, 0], s[:4, 1]
                    if QPolygonF([QPointF(float(x), float(y)) for x, y in zip(xs, ys, strict=True)]).containsPoint(
                            QPointF(float(q[0]), float(q[1])), Qt.OddEvenFill):
                        d = 0.0
                    else:
                        d = _dist_segmentos_px(q, s, ok)
                else:
                    d = math.inf
            else:
                d = _dist_segmentos_px(q, s, ok)
            if d < mejor[0]:
                mejor = (d, sub)
        if self.esfera:
            s, ok = g.pantalla([self.centro])
            if ok[0]:
                d = float(np.linalg.norm(s[0] - q)) - self.r_esfera
                if d < mejor[0] or d <= 0:
                    mejor = (max(d, 0.0), ("esfera", 0))
        return max(mejor[0] - MARGEN_TRIADA_PX, 0.0), mejor[1]      # P-708: se agarra sin tanta puntería

    def etiqueta(self, g):
        """P-708: arrastrando un cuadradito o la bolita, cuánto se movió (las flechas y los aros ya tienen su caja)."""
        a = g._arrastre
        if a is None or a["m"].ident != self.ident or (a.get("sub") or ("",))[0] not in ("plano", "esfera"):
            return None
        movidos = [f"{n} {g.valor(k):g} mm" for n, k in zip("XYZ", self.claves, strict=True) if k and abs(g.valor(k)) > 1e-9]
        return (" · ".join(movidos), self.centro) if movidos else None

    def _valores(self, g, claves):
        return np.array([g.valor(k) for k in claves], float)

    def empezar(self, g, pos, sub):
        o, r = g.rayo(pos)
        c = self.centro.copy()
        tipo, i = sub
        if tipo == "eje":
            v0 = g.valor(self.claves[i])
            if fraccion_visible(g.visor, self.ejes[i]) < APUNTA_A_CAMARA:       # apunta a la cámara: se sigue la flecha dibujada
                est = _empezar_en_pantalla(g, pos, c, self._dir(g, i))
                return None if est is None else {**est, "sub": sub, "c": c, "v0": v0, "signo": self._signo(g, i)}
            s0 = recta_rayo(o, r, c, self.ejes[i])
            return None if s0 is None else {"sub": sub, "c": c, "s0": s0, "v0": v0, "todos": self._valores(g, self.claves)}
        if tipo == "giro":
            _, a, b = self._base(i)
            p = plano_rayo(o, r, c, self.ejes[i])
            if p is not None and abs(float(unitario(r) @ self.ejes[i])) >= 0.08:
                w = p - c
                ang = math.atan2(float(w @ b), float(w @ a))
                return {"sub": sub, "c": c, "a0": ang, "ultimo": ang, "v0": g.valor(self.giros[i])}
            # H-61: el plano del arco se ve de canto: se arrastra a lo largo de la tangente del asa en pantalla.
            m = math.radians(45.0)             # el punto del asa, en el medio del arco (de 15° a 75°)
            radio = self.largo * self.esc(g, c) * 0.7
            tangente = -a * math.sin(m) + b * math.cos(m)
            est = _arco_pantalla(g, c + (a * math.cos(m) + b * math.sin(m)) * radio, tangente, radio, pos)
            return None if est is None else {**est, "sub": sub, "c": c, "v0": g.valor(self.giros[i])}
        n = self.ejes[i] if tipo == "plano" else np.asarray(g.visor.R[2], float)
        p0 = plano_rayo(o, r, c, n)
        if p0 is None:
            return None
        return {"sub": sub, "c": c, "n": n, "p0": p0, "v0": self._valores(g, self.claves)}

    def mover(self, g, estado, pos):
        o, r = g.rayo(pos)
        tipo, i = estado["sub"]
        c = estado["c"]
        if tipo == "eje":
            if estado.get("pantalla"):
                return {self.claves[i]: estado["v0"] + estado["signo"] * _mover_en_pantalla(estado, pos)}
            s = recta_rayo(o, r, c, self.ejes[i])
            if s is None:
                return {}
            delta = np.zeros(3)
            delta[i] = s - estado["s0"]
            delta = self._enganchar(g, c, estado["todos"], delta, (i,))     # B7: la flecha también se engancha (solo su eje)
            return {self.claves[i]: estado["v0"] + float(delta[i])}
        if tipo == "giro":
            if estado.get("pantalla"):
                return {self.giros[i]: estado["v0"] + math.degrees(_mover_arco_pantalla(estado, pos))}
            _, a, b = self._base(i)
            p = plano_rayo(o, r, c, self.ejes[i])
            if p is None:
                return {}
            w = p - c
            ang = _desenvolver(math.atan2(float(w @ b), float(w @ a)), estado["ultimo"])
            estado["ultimo"] = ang
            return {self.giros[i]: estado["v0"] + math.degrees(ang - estado["a0"])}
        p = plano_rayo(o, r, c, estado["n"])
        if p is None:
            return {}
        delta = self.ejes @ (p - estado["p0"])
        if tipo == "plano":
            delta[i] = 0.0
        delta = self._enganchar(g, c, estado["v0"], delta, tuple(k for k in range(3) if tipo != "plano" or k != i))
        nuevos = estado["v0"] + delta
        return {k: float(v) for k, v in zip(self.claves, nuevos, strict=True)}

    def cajas(self, g, arrastre):
        k = self.esc(g, self.centro)
        if self.compacta and arrastre is None and any(      # P-708: arrastrando, solo el número de lo que se agarró
                abs(g.valor(c)) > 1e-9 for c in self.claves if c is not None):
            # P-489: como Fusion, los 3 campos (X, Y, Z) pegados a sus flechas mientras hay un movimiento
            frente = self._eje_de_frente(g)
            return [(self.claves[i], self.centro + self._dir(g, i) * self.largo * k) for i in range(3) if i != frente]
        if arrastre is None:
            return []
        tipo, i = arrastre
        if tipo == "eje":
            return [(self.claves[i], self.centro + self._dir(g, i) * self.largo * k)]
        if tipo == "giro" and self.giros:
            _, a, b = self._base(i)
            return [(self.giros[i], self.centro + (a + b) * self.largo * k * 0.7 / math.sqrt(2))]
        return []


# ---------------------------------------------------------------- contorno y huella
def _contornos(prims):
    """Contorno oscuro bajo cada línea de las asas (se dibuja antes que ellas): el asa se separa del fondo y del modelo.
    El anillo del ángulo (P-139) va sin él, fino como en Fusion."""
    return [("lineas", p[1], CONTORNO, float(p[3]) + GROSOR_CONTORNO) for p in prims
            if p[0] == "lineas" and len(p[1]) > 1 and p[2] not in _SIN_CONTORNO]


def _con_estilo(prims, grupo):
    """P-149: (contornos, dibujo) con el color y la opacidad que la persona eligió para el grupo. Con los de fábrica no
    toca nada. Los contornos se sacan del dibujo original, antes de cambiar los colores que los excluyen."""
    contornos = _contornos(prims)
    op = estilo_asas.opacidad(grupo)
    if estilo_asas.propio(grupo):
        c = estilo_asas.rgb(grupo)
        if grupo == "anillo":
            cambia = {AnilloAngulo.AZUL: c, AnilloAngulo.AZUL_EN_OSCURO: c, AnilloAngulo.AZUL_ASA: c}
        else:
            cambia = {AMARILLO: c, AMARILLO_ACTIVO: _aclarar(c),       # B-1191: la tríada compacta también
                      **{tuple(colores_boceto.rgb(f"triada_{n}")): c for n in "xyz"}}
        prims = [p if p[2] is None else (p[0], p[1], cambia.get(tuple(p[2]), p[2]), *p[3:]) for p in prims]
    if op < 1.0:
        prims = [_con_alfa(p, op) for p in prims]
        contornos = [_con_alfa(p, op) for p in contornos]
    return contornos, prims


def _con_alfa(prim, op):
    """La primitiva con su alfa multiplicado por `op`: el cuarto valor del color, o el alfa propio de los triángulos."""
    if prim[0] == "tris":
        return (*prim[:3], prim[3] * op)
    color = prim[2] if prim[2] is not None else (1.0, 1.0, 1.0)
    return (prim[0], prim[1], (*color[:3], (color[3] if len(color) > 3 else 1.0) * op), *prim[3:])


# Coordenadas baricéntricas de 15 puntos que reparten un triángulo (B-1259: asas dibujadas con relleno).
_EN_TRIANGULO = np.array([(i, j, 4 - i - j) for i in range(5) for j in range(5 - i)], float) / 4


def _huella(prims):
    """Puntos del mundo sobre las asas: 5 por segmento de línea, 15 por triángulo relleno y las marcas."""
    puntos = []
    for p in prims:
        if not len(p[1]):
            continue
        d = np.asarray(p[1], float).reshape(-1, 3)
        if p[0] == "lineas":
            d = d[:len(d) - len(d) % 2]
            a, b = d[0::2], d[1::2]
            puntos += [a + (b - a) * t for t in (0.0, 0.25, 0.5, 0.75, 1.0)]
        elif p[0] in ("tris", "silueta"):
            tris = d[:len(d) - len(d) % 3].reshape(-1, 3, 3)
            puntos.append((_EN_TRIANGULO @ tris).reshape(-1, 3))
        elif p[0] == "puntos":
            puntos.append(d)
    return np.concatenate(puntos) if puntos else np.zeros((0, 3))


TOPE_TRIANGULOS_COPIA, TOPE_PUNTOS_COPIAS = 200, 20000     # por encima, la cámara se trababa con piezas complejas
# Los 12 triángulos de una caja, por índice de esquina (bit 0: x, bit 1: y, bit 2: z).
_CARAS_CAJA = np.array([(0, 1, 3), (0, 3, 2), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4),
                        (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 3, 7), (1, 7, 5)])


def _liviana(vertices):
    """La malla de una copia tal cual; si es grande, los 12 triángulos de su caja."""
    # shortcut: un solo dibujo con muchas copias queda como UNA caja y tapa sus huecos; separar por copia si molesta.
    v = np.asarray(vertices, float).reshape(-1, 3)
    if len(v) <= 3 * TOPE_TRIANGULOS_COPIA:
        return v
    mn, mx = v.min(0), v.max(0)
    esquinas = np.array([[(mx if i >> eje & 1 else mn)[eje] for eje in range(3)] for i in range(8)])
    return esquinas[_CARAS_CAJA].reshape(-1, 3)


def _tapado(rect, tris):
    """Cuántos de 24 puntos repartidos en `rect` caen dentro de algún triángulo en pantalla (Mx3x2)."""
    if not len(tris):
        return 0
    lo, hi = tris.min(1), tris.max(1)
    t = tris[(hi[:, 0] >= rect.left()) & (lo[:, 0] <= rect.right()) & (hi[:, 1] >= rect.top()) & (lo[:, 1] <= rect.bottom())]
    if not len(t):
        return 0
    xs, ys = np.meshgrid(np.linspace(rect.left(), rect.right(), 6), np.linspace(rect.top(), rect.bottom(), 4))
    return int(_adentro(np.stack([xs.ravel(), ys.ravel()], axis=1), t).sum())


def _adentro(q, tris):
    """Cuáles de los puntos `q` (Nx2) caen dentro de algún triángulo (Mx3x2)."""
    dentro, libres = np.zeros(len(q), bool), np.arange(len(q))
    tanda = max(1, 100_000 // max(1, len(q)))           # de a tandas: la memoria no crece con las copias
    for i in range(0, len(tris), tanda):
        a, b, c = tris[i:i + tanda, 0], tris[i:i + tanda, 1], tris[i:i + tanda, 2]
        p = q[libres]
        lados = [(v - u)[None, :, 0] * (p[:, None, 1] - u[None, :, 1])
                 - (v - u)[None, :, 1] * (p[:, None, 0] - u[None, :, 0]) for u, v in ((a, b), (b, c), (c, a))]
        area = (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]
        en = np.all([s >= 0 for s in lados], axis=0) | np.all([s <= 0 for s in lados], axis=0)
        adentro = (en & (np.abs(area) > 1e-9)).any(axis=1)
        dentro[libres[adentro]] = True
        libres = libres[~adentro]
        if not len(libres):
            break
    return dentro


def _rejilla_libre(ancho, alto, w, h, centro, rellenos):
    """Esquinas de una rejilla sobre toda la vista, sin las de centro tapado, de la más cercana a `centro` a la más
    lejana (B-1257)."""
    x, y = np.meshgrid(np.arange(2, w - ancho - 1, ancho // 2), np.arange(2, h - alto - 1, alto))
    medios = np.stack([x.ravel() + ancho / 2, y.ravel() + alto / 2], axis=1)
    medios = medios[~_adentro(medios, rellenos)]                # con todo tapado no queda nada que probar
    medios = medios[np.argsort(((medios - centro) ** 2).sum(1), kind="stable")]
    return (medios - (ancho / 2, alto / 2)).astype(int).tolist()


def _candidatos_caja(ancho, alto):
    """Desplazamientos (dx, dy) de la esquina de la caja respecto del punto al que pertenece, del más cercano al más lejano."""
    salida = []
    for d in (14, 30, 56, 90):
        salida += [(d, -alto - 6), (d, -alto / 2), (d, 6), (-ancho - d, -alto - 6), (-ancho - d, -alto / 2),
                   (-ancho - d, 6), (-ancho / 2, -alto - d), (-ancho / 2, d)]
    return salida


def _choques(rect, huella):
    """Cuántos puntos de la huella de las asas caen dentro de `rect` (con un margen)."""
    if not len(huella):
        return 0
    m = MARGEN_CAJA_PX
    x, y = huella[:, 0], huella[:, 1]
    return int(np.count_nonzero((x >= rect.left() - m) & (x <= rect.right() + m) & (y >= rect.top() - m) & (y <= rect.bottom() + m)))


# ---------------------------------------------------------------- caja de valor
def qss_caja():
    """Estilo de la caja de valor con el color del borde y el tamaño de letra que eligió la persona (P-149)."""
    borde = "".join(f"{round(c * 255):02x}" for c in estilo_asas.rgb("cajas"))
    f = temas.letra("vista")
    letra = f'font-family: "{f.family()}"; font-size: {f.pointSizeF() * estilo_asas.tamano("cajas"):.1f}pt;'
    return f"""
QLineEdit#caja_manipulador {{ background: {colores_boceto.hex('caja_fondo')}; color: {colores_boceto.hex('caja_texto')};
                              border: 1px solid {colores_boceto.hex('caja_borde')}; {letra}
                              padding: 1px 4px; selection-background-color: {temas.color('seleccion')};
                              selection-color: {temas.color('seleccion_texto')}; }}
QLineEdit#caja_manipulador:focus {{ border: 1px solid #{borde}; }}
"""
# B-375: el valor fuera de rango (o que no se entiende), como Fusion: subrayado rojo
QSS_CAJA_ROJA = "QLineEdit#caja_manipulador { background: #ffd9d9; border-bottom: 2px solid #e0302a; }"


class CajaValor(QLineEdit):
    """Caja de valor flotante junto al manipulador (hija del visor). Enter aplica, Esc vuelve."""

    def __init__(self, gestor, clave):
        super().__init__(gestor.visor)
        self.gestor, self.clave = gestor, clave
        self.setObjectName("caja_manipulador")
        self.setStyleSheet(qss_caja())
        self.ajustar_ancho()
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.punto = None
        # P-144: como el «⋮» de Fusion y el campo del panel, ofrece los parámetros para usarlos en la expresión
        self.lista = autocompletar(self, self.parametros)
        self.accion_menu = self.addAction(icono("mas_opciones"), QLineEdit.ActionPosition.TrailingPosition)
        self.accion_menu.setToolTip("Valores recientes, parámetros y Medir")
        self.accion_menu.triggered.connect(self.abrir_menu)

    def ajustar_ancho(self):
        self.setFixedWidth(max(round(112 * estilo_asas.tamano("cajas")), self.fontMetrics().horizontalAdvance("123,45 mm") + 32))

    def parametros(self):
        tabla = getattr(self.gestor.ctx, "parametros", None)          # el diálogo de Animación no tiene tabla
        return nombres_sugeridos(tabla) if tabla is not None else []

    def menu(self):
        """Como el «⋮» de Fusion (P-144): los últimos valores tecleados de este tipo (elegir uno lo aplica), los
        parámetros (favoritos primero: se escriben donde está el cursor) y, en una longitud, Medir."""
        menu = QMenu(self)
        tipo = self.gestor.tipo(self.clave)
        for texto in [x for x in RECIENTES.get(tipo, []) if x != self.text().strip()]:     # el que ya está no
            menu.addAction(texto, lambda x=texto: (self.setText(x), self.gestor.aplicar_caja(self)))
        nombres = self.parametros()
        if nombres and menu.actions():
            menu.addSeparator()
        for nombre in nombres:
            menu.addAction(nombre, lambda n=nombre: (self.setFocus(), self.insert(n)))
        if tipo == LONGITUD and isinstance(self.gestor.panel, QWidget):    # Animación y la vista previa no se atenúan
            if menu.actions():
                menu.addSeparator()
            menu.addAction(icono("medir"), "Medir", lambda: self.gestor.medir_en_caja(self.clave))
        if not menu.actions():
            menu.addAction("Sin valores recientes ni parámetros").setEnabled(False)
        return menu

    def abrir_menu(self):
        menu = self.menu()                  # como Fusion: debajo de la caja, alineado a su borde derecho
        menu.exec(self.mapToGlobal(self.rect().bottomRight()) - QPoint(menu.sizeHint().width() - 1, -1))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.gestor.aplicar_caja(self):
                self.gestor.aceptar_comando()            # B-468: como Fusion, Enter aplica el valor y acepta el comando
            e.accept()
            return
        if e.key() == Qt.Key_Escape:
            self.gestor.cancelar_comando()               # B-468: un solo Esc cancela
            e.accept()
            return
        # Auditoría de Mover: la caja enfocada sola se quedaba con → ←. Sin nada tecleado y con todo elegido, siguen
        # siendo del comando; con el cursor puesto en el texto, lo mueven.
        if e.key() in (Qt.Key_Left, Qt.Key_Right) and not self.isModified() and self.selectedText() == self.text() \
                and self.gestor.comando.tecla(self.gestor.panel, e):
            self.selectAll()            # el valor nuevo queda elegido: la flecha siguiente también mueve
            return
        super().keyPressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        # P-489/B-1202: el texto queda listo para reemplazarlo. B-475: si ya se tecleó algo, no (el «15» quedaba en «5»)
        QTimer.singleShot(0, lambda: isValid(self) and not self.isModified() and self.selectAll())

    def focusNextPrevChild(self, siguiente):
        """P-489: Tab aplica el valor y pasa al campo siguiente (X→Y→Z) con su texto seleccionado, como Fusion."""
        cajas = [c for c in self.gestor.cajas.values() if isValid(c) and not c.isHidden()]
        if len(cajas) < 2 or self not in cajas:
            return super().focusNextPrevChild(siguiente)
        self.gestor.aplicar_caja(self)
        otra = cajas[(cajas.index(self) + (1 if siguiente else -1)) % len(cajas)]
        otra.setFocus(Qt.TabFocusReason)
        otra.selectAll()
        return True

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() in (Qt.PopupFocusReason, Qt.ActiveWindowFocusReason):
            return                  # «⋮», sugerencias o Alt+Tab: se vuelve a la misma caja con lo tecleado
        self.gestor.confirmar_caja(self)
        self.gestor.sincronizar_cajas()


RECIENTES = {}              # tipo de valor → últimos textos aplicados en una caja (P-144), el más nuevo primero
MAX_RECIENTES = 5
CAPA_MEDIR = "medir_caja"


def recordar_valor(tipo, texto):
    lista = [texto] + [x for x in RECIENTES.get(tipo, []) if x != texto]
    RECIENTES[tipo] = lista[:MAX_RECIENTES]


class FantasmaMover(Manipulador):
    """P-454/P-489: mientras se mueve o gira con Mover/copiar, la sombra del original (translúcida, sin caja ni líneas).
    Solo dibuja: no toca el kernel. `valores()` devuelve (traslación en mm como vector, ángulo en grados); sin movimiento
    no se ve nada. Las medidas van en los campos editables del visor (`Triada.cajas`)."""
    ident = "fantasma_mover"
    GRIS = (0.62, 0.64, 0.68)
    EN_HUELLA = False      # G1: no es un asa; las cajas de valor esquivaban sus miles de puntos (260 ms por movimiento)

    def __init__(self, caja, valores, tris=None):
        self.caja, self.valores = (np.asarray(caja[0], float), np.asarray(caja[1], float)), valores
        self.tris = None if tris is None else np.asarray(tris, np.float32).reshape(-1, 3)

    def _mov(self, g):
        try:
            d, ang = self.valores(g)
        except Exception:  # noqa: BLE001 — un valor a medio teclear no dibuja nada
            return None
        d = np.asarray(d, float)
        return (d, float(ang)) if float(np.linalg.norm(d)) > 1e-9 or abs(ang) > 1e-9 else None

    def dibujar(self, g, activo):
        """P-489: solo la sombra, el original translúcido donde estaba (como Fusion): sin caja, sin líneas ni guías."""
        if self.tris is None or not len(self.tris) or self._mov(g) is None:
            return []
        return [("tris", self.tris, self.GRIS, 0.28)]


# ---------------------------------------------------------------- gestor
class GestorManipuladores(QObject):
    """Une los manipuladores de un comando con el visor y el panel (ver el docstring del módulo)."""

    def __init__(self, panel):
        super().__init__(panel if isinstance(panel, QObject) else None)    # el diálogo de Animación no es un QObject
        self.panel, self.visor, self.ctx, self.comando = panel, panel.visor, panel.ctx, panel.comando
        self.manips = []
        self.cajas = {}                 # clave → CajaValor
        self._hover = None              # (ident, sub)
        self._arrastre = None           # {"m", "sub", "estado"}
        self._base_apoyo = None         # (estado, selección) de la que salen las asas: el valor solo las mueve
        self._escribiendo = False
        self._sincronizando = False
        self._cerrado = False
        self.oculto = False             # P-259: Aceptar calcula aparte con la tarjeta oculta
        self._firma = None
        self._huella = np.zeros((0, 3))     # puntos del mundo sobre las asas: ahí no se pone ninguna caja
        self._copias = None                 # (capas, sus dibujos livianos, cámara, puntos y triángulos en pantalla)
        self._redibujo_pendiente = False
        self._decimales = 2
        self._cursor = None
        self._pila_arrastres, self._pila_rehacer = [], []
        self.trazo = None               # `Trazo` en curso
        self._tragar_soltar = False
        self._valores_vistos = None     # P-700: con qué valores se miró por última vez (ver `seguir_asas`)
        self._sano = None               # B-345: valores del asa agarrada con la última previa sana
        self._soltado = None            # B-2572: (sano, soltado) a la espera de una previa pesada
        self._freno = {}                # B-345: clave → (valor sano, sentido) que el asa no pasa en este arrastre
        self._saltos = None             # P-456: etiqueta «Salto 5 mm · 15°» junto a la tríada
        self._tamano = None             # B-2453: el rótulo de `Manipulador.etiqueta`
        self._aviso_tope = ""          # B-364: por qué frenó el asa, se muestra mientras sigue agarrada
        self._midiendo = None           # P-144: {"clave", "hits"} mientras el «⋮» › Medir espera dos clics
        self.visor.installEventFilter(self)
        self.visor.camara_cambiada.connect(self._camara)

    # ------------------------------------------------------------ datos para los manipuladores
    def campo(self, clave):
        return next((c for c in self.panel.campos if c.clave == clave), None)

    def tipo(self, clave):
        return getattr(self.campo(clave), "tipo", LONGITUD)

    def valor(self, clave):
        """Valor numérico actual del campo (mm o grados); 0 si la expresión no se puede evaluar."""
        try:
            return float(self.ctx.evaluar(str(self.panel.valores.get(clave, "0")), self.tipo(clave)))
        except Exception:  # noqa: BLE001 — una expresión inválida no rompe el dibujo
            return 0.0

    def escala(self, p):
        return mm_por_px(self.visor, p)

    def pantalla(self, puntos):
        s, ok = self.visor.puntos_pantalla(np.asarray(puntos, float).reshape(-1, 3))
        return np.asarray(s, float), np.asarray(ok, bool)

    def rayo(self, pos):
        o, r = self.visor.rayo(pos)
        return np.asarray(o, float), np.asarray(r, float)

    @property
    def arrastrando(self):
        return self._arrastre is not None

    # ------------------------------------------------------------ ciclo de vida
    def actualizar(self):
        """Recalcula los manipuladores con los valores del panel (la selección cambia su origen)."""
        if self._cerrado or self._escribiendo:
            return
        base = None
        if self.comando.CLAVE == "extruir" and getattr(self.panel, "_prisma_previa", None) is not None:
            # FL-2: de los elegidos solo su referencia; el `repr` de sus mallas costaba 120 ms por tecla
            datos = {k: [h.get("ref", h) if isinstance(h, dict) else h for h in v] if isinstance(v, list) else v
                     for k, v in self.panel.valores.items() if k not in ("distancia", "distancia2")}
            # P-99: arrastrando la flecha no se rearman las asas; fuera del arrastre la distancia entra en la base, porque
            # el tope del asa de conicidad depende de ella (B-360)
            base = (self.ctx.estado, repr(datos), self.valor("distancia") < 0,
                    None if self.arrastrando else (self.valor("distancia"), self.valor("distancia2")))
        elif self.comando.CLAVE == "vaciado":
            v = self.panel.valores
            base = (self.ctx.estado, repr([h["ref"] for h in v.get("caras") or []]), v.get("direccion"))
        elif self.comando.CLAVE in ("empalme_3d", "chaflan_3d"):     # el asa nace de la arista; el valor solo mueve su punta
            v = self.panel.valores
            base = (self.ctx.estado, _firma_elegidas(v.get("aristas")), v.get("tipo"),
                    v.get("tipo_radio"))    # P-143: la flecha va donde se hizo clic
        if base is not None and base == self._base_apoyo:
            self.redibujar()  # el valor solo mueve la flecha; no cambia su cara de apoyo ni su normal
            return
        try:
            self.manips = [m for m in (self.comando.manipuladores(self.ctx, self.panel.valores) or []) if m is not None]
            self._base_apoyo = base
        except Exception:  # noqa: BLE001 — un manipulador que no se puede calcular no rompe el comando
            log.debug("manipuladores de %s", self.comando.CLAVE, exc_info=True)
            self.manips = []
            self._base_apoyo = None
        if self._hover is not None and not any(m.ident == self._hover[0] for m in self.manips):
            self._hover = None
        area = (self.panel.parentWidget() if self.manips and getattr(self.comando, "TARJETA_SIN_TAPAR", False)
                and self._arrastre is None
                and getattr(self.panel, "_lado_libre", None) is None else None)
        if area is not None and hasattr(area, "reubicar"):
            area.reubicar()                   # B-1200: ya hay asas: la tarjeta puede salir de encima de la pieza
        if self._arrastre is not None:        # P-490: las asas se rearman en cada cuadro; el imán del arrastre sigue siendo el de la vieja
            viejo = self._arrastre["m"]
            for m in self.manips:
                if m.ident == viejo.ident and isinstance(m, Triada) and isinstance(viejo, Triada):
                    m._iman_actual = viejo._iman_actual
        self.redibujar()

    def redibujar(self):
        if self._cerrado or self.oculto:
            return
        prims, contornos, huella = [], [], []
        for m in self.manips:
            activo = None
            if self._arrastre is not None and self._arrastre["m"].ident == m.ident:
                activo = self._arrastre["sub"]
            elif self._hover is not None and self._hover[0] == m.ident:
                activo = self._hover[1]
            try:
                propias = m.dibujar(self, activo)
            except Exception:  # noqa: BLE001
                log.debug("dibujo de manipulador", exc_info=True)
                continue
            fondo, propias_estilo = _con_estilo(propias, m.GRUPO)
            contornos += fondo
            prims += propias_estilo
            if m.EN_HUELLA:
                huella += propias
        self._firma = self._firma_camara()
        self._huella = _huella(huella)
        self.visor.set_capa(CAPA, (contornos + prims) or None)
        self.sincronizar_cajas()
        self._etiqueta_saltos()
        self._etiqueta_asa()

    def _rotulo(self, rotulo, nombre, texto):
        """El rótulo chico sobre el visor (se crea la primera vez), con los colores de las cajas de valor."""
        if rotulo is None:
            rotulo = QLabel(self.visor)
            rotulo.setObjectName(nombre)
            rotulo.setAttribute(Qt.WA_TransparentForMouseEvents)
        estilo = (f"QLabel#{nombre} {{ background: {colores_boceto.hex('caja_fondo')}; "
                  f"color: {colores_boceto.hex('caja_texto')}; border: 1px solid {colores_boceto.hex('caja_borde')}; "
                  "padding: 1px 4px; }")
        if rotulo.styleSheet() != estilo:
            rotulo.setStyleSheet(estilo)
        rotulo.setText(texto)
        rotulo.adjustSize()
        return rotulo

    def _etiqueta_asa(self):
        """B-2453: el rótulo del asa que lo pide (el tamaño de Rosca), arriba de su línea."""
        dato = next((d for m in self.manips if (d := m.etiqueta(self)) is not None), None)
        q = None if dato is None else self.visor.proyectar(dato[1])
        if q is None:
            if self._tamano is not None:
                self._tamano.hide()
            return
        self._tamano = self._rotulo(self._tamano, "etiqueta_asa", dato[0])
        self._tamano.move(round(q.x() - self._tamano.width() / 2), round(q.y()) - self._tamano.height() - 6)
        self._tamano.show()

    def _etiqueta_saltos(self):
        """P-456: con el desplazamiento incremental prendido, «Salto 5 mm · 15°» chico debajo de la tríada (Fusion lo
        guarda en un menú; acá se ve). Sin tríada o sin incremento no hay etiqueta."""
        saltos = self._saltos_vigentes()
        tri = next((m for m in self.manips if isinstance(m, Triada)), None)
        if tri is None or saltos is None:
            if self._saltos is not None:
                self._saltos.hide()
            return
        lineal, angular = saltos
        fino = " · Ctrl: fino" if hasattr(self.comando, "SALTOS") else ""
        self._saltos = self._rotulo(self._saltos, "etiqueta_saltos", f"Salto {lineal:g} mm · {angular:g}°{fino}")
        self._saltos.setToolTip("Desplazamiento incremental: cada paso del asa salta esta distancia y este ángulo. "
                                "Se cambia en Rejilla › Mover las flechas de a saltos.")
        q = self.visor.proyectar(tri.centro)
        if q is None:
            self._saltos.hide()
            return
        self._saltos.move(round(q.x() - self._saltos.width() / 2), round(q.y() + tri.largo) + 16)      # P-708: bajo las flechas
        self._saltos.show()

    def mostrar_previa(self, prims):
        """Dibujo extra de la vista previa del comando (p. ej. el agujero en rojo); None lo borra."""
        if not self._cerrado:
            self.visor.set_capa(CAPA_PREVIA, prims or None)
            self._ubicar_cajas()

    def ocultar(self, oculto):
        """P-259: mientras Aceptar calcula aparte, las asas y sus cajas no se ven, como la tarjeta."""
        self.oculto = oculto
        if not oculto:
            self.redibujar()
            return
        self.visor.set_capa(CAPA, None)
        for rotulo in (self._saltos, self._tamano):
            if rotulo is not None:
                rotulo.hide()
        for caja in self.cajas.values():
            caja.hide()

    def cerrar(self):
        if self._cerrado:
            return
        self._terminar_medir()
        self._cerrado = True
        self._arrastre = self._hover = self.trazo = None
        try:
            self.visor.removeEventFilter(self)
            self.visor.camara_cambiada.disconnect(self._camara)
        except (RuntimeError, TypeError):
            pass
        self._restaurar_cursor()
        self.visor.set_capa(CAPA, None)
        self.visor.set_capa(CAPA_PREVIA, None)
        for caja in self.cajas.values():
            self._quitar_caja(caja)
        self.cajas = {}
        self.manips = []
        for rotulo in (self._saltos, self._tamano):
            if rotulo is not None:
                self._quitar_caja(rotulo)
        self._saltos = self._tamano = None

    @staticmethod
    def _quitar_caja(caja):
        if not isValid(caja):               # B-518: Qt ya la borró (cierre de la ventana con el panel abierto)
            return
        caja.hide()
        caja.setParent(None)                 # deja de ser hija del visor ya mismo (no espera al bucle de eventos)
        caja.deleteLater()

    # ------------------------------------------------------------ cámara
    def _firma_camara(self):
        v = self.visor
        try:
            return (tuple(np.round(np.asarray(v.objetivo, float), 5)), round(float(v.distancia), 5),
                    tuple(np.round(np.asarray(v.R, float).ravel(), 6)), v.width(), v.height(), bool(v.ortografica))
        except Exception:  # noqa: BLE001
            return None

    def _camara(self):
        """La cámara cambió (se emite en cada cuadro): el tamaño en pantalla tiene que seguir constante
        y las cajas siguen a sus manipuladores. Solo se redibuja si la cámara se movió de verdad."""
        if self._cerrado or self.oculto:
            return
        if self._firma_camara() != self._firma and not self._redibujo_pendiente:
            self._redibujo_pendiente = True
            QTimer.singleShot(0, self, self._redibujar_por_camara)
        else:
            self._ubicar_cajas()

    def _redibujar_por_camara(self):
        self._redibujo_pendiente = False
        self.redibujar()

    # ------------------------------------------------------------ cajas de valor
    def sincronizar_cajas(self):
        if self._cerrado or self._sincronizando or self.oculto:
            return
        self._sincronizando = True
        try:
            self._sincronizar_cajas()
        finally:
            self._sincronizando = False

    def aceptar_comando(self):
        """Enter en una caja: acepta el comando si el panel lo deja (con un valor inválido Aceptar está apagado)."""
        p = self.panel
        if hasattr(p, "aceptar") and getattr(getattr(p, "boton_ok", None), "isEnabled", lambda: True)():
            p.aceptar()

    def cancelar_comando(self):
        if hasattr(self.panel, "cancelar"):
            self.panel.cancelar()

    def enfocar_caja(self, forzar=False):
        """B-468: la caja principal (la primera) queda enfocada: teclear un número entra directo, sin clic."""
        if self._cerrado or not self.cajas:
            return
        w = QApplication.focusWidget()
        if not forzar and isinstance(w, (QLineEdit, QComboBox)) and w.isVisible():
            return                      # no se le saca el teclado a un campo que la persona está usando
        caja = next((c for c in self.cajas.values() if isValid(c) and not c.isHidden()), None)    # B-518: el foco diferido puede llegar con la caja ya borrada por Qt
        if caja is not None:
            caja.setFocus()
            caja.selectAll()

    def _sincronizar_cajas(self):
        sub = self._arrastre["sub"] if self._arrastre is not None else None
        pedidas = {}
        for m in self.manips:
            arr = sub if self._arrastre is not None and self._arrastre["m"].ident == m.ident else None
            try:
                for clave, punto in m.cajas(self, arr):
                    pedidas[clave] = (punto, m)
            except Exception:  # noqa: BLE001
                log.debug("cajas de manipulador", exc_info=True)
        for clave in [c for c in self.cajas if c not in pedidas]:
            self._quitar_caja(self.cajas.pop(clave))
        nuevas = False
        for clave, (punto, manipulador) in pedidas.items():
            caja = self.cajas.get(clave)
            if caja is None:
                nuevas = True
                caja = self.cajas[clave] = CajaValor(self, clave)
                campo = getattr(self.panel, "_por_clave", {}).get(clave)     # B-1450: vacío muestra en gris el valor que se usa
                if getattr(campo, "vacio_ok", False):
                    caja.setPlaceholderText(str(campo.defecto or ""))
                if clave == "escala" and self.comando.CLAVE in CON_ESCALA:
                    caja.setAlignment(Qt.AlignCenter)
            caja.punto = np.asarray(punto, float)
            caja.manipulador = manipulador
            # B-550/B-475: se protege lo tecleado sin aplicar, con o sin el foco (Alt+Tab mientras calcula). Salir de la
            # caja lo aplica, así que una cota antigua nunca queda marcada como pendiente.
            profundidad_agujero = self.comando.CLAVE == "agujero" and clave == "profundidad"
            # B-1302: la caja con el foco sin nada tecleado (el anillo de Girar nace enfocado) también sigue al valor
            if not caja.isModified() or (profundidad_agujero and self.arrastrando):
                texto = self.texto_caja(caja)
                if caja.text() != texto:
                    foco = caja.hasFocus()
                    caja.setText(texto)
                    caja.setCursorPosition(0)
                    if foco:
                        caja.selectAll()        # teclear sigue reemplazando el valor, como al enfocarla
                roja = clave in getattr(self.panel, "invalidos", ()) and not any(      # B-375
                    c.clave == clave and self.panel._a_medio_teclear(c) for c in getattr(self.panel, "campos", ()))  # B-973
                estilo = qss_caja() + (QSS_CAJA_ROJA if roja else "")
                if caja.styleSheet() != estilo:        # setStyleSheet repule el widget: caro en cada movimiento
                    caja.setStyleSheet(estilo)
                    caja.ajustar_ancho()
        # el orden de las asas (la primera es la principal), también si una vuelve a aparecer
        self.cajas = {c: self.cajas[c] for c in pedidas if c in self.cajas}
        self._ubicar_cajas()
        if nuevas:
            QTimer.singleShot(0, self.enfocar_caja)     # tras mostrarlas

    def rectangulos_cajas(self):
        """{clave: QRect} de las cajas de valor visibles."""
        return {c: k.geometry() for c, k in self.cajas.items() if not k.isHidden()}

    def huella_pantalla(self):
        """Puntos en pantalla (Nx2) sobre todas las asas."""
        if not len(self._huella):
            return np.zeros((0, 2))
        s, ok = self.pantalla(self._huella)
        return s[ok]

    def _obstaculos_fijos(self):
        """P-469: rectángulos (en coordenadas del visor) de la tarjeta del comando, el cubo y la barra: las medidas no se les ponen encima."""
        area = self.visor.parent()
        fuera = []
        for nombre in ("panel", "viewcube", "barra"):
            w = getattr(area, nombre, None)
            if w is not None and isValid(w) and w.isVisible():
                fuera.append(QRect(self.visor.mapFromGlobal(w.mapToGlobal(QPoint(0, 0))), w.size()))
        return fuera

    def copias_pantalla(self):
        """(puntos Nx2 sobre las líneas y marcas, triángulos Mx3x2) en pantalla de las copias de la previa (B-1257)."""
        guardadas = getattr(self.visor, "_capas", {})
        # En los patrones, además, su dibujo de previa y los cuerpos (original y copias); en los demás comandos la
        # previa es lo que se está editando y la caja va al lado.
        patron = getattr(self.comando, "COPIAS_EN_PREVIA", False)
        capas = [guardadas.get(CAPA_DE_PLUGIN), guardadas.get(CAPA_PREVIA) if patron else None,
                 getattr(self.visor, "_mallas", None) if patron else None]
        firma = self._firma_camara()
        iguales = self._copias is not None and all(a is b for a, b in zip(self._copias[0], capas, strict=True))
        if iguales and self._copias[2] == firma:
            return self._copias[3]
        if iguales:
            dibujos = self._copias[1]       # solo se movió la cámara: las cajas de las mallas ya están hechas
        else:
            dibujos = [p for capa in capas[:2] if capa for p in capa]
            dibujos += [("tris", x["v"]) for x in capas[2] or ()]
            dibujos = [(p[0], _liviana(p[1]) if p[0] in ("tris", "silueta") else p[1]) for p in dibujos if len(p[1])]
        puntos, tris = [np.zeros((0, 2))], [np.zeros((0, 3, 2))]
        for p in dibujos:
            s, ok = self.pantalla(p[1])
            if p[0] in ("tris", "silueta"):
                n = len(s) - len(s) % 3
                tris.append(s[:n].reshape(-1, 3, 2)[ok[:n].reshape(-1, 3).all(1)])
            elif p[0] == "lineas":
                n = len(s) - len(s) % 2
                v = ok[:n].reshape(-1, 2).all(1)
                a, b = s[:n:2][v], s[1:n:2][v]
                if len(a):          # un punto cada ~8 px; tope de 64 por segmento
                    k = np.clip(np.linalg.norm(b - a, axis=1) // 8 + 2, 2, 64).astype(int)
                    t = (np.arange(k.sum()) - np.repeat(np.cumsum(k) - k, k)) / np.repeat(k - 1, k)
                    puntos.append(np.repeat(a, k, axis=0) + np.repeat(b - a, k, axis=0) * t[:, None])
            elif p[0] == "puntos":
                puntos.append(s[ok])
        puntos = np.concatenate(puntos)
        hechas = (puntos[::len(puntos) // TOPE_PUNTOS_COPIAS + 1], np.concatenate(tris))
        self._copias = (capas, dibujos, firma, hechas)
        return hechas

    def _ubicar_cajas(self):
        if self._cerrado or self.oculto:
            return
        huella = self.huella_pantalla()
        copias, rellenos = self.copias_pantalla() if self.cajas else (None, None)
        ocupadas = self._obstaculos_fijos()
        w, h = self.visor.width(), self.visor.height()
        for i, caja in enumerate(self.cajas.values()):
            if caja.punto is None:
                continue
            s, ok = self.pantalla([caja.punto])
            fuera = not ok[0] or not (-40 <= s[0][0] <= w + 40 and -40 <= s[0][1] <= h + 40)
            # B-548: la principal no se esconde, queda en el borde; si no, el teclado iba a la de al lado (380 copias)
            if fuera and (i > 0 or not np.isfinite(s[0]).all()):
                caja.hide()
                continue
            caja.resize(caja.width(), caja.sizeHint().height())
            ancho, alto = caja.width(), caja.height()
            mejor = None
            for dx, dy in _candidatos_caja(ancho, alto):
                x = int(max(2, min(w - ancho - 2, s[0][0] + dx)))
                y = int(max(2, min(h - alto - 2, s[0][1] + dy)))
                rect = QRect(x, y, ancho, alto)
                choques = _choques(rect, huella) + 1000 * sum(
                    rect.intersects(o.adjusted(-AIRE_CAJAS_PX, -AIRE_CAJAS_PX, AIRE_CAJAS_PX, AIRE_CAJAS_PX))
                    for o in ocupadas)
                if mejor is not None and choques > mejor[0][0]:
                    continue
                nota = (choques, _choques(rect, copias) + _tapado(rect, rellenos))     # asas y tarjeta mandan sobre las copias
                if mejor is None or nota < mejor[0]:
                    mejor = (nota, rect)
                if nota == (0, 0):
                    break
            if mejor[0] != (0, 0) and (len(copias) or len(rellenos)):
                # De cerca la pieza ocupa más que los desplazamientos de arriba: el lugar libre más cercano de la
                # vista. Si no hay ninguno, queda la mejor de las cercanas.
                for x, y in _rejilla_libre(ancho, alto, w, h, s[0], rellenos):
                    rect = QRect(x, y, ancho, alto)
                    if not (_choques(rect, huella) or _choques(rect, copias) or _tapado(rect, rellenos) or any(
                            rect.intersects(o.adjusted(-AIRE_CAJAS_PX, -AIRE_CAJAS_PX, AIRE_CAJAS_PX, AIRE_CAJAS_PX))
                            for o in ocupadas)):
                        mejor = ((0, 0), rect)
                        break
            caja.move(mejor[1].topLeft())
            ocupadas.append(mejor[1])
            if not caja.isVisible():
                caja.show()
            caja.raise_()

    def texto_caja(self, caja):
        """Texto del campo (la escala, con dos decimales)."""
        if caja.clave == "escala" and self.comando.CLAVE in CON_ESCALA:
            return f"{self.valor(caja.clave):.2f}"
        texto = str(self.panel.valores.get(caja.clave, ""))
        return en_pantalla(texto) if self.tipo(caja.clave) == LONGITUD else texto

    # ------------------------------------------------------------ «⋮» › Medir (P-144)
    def medir_en_caja(self, clave):
        """Como Fusion: el panel se atenúa, dos clics en la vista miden la distancia (la herramienta Medir) y el
        valor va a la caja; Esc vuelve sin cambiar nada."""
        self._midiendo = {"clave": clave, "hits": []}
        self.panel.setEnabled(False)
        self.visor.setFocus()

    def _filtrar_medir(self, e, t):
        if t == QEvent.KeyPress and e.key() == Qt.Key_Escape:
            self._terminar_medir()
            return True
        if t not in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick) \
                or e.button() != Qt.LeftButton:
            return False                    # girar, desplazar y acercar siguen andando
        if t == QEvent.MouseButtonRelease:
            from .comandos.inspeccionar import GEOMETRIA
            hit = self.visor.elegir_entidad(e.position(), GEOMETRIA)
            if hit is not None:
                hits = self._midiendo["hits"]
                hits.append(hit)
                self.visor.set_capa(CAPA_MEDIR, [p for h in hits for p in h.get("dibujo") or []])
                if len(hits) == 2:
                    self._medida_a_caja()
        return True

    def _medida_a_caja(self):
        from ..nucleo import analisis as an
        from . import formato
        from .comandos.inspeccionar import _entrada
        clave, (a, b) = self._midiendo["clave"], self._midiendo["hits"]
        self._terminar_medir()
        caja = self.cajas.get(clave)
        try:
            d = an.medir(_entrada(a, self.ctx.estado), _entrada(b, self.ctx.estado))["distancia"]
        except Exception as e:  # noqa: BLE001 — lo que no se puede medir se avisa en la caja, como un valor inválido
            if caja is not None:
                caja.setStyleSheet(qss_caja() + QSS_CAJA_ROJA)
                caja.setToolTip(str(e))
            return
        if caja is not None:
            caja.setText(f"{formato.longitud(d):.2f} {formato.sufijo()}")
            self.aplicar_caja(caja)

    def _terminar_medir(self):
        if self._midiendo is None:
            return
        self._midiendo = None
        self.visor.set_capa(CAPA_MEDIR, None)
        self.panel.setEnabled(True)

    def aplicar_caja(self, caja):
        texto = caja.text().strip()
        if self.tipo(caja.clave) == LONGITUD:       # B-1689: la caja muestra y lee en la unidad del documento
            guardado = str(self.panel.valores.get(caja.clave, ""))
            texto = guardado if texto == en_pantalla(guardado) else en_unidad(texto, evaluador(self.ctx))
        try:
            valor = self.ctx.evaluar(texto, self.tipo(caja.clave))
            if caja.clave == "escala" and self.comando.CLAVE in CON_ESCALA and valor <= 0:
                raise ValueError("El factor de escala debe ser positivo.")
        except Exception as e:  # noqa: BLE001 — se marca la caja en rojo, como el panel
            caja.setStyleSheet(qss_caja() + QSS_CAJA_ROJA)
            caja.setToolTip(str(e))
            return False
        caja.setToolTip("")
        if re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", texto) and self.tipo(caja.clave) in (LONGITUD, ANGULO):
            texto += " deg" if self.tipo(caja.clave) == ANGULO else " mm"      # B-405: «0» y el «0 mm» del campo se ven igual
        recordar_valor(self.tipo(caja.clave), texto)
        caja.setModified(False)              # B-475: ya está en el campo; salir de la caja no lo vuelve a aplicar
        entera = isinstance(getattr(self.panel, "widgets", {}).get(caja.clave), QSpinBox)
        self.panel.set_valor(caja.clave, round(valor) if entera else texto)      # «2*3» en una cantidad: 6 (antes, excepción)
        if self.comando.CLAVE == "agujero" and caja.clave == "profundidad":
            caja.setText(self.texto_caja(caja))
        caja.selectAll()
        return True

    def confirmar_caja(self, caja):
        """B-475: lo tecleado no se pierde al salir de la caja ni al Aceptar: va al campo como si se hubiera escrito ahí."""
        if self._cerrado or self._sincronizando or getattr(self.panel, "cerrando", False) or not caja.isModified():
            return
        if self.aplicar_caja(caja):
            return
        caja.setModified(False)                  # no se entiende: el campo de texto lo dice y apaga Aceptar
        if isinstance(getattr(self.panel, "widgets", {}).get(caja.clave), QLineEdit):
            self.panel.set_valor(caja.clave, caja.text().strip())

    def confirmar_cajas(self):
        for caja in list(self.cajas.values()):
            if isValid(caja):
                self.confirmar_caja(caja)

    # ------------------------------------------------------------ ratón
    def _tocado(self, pos):
        q = np.array([pos.x(), pos.y()], float)
        mejor = (TOL_PX, None, None)
        for m in self.manips:
            if getattr(m, "inerte", False):       # B-1193: se dibuja pero no responde al mouse
                continue
            try:
                d, sub = m.tocar(self, q)
            except Exception:  # noqa: BLE001
                continue
            if d < mejor[0]:
                mejor = (d, m, sub)
        return (mejor[1], mejor[2]) if mejor[1] is not None else None

    def _decimales_en(self, punto):
        mm = self.escala(punto)
        return int(max(0, min(3, -math.floor(math.log10(max(mm, 1e-6))) + 1)))

    def texto(self, clave, valor):
        """Valor redondeado como lo escribe Fusion en el campo: "30.33 mm", "15.5 deg"."""
        tipo = self.tipo(clave)
        dec, unidad = (1, "deg") if tipo == ANGULO else ((3, "") if tipo == ESCALAR else (self._decimales, "mm"))
        s = f"{valor:.{dec}f}"
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        if s in ("-0", ""):
            s = "0"
        return f"{s} {unidad}".strip()

    def empezar_arrastre(self, pos):
        """Si `pos` (píxeles del visor) cae sobre un asa, empieza a arrastrarla. Devuelve True si la tomó."""
        if self._cerrado or getattr(self.visor, "modo", None) is not None:
            return False
        tocado = self._tocado(pos)
        if tocado is None:
            return False
        m, sub = tocado
        estado = m.empezar(self, pos, sub)
        if estado is None:
            return False
        o, r = self.rayo(pos)
        self._decimales = self._decimales_en(o + r * float(getattr(self.visor, "distancia", 100.0)))
        self._arrastre = {"m": m, "sub": sub, "estado": estado, "claves": set(), "antes": dict(self.panel.valores),
                          "otros": False}           # B-2465: el asa escribió algo que no es un número
        # B-2572: agarrada antes de la primera previa todavía no se sabe si el valor sirve: se frena igual. Solo queda sin
        # freno lo que ya se calculó y falló.
        pendiente = getattr(self.panel, "_hijo_previa", None) is not None or \
            getattr(self.panel, "_t_previa", None) is not None and self.panel._t_previa.isActive()
        previa_ok = getattr(self.panel, "_previa_ok", False)
        self._sano = {} if pendiente or previa_ok else None
        self._sin_probar = pendiente and not previa_ok      # se comprueba antes de volver a ese valor
        self._freno, self._soltado = {}, None
        self._aviso_tope = ""
        self.redibujar()
        return True

    def arrastrar(self, pos):
        if self._arrastre is None:
            return
        a = self._arrastre
        try:
            nuevos = a["m"].mover(self, a["estado"], pos)
        except Exception:  # noqa: BLE001
            log.debug("arrastre de manipulador", exc_info=True)
            return
        self._a_incrementos(a["m"], nuevos)
        a["otros"] = a.get("otros") or any(not isinstance(v, (int, float)) or isinstance(v, bool) for v in nuevos.values())
        for k, (sano, sentido) in self._freno.items():
            if isinstance(nuevos.get(k), (int, float)) and (nuevos[k] - sano) * sentido > 0:
                nuevos[k] = sano
        for k, v in nuevos.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and k not in a["claves"]:
                a["claves"].add(k)
                if self._sano is not None:
                    self._sano[k] = self.valor(k)        # el valor con que se agarró el asa tenía la previa sana
        self.escribir(nuevos)

    def _saltos_vigentes(self):
        """(mm, grados) que salta un asa, o None: el ajuste general si está prendido; si no, los propios del comando
        (P-707: Mover/copiar salta de fábrica)."""
        cfg = getattr(self.visor, "config", None)
        return cfg.incrementos if getattr(cfg, "incremental", False) else getattr(self.comando, "SALTOS", None)

    def _a_incrementos(self, m, nuevos):
        """P-202, Fusion «Incremental Move» (barra de navegación › Rejilla y forzados): con «Desplazamiento incremental»
        el asa salta de a un incremento fijo, el lineal en medidas y el angular en ángulos («Definir incrementos»). El
        valor queda en un múltiplo del incremento; si ese múltiplo toca o pasa un tope del asa, queda el valor acotado."""
        saltos = self._saltos_vigentes()
        if saltos is None or hasattr(self.comando, "SALTOS") and QApplication.keyboardModifiers() & Qt.ControlModifier:
            return                                  # P-707: en Mover, con Ctrl apretado se mueve fino
        from .comando import Entero
        lineal, angular = saltos
        for k, v in nuevos.items():
            paso = {LONGITUD: lineal, ANGULO: angular}.get(self.tipo(k))
            if not paso or isinstance(v, bool) or not isinstance(v, (int, float)) or isinstance(self.campo(k), Entero):
                continue
            if k in getattr(m, "frenados", ()):       # P-706: quedó justo en el contacto
                continue
            s = round(v / paso) * paso
            mn, mx = getattr(m, "minimo", None), getattr(m, "maximo", None)
            if (mn is None or s > mn + 1e-9) and (mx is None or s < mx - 1e-9):
                nuevos[k] = s

    def _puntos_de_asas(self):
        puntos = {}
        for m in self.manips:
            try:
                if hasattr(m, "_donde"):              # asa propia de un plugin
                    donde = m._donde(self)
                    if donde is not None:
                        puntos[m.ident] = [np.asarray(donde[2], float)]
                elif isinstance(m, Flecha):
                    puntos[m.ident] = [np.asarray(p, float) for p in m.puntos(self)]
            except Exception:  # noqa: BLE001 — un asa que no se puede ubicar no mueve la cámara
                log.debug("punto de manipulador", exc_info=True)
        return {k: v for k, v in puntos.items() if all(np.isfinite(p).all() for p in v)}

    def _afuera(self, puntos):
        s, ok = self.pantalla(puntos)
        return not ok.all() or bool(((s < 0) | (s > (self.visor.width(), self.visor.height()))).any())

    def seguir_asas(self):
        """P-697 y P-700: si un cambio de valores deja un asa fuera de la pantalla, la vista se aleja hasta mostrarla.
        Solo con valores nuevos: acercar o desplazar la vista a mano no la devuelve."""
        if self._cerrado or self.oculto or self._arrastre is not None:
            return
        # de lo elegido solo su referencia: el `repr` de sus mallas es lento
        firma = repr({k: [h.get("ref", h) if isinstance(h, dict) else h for h in v] if isinstance(v, list) else v
                      for k, v in self.panel.valores.items()})
        if firma == self._valores_vistos:
            return
        self._valores_vistos = firma
        for _ in range(3):          # las asas a distancia fija en píxeles se corren al alejarse
            puntos = [p for v in self._puntos_de_asas().values() for p in v]
            if not puntos or not self._afuera(puntos):
                return
            caja = self.visor._caja_escena()
            self.visor.encuadrar(np.array(puntos + ([] if caja is None else [np.asarray(c, float) for c in caja])))
            self.redibujar()

    def previa_calculada(self, sana):
        """B-345: el asa frena donde la pieza lo admite. Con el asa agarrada, una previa sana guarda los valores; una que
        falla (rojo) los vuelve al último sano y el asa no pasa de ahí en ese sentido hasta soltarla. Lo tecleado no
        pasa por acá: puede quedar en rojo. El tope exacto que conoce un comando va en el asa (`minimo`/`maximo`)."""
        if not (self._cerrado or self.oculto):
            self._ubicar_cajas()    # la previa ya está en el visor: las cajas esquivan las copias nuevas (B-1257)
        if getattr(self.comando, "SIGUE_ASAS", False):
            self.seguir_asas()      # también con la previa en rojo: la flecha es con lo que se arregla
        if self._arrastre is None or self._sano is None:
            soltado, self._soltado = self._soltado, None        # B-2572: la previa de lo soltado llegó tarde y falló
            if soltado and not sana and all(self.valor(k) == v for k, v in soltado[1].items()):
                self.escribir(soltado[0])
            return
        actuales = {k: self.valor(k) for k in self._arrastre["claves"]}
        if sana:
            self._sano.update(actuales)
            previo = self.panel.mensaje.text()
            if self._aviso_tope and self._aviso_tope not in previo:    # B-364: frenar callado parecía arbitrario (Fusion avisa)
                self.panel._mostrar(" ".join(t for t in (previo, self._aviso_tope) if t), tipo="aviso")
            return
        malos = {k: v for k, v in actuales.items() if k in self._sano and abs(v - self._sano[k]) > 1e-9}
        if not malos:
            return
        if self._sin_probar:         # B-2572: si el valor con que se agarró tampoco sirve, no hay adónde frenar
            self._sin_probar = False
            if self.panel.previa_sana({k: self.texto(k, self._sano[k]) for k in malos}, 300) is False:
                self._sano = None
                return
        tope = self._buscar_tope(malos)
        self._aviso_tope = " ".join(f"{getattr(self.campo(k), 'etiqueta', k)} máx. {self.texto(k, v)}"
                                    for k, v in tope.items())      # P-158: 1 renglon; el error ya esta en rojo
        for k, v in tope.items():
            self._freno[k] = (v, 1.0 if malos[k] > v else -1.0)
        self.escribir(tope)

    def _buscar_tope(self, malos, vueltas=8, segundos=0.3):
        """El último valor sano entre el sano y el que falló, por bisección con previas que no se muestran (redondeado
        como se escribe, así lo escrito es lo probado). Corre en la ventana: corta a los `segundos`, tras 4 pruebas. Si
        la previa no se puede probar acá (pesada), el último sano."""
        import time

        def en(t):
            return {k: self._sano[k] + (v - self._sano[k]) * t for k, v in malos.items()}
        lo, hi, fin = 0.0, 1.0, time.monotonic() + segundos
        for vuelta in range(vueltas):
            if vuelta >= 4 and time.monotonic() > fin:      # B-454: con menos pruebas un arrastre largo frena donde arrancó
                break
            medio = (lo + hi) / 2
            # B-454: una previa de 30 ms a `segundos` va al proceso aparte al teclear, pero la bisección sí la prueba acá
            sana = self.panel.previa_sana({k: self.texto(k, v) for k, v in en(medio).items()}, segundos * 1000)
            if sana is None:
                break
            lo, hi = (medio, hi) if sana else (lo, medio)
        return {k: float(self.ctx.evaluar(self.texto(k, v), self.tipo(k))) for k, v in en(lo).items()}

    def soltar(self):
        if self._arrastre is None:
            return
        # B-2572: con la previa atrasada (plugin, cálculo aparte) el freno no llegó a correr: se prueba lo que se soltó
        if self._sano is not None and self._arrastre["claves"]:
            sueltos = {k: self.valor(k) for k in self._arrastre["claves"]}
            sana = self.panel.previa_sana({k: self.texto(k, v) for k, v in sueltos.items()}, 300)
            if sana is False:
                self.previa_calculada(False)
            elif sana is None:      # pesada: decide la previa cuando llegue (ver `previa_calculada`)
                self._soltado = ({k: self._sano[k] for k in sueltos if k in self._sano}, sueltos)
        a, self._arrastre = self._arrastre, None
        antes = {k: a["antes"].get(k) for k in a["claves"]}
        if a.get("otros"):      # con un texto (el tamaño de Rosca) la tarjeta cambia otros campos sola: van todos, en su orden
            antes = {k: v for k, v in a["antes"].items() if k in antes or str(v) != str(self.panel.valores.get(k))}
        if any(str(antes[k]) != str(self.panel.valores.get(k)) for k in antes):
            self._pila_arrastres.append(antes)       # P-461: Ctrl+Z dentro de la tarjeta lo deshace
            self._pila_rehacer.clear()
        self.panel._choque_pendiente = True        # P-460: el aviso va con la previa exacta de lo soltado
        self.actualizar()          # B-360: rearma las asas con los topes del valor nuevo (el de la conicidad usa la distancia)
        self.enfocar_caja()                       # B-1203: tras soltar la flecha el teclado queda en la caja: Enter acepta
        if getattr(self.panel, "_prisma_previa", None) is not None or getattr(self.panel, "_previa_rapida", False):
            self.panel._t_previa.start(0)  # el B-rep exacto reemplaza al estimado incluso sin otro movimiento
        elif not (getattr(self.panel, "_t_previa", None) and self.panel._t_previa.isActive() or getattr(self.panel, "_hijo_previa", None)):
            self.panel.avisar_choque()    # B-2582: con la previa en camino avisa ella (`_previa_lista`)

    def puede_deshacer(self, rehacer=False):
        return bool(self._pila_rehacer if rehacer else self._pila_arrastres)

    def deshacer_arrastre(self, rehacer=False):
        """P-461: devuelve los campos al valor que tenían antes del último arrastre (`rehacer`: lo repone, B-2465).
        False si no hay ninguno."""
        if not self.puede_deshacer(rehacer):
            return False
        de, a = self._pila_arrastres, self._pila_rehacer
        if rehacer:
            de, a = a, de
        valores = de.pop()
        a.append({k: self.panel.valores.get(k) for k in valores})
        self._escribiendo = True
        try:
            for k, v in valores.items():
                self.panel.set_valor(k, v)
        finally:
            self._escribiendo = False
        self.actualizar()
        return True

    def escribir(self, nuevos):
        """Escribe valores numéricos redondeados en los campos del panel (dispara la vista previa)."""
        cambio = False
        self._escribiendo = True
        try:
            for clave, v in nuevos.items():
                from .comando import Entero
                if isinstance(v, bool) or not isinstance(v, (int, float)) or isinstance(self.campo(clave), Entero):
                    if str(self.panel.valores.get(clave)) != str(v):      # selección, casilla o cantidad entera
                        self.panel.set_valor(clave, v)
                        cambio = True
                    continue
                texto = self.texto(clave, v)
                if texto != str(self.panel.valores.get(clave)):
                    self.panel.set_valor(clave, texto)
                    cambio = True
        finally:
            self._escribiendo = False
        if cambio:
            self.actualizar()

    def _poner_cursor(self, mano):
        if mano and self._cursor is None:
            self._cursor = self.visor.cursor()
            self.visor.setCursor(Qt.PointingHandCursor)
        elif not mano:
            self._restaurar_cursor()

    def _restaurar_cursor(self):
        if self._cursor is not None:
            self.visor.setCursor(self._cursor)
            self._cursor = None

    def _filtrar_trazo(self, e, t):
        """Con un `Trazo` en curso el mouse dibuja sin botón apretado y el clic lo fija (sin mover, el clic va al asa)."""
        if t == QEvent.MouseMove and not e.buttons():
            self.escribir(self.trazo.mover(self, e.position()))
            return True
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            movido, self.trazo = self.trazo.movido, None
            self._tragar_soltar = movido
            return movido
        return False

    def eventFilter(self, obj, e):
        if obj is not self.visor or self._cerrado:
            return False
        t = e.type()
        if self._midiendo is not None:
            return self._filtrar_medir(e, t)
        if self._tragar_soltar and t == QEvent.MouseButtonRelease:
            self._tragar_soltar = False
            return True
        if self.trazo is not None:
            return self._filtrar_trazo(e, t)
        if not self.manips and self._arrastre is None:
            return False
        if t in (QEvent.ShortcutOverride, QEvent.KeyPress) and e.text() and e.text() in "0123456789-+.,"\
                and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)\
                and any(not c.isHidden() for c in self.cajas.values()):
            if t == QEvent.ShortcutOverride:              # B-475: «1» es también un atajo y le ganaba a la caja
                e.accept()
                return True
            self.enfocar_caja(forzar=True)               # B-468: teclear un número con el teclado en la vista entra en la caja
            caja = QApplication.focusWidget()
            if isinstance(caja, CajaValor):
                QApplication.sendEvent(caja, QKeyEvent(QEvent.KeyPress, e.key(), e.modifiers(), e.text()))
                return True
        if t == QEvent.KeyPress and self.cajas and e.key() in (Qt.Key_Return, Qt.Key_Enter) and self._arrastre is None:
            self.aceptar_comando()                      # B-1203: Enter con el foco en la vista acepta, como en la caja
            return True
        if t == QEvent.ToolTip:
            tocado = self._tocado(e.pos())
            ayuda = getattr(tocado[0], "ayuda", "") if tocado else ""
            if ayuda:
                QToolTip.showText(e.globalPos(), ayuda, self.visor)
                return True
        sigue = next((m for m in self.manips if getattr(m, "sigue_mouse", False)), None)      # P-487: el punto de giro sigue al mouse
        if sigue is not None and getattr(self.visor, "modo", None) is None:
            if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton and self._arrastre is None:
                sigue.fijar(self)               # B-1199: el clic fija el punto; el cuerpo elegido no se toca
                self._tragar_soltar = True
                e.accept()
                return True
            if t == QEvent.MouseMove and not e.buttons():
                sigue.seguir(self, e.position())
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            if self.empezar_arrastre(e.position()):
                e.accept()
                return True
        elif t == QEvent.MouseMove:
            if self._arrastre is not None:
                self.arrastrar(e.position())
                return True
            if not e.buttons() and getattr(self.visor, "modo", None) is None:
                tocado = self._tocado(e.position())
                nuevo = (tocado[0].ident, tocado[1]) if tocado is not None else None
                if nuevo != self._hover:
                    self._hover = nuevo
                    self._poner_cursor(nuevo is not None)
                    self.redibujar()
        elif t == QEvent.MouseButtonRelease and self._arrastre is not None and e.button() == Qt.LeftButton:
            self.soltar()
            return True
        elif t == QEvent.MouseButtonDblClick and self._tocado(e.position()) is not None:
            return True
        return False


# ---------------------------------------------------------------- ayudas para los comandos
def entidad(hit, estado):
    """Entidad resuelta de una selección (dict de hit o referencia); None si no se puede."""
    from ..timeline import entidades as ent
    ref = hit.get("ref", hit) if isinstance(hit, dict) else hit
    try:
        return ent.resolver(ref, estado)
    except Exception:  # noqa: BLE001
        return None


def centroide(forma):
    """Centro de una cara (superficie) o de una arista/alambre (longitud)."""
    from ..nucleo.consultas import centroide as consultar
    return consultar(forma)


def base_perfiles(seleccion, estado):
    """(centro, plano, formas) de perfiles / caras planas / curvas elegidos, con el mismo plano que usa
    la extrusión (el del boceto si hay perfiles; si no, el de la primera cara). None si no hay nada."""
    puntos, formas, plano, plano_cara = [], [], None, None
    for h in seleccion or []:
        e = entidad(h, estado)
        if e is None or e.forma is None:
            continue
        if e.tipo == "perfil" and plano is None:
            plano = e.plano
        elif e.plano is not None and plano_cara is None:
            plano_cara = e.plano
        formas.append(e.forma)
        puntos.append(centroide(e.forma))
    plano = plano or plano_cara
    if plano is None or not puntos:
        return None
    return np.mean(puntos, axis=0), plano, formas


_PUNTOS_BORDE = {}       # P-99: id(forma) → (forma, puntos); el perfil es el mismo objeto mientras no cambie el estado


def base_sobre_cara(br, centro, estado):
    """B-2161: (punto, normal hacia afuera del sólido) del centro de un perfil dibujado en la hoja de una cara curva, ya
    puesto sobre esa cara. `centro`: el del perfil en la hoja. None si la cara ya no está."""
    from ..nucleo.consultas import cara_invertida
    cara = entidad(br.envuelto["cara"], estado)
    if br.mapa is None or cara is None or cara.forma is None:
        return None
    hoja = br.mapa.plano_hoja()
    x, y = float((centro - hoja.origen) @ hoja.u), float((centro - hoja.origen) @ hoja.v)
    h = 1e-4
    punto, x0, x1, y0, y1 = br.mapa.a_cara([[x, y], [x - h, y], [x + h, y], [x, y - h], [x, y + h]])
    n = unitario(np.cross(x1 - x0, y1 - y0))     # cilindro y cono: hacia afuera del eje; extrusión: ya sale del material
    en_agujero = br.mapa.tipo != "extrusion" and cara_invertida(cara.forma)
    return punto, -n if en_agujero else n        # en un agujero, hacia el eje


def punto_borde(formas, centro, direccion):
    """Punto del contorno de las formas más alejado del centro según `direccion` (para la conicidad). P-99: teselar los
    17 perfiles del llavero en cada clic costaba ~20 ms; los puntos se recuerdan por forma."""
    from ..nucleo import geometria as geo
    pts = []
    for f in formas:
        guardado = _PUNTOS_BORDE.get(id(f))
        if guardado is None or guardado[0] is not f:
            try:
                v = geo.teselar(f, 0.2)[0]
                v = v if len(v) else np.array([centroide(f)])
            except Exception:  # noqa: BLE001
                v = np.array([centroide(f)])
            if len(_PUNTOS_BORDE) >= 256:
                _PUNTOS_BORDE.clear()                      # guarda la forma: su id no se reutiliza mientras esté
            guardado = _PUNTOS_BORDE[id(f)] = (f, v)
        pts.append(guardado[1])
    pts = np.concatenate(pts).astype(float)
    return pts[int(np.argmax((pts - centro) @ direccion))]


def punto_en_cara(cara, punto, tolerancia=1e-3):
    """True si `punto` (sobre el plano de la cara) cae dentro de la cara o en su borde."""
    from ..nucleo.consultas import punto_en_cara as consultar
    return consultar(cara, punto, tolerancia)


def puntos_enganche_cara(cara, maximo=60):
    """Puntos donde se engancha un agujero (o lo que se coloque) sobre una cara: [(punto 3D, tipo)], tipo en
    "centro" (centro de la cara), "vertice", "medio" (punto medio de una arista) y "centro_arco" (de un círculo)."""
    from ..nucleo.consultas import puntos_enganche_cara as consultar
    return consultar(cara, maximo)


def punto_normal_cara(cara):
    """Punto representativo de una cara y su normal hacia afuera del material."""
    from ..nucleo.solidos_modificar import _punto_normal
    p, n = _punto_normal(cara)
    return np.asarray(p, float), unitario(n)


def datos_arista(arista, forma_cuerpo, punto=None):
    """(punto medio, dirección hacia donde avanza la superficie del empalme/chaflán al crecer, ángulo
    entre las normales de las caras en radianes) de una arista del cuerpo."""
    from ..nucleo.consultas import datos_arista as consultar
    return consultar(arista, forma_cuerpo, punto)


def herramientas_rojas(formas, deflexion=0.1):
    """Primitivas de la vista previa en rojo de lo que se va a cortar."""
    from ..nucleo import geometria as geo
    tris = [geo.teselar(f, deflexion)[0] for f in formas if f is not None]
    tris = [t for t in tris if len(t)]
    return tris_rojos(np.concatenate(tris)) if tris else []


def tris_rojos(tris):
    """Primitiva de triángulos sueltos (N×3) en el rojo translúcido de «Cortar»."""
    return [("tris", tris, estilo_asas.rgb("previa_corte"), 0.45 * estilo_asas.opacidad("previa_corte"))]
