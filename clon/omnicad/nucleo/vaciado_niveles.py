"""Vaciado hacia adentro de una placa con relieve, por niveles (B-2218, B-2219): cuando el espesor hace desaparecer
caras, el desfase del núcleo falla o deja la pieza casi maciza.

Vale para un apilado recto: todas las caras son horizontales o verticales respecto de la cara plana más grande. A la
altura z, el hueco es lo común de los cortes de la pieza que hay entre z − t y z + t, cada uno desfasado t hacia
adentro (`manifold3d`, que sí deja desaparecer regiones). Medido contra Fusion en 10 casos: 0,09 % o menos.

Pura: recibe formas OCC y devuelve una forma OCC, o None si la pieza no es de este tipo."""
import math

import manifold3d as m3
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
    BRepBuilderAPI_Transform,
)
from OCP.BRepGProp import BRepGProp_Face
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.GC import GC_MakeArcOfCircle
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.GeomAbs import GeomAbs_Plane
from OCP.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopAbs import TopAbs_EDGE, TopAbs_REVERSED, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from . import geometria as geo

FLECHA = 0.003          # mm: lo que se aparta de una curva su polígono
TOPE_NIVELES = 40


def _normales(cara, n=5):
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    superficie = BRepGProp_Face(cara)
    for i in range(n):
        for j in range(n):
            p, m = gp_Pnt(), gp_Vec()
            superficie.Normal(u0 + (u1 - u0) * (i + 0.5) / n, v0 + (v1 - v0) * (j + 0.5) / n, p, m)
            if m.Magnitude() > 1e-9:
                yield p, np.array([m.X(), m.Y(), m.Z()]) / m.Magnitude()


def _contornos(cara):
    """Los alambres de una cara plana horizontal, como polígonos (x, y)."""
    explorador = TopExp_Explorer(cara, TopAbs_WIRE)
    while explorador.More():
        recorrido = BRepTools_WireExplorer(TopoDS.Wire(explorador.Current()), cara)
        puntos = []
        while recorrido.More():
            trozo = GCPnts_QuasiUniformDeflection(BRepAdaptor_Curve(recorrido.Current()), FLECHA)
            tramo = [trozo.Value(i) for i in range(1, trozo.NbPoints() + 1)]
            if recorrido.Orientation() == TopAbs_REVERSED:
                tramo.reverse()
            puntos += [(p.X(), p.Y()) for p in tramo[:-1]]
            recorrido.Next()
        if len(puntos) > 2:
            yield puntos
        explorador.Next()


def _region(caras):
    contornos = [c for cara in caras for c in _contornos(cara)]
    return m3.CrossSection(contornos, m3.FillRule.EvenOdd) if contornos else m3.CrossSection()


def _misma(a, b):
    """Dos regiones que solo difieren en lo que yerran sus polígonos: la diferencia desaparece al achicarla."""
    if a.is_empty() or b.is_empty():
        return False
    return all(d.offset(-2 * FLECHA, m3.JoinType.Miter, 20.0, 0).is_empty() for d in (a - b, b - a))


def _circulo(a, b, c):
    """(centro, radio) del círculo por tres puntos; None si están casi en línea."""
    ab, ac = b - a, c - a
    d = 2 * (ab[0] * ac[1] - ab[1] * ac[0])
    if abs(d) < 1e-9:
        return None
    centro = a + np.array([ac[1] * (ab @ ab) - ab[1] * (ac @ ac), ab[0] * (ac @ ac) - ac[0] * (ab @ ab)]) / d
    radio = float(np.linalg.norm(a - centro))
    return (centro, radio) if radio < 1e4 else None


