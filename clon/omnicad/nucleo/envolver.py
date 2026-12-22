"""Mapa entre una «hoja» plana y una cara curva (P-543, fase F0 de `docs/plan_boceto_caras_curvas.md`). Sin Qt, solo numpy y OCC.

La hoja es un plano de coordenadas (x, y) en mm con su origen en el punto `ancla` de la cara; el mapa es una isometría de lo
desarrollado: un segmento de la hoja mide en la cara lo mismo (arco = distancia). Cilindro: `x` corre por la circunferencia
y `y` por el eje. Cono: desarrollo polar con centro en el vértice, `y` sigue la generatriz. Es la herramienta pública de
`sdk.geo.mapa_de_cara`; la usan también el Repujado envuelto y el boceto sobre una cara curva (`hoja_de_cara`).

Esfera y forma libre (F4) no se desarrollan sin deformar: `MapaEsfera` conserva las distancias medidas desde el ancla
(proyección acimutal equidistante) y `MapaForma` proyecta según la normal del ancla; los dos dicen cuánto estiran con
`distorsion`.

Equivale, en Fusion, a dibujar sobre un plano tangente y proyectar/envolver sobre la cara (Emboss › Wrap)."""
import math

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.Geom import Geom_ConicalSurface, Geom_CylindricalSurface
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere
from OCP.TopAbs import TopAbs_REVERSED
from OCP.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Vec

from . import geometria as geo


def _unitario(v):
    n = float(np.linalg.norm(v))
    return np.asarray(v, float) / n


def _np(v):
    return np.array([v.X(), v.Y(), v.Z()], float)


def _envolver(angulos):
    """Ángulos al intervalo (-π, π]: la costura queda en el lado opuesto al ancla."""
    return (np.asarray(angulos, float) + math.pi) % (2 * math.pi) - math.pi


class _Distorsion:
    """`distorsion` de todos los mapas (el cilindro y el cono dan 1 en todas partes)."""

    def distorsion(self, puntos, paso=1e-3):
        """Cuánto estira el mapa en cada punto (x, y) de la hoja: el mayor cambio de escala entre la hoja y la cara, ≥ 1 (1 = las medidas
        no cambian; 1,1 = una medida de la hoja sale 10 % más corta o más larga en la cara). NaN donde la hoja no cae en la cara."""
        p = np.atleast_2d(np.asarray(puntos, float))
        salida = np.empty(len(p))
        for k, (x, y) in enumerate(p):
            q = self.a_cara([(x + paso, y), (x - paso, y), (x, y + paso), (x, y - paso)])
            if not np.isfinite(q).all():
                salida[k] = math.nan
                continue
            s = np.linalg.svd(np.stack([(q[0] - q[1]) / (2 * paso), (q[2] - q[3]) / (2 * paso)], axis=1), compute_uv=False)
            salida[k] = max(s[0], 1 / max(s[1], 1e-12))
        return salida if np.ndim(puntos) > 1 else salida[0]


class MapaDeCara(_Distorsion):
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

    def interseccion_rayo(self, origen, direccion):
        """El punto de la hoja (x, y) donde el rayo toca la cara por primera vez (el que ve la cámara). Si pasa de largo (fuera de la
        silueta) da el punto de la silueta más cercano al rayo, así un clic en el fondo cae al borde y no salta. None solo si el
        rayo no mira hacia la cara. Cuadrática cerrada, sin OpenCascade: sirve para apuntar con el mouse cuadro a cuadro (P-552)."""
        o, d = np.asarray(origen, float) - self.origen, _unitario(direccion)
        e = self.eje
        if self.tipo == "cilindro":
            po, do = o - e * float(o @ e), d - e * float(d @ e)
            a, b, c = float(do @ do), 2 * float(po @ do), float(po @ po) - self.radio ** 2
        else:                                              # cono: (q·e)² = cos²α |q|², con q·e > 0 (la hoja del ancla)
            k = self._coseno ** 2
            a, b = float(d @ e) ** 2 - k, 2 * (float(o @ e) * float(d @ e) - k * float(o @ d))
            c = float(o @ e) ** 2 - k * float(o @ o)
        if abs(a) < 1e-12:
            raices = [-c / b] if abs(b) > 1e-12 else []
        else:
            disc = b * b - 4 * a * c
            raices = [-b / (2 * a)] if disc < 0 else [(-b - math.sqrt(disc)) / (2 * a), (-b + math.sqrt(disc)) / (2 * a)]
        for t in sorted(raices):
            if t > 0 and (self.tipo == "cilindro" or float((o + t * d) @ e) > 0):
                return self.a_hoja(self.origen + o + t * d)
        return None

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


