"""Mapa entre una «hoja» plana y una cara curva (P-543, fase F0 de `docs/plan_boceto_caras_curvas.md`). Sin Qt, solo numpy y OCC.

La hoja es un plano de coordenadas (x, y) en mm con su origen en el punto `ancla` de la cara; el mapa es una isometría de lo
desarrollado: un segmento de la hoja mide en la cara lo mismo (arco = distancia). Cilindro: `x` corre por la circunferencia
y `y` por el eje. Cono: desarrollo polar con centro en el vértice, `y` sigue la generatriz. Es la herramienta pública de
`sdk.geo.mapa_de_cara`; la usan también el Repujado envuelto y el boceto sobre una cara curva (`hoja_de_cara`).

Equivale, en Fusion, a dibujar sobre un plano tangente y proyectar/envolver sobre la cara (Emboss › Wrap)."""
import math

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.Geom import Geom_ConicalSurface, Geom_CylindricalSurface
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt

from . import geometria as geo


def _unitario(v):
    n = float(np.linalg.norm(v))
    return np.asarray(v, float) / n


def _np(v):
    return np.array([v.X(), v.Y(), v.Z()], float)


def _envolver(angulos):
    """Ángulos al intervalo (-π, π]: la costura queda en el lado opuesto al ancla."""
    return (np.asarray(angulos, float) + math.pi) % (2 * math.pi) - math.pi


class MapaDeCara:
    """`a_cara(puntos_2d)` lleva puntos (x, y) de la hoja a la cara; `a_hoja(puntos_3d)` hace el camino de vuelta. Los dos aceptan
    un punto o una lista de puntos y devuelven arreglos de numpy. `tipo`: «cilindro» o «cono»; `limite_x`: el ancho (mm, a cada
    lado del ancla) que cabe sin pasar de media vuelta de la cara (más allá, `a_hoja` ya no vuelve al mismo lugar)."""

    def __init__(self, tipo, origen, eje, radial, ancla, radio, semiangulo=None):
        self.tipo, self.origen, self.eje, self.u = tipo, np.asarray(origen, float), _unitario(eje), _unitario(radial)
        self.v = np.cross(self.eje, self.u)                  # el sentido en que crece x: antihorario mirando contra el eje
        self.radio, self.semiangulo, self.ancla = float(radio), semiangulo, np.asarray(ancla, float)
        if tipo == "cilindro":
            self._h0 = float((self.ancla - self.origen) @ self.eje)
            self.limite_x = math.pi * self.radio
        else:                                              # cono: `origen` es el vértice y `radio` el de la ancla
            self._seno, self._coseno = math.sin(semiangulo), math.cos(semiangulo)
            self._rho0 = float((self.ancla - self.origen) @ self.eje) / self._coseno      # largo de la generatriz hasta el ancla
            self.limite_x = math.pi * self._seno * self._rho0

    def a_cara(self, puntos):
        p = np.atleast_2d(np.asarray(puntos, float))
        x, y = p[:, 0], p[:, 1]
        if self.tipo == "cilindro":
            t, h = x / self.radio, self._h0 + y
            radial = np.cos(t)[:, None] * self.u + np.sin(t)[:, None] * self.v
            salida = self.origen + h[:, None] * self.eje + self.radio * radial
        else:
            rho, fi = np.hypot(x, y + self._rho0), np.arctan2(x, y + self._rho0)
            t = fi / self._seno
            radial = np.cos(t)[:, None] * self.u + np.sin(t)[:, None] * self.v
            salida = self.origen + (rho * self._coseno)[:, None] * self.eje + (rho * self._seno)[:, None] * radial
        return salida if np.ndim(puntos) > 1 else salida[0]

    def superficie(self):
        """La superficie de OpenCascade en el marco del mapa: sus parámetros (u, v) son los de `a_uv` (cilindro: ángulo y
        altura; cono: ángulo y largo de generatriz desde el vértice)."""
        ax3 = gp_Ax3(gp_Pnt(*self.origen), gp_Dir(*self.eje), gp_Dir(*self.u))
        if self.tipo == "cilindro":
            return Geom_CylindricalSurface(ax3, self.radio)
        return Geom_ConicalSurface(ax3, self.semiangulo, 0.0)

    def a_uv(self, puntos):
        """Puntos (x, y) de la hoja → parámetros (u, v) de `superficie()`: en mm, sin pasar por la cara (para interpolar bien)."""
        p = np.atleast_2d(np.asarray(puntos, float))
        x, y = p[:, 0], p[:, 1]
        if self.tipo == "cilindro":
            salida = np.stack([x / self.radio, self._h0 + y], axis=1)
        else:
            salida = np.stack([np.arctan2(x, y + self._rho0) / self._seno, np.hypot(x, y + self._rho0)], axis=1)
        return salida if np.ndim(puntos) > 1 else salida[0]

    def plano_hoja(self):
        """La hoja como `geo.Plano`: origen en el ancla, `u` hacia donde crece x, normal hacia afuera de la cara."""
        x = self.v
        y = self.eje if self.tipo == "cilindro" else self._coseno * self.eje + self._seno * self.u
        return geo.Plano.desde_marco(self.ancla, np.cross(x, y), x, "Hoja")

    def a_hoja(self, puntos):
        p = np.atleast_2d(np.asarray(puntos, float)) - self.origen
        t = _envolver(np.arctan2(p @ self.v, p @ self.u))
        eje = p @ self.eje
        if self.tipo == "cilindro":
            salida = np.stack([t * self.radio, eje - self._h0], axis=1)
        else:
            rho = np.maximum(eje / self._coseno, 0.0)
            fi = t * self._seno
            salida = np.stack([rho * np.sin(fi), rho * np.cos(fi) - self._rho0], axis=1)
        return salida if np.ndim(puntos) > 1 else salida[0]


