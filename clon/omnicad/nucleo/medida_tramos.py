"""Volumen, área, centro e inercia integrados tramo por tramo de las splines (B-2622).

OpenCascade integra cada cara con pocos puntos y solo la parte en los nudos que le declaran como cortes de continuidad.
Los de una spline de grado 5 (la de los bocetos) no cuentan (`NbIntervals(CN)` da 1), así que una con cientos de tramos,
como las de un trazado, salía hasta 23 % mal. Acá cada cara se integra con Green en sus coordenadas (u, v), por sus
pcurvas, cortando en todos los nudos: sirve con cualquier recorte. Se usa solo cuando hay nudos escondidos (`hace_falta`);
el resto de las piezas sigue por OpenCascade."""
import math
from array import array

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
from OCP.BRepTools import BRepTools
from OCP.Geom import (Geom_BezierSurface, Geom_BSplineCurve, Geom_BSplineSurface, Geom_Circle,
                      Geom_ConicalSurface, Geom_CylindricalSurface, Geom_Ellipse, Geom_OffsetCurve,
                      Geom_OffsetSurface, Geom_Plane, Geom_RectangularTrimmedSurface, Geom_SphericalSurface,
                      Geom_SurfaceOfLinearExtrusion, Geom_SurfaceOfRevolution, Geom_ToroidalSurface, Geom_TrimmedCurve)
from OCP.Geom2d import Geom2d_BSplineCurve, Geom2d_Circle, Geom2d_Ellipse, Geom2d_OffsetCurve, Geom2d_TrimmedCurve
from OCP.GeomAbs import GeomAbs_CurveType, GeomAbs_Shape, GeomAbs_SurfaceType
from OCP.gp import gp_Pnt, gp_Pnt2d, gp_Vec, gp_Vec2d
from OCP.GProp import GProp_PGProps
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

_TRAMOS_OCULTOS = 12        # con menos, OpenCascade erra menos de 0,05 %
_TOPE_PUNTOS = 100_000      # tramos del borde × tramos hacia adentro de una cara
_ANGULOS = np.arange(-16, 17) * (math.pi / 4)       # cortes de las direcciones angulares
_GAUSS = np.polynomial.legendre.leggauss(6)            # por tramo de borde: exacto hasta grado 11
_GAUSS_RECTO = np.polynomial.legendre.leggauss(3)   # a lo largo de una recta el integrando es de grado ≤ 5: exacto
_LIBRES = (GeomAbs_SurfaceType.GeomAbs_BSplineSurface, GeomAbs_SurfaceType.GeomAbs_BezierSurface,
           GeomAbs_SurfaceType.GeomAbs_OffsetSurface)
_LLANAS = (GeomAbs_SurfaceType.GeomAbs_SurfaceOfExtrusion, GeomAbs_SurfaceType.GeomAbs_Cylinder)


def _explorar(forma, tipo):
    ex = TopExp_Explorer(forma, tipo)
    while ex.More():
        yield ex.Current()
        ex.Next()


def _repetidos(nudos, periodica):
    """Los nudos de una spline periódica, también una vuelta antes y una después (las pcurvas se pasan del período)."""
    if not periodica:
        return nudos
    periodo = nudos[-1] - nudos[0]
    return np.unique(np.concatenate([nudos - periodo, nudos, nudos + periodo]))


def _nudos(curva):
    """Parámetros donde hay que cortar la integral de una curva (2D o 3D)."""
    while isinstance(curva, (Geom_TrimmedCurve, Geom_OffsetCurve, Geom2d_TrimmedCurve, Geom2d_OffsetCurve)):
        curva = curva.BasisCurve()
    if isinstance(curva, (Geom_BSplineCurve, Geom2d_BSplineCurve)):
        k = np.array([curva.Knot(i) for i in range(1, curva.NbKnots() + 1)])
        return _repetidos(k, curva.IsPeriodic())
    if isinstance(curva, (Geom_Circle, Geom_Ellipse, Geom2d_Circle, Geom2d_Ellipse)):
        return _ANGULOS
    return np.empty(0)


_TOLERANCIA_SANA = 1e-2     # mm de un borde; con pcurvas rotas (99 mm) la integral por el borde erraba 14 %