LIMITE_MM = 1e6      # 1 km: más allá no hay pieza y el kernel da basura


class _MapaSuelto(_Distorsion):
    """Lo común de los mapas que deforman (esfera y forma libre): una hoja tangente en `ancla` con `x` = Z × normal (hacia donde
    crece x), `y` = normal × x (hacia arriba si la cara no es horizontal). La hoja es la de `plano_hoja()`."""

    def __init__(self, ancla, normal):
        self.ancla, self.normal = np.asarray(ancla, float), _unitario(normal)
        x = np.cross((0.0, 0.0, 1.0), self.normal)
        self.x = _unitario(x) if float(np.linalg.norm(x)) > 1e-9 else np.array([1.0, 0.0, 0.0])
        self.y = np.cross(self.normal, self.x)

    def plano_hoja(self):
        return geo.Plano.desde_marco(self.ancla, self.normal, self.x, "Hoja")


class MapaEsfera(_MapaSuelto):
    """Hoja ↔ esfera con la proyección acimutal equidistante centrada en el ancla: lo que se mide desde el ancla (cualquier
    recta de la hoja que pasa por el origen) mide en la esfera lo mismo; lo demás se estira (más cuanto más lejos). `limite_x` es
    el radio de la hoja que llega al polo opuesto (π·R); más allá, `a_cara` da NaN."""
    tipo = "esfera"

    def __init__(self, centro, radio, ancla):
        self.origen, self.radio = np.asarray(centro, float), float(radio)
        n = np.asarray(ancla, float) - self.origen
        super().__init__(self.origen + _unitario(n) * self.radio, n)
        self.limite_x = math.pi * self.radio

    def a_cara(self, puntos):
        p = np.atleast_2d(np.asarray(puntos, float))
        r = np.hypot(p[:, 0], p[:, 1])
        c = r / self.radio                                          # el ángulo desde el ancla
        dir_hoja = np.where(r[:, None] > 1e-12, (p[:, :1] * self.x + p[:, 1:] * self.y) / np.maximum(r, 1e-12)[:, None], self.x)
        salida = self.origen + self.radio * (np.cos(c)[:, None] * self.normal + np.sin(c)[:, None] * dir_hoja)
        salida[r > self.limite_x + 1e-9] = math.nan
        return salida if np.ndim(puntos) > 1 else salida[0]

    def a_hoja(self, puntos):
        rel = np.atleast_2d(np.asarray(puntos, float)) - self.origen
        coseno = np.clip(rel @ self.normal / np.maximum(np.linalg.norm(rel, axis=1), 1e-12), -1.0, 1.0)
        c = np.arccos(coseno)
        lado = np.stack([rel @ self.x, rel @ self.y], axis=1)
        largo = np.maximum(np.hypot(lado[:, 0], lado[:, 1]), 1e-12)
        salida = lado / largo[:, None] * (c * self.radio)[:, None]
        return salida if np.ndim(puntos) > 1 else salida[0]


class MapaForma(_MapaSuelto):
    """Hoja ↔ cara libre (spline, toro, revolución…): la hoja es el plano tangente en el ancla y cada punto sube o baja por la normal
    del ancla hasta la cara. Las medidas se acortan donde la cara se inclina (`distorsion` las mide); `a_cara` da NaN donde esa
    recta no toca la cara. No vuelve al mismo lugar si la cara se dobla sobre sí misma (queda la parte más cercana a la hoja)."""
    tipo = "forma"
    limite_x = math.inf

    def __init__(self, cara, ancla, normal):
        super().__init__(ancla, normal)
        self.cara, self._cortador = cara, None

    def a_cara(self, puntos):
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        from OCP.gp import gp_Lin
        if self._cortador is None:
            self._cortador = IntCurvesFace_ShapeIntersector()
            self._cortador.Load(self.cara, 1e-7)
        p = np.atleast_2d(np.asarray(puntos, float))
        salida = np.full((len(p), 3), math.nan)
        direccion = gp_Dir(*self.normal)
        for k, (x, y) in enumerate(p):
            q = self.ancla + x * self.x + y * self.y
            self._cortador.Perform(gp_Lin(gp_Pnt(*q), direccion), -LIMITE_MM, LIMITE_MM)
            cortes = [(abs(self._cortador.WParameter(i)), i) for i in range(1, self._cortador.NbPnt() + 1)] if self._cortador.IsDone() else []
            if cortes:
                salida[k] = _np(self._cortador.Pnt(min(cortes)[1]))
        return salida if np.ndim(puntos) > 1 else salida[0]

    def a_hoja(self, puntos):
        rel = np.atleast_2d(np.asarray(puntos, float)) - self.ancla
        salida = np.stack([rel @ self.x, rel @ self.y], axis=1)
        return salida if np.ndim(puntos) > 1 else salida[0]