def mapa_de_cara(cara, ancla):
    """El `MapaDeCara` de una cara cilíndrica o cónica con su hoja centrada en `ancla` (el punto 3D más cercano de la cara).
    `geo.ErrorGeometria` si la cara no es de las dos (esfera y forma libre: `docs/plan_boceto_caras_curvas.md`, F4)."""
    superficie = BRepAdaptor_Surface(cara)
    tipo = superficie.GetType()
    if tipo not in (GeomAbs_Cylinder, GeomAbs_Cone):
        raise geo.ErrorGeometria("El mapa de cara sirve para caras cilíndricas o cónicas (la elegida es plana, esférica o libre).")
    ancla = np.asarray(ancla, float)
    if tipo == GeomAbs_Cylinder:
        c = superficie.Cylinder()
        origen, eje, radio = _np(c.Location()), _np(c.Axis().Direction()), c.Radius()
        rel = ancla - origen
        radial = rel - eje * float(rel @ eje)
        if float(np.linalg.norm(radial)) < 1e-9:
            raise geo.ErrorGeometria("El ancla está sobre el eje del cilindro: elegí un punto de la cara.")
        return MapaDeCara("cilindro", origen, eje, radial, origen + eje * float(rel @ eje) + _unitario(radial) * radio, radio)
    c = superficie.Cone()
    vertice, eje, semiangulo = _np(c.Apex()), _np(c.Axis().Direction()), abs(c.SemiAngle())
    if float((ancla - vertice) @ eje) < 0:                  # el cono se abre hacia el otro lado del eje
        eje = -eje
    rel = ancla - vertice
    radial = rel - eje * float(rel @ eje)
    if float(np.linalg.norm(radial)) < 1e-9:
        raise geo.ErrorGeometria("El ancla está en el vértice o sobre el eje del cono: elegí otro punto de la cara.")
    rho = float(rel @ eje) / math.cos(semiangulo)
    punto = vertice + rho * (math.cos(semiangulo) * eje + math.sin(semiangulo) * _unitario(radial))
    return MapaDeCara("cono", vertice, eje, radial, punto, rho * math.sin(semiangulo), semiangulo)


LIMITE_MM = 1e6      # 1 km: más allá no hay pieza y el kernel da basura


def ancla_valida(ancla):
    """`[u, v]` de dos números finitos de hasta ±LIMITE_MM (el ancla de una receta a mano puede traer cualquier cosa)."""
    return (isinstance(ancla, (list, tuple)) and len(ancla) == 2
            and all(isinstance(c, (int, float)) and abs(c) <= LIMITE_MM for c in ancla))      # NaN no pasa el <=


def ancla_de_cara(cara, punto):
    """El ancla de un boceto envuelto: [u, v] de la cara (parámetros de OpenCascade) del punto de la cara más cercano a
    `punto`. Sigue a la cara si el cuerpo se mueve o cambia de radio (el punto 3D no)."""
    from .construccion import _proyectar_en_cara
    try:
        p = np.asarray(punto, float)
    except (ValueError, TypeError):
        p = None
    if p is None or p.shape != (3,) or not (np.abs(p) <= LIMITE_MM).all():      # NaN no pasa el <=
        raise geo.ErrorGeometria("El punto de la cara: 3 números, hasta 1e6.")
    return [float(c) for c in _proyectar_en_cara(cara, p)]


def ancla_central(cara):
    """El ancla [u, v] en el medio de la cara (donde no se tocó ningún punto)."""
    from OCP.BRepTools import BRepTools
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    return [(u0 + u1) / 2, (v0 + v1) / 2]


def hoja_de_cara(cara, ancla):
    """El `MapaDeCara` de la cara con su hoja en el ancla `[u, v]` (de `ancla_de_cara`)."""
    if not ancla_valida(ancla):
        raise geo.ErrorGeometria("El ancla: 2 números, hasta 1e6.")
    p = BRepAdaptor_Surface(cara).Value(float(ancla[0]), float(ancla[1]))
    return mapa_de_cara(cara, (p.X(), p.Y(), p.Z()))