def hace_falta(forma, minimo=None, tope_cara=math.inf, tope=math.inf):
    """True si un borde de `forma` es una spline con muchos tramos (`minimo`) que OpenCascade no ve como cortes, o si pasa
    los topes con los que `geometria` deja de partir las caras (una de grado 3 importada, con 800 a la vista: −43 % de
    volumen). Los topes no cuentan si hay caras de spline (solevaciones): ahí esa integral, con su control por malla,
    está bien y el kernel decide con ella. False si algún borde tiene una tolerancia grande (pcurvas rotas, como las de
    un Vaciado de la 0.4.0): ahí Green no cierra."""
    aristas = [TopoDS.Edge(e) for e in _explorar(forma, TopAbs_EDGE)]
    if any(BRep_Tool.Tolerance_s(a) > _TOLERANCIA_SANA for a in aristas):
        return False
    if any(BRepAdaptor_Surface(TopoDS.Face(f), False).GetType() in _LIBRES for f in _explorar(forma, TopAbs_FACE)):
        tope_cara = tope = math.inf
    total = 0
    for arista in aristas:
        if not BRep_Tool.IsGeometric_s(arista):
            continue
        c = BRepAdaptor_Curve(arista)
        if c.GetType() not in (GeomAbs_CurveType.GeomAbs_BSplineCurve, GeomAbs_CurveType.GeomAbs_OffsetCurve):
            continue
        k = _nudos(BRep_Tool.Curve_s(arista, 0.0, 1.0))
        tramos = int(((k > c.FirstParameter()) & (k < c.LastParameter())).sum()) + 1
        if tramos < (minimo or _TRAMOS_OCULTOS):
            continue
        total += tramos
        if (tramos > tope_cara or total > tope
                or c.NbIntervals(GeomAbs_Shape.GeomAbs_CN) < tramos):
            return True
    return False


def _cortes(sup):
    """(cortes en u, cortes en v) de una superficie; None si no se sabe."""
    nada = np.empty(0)
    while isinstance(sup, (Geom_RectangularTrimmedSurface, Geom_OffsetSurface)):
        sup = sup.BasisSurface()
    if isinstance(sup, Geom_BSplineSurface):
        u = np.array([sup.UKnot(i) for i in range(1, sup.NbUKnots() + 1)])
        v = np.array([sup.VKnot(i) for i in range(1, sup.NbVKnots() + 1)])
        return _repetidos(u, sup.IsUPeriodic()), _repetidos(v, sup.IsVPeriodic())
    if isinstance(sup, Geom_SurfaceOfLinearExtrusion):
        return _nudos(sup.BasisCurve()), nada
    if isinstance(sup, Geom_SurfaceOfRevolution):
        return _ANGULOS, _nudos(sup.BasisCurve())
    if isinstance(sup, (Geom_Plane, Geom_BezierSurface)):
        return nada, nada
    if isinstance(sup, (Geom_CylindricalSurface, Geom_ConicalSurface)):
        return _ANGULOS, nada
    if isinstance(sup, (Geom_SphericalSurface, Geom_ToroidalSurface)):
        return _ANGULOS, _ANGULOS
    return None


def _gauss(cortes, regla=_GAUSS):
    """Puntos y pesos de Gauss en cada tramo de `cortes` (en orden de recorrido: al revés, los pesos salen negativos)."""
    x, w = regla
    medio, semi = (cortes[1:] + cortes[:-1]) / 2, np.diff(cortes) / 2
    return (medio[:, None] + semi[:, None] * x).ravel(), (semi[:, None] * w).ravel()


def _cortes_de_borde(pc, superficie):
    """Parámetros de la pcurva donde cortar: sus nudos y donde cruza un nudo de la superficie."""
    a, b = pc.FirstParameter(), pc.LastParameter()
    k = _nudos(pc.Curve())
    base = np.concatenate([[a], k[(k > a) & (k < b)], [b]])
    punto = gp_Pnt2d()

    def uv(t):
        pc.D0(float(t), punto)
        return punto.X(), punto.Y()

    gruesa = np.array([uv(t) for t in np.linspace(a, b, 17)])
    dentro = sum(int(((s > gruesa[:, i].min()) & (s < gruesa[:, i].max())).sum()) for i, s in enumerate(superficie))
    extra = []
    if dentro:
        t = np.linspace(a, b, 4 * dentro + 17)
        q = np.array([uv(x) for x in t])
        for i, s in enumerate(superficie):
            donde = np.searchsorted(s, q[:, i])
            for j in np.flatnonzero(np.diff(donde)):
                q0, q1 = q[j, i], q[j + 1, i]
                for valor in s[min(donde[j], donde[j + 1]):max(donde[j], donde[j + 1])]:
                    extra.append(t[j] + (t[j + 1] - t[j]) * min(1.0, max(0.0, (valor - q0) / (q1 - q0))))
    return np.unique(np.concatenate([base, extra]))