def mapa_de_cara(cara, ancla):
    """El mapa de una cara curva con su hoja centrada en `ancla` (el punto 3D más cercano de la cara): `MapaDeCara` si es un
    cilindro o un cono (sin deformar), `MapaEsfera` si es una esfera y `MapaForma` para cualquier otra cara curva (F4: estiran,
    ver `distorsion`). `geo.ErrorGeometria` si la cara es plana."""
    superficie = BRepAdaptor_Surface(cara)
    tipo = superficie.GetType()
    if tipo == GeomAbs_Plane:
        raise geo.ErrorGeometria("El mapa de cara sirve para caras curvas: la elegida es plana (ahí la hoja es la misma cara).")
    try:
        ancla = np.asarray(ancla, float)
    except (ValueError, TypeError):
        ancla = None
    if ancla is None or ancla.shape != (3,) or not (np.abs(ancla) <= LIMITE_MM).all():      # NaN no pasa el <=
        raise geo.ErrorGeometria("El ancla: un punto de la cara, 3 números, hasta 1e6.")
    if tipo == GeomAbs_Sphere:
        c = superficie.Sphere()
        centro = _np(c.Location())
        if float(np.linalg.norm(ancla - centro)) < 1e-9:
            raise geo.ErrorGeometria("El ancla está en el centro de la esfera: elegí un punto de la cara.")
        return MapaEsfera(centro, c.Radius(), ancla)
    if tipo not in (GeomAbs_Cylinder, GeomAbs_Cone):
        u, v = _uv_cercano(cara, ancla)
        p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
        superficie.D1(u, v, p, du, dv)
        normal = np.cross(_np(du), _np(dv))
        if float(np.linalg.norm(normal)) < 1e-9:
            raise geo.ErrorGeometria("La cara no tiene normal en ese punto (es un vértice o un polo): elegí otro punto.")
        return MapaForma(cara, _np(p), -normal if cara.Orientation() == TopAbs_REVERSED else normal)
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


def ancla_valida(ancla):
    """`[u, v]` de dos números finitos de hasta ±LIMITE_MM (el ancla de una receta a mano puede traer cualquier cosa)."""
    return (isinstance(ancla, (list, tuple)) and len(ancla) == 2
            and all(isinstance(c, (int, float)) and abs(c) <= LIMITE_MM for c in ancla))      # NaN no pasa el <=


