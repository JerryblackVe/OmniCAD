"""Mapa entre una «hoja» plana y una cara curva (P-543, fase F0 de `docs/plan_boceto_caras_curvas.md`). Sin Qt, solo numpy y OCC.

La hoja es un plano de coordenadas (x, y) en mm con su origen en el punto `ancla` de la cara; el mapa es una isometría de lo
desarrollado: un segmento de la hoja mide en la cara lo mismo (arco = distancia). Cilindro: `x` corre por la circunferencia
y `y` por el eje. Cono: desarrollo polar con centro en el vértice, `y` sigue la generatriz. Es la herramienta pública de
`sdk.geo.mapa_de_cara`; el Repujado todavía no la usa (queda como F0.2 del plan).

Equivale, en Fusion, a dibujar sobre un plano tangente y proyectar/envolver sobre la cara (Emboss › Wrap)."""
import math

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder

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