def _puntos_de_cara(cara):
    """(puntos, vector área con su signo, área con su signo) de la cuadratura de una cara; None si no se puede."""
    invertida = cara.Orientation() == TopAbs_REVERSED
    cara = TopoDS.Face(cara.Oriented(TopAbs_FORWARD))
    geometria = BRep_Tool.Surface_s(cara)
    cortes = None if geometria is None else _cortes(geometria)
    if cortes is None or not cara.NbChildren():
        return None
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    dentro = [int(((k > a) & (k < b)).sum()) for k, a, b in ((cortes[0], u0, u1), (cortes[1], v0, v1))]
    adentro = 1 if dentro[1] <= dentro[0] else 0        # la dirección con menos tramos se integra por dentro
    afuera = 1 - adentro
    desde = (u0, v0)[adentro]
    nudos = cortes[adentro]
    sup = BRepAdaptor_Surface(cara, False)
    tipo = sup.GetType()
    # plano, o extrusión/cilindro integrado a lo largo: la normal no cambia y el punto avanza parejo, así que alcanza
    # con una evaluación por punto del borde y el resto sale con NumPy (5× más rápido en un trazado)
    llana = tipo == GeomAbs_SurfaceType.GeomAbs_Plane or adentro == 1 and tipo in _LLANAS and not nudos.size
    regla = _GAUSS_RECTO if tipo == GeomAbs_SurfaceType.GeomAbs_Cone else _GAUSS
    pares = list(zip(*(a.tolist() for a in regla), strict=True))
    p, du, dv, uv, duv = gp_Pnt(), gp_Vec(), gp_Vec(), gp_Pnt2d(), gp_Vec2d()
    puntos, normales, pesos = array("d"), array("d"), array("d")   # planos: millones de tuplas costaban 3× más
    borde = array("d")                  # caras llanas: (punto en `desde`, avance, normal, largo, paso) por punto de borde
    for e in _explorar(cara, TopAbs_EDGE):
        arista = TopoDS.Edge(e)
        if arista.Orientation() not in (TopAbs_FORWARD, TopAbs_REVERSED):
            continue
        pc = BRepAdaptor_Curve2d(arista, cara)
        cortes_borde = _cortes_de_borde(pc, cortes)
        # shortcut: una superficie con muchos tramos en las DOS direcciones y muy recortada tardaría minutos en Python
        # (una importada); ahí queda la de OpenCascade. Un trazado tiene un solo tramo hacia adentro.
        if len(cortes_borde) * (dentro[adentro] + 1) > _TOPE_PUNTOS:
            return None
        ts, ws = _gauss(cortes_borde)
        signo = -1.0 if arista.Orientation() == TopAbs_REVERSED else 1.0
        signo *= -1.0 if adentro == 1 else 1.0          # Green: ∬f du dv = −∮(∫f dv) du = ∮(∫f du) dv
        for t, w in zip(ts, ws, strict=True):
            pc.D1(float(t), uv, duv)
            q, d = (uv.X(), uv.Y()), (duv.X(), duv.Y())
            paso = signo * w * d[afuera]
            hasta = q[adentro]
            if abs(paso) < 1e-14 or abs(hasta - desde) < 1e-14:
                continue
            if llana:
                if adentro == 1:
                    sup.D1(q[0], desde, p, du, dv)
                else:
                    sup.D1(desde, q[1], p, du, dv)
                borde.extend(p.Coord())
                borde.extend((dv if adentro == 1 else du).Coord())
                borde.extend(du.Crossed(dv).Coord())
                borde.extend((hasta - desde, paso))
                continue
            if nudos.size:
                entre = nudos[(nudos > min(desde, hasta)) & (nudos < max(desde, hasta))]
            else:
                entre = nudos
            if entre.size:
                ss, sw = _gauss(np.concatenate([[desde], entre if hasta > desde else entre[::-1], [hasta]]), regla)
                interior = zip(ss.tolist(), sw.tolist(), strict=True)
            else:                           # un solo tramo: sin NumPy, que acá pesa más que la cuenta
                medio, semi = (hasta + desde) / 2, (hasta - desde) / 2
                interior = [(medio + semi * x, semi * w) for x, w in pares]
            for s, ps in interior:
                if adentro == 1:
                    sup.D1(q[0], s, p, du, dv)
                else:
                    sup.D1(s, q[1], p, du, dv)
                puntos.extend(p.Coord())
                normales.extend(du.Crossed(dv).Coord())
                pesos.append(paso * ps)
    if llana:
        b = np.frombuffer(borde).reshape(-1, 11)
        x, w = _GAUSS_RECTO
        s = np.outer(b[:, 9], (x + 1) / 2)                  # distancia desde `desde` de cada punto interior
        pesos = (np.outer(b[:, 9] * b[:, 10], w / 2)).ravel()
        puntos = (b[:, None, :3] + s[:, :, None] * b[:, None, 3:6]).ravel()
        normales = np.repeat(b[:, 6:9], len(x), axis=0).ravel()
    else:
        puntos, normales, pesos = (np.frombuffer(a) for a in (puntos, normales, pesos))
    if not pesos.size:
        return None
    normales = normales.reshape(-1, 3) * pesos[:, None]
    areas = np.linalg.norm(normales, axis=1) * np.sign(pesos)
    return puntos.reshape(-1, 3), -normales if invertida else normales, areas