def _uv_cercano(cara, punto):
    """(u, v) del punto de la cara (recortada) más cercano a `punto`: la proyección sobre la superficie entera puede caer en la parte
    que el recorte sacó; entonces se busca contra la cara misma."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.TopAbs import TopAbs_OUT
    from OCP.gp import gp_Pnt2d
    u, v = ancla_de_cara(cara, punto)
    if BRepClass_FaceClassifier(cara, gp_Pnt2d(u, v), 1e-7).State() != TopAbs_OUT:
        return u, v
    cerca = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*map(float, punto))).Vertex(), cara)
    if not cerca.Perform() or cerca.NbSolution() == 0:
        return u, v
    return ancla_de_cara(cara, _np(cerca.PointOnShape2(1)))       # el punto más cercano suele estar en una arista: su (u, v) sale de proyectarlo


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


def muestrear_cara(cara, punto):
    """Muestrea una cara (también una libre) en el punto de su superficie más cercano a `punto` (SDK 1.88, `sdk.geo.muestrear_cara`;
    en Fusion, el punto de «Medir» sobre una cara). Da un dict: `punto` (x, y, z) y `normal` unitaria que sale del material,
    `du` y `dv` (las derivadas de la superficie, tangentes a ella), `u` y `v` (sus parámetros), `distancia` de `punto` a la
    superficie y `dentro`: si ese punto cae en la cara recortada (False: sobre la superficie entera pero fuera de la cara; el
    punto de la superficie es el que se devuelve igual). `geo.ErrorGeometria` si `punto` no son 3 números o si ahí la superficie
    no tiene normal (un polo)."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_OUT
    from OCP.gp import gp_Pnt2d
    try:
        u, v = ancla_de_cara(cara, punto)        # valida `punto`
    except geo.ErrorGeometria as e:
        if "proyectar" in str(e):
            raise geo.ErrorGeometria("Ese punto está sobre el eje o en el centro de la superficie: todos sus puntos quedan a la misma "
                                     "distancia y no hay uno más cercano. Mové el punto.") from e
        raise
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    BRepAdaptor_Surface(cara).D1(u, v, p, du, dv)
    normal = np.cross(_np(du), _np(dv))
    largo = float(np.linalg.norm(normal))
    if largo < 1e-9:
        raise geo.ErrorGeometria("La cara no tiene normal en ese punto (es un polo o un vértice de la superficie): elegí otro punto.")
    normal = normal / largo
    if cara.Orientation() == TopAbs_REVERSED:
        normal = -normal
    dentro = BRepClass_FaceClassifier(cara, gp_Pnt2d(u, v), 1e-7).State() != TopAbs_OUT
    sobre = _np(p)
    return {"punto": tuple(float(c) for c in sobre), "normal": tuple(float(c) for c in normal),
            "du": tuple(float(c) for c in _np(du)), "dv": tuple(float(c) for c in _np(dv)), "u": float(u), "v": float(v),
            "distancia": float(np.linalg.norm(sobre - np.asarray(punto, float))), "dentro": bool(dentro)}


def ancla_central(cara):
    """El ancla [u, v] en el medio de la cara (donde no se tocó ningún punto)."""
    from OCP.BRepTools import BRepTools
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    return [(u0 + u1) / 2, (v0 + v1) / 2]


def hoja_de_cara(cara, ancla):
    """El `MapaDeCara` de la cara con su hoja en el ancla `[u, v]` (de `ancla_de_cara`)."""
    if not ancla_valida(ancla):
        raise geo.ErrorGeometria("El ancla: 2 números, hasta 1e6.")
    superficie = BRepAdaptor_Surface(cara)
    if superficie.GetType() not in (GeomAbs_Cylinder, GeomAbs_Cone):
        raise geo.ErrorGeometria("La hoja de un boceto sirve para caras cilíndricas o cónicas (la elegida es plana, esférica o libre).")
    p = superficie.Value(float(ancla[0]), float(ancla[1]))
    return mapa_de_cara(cara, (p.X(), p.Y(), p.Z()))


def hoja_de_cara_curva(cara, punto):
    """(hoja, ancla [u, v]) de una cara cilíndrica o cónica tocada en `punto`; (None, None) si es de otra forma (P-76)."""
    if BRepAdaptor_Surface(cara).GetType() not in (GeomAbs_Cylinder, GeomAbs_Cone):
        return None, None                     # esfera y forma libre: F4 del plan
    try:
        ancla = ancla_de_cara(cara, punto)
        return hoja_de_cara(cara, ancla).plano_hoja(), ancla
    except geo.ErrorGeometria:
        return None, None


def partir_segmentos(a, b, paso, con_indice=False):
    """Segmentos de la hoja de `a` a `b` (n, 2) → (a2, b2): los mismos partidos en pedazos de `paso` mm como mucho (200 por
    segmento). Una recta de la hoja, puesta en la cara, es un arco: con solo sus dos puntos se dibujaría como cuerda.
    Con `con_indice`, también de qué segmento original sale cada pedazo."""
    d = b - a
    k = np.clip(np.ceil(np.hypot(d[:, 0], d[:, 1]) / max(paso, 1e-6)), 1, 200).astype(int)
    idx = np.repeat(np.arange(len(d)), k)
    j, kk = np.arange(int(k.sum())) - np.repeat(np.cumsum(k) - k, k), np.repeat(k, k)
    partido = (a[idx] + d[idx] * (j / kk)[:, None], a[idx] + d[idx] * ((j + 1) / kk)[:, None])
    return (*partido, idx) if con_indice else partido


