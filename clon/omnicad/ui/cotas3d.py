# -*- coding: utf-8 -*-
"""P-624: el dibujo de las cotas del Boceto 3D en la vista, como Fusion y como las del boceto plano: líneas auxiliares,
línea de cota con flechas y, en las de ángulo, el arco en la esquina. Va en un widget transparente sobre el visor, con
flechas y separaciones en píxeles; los números son los rótulos de siempre, puestos junto a su raya."""
import math

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..restricciones import boceto3d as b3
from . import temas
from .editor_boceto_comun import color_lienzo
from .editor_boceto_dibujo import LienzoDibujoMixin

SEPARACION, ESCALON = 45, 22     # px: de la línea medida a su línea de cota, y entre cotas que medirían encima
RADIO_MINIMO = 26                # px: del arco del ángulo
DE_COSTADO = 0.45                # si en pantalla la separación casi no sale de la línea, la cota se corre al costado
_PASOS = 24


def _unit(v):
    n = math.sqrt(float(v @ v))
    return v / n if n > 1e-9 else None


def _perpendicular(v, u):
    """La parte de `v` perpendicular al unitario `u`, unitaria; None si son paralelos."""
    return _unit(v - (v @ u) * u)


def _de_costado(u, preferida):
    """Una perpendicular a `u`: la parte de `preferida`, o la primera que no sea paralela."""
    for v in (preferida, np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0])):
        if v is not None and (n := _perpendicular(np.asarray(v, float), u)) is not None:
            return n
    return np.array([0.0, 1.0, 0.0])


def _encimadas(N, U, vista):
    """Por fila: ¿vista desde `vista`, la separación `N` de la línea `U` casi no la aparta de ella en la pantalla?"""
    pn, pu = (X - np.outer(X @ vista, vista) for X in (N, U))
    pu /= np.maximum(np.linalg.norm(pu, axis=1), 1e-9)[:, None]
    return np.linalg.norm(pn - (pn * pu).sum(axis=1)[:, None] * pu, axis=1) < DE_COSTADO


def _marca_largo(g, P, vecinas, entidades, centro, mm_px, vista, escalon):
    ids = g["curvas"][entidades[0]]["puntos"] if len(entidades) == 1 else entidades
    ia, ib = ids[0], ids[-1]
    a, b = P[ia], P[ib]
    u = _unit(b - a)
    if u is None:
        return None
    # hacia afuera de la esquina: del lado contrario a las líneas que salen de las puntas medidas
    otras = [n for comun in (ia, ib) for cid, lejos in vecinas.get(comun, ())
             if cid not in entidades and lejos not in (ia, ib) and (n := _perpendicular(P[lejos] - P[comun], u)) is not None]
    # la primera vecina (la de la punta de partida), no la suma: con dos, la diagonal caía sobre la propia línea
    normal = n = -otras[0] if otras else _de_costado(u, (a + b) / 2 - centro)
    if vista is not None and _encimadas(n[None], u[None], vista)[0]:
        costado = _de_costado(u, np.cross(u, vista))
        n = costado if float(costado @ n) >= 0 else -costado
    corre = n * (SEPARACION + ESCALON * escalon) * mm_px
    return {"auxiliares": [(a, a + corre), (b, b + corre)], "linea": [a + corre, b + corre],
            "ancla": (a + b) / 2 + corre, "desde": (a + b) / 2 + corre, "normal": (normal, u)}


def _piernas(g, P, a, c):
    """(vértice, [(dirección, largo)] de cada línea desde él, ¿es una esquina del dibujo?). Sin punta común, el vértice es
    donde se cruzan las dos rectas (o lo más cerca que pasan) y cada pierna va hacia su línea."""
    lineas = [g["curvas"][k]["puntos"] for k in (a, c)]
    comun = b3.punta_comun(g, a, c)
    if comun is not None:
        o = P[lineas[0][comun[0]]]
        return o, [(P[pts[-1 if i == 0 else 0]] - o, pts) for pts, i in zip(lineas, comun, strict=True)], True
    (p1, q1), (p2, q2) = ((P[pts[0]], P[pts[-1]]) for pts in lineas)
    d1, d2 = _unit(q1 - p1), _unit(q2 - p2)
    if d1 is None or d2 is None:
        return None, [], False
    coseno, w = float(d1 @ d2), p1 - p2
    if 1 - coseno * coseno > 1e-9:
        t = (coseno * float(d2 @ w) - float(d1 @ w)) / (1 - coseno * coseno)
        o = (p1 + t * d1 + p2 + (float(d2 @ w) + t * coseno) * d2) / 2
    else:
        o = (p1 + q1 + p2 + q2) / 4
    return o, [(max((p - o, q - o), key=np.linalg.norm), pts)
               for (p, q), pts in zip(((p1, q1), (p2, q2)), lineas, strict=True)], False