class Medida:
    """Lo que se usa de un `GProp_GProps`: masa (con signo), centro de masa e inercia."""

    def __init__(self, masa, centro, segundos):
        """`segundos`: ∫ (x − centro)(x − centro)ᵀ sobre la pieza. Seis masas puntuales en sus ejes principales tienen
        esos mismos momentos, así OpenCascade arma el tensor y los ejes como siempre."""
        self._masa = masa
        self._props = GProp_PGProps()
        momentos, ejes = np.linalg.eigh(segundos * math.copysign(1.0, masa))
        for momento, eje in zip(momentos, ejes.T, strict=True):
            brazo = math.sqrt(max(0.0, 3 * momento / abs(masa)))
            for lado in (-brazo, brazo):
                self._props.AddPoint(gp_Pnt(*map(float, centro + lado * eje)), abs(masa) / 6)

    def Mass(self):
        return self._masa

    def CentreOfMass(self):
        return self._props.CentreOfMass()

    def MatrixOfInertia(self):
        return self._props.MatrixOfInertia()

    def PrincipalProperties(self):
        return self._props.PrincipalProperties()


def medir(forma):
    """(`Medida` del volumen, `Medida` del área) de `forma`, con una sola pasada por sus caras; None en la que no salga
    (sin sólidos, sin masa) y en las dos si alguna cara no se puede integrar así."""
    try:
        partes = []
        for f in _explorar(forma, TopAbs_FACE):
            if f.Orientation() not in (TopAbs_FORWARD, TopAbs_REVERSED):
                continue
            parte = _puntos_de_cara(TopoDS.Face(f))
            if parte is None:
                return None, None
            partes.append(parte)
        x, vector, area = (np.concatenate(c) for c in zip(*partes, strict=True))
        ref = (x.min(0) + x.max(0)) / 2     # cerca de la pieza, para no perder cifras
        x = x - ref
        solido = next(_explorar(forma, TopAbs_SOLID), None) is not None
        # volumen, por el teorema de la divergencia: ∫g dV = ∮g (x·n) dS / (3 + grado de g)
        volumen = _medida(x, np.einsum("ij,ij->i", x, vector), (3, 4, 5), ref) if solido else None
        return volumen, _medida(x, area, (1, 1, 1), ref)
    except Exception:  # noqa: BLE001 — Standard_Failure de OCP: queda la integración de OpenCascade
        return None, None


def _medida(x, peso, divisores, ref):
    d0, d1, d2 = divisores
    masa = float(peso.sum()) / d0
    if not abs(masa) > 1e-9:
        return None
    centro = (x * peso[:, None]).sum(0) / d1 / masa
    segundos = (x * peso[:, None]).T @ x / d2 - masa * np.outer(centro, centro)
    return Medida(masa, centro + ref, segundos)