def caja_de_hoja(mapa, cara, borde=None):
    """(x0, x1, y0, y1) de la hoja donde cabe el dibujo de un boceto sobre `cara` (su contorno desenrollado, sin pasar de media vuelta);
    sin contorno, solo el límite en x. `borde`: el de `borde_en_hoja`, si ya está calculado. Lo que sale de ahí cae fuera de la pieza (B-1377, B-1423)."""
    if borde is None:
        borde = borde_en_hoja(mapa, cara) if cara is not None else []
    if not borde:
        return (-mapa.limite_x, mapa.limite_x, -1e9, 1e9)
    (x0, y0), (x1, y1) = np.vstack(borde).min(axis=0), np.vstack(borde).max(axis=0)
    if x1 - x0 >= 1.9 * mapa.limite_x:        # shortcut: una cara de vuelta entera (el muestreo deja un hueco en la costura)
        x0, x1 = -mapa.limite_x, mapa.limite_x
    return (max(x0, -mapa.limite_x), min(x1, mapa.limite_x), y0, y1)


def fuera_de_caja(a, b, caja):
    """Máscara (n,) de los tramos de la hoja `a`→`b` (n, 2) con algún extremo fuera de `caja` = (x0, x1, y0, y1): lo que el dibujo
    pone fuera de la cara (rojo, UX-9)."""
    x0, x1, y0, y1 = caja
    fuera = np.zeros(len(a), bool)
    for p in (a, b):
        fuera |= (p[:, 0] < x0 - 1e-6) | (p[:, 0] > x1 + 1e-6) | (p[:, 1] < y0 - 1e-6) | (p[:, 1] > y1 + 1e-6)
    return fuera


def recortar_polilinea(puntos, caja):
    """La polilínea (n, 2) de la hoja recortada a `caja` = (x0, x1, y0, y1) (Liang-Barsky por tramo): lista de pedazos (m, 2) que
    quedan dentro, con el punto exacto donde cruzan el borde; los tramos de afuera se tiran (B-1521: igual que el relleno)."""
    p = np.asarray(puntos, float)
    if len(p) < 2:
        return [p] if len(p) else []
    x0, x1, y0, y1 = caja
    piezas, actual = [], []
    for a, b in zip(p[:-1], p[1:], strict=True):
        d, t0, t1 = b - a, 0.0, 1.0
        for q, r in ((-d[0], a[0] - x0), (d[0], x1 - a[0]), (-d[1], a[1] - y0), (d[1], y1 - a[1])):
            if abs(q) < 1e-15:
                if r < 0:
                    t0, t1 = 1.0, 0.0
                continue
            k = r / q
            if q < 0:
                t0 = max(t0, k)
            else:
                t1 = min(t1, k)
        if t0 > t1:                                           # el tramo entero cae afuera: corta la pieza
            if len(actual) > 1:
                piezas.append(np.array(actual))
            actual = []
            continue
        ini, fin = a + d * t0, a + d * t1
        if actual and t0 == 0.0:
            actual.append(fin)
        else:
            if len(actual) > 1:
                piezas.append(np.array(actual))
            actual = [ini, fin]
        if t1 < 1.0:                                          # sale por el borde: la pieza termina ahí
            piezas.append(np.array(actual))
            actual = []
    if len(actual) > 1:
        piezas.append(np.array(actual))
    return piezas


def densificar(puntos, paso):
    """La polilínea (n, 2) de la hoja con cada tramo partido en pedazos de `paso` mm como mucho (`partir_segmentos`)."""
    p = np.asarray(puntos, float)
    if len(p) < 2:
        return p
    d = np.diff(p, axis=0)
    if float((d * d).sum(axis=1).max()) <= paso * paso:       # ya está fina (un círculo muestreado): nada que partir
        return p
    a2, b2 = partir_segmentos(p[:-1], p[1:], paso)
    return np.vstack([a2, b2[-1:]])