def _marca_angulo(g, P, cota, mm_px, escalon):
    a, c = cota["entidades"]
    o, piernas, esquina = _piernas(g, P, a, c)
    if o is None:
        return None
    e1, e2 = _unit(piernas[0][0]), _unit(piernas[1][0])
    if e1 is None or e2 is None:
        return None
    # el arco va donde el número es cierto: en una cota nueva, la esquina que se ve; en una vieja puede ser la de afuera
    medida = b3.medir_angulo(g, P, a, c, cota.get("al_reves", False))
    angulo = math.acos(float(np.clip(e1 @ e2, -1, 1)))
    prolongada = abs(math.pi - angulo - medida) < abs(angulo - medida) - 1e-9
    if prolongada:
        e2, angulo = -e2, math.pi - angulo
    largos = [float(np.linalg.norm(v)) for v, _pts in piernas]
    radio = max(0.38 * min(largos), RADIO_MINIMO * mm_px) + ESCALON * escalon * mm_px
    n = _de_costado(e1, e2)
    arco = [o + radio * (math.cos(angulo * i / _PASOS) * e1 + math.sin(angulo * i / _PASOS) * n)
            for i in range(_PASOS + 1)]
    auxiliares = []
    for i, e in enumerate((e1, e2)):        # donde la línea no llega hasta el arco, se prolonga hasta él
        puntas = [float((P[p] - o) @ e) for p in (piernas[i][1][0], piernas[i][1][-1])]
        desde = max(0.0, max(puntas))
        if (i == 1 and prolongada) or (not esquina and min(puntas) > radio):
            auxiliares.append((o, o + (radio if i == 1 and prolongada else min(puntas)) * e))
        elif radio > desde:
            auxiliares.append((o + desde * e, o + radio * e))
    return {"auxiliares": auxiliares, "linea": arco, "ancla": arco[_PASOS // 2], "desde": o}


def marcas(boceto, mm_px, vista=None):
    """[{"auxiliares": [(p, q)], "linea": [p, …], "ancla": p, "desde": p} | None] de las cotas 3D, en el orden de
    `datos(boceto)["cotas"]` y en coordenadas del boceto. `mm_px`: mm por píxel; `vista`: hacia dónde mira la cámara. La
    raya de cota lleva una flecha en cada punta. El número va centrado en «ancla» si «desde» es ese mismo punto (los
    largos); si no, pegado a «ancla» del lado contrario a «desde» (el arco del ángulo)."""
    g = b3.datos(boceto)
    P = {p: np.array(x, float) for p, x in g["puntos"].items()}
    centro = sum(P.values()) / len(P) if P else None
    puestas, salida, vecinas = [], [], {}
    for cid, c in g["curvas"].items():
        if c["tipo"] == "linea":
            p, q = c["puntos"]
            vecinas.setdefault(p, []).append((cid, q))
            vecinas.setdefault(q, []).append((cid, p))
    for cota in g["cotas"].values():
        entidades = cota["entidades"]
        try:
            if cota.get("tipo") == "angulo":
                comun = b3.punta_comun(g, *entidades)
                clave = ("angulo", g["curvas"][entidades[0]]["puntos"][comun[0]] if comun else frozenset(entidades))
                marca = _marca_angulo(g, P, cota, mm_px, puestas.count(clave))
            else:
                clave = ("largo", frozenset(g["curvas"][entidades[0]]["puntos"] if len(entidades) == 1 else entidades))
                marca = _marca_largo(g, P, vecinas, entidades, centro, mm_px, vista, puestas.count(clave))
        except (KeyError, IndexError, ValueError, ZeroDivisionError):       # dibujar nunca debe fallar
            marca, clave = None, None
        puestas.append(clave)
        salida.append(marca)
    return salida


class DibujoCotas3D(QWidget):
    """Las rayas de las cotas 3D sobre el visor, y dónde va cada número. No toma el mouse."""

    def __init__(self, visor, boceto, plano):
        super().__init__(visor)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.visor, self.boceto, self.plano = visor, boceto, plano
        self._marcas = self._cuadro = None
        self._mm_px, self._de_canto, self._normales, self._mundo = 0.0, False, np.zeros((2, 0, 3)), np.zeros((0, 3))
        self.setGeometry(visor.rect())
        visor.camara_cambiada.connect(self._seguir)
        self.show()
        self.lower()            # los rótulos y los paneles van encima

    def _seguir(self):
        self.setGeometry(self.visor.rect())
        self.update()

    def cuadro(self):
        """[(auxiliares, raya, ancla, desde) en píxeles | None] con la cámara de ahora. Se proyectan todos los puntos
        juntos, y la geometría se rehace solo si cambia el zoom o alguna raya queda de canto (50 cotas, al girar)."""
        v = self.visor
        mm_px = 1.0 / max(v.px_por_mm(), 1e-9)
        vista = np.asarray(b3.a_boceto(self.plano, v.R[2], vector=True), float)
        if self._marcas is None or mm_px != self._mm_px or self._de_canto or (
                _encimadas(*self._normales, vista).any()):
            self._marcas, self._mm_px = marcas(self.boceto, mm_px, vista), mm_px
            self._normales = np.array([m["normal"] for m in self._marcas if m and "normal" in m], float).reshape(
                -1, 2, 3).transpose(1, 0, 2)
            self._de_canto = bool(_encimadas(*self._normales, vista).any())
            puntos = [p for m in self._marcas if m
                      for p in (*(q for par in m["auxiliares"] for q in par), *m["linea"], m["ancla"], m["desde"])]
            o, u, w, n = (np.asarray(x, float) for x in (self.plano.origen, self.plano.u, self.plano.v,
                                                         self.plano.normal))
            self._mundo = o + np.array(puntos, float).reshape(-1, 3) @ np.array([u, w, n])
        pantalla, visibles = v.puntos_pantalla(self._mundo) if len(self._mundo) else ((), ())
        it = iter([QPointF(x, y) if ok else None for (x, y), ok in zip(np.asarray(pantalla, float).tolist(),
                                                                       np.asarray(visibles).tolist(), strict=True)])
        self._cuadro = []
        for m in self._marcas:
            if m is None:
                self._cuadro.append(None)
                continue
            aux = [(next(it), next(it)) for _ in m["auxiliares"]]
            raya = [next(it) for _ in m["linea"]]
            ancla, desde = next(it), next(it)
            entera = all(q is not None for q in (*(q for par in aux for q in par), *raya, ancla, desde))
            self._cuadro.append((aux, raya, ancla, desde) if entera else None)
        return self._cuadro

    def centro(self, i, ancho, alto):
        """El centro del rótulo `ancho`×`alto` de la cota `i`: sobre su línea (largo) o por fuera de su arco (ángulo). None
        si no se ve.
        Usa el último `cuadro()` (el visor lo pide una vez antes de ubicar los rótulos)."""
        cuadro = self._cuadro if self._cuadro is not None else self.cuadro()
        if i >= len(cuadro) or cuadro[i] is None:
            return None
        _aux, _raya, ancla, desde = cuadro[i]
        d = ancla - desde
        largo = math.hypot(d.x(), d.y())
        if largo <= 1e-6:
            return ancla
        fuera = d / largo
        return ancla + fuera * ((abs(fuera.x()) * ancho + abs(fuera.y()) * alto) / 2 + 3)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # claras como la imagen aprobada (26/12), salvo sobre un fondo casi blanco; el color propio de Preferencias manda
        color = color_lienzo("cota_linea", temas.luminancia(temas.colores_lienzo()[0]) < 0.5)
        pluma = QPen(color, temas.grosor("cotas"))
        for marca in self.cuadro():
            if marca is None:
                continue
            auxiliares, raya, _ancla, _desde = marca
            p.setPen(pluma)
            p.setBrush(Qt.NoBrush)
            for par in auxiliares:
                if (linea := LienzoDibujoMixin._auxiliar_cota(*par)) is not None:
                    p.drawLine(*linea)
            p.drawPolyline(QPolygonF(raya))
            largo = sum(math.hypot((b - a).x(), (b - a).y()) for a, b in zip(raya, raya[1:], strict=False))
            if largo > 18:          # más corta, las flechas la taparían
                p.setBrush(color)
                paso = min(3, len(raya) - 1)
                LienzoDibujoMixin._flecha(p, raya[0], raya[paso])
                LienzoDibujoMixin._flecha(p, raya[-1], raya[-1 - paso])