def _arco_hasta(puntos, i):
    """El último punto que sigue, con `puntos[i:]`, un mismo arco (vértices y medios de lado a 0,006 mm)."""
    ultimo = i
    j = i + 3
    while j < len(puntos):
        hallado = _circulo(puntos[i], puntos[(i + j) // 2], puntos[j])
        if hallado is None:
            break
        centro, radio = hallado
        tramo = puntos[i:j + 1]
        medidos = np.concatenate([tramo, (tramo[1:] + tramo[:-1]) / 2])
        if np.abs(np.linalg.norm(medidos - centro, axis=1) - radio).max() > 2 * FLECHA:
            break
        ultimo, j = j, j + 1
    return ultimo


def _alambre(puntos, z):
    """El polígono cerrado como alambre a la altura `z`, con los tramos en círculo hechos arcos."""
    puntos = np.asarray(puntos, float)
    antes, despues = puntos - np.roll(puntos, 1, axis=0), np.roll(puntos, -1, axis=0) - puntos
    giro = np.abs(np.arctan2(antes[:, 0] * despues[:, 1] - antes[:, 1] * despues[:, 0], (antes * despues).sum(axis=1)))
    puntos = np.roll(puntos, -int(giro.argmax()), axis=0)      # arranca en la esquina más viva: no parte un arco
    puntos = np.concatenate([puntos, puntos[:1]])

    def p(i):
        return gp_Pnt(float(puntos[i][0]), float(puntos[i][1]), z)

    alambre, i = BRepBuilderAPI_MakeWire(), 0
    while i < len(puntos) - 1:
        j = _arco_hasta(puntos[:i + len(puntos) // 2 + 1], i)    # de a medio contorno: un círculo entero son dos arcos
        if j > i:
            alambre.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p(i), p((i + j) // 2), p(j)).Value()).Edge())
        else:
            j = i + 1
            alambre.Add(BRepBuilderAPI_MakeEdge(p(i), p(j)).Edge())
        i = j
    return alambre.Wire()


def _prismas(region, a, b):
    for isla in region.decompose():
        contornos = isla.to_polygons()
        if not contornos:
            continue
        areas = [float((c[:, 0] * np.roll(c[:, 1], -1) - np.roll(c[:, 0], -1) * c[:, 1]).sum()) for c in contornos]
        fuera = int(np.argmax(areas))       # antihorario y el de mayor área; los agujeros, horarios
        cara = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0, 0, a), gp_Dir(0, 0, 1)), _alambre(contornos[fuera], a), True)
        for k, contorno in enumerate(contornos):
            if k != fuera:
                cara.Add(_alambre(contorno, a))
        yield BRepPrimAPI_MakePrism(cara.Face(), gp_Vec(0, 0, b - a)).Shape()


def _aristas_de(cara):
    explorador = TopExp_Explorer(cara, TopAbs_EDGE)
    while explorador.More():
        yield explorador.Current()
        explorador.Next()


def _resalte(local, quitadas):
    """El resalte que se quita entero, curvo o no, parado sobre el primer o el último nivel que queda (la cadena tangente
    del mango de `padel`): (la pieza sin él, -1 abajo o 1 arriba, la boca que deja). None si no lo es: lo que queda y lo
    toca tiene que ser plano en ese nivel (una pared que sigue hacia el resalte tiene que seguir en pie). La boca no se
    achica: sus paredes se quitan y el hueco sigue derecho, como Fusion."""
    quedan = [c for c in geo.caras(local) if not any(c.IsSame(q) for q in quitadas)]
    if not quitadas or not quedan:
        return None
    cajas = [geo.caja_envolvente(c) for c in quedan]
    fuera = [geo.caja_envolvente(c) for c in quitadas]
    (x0, y0, z0), (x1, y1, z1) = geo.caja_envolvente(local)
    bordes = [a for q in quitadas for a in _aristas_de(q)]
    pie = [caja for c, caja in zip(quedan, cajas, strict=True)
           if any(a.IsSame(b) for a in _aristas_de(c) for b in bordes)]
    for fin, z in ((1, round(max(c[1][2] for c in cajas), 5)), (-1, round(min(c[0][2] for c in cajas), 5))):
        sale = max(c[1][2] for c in fuera) - z if fin > 0 else z - min(c[0][2] for c in fuera)
        entero = all((c[0][2] >= z - 1e-4) if fin > 0 else (c[1][2] <= z + 1e-4) for c in fuera)
        if not entero or sale < 1e-3 or any(max(abs(c[0][2] - z), abs(c[1][2] - z)) > 1e-4 for c in pie):
            continue
        desde, hasta = (z0 - 1, z) if fin > 0 else (z, z1 + 1)
        base = geo.booleano(local, geo.caja(x1 - x0 + 2, y1 - y0 + 2, hasta - desde, origen=(x0 - 1, y0 - 1, desde)),
                            "intersecar")
        plano = gp_Pln(gp_Pnt(0, 0, z + fin * 1e-3), gp_Dir(0, 0, 1))
        hoja = BRepBuilderAPI_MakeFace(plano, x0 - 1, x1 + 1, y0 - 1, y1 + 1).Face()
        return base, fin, _region(geo.caras(BRepAlgoAPI_Common(local, hoja).Shape()))
    return None


def vaciar(forma, quitadas, ti, solo_si_desaparece=False):
    """`forma` vaciada `ti` hacia adentro con esquinas vivas, quitando `quitadas` (caras horizontales de los extremos, o
    un resalte entero: `_resalte`).
    None si no es un apilado recto de un solo sólido. False si, con `solo_si_desaparece`, el desfase no le saca contornos
    a ningún corte y no se intentó (ahí el núcleo puede solo, y con las curvas exactas)."""
    if len(geo.solidos(forma)) != 1:
        return None
    planas = [c for c in geo.caras(forma) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Plane]
    if not planas:
        return None
    eje = next(_normales(max(planas, key=geo.area), 1))[1]
    ida = gp_Trsf()
    ida.SetTransformation(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(*map(float, eje))))       # del mundo al marco del eje
    mover = BRepBuilderAPI_Transform(forma, ida, True)
    local = mover.Shape()
    movidas = [TopoDS.Face(mover.ModifiedShape(c)) for c in quitadas]
    fin, boca = 0, None
    if (resalte := _resalte(local, movidas)) is not None:
        (local, fin, boca), movidas = resalte, []
        forma = BRepBuilderAPI_Transform(local, ida.Inverted(), True).Shape()

    niveles, tapas = [], []
    for cara in geo.caras(local):
        normales = list(_normales(cara))
        verticales = [abs(n[2]) for _p, n in normales]
        if not normales or max(verticales) < 1e-6:
            continue
        if min(verticales) < 1 - 1e-9:
            return None                     # inclinada o curva: no es un apilado recto
        z = normales[0][0].Z()
        niveles.append(z)
        tapas.append((z, 1 if normales[0][1][2] > 0 else -1, cara))
    zs = []
    for z in sorted(niveles):
        if not zs or z - zs[-1] > 1e-6:
            zs.append(z)
    if not 2 <= len(zs) <= TOPE_NIVELES:
        return None

    abajo, arriba = [], []
    for movida in movidas:
        dato = next(((z, s) for z, s, c in tapas if c.IsSame(movida)), None)
        if dato and dato[1] < 0 and abs(dato[0] - zs[0]) < 1e-6:
            abajo.append(movida)
        elif dato and dato[1] > 0 and abs(dato[0] - zs[-1]) < 1e-6:
            arriba.append(movida)
        else:
            return None                     # una pared o un escalón quitado: no entra en este camino

    (x0, y0, _z0), (x1, y1, _z1) = geo.caja_envolvente(local)
    cortes = []
    for a, b in zip(zs, zs[1:], strict=False):
        plano = gp_Pln(gp_Pnt(0, 0, (a + b) / 2), gp_Dir(0, 0, 1))
        hoja = BRepBuilderAPI_MakeFace(plano, x0 - 1, x1 + 1, y0 - 1, y1 + 1).Face()
        cortes.append(_region(geo.caras(BRepAlgoAPI_Common(local, hoja).Shape())))
    volumen = sum(c.area() * (b - a) for c, a, b in zip(cortes, zs, zs[1:], strict=False))
    if abs(volumen - geo.volumen_exacto(local)) > 2e-3 * volumen:
        return None                         # los cortes no explican la pieza

    def desfasar(region):
        return region.offset(-ti, m3.JoinType.Miter, 20.0, 0).simplify(FLECHA)      # esquinas vivas hasta muy cerradas

    def piezas(region):
        return region.num_contour(), len(region.decompose())

    if solo_si_desaparece and all(piezas(desfasar(c)) == piezas(c) for c in cortes):
        return False

    capas = [(zs[0] - 2 * ti, zs[0], boca if fin < 0 else desfasar(_region(abajo)))]
    capas += [(a, b, desfasar(c)) for c, a, b in zip(cortes, zs, zs[1:], strict=False)]
    capas.append((zs[-1], zs[-1] + 2 * ti, boca if fin > 0 else desfasar(_region(arriba))))

    marcas = sorted({min(max(z + d, zs[0]), zs[-1]) for z in zs for d in (-ti, 0.0, ti)})
    tramos = []                             # [desde, hasta, capas que mira]
    for a, b in zip(marcas, marcas[1:], strict=False):
        if b - a < 1e-6:
            continue
        medio = (a + b) / 2
        mira = tuple(k for k, (lo, hi, _r) in enumerate(capas) if lo < medio + ti - 1e-9 and hi > medio - ti + 1e-9)
        if tramos and tramos[-1][2] == mira and math.isclose(tramos[-1][1], a, abs_tol=1e-6):
            tramos[-1][1] = b
        else:
            tramos.append([a, b, mira])

    trozos = []                             # [desde, hasta, región, cuántas capas la formaron]
    for a, b, mira in tramos:
        comun = capas[mira[0]][2]
        for k in mira[1:]:
            comun = comun ^ capas[k][2]
        # B-2411: la boca y el corte son el mismo contorno muestreado distinto; dos prismas casi iguales dejaban
        # escalones de micrones que el mallador no podía triangular. Se levanta uno solo, con la región de menos cruces.
        if trozos and math.isclose(trozos[-1][1], a, abs_tol=1e-6) and _misma(trozos[-1][2], comun):
            trozos[-1][1] = b
            if len(mira) < trozos[-1][3]:
                trozos[-1][2:] = comun, len(mira)
        else:
            trozos.append([a, b, comun, len(mira)])

    huecos = []
    for a, b, comun, _n in trozos:
        if comun.is_empty():
            continue
        if (abajo or fin < 0) and a - zs[0] < 1e-6:     # la boca se atraviesa: sin caras pegadas en el corte
            a -= ti
        if (arriba or fin > 0) and zs[-1] - b < 1e-6:
            b += ti
        huecos += _prismas(comun, a, b)
    if not huecos:
        return None
    hueco = geo.unir_todos(huecos)          # apilados se tocan: el corte los quiere como un solo cuerpo
    vuelta = BRepBuilderAPI_Transform(hueco, ida.Inverted(), True).Shape()
    return geo.booleano(forma, vuelta, "cortar")