def borde_en_hoja(mapa, cara, muestras=72):
    """El contorno de la `cara` del mapa (y sus agujeros) desenrollado en la hoja: lista de polilíneas (n, 2) en mm. Un tramo que cruza
    la costura (salto de más de media vuelta en x) se corta ahí, para no dibujar una línea de lado a lado. La arista de la
    costura misma no cuenta: no es un borde de la pieza."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    salida = []
    ex = TopExp_Explorer(cara, TopAbs_EDGE)
    while ex.More():
        arista = TopoDS.Edge(ex.Current())
        ex.Next()
        if BRep_Tool.IsClosed_s(arista, cara):
            continue
        curva = BRepAdaptor_Curve(arista)
        pts = np.array([[q.X(), q.Y(), q.Z()] for q in
                        (curva.Value(t) for t in np.linspace(curva.FirstParameter(), curva.LastParameter(), muestras))])
        h = mapa.a_hoja(pts)
        cortes = np.nonzero(np.abs(np.diff(h[:, 0])) > mapa.limite_x)[0] + 1
        salida.extend(t for t in np.split(h, cortes) if len(t) > 1)
    return salida


def _recortar_a_caja(t, caja):
    """Triángulos (n, 3, 2) de la hoja recortados a `caja` = (x0, x1, y0, y1) (Sutherland-Hodgman por triángulo, el sobrante en abanico):
    solo se recorre en Python lo que cruza el borde."""
    x0, x1, y0, y1 = caja
    lo, hi = t.min(axis=1), t.max(axis=1)
    adentro = (lo[:, 0] >= x0) & (hi[:, 0] <= x1) & (lo[:, 1] >= y0) & (hi[:, 1] <= y1)
    fuera = (hi[:, 0] < x0) | (lo[:, 0] > x1) | (hi[:, 1] < y0) | (lo[:, 1] > y1)
    salida = [t[adentro]]
    for tri in t[~adentro & ~fuera]:
        poli = [tuple(p) for p in tri]
        for eje, valor, mantener in ((0, x0, 1), (0, x1, -1), (1, y0, 1), (1, y1, -1)):
            entrada, poli = poli, []
            for a, b in zip(entrada, entrada[1:] + entrada[:1], strict=True):
                da, db = (a[eje] - valor) * mantener, (b[eje] - valor) * mantener
                if da >= 0:
                    poli.append(a)
                if (da >= 0) != (db >= 0):
                    k = da / (da - db)
                    poli.append((a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k))
            if len(poli) < 3:
                break
        if len(poli) >= 3:
            salida.append(np.array([[poli[0], poli[i], poli[i + 1]] for i in range(1, len(poli) - 1)], float))
    return np.concatenate(salida)


def envolver_triangulos(tris, mapa, paso=None, caja=None):
    """Triángulos (n, 3, 3) o (3n, 3) sobre la hoja → triángulos sobre la cara (la misma forma), levantados un pelo (2 % del
    radio, entre 0,05 y 0,5 mm) para que no parpadeen con la malla de la pieza. Antes se parten en cuatro hasta que ningún lado
    pasa de `paso` mm (6 vueltas como mucho): uno plano y grande quedaría adentro de la cara, no sobre ella. Con `caja` (x0, x1, y0, y1)
    de la hoja, antes de partirlos se recortan a ella: lo que sale de la cara no se pone (B-1423) y un círculo mucho más grande que
    la cara la rellena entera (B-1463: sin recortar, 6 vueltas no alcanzan para un triángulo de metros)."""
    paso = max(mapa.radio * 0.25, 0.3) if paso is None else paso
    hoja = mapa.plano_hoja()
    d = np.asarray(tris, float).reshape(-1, 3) - hoja.origen
    t = np.stack([d @ hoja.u, d @ hoja.v], axis=1).reshape(-1, 3, 2)
    if caja is not None:
        t = _recortar_a_caja(t, caja)
    for _ in range(6):
        a, b, c = t[:, 0], t[:, 1], t[:, 2]
        largo = np.maximum.reduce([np.hypot(*(a - b).T), np.hypot(*(b - c).T), np.hypot(*(c - a).T)])
        grande = largo > paso
        if not grande.any():
            break
        a, b, c = a[grande], b[grande], c[grande]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        t = np.concatenate([t[~grande], np.stack([a, ab, ca], 1), np.stack([ab, b, bc], 1), np.stack([ca, bc, c], 1),
                            np.stack([ab, bc, ca], 1)])
    q = mapa.a_cara(t.reshape(-1, 2))
    r = q - mapa.origen
    r -= np.outer(r @ mapa.eje, mapa.eje)                     # el vector desde el eje: la normal de la cara (cilindro y cono)
    q = q + r * (min(max(mapa.radio * 0.02, 0.05), 0.5) / np.maximum(np.linalg.norm(r, axis=1), 1e-12))[:, None]
    return q.reshape(-1, 3) if np.ndim(tris) == 2 else q.reshape(-1, 3, 3)
