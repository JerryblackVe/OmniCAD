"""Pared delgada armada como UNA cara plana cortando el plano con las curvas desfasadas: sirve cuando el espesor pasa el
radio de la curva y el desfase se cruza consigo mismo, en cadenas abiertas (B-2267) y en contornos cerrados (B-2566).

La regla es la de Extrusión delgada de Fusion 360 (medida en S, gancho y U, ±0,01 %): la pared es todo lo que barre el
tramo normal a la curva. Se cortan el plano con las curvas desfasadas exactas y las dos tapas, y quedan los pedazos que
ese tramo barre."""
import numpy as np
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Splitter
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                BRepBuilderAPI_MakeWire)
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools_WireExplorer
from OCP.collections import List_TopoDS_Shape
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.Geom import Geom_Circle, Geom_Line, Geom_OffsetCurve
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line
from OCP.GeomAdaptor import GeomAdaptor_Curve
from OCP.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
from OCP.ShapeFix import ShapeFix_Shape
from OCP.TopAbs import TopAbs_FORWARD, TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Iterator

from . import geometria as geo

MUY_CERRADA = "⚠ La curva es muy cerrada: bajá el espesor."
_MUESTRAS = 4000        # por arista
_PASO = 1e-3            # mm a cada lado de un borde para comprobar de qué lado queda la pared
_PARTES = (8, 13, 5, 11, 3, 21)     # tramos por arista de un contorno cerrado; si un corte falla, se prueba con otra cantidad
_TAPA = 0.25            # parte de una tapa que la pared puede pisar (Fusion: hace hasta 0,1 y rechaza desde 0,42)


def _muestrear(alambre):
    """[(arista, signo del recorrido, parámetros, puntos, tangentes unitarias)] en el orden del alambre."""
    salida, explorador = [], BRepTools_WireExplorer(alambre)
    while explorador.More():
        arista = explorador.Current()
        signo = -1.0 if arista.Orientation() == TopAbs_REVERSED else 1.0
        curva = BRepAdaptor_Curve(arista)
        us = np.linspace(curva.FirstParameter(), curva.LastParameter(), _MUESTRAS)[::int(signo)]
        puntos, tangentes = [], []
        for u in us:
            p, v = gp_Pnt(), gp_Vec()
            curva.D1(float(u), p, v)
            puntos.append(p.Coord())
            tangentes.append(v.Coord())
        tangentes = signo * np.array(tangentes)
        largos = np.linalg.norm(tangentes, axis=1)
        if largos.min() < 1e-9:
            return None
        salida.append((arista, signo, us, np.array(puntos), tangentes / largos[:, None]))
        explorador.Next()
    return salida


def _barrido(p, t, nl, q, izquierda, derecha):
    """¿El tramo normal de algún punto de la curva pasa por `q`? (todo en 2D)."""
    d = q - p
    g = (d * t).sum(1)
    i = np.nonzero((g[:-1] >= 0) != (g[1:] >= 0))[0]
    if not len(i):
        return False
    f = g[i] / (g[i] - g[i + 1])
    u = (1 - f) * (d[i] * nl[i]).sum(1) + f * (d[i + 1] * nl[i + 1]).sum(1)
    return bool(((u > -derecha) & (u < izquierda)).any())


def _desfasada(curva, desfase, n):
    """La curva corrida `desfase` mm (como `Geom_OffsetCurve`), con rectas y círculos como tales: corridas como curva
    «desfasada», los bordes encimados (una recta que cae sobre otra) cerraban el programa al cortar el plano. None si
    el círculo queda en un punto."""
    dato = GeomAdaptor_Curve(curva)
    if dato.GetType() == GeomAbs_Line:
        recta = dato.Line()
        lado = recta.Direction().Crossed(n)
        return Geom_Line(recta.Translated(gp_Vec(lado).Multiplied(desfase)))
    if dato.GetType() == GeomAbs_Circle:
        circulo = dato.Circle()
        radio = circulo.Radius() + desfase * (1 if circulo.Axis().Direction().Dot(n) > 0 else -1)
        if abs(radio) < 1e-6:
            return None
        ejes = circulo.Position()
        if radio < 0:           # pasó el centro: el mismo círculo, medio giro después
            ejes.SetXDirection(ejes.XDirection().Reversed())
        return Geom_Circle(ejes, abs(radio))
    return Geom_OffsetCurve(curva, desfase, n)


def _tramos_de_desfase(arista, signo, us, t, largo, d):
    """Aristas del desfase de `arista` a `d` mm (positivo = izquierda del recorrido), cortadas en sus retrocesos (radio =
    d) y cada 90° de giro: ningún tramo se cruza consigo mismo y el corte del plano encuentra los cruces entre tramos."""
    giro = np.arctan2(t[:-1, 0] * t[1:, 1] - t[:-1, 1] * t[1:, 0], (t[:-1] * t[1:]).sum(1))
    avanza = 1 - d * giro / np.maximum(largo, 1e-12)
    cortes = {0, len(us) - 1} | set(np.nonzero((avanza[:-1] >= 0) != (avanza[1:] >= 0))[0] + 1)
    cortes |= set(np.nonzero(np.diff(np.floor(np.cumsum(np.abs(giro)) / (np.pi / 2))))[0] + 1)
    for i in np.nonzero(np.abs(giro) > 0.05)[0]:      # horquilla: en su propio tramo, o el kernel integra mal el volumen
        cortes |= {max(i - 1, 0), i, i + 1, min(i + 2, len(us) - 1)}
    cortes = sorted(cortes)
    curva = BRep_Tool.Curve_s(arista, 0.0, 1.0)
    return curva, [(min(us[i], us[j]), max(us[i], us[j])) for i, j in zip(cortes, cortes[1:], strict=False)], -signo * d


def _sin_sueltas(cara):
    """La cara sin los restos «internos» que deja el corte donde un desfase toca a otro: el prisma salía inválido."""
    limpia, constructor = cara.EmptyCopied(), BRep_Builder()
    for alambre in _hijos(cara):
        if any(a.Orientation() in (TopAbs_FORWARD, TopAbs_REVERSED) for a in _hijos(alambre)):
            constructor.Add(limpia, alambre)
    return TopoDS.Face(limpia)


def _hijos(forma):
    it = TopoDS_Iterator(forma)
    while it.More():
        yield it.Value()
        it.Next()


def cara_de_pared(alambre, normal, izquierda, derecha, *, tapas=True):
    """Cara plana de la pared de `alambre` (cadena abierta en un plano perpendicular a `normal`), `izquierda` y `derecha`
    mm a cada lado del recorrido mirando desde `normal`. Lanza `MUY_CERRADA` si la pared se come una tapa o no queda en
    una pieza, o si la cadena tiene quiebres o no es plana. tapas=False: la cadena es un tramo de un contorno cerrado."""
    try:
        return _armar(alambre, normal, izquierda, derecha, tapas)
    except geo.ErrorGeometria:
        raise
    except Exception as e:  # noqa: BLE001 — camino de rescate: el usuario ve el aviso, no el error interno
        raise geo.ErrorGeometria(MUY_CERRADA) from e


def _armar(alambre, normal, izquierda, derecha, tapas):
    fallo = geo.ErrorGeometria(MUY_CERRADA)
    aristas = _muestrear(alambre)
    if not aristas:
        raise fallo
    n = np.asarray(normal, float) / np.linalg.norm(normal)
    origen = aristas[0][3][0]
    x = np.cross(n, (1.0, 0, 0) if abs(n[0]) < 0.9 else (0, 1.0, 0))
    x /= np.linalg.norm(x)
    base = np.array((x, np.cross(n, x)))
    p3 = np.vstack([a[3] for a in aristas])
    t3 = np.vstack([a[4] for a in aristas])
    quiebre = any((a[4][-1] @ b[4][0]) < 1 - 1e-6 for a, b in zip(aristas, aristas[1:], strict=False))
    if quiebre or np.abs((p3 - origen) @ n).max() > 1e-6 or np.abs(t3 @ n).max() > 1e-6:
        raise fallo
    p, t = (p3 - origen) @ base.T, t3 @ base.T
    nl = np.c_[-t[:, 1], t[:, 0]]

    def barrido(q):
        return _barrido(p, t, nl, q, izquierda, derecha)

    for i, afuera in ((0, -1), (-1, 1)) if tapas else ():
        tapa = [p[i] + afuera * _PASO * t[i] + u * nl[i] for u in np.linspace(-derecha, izquierda, 101)[1:-1]]
        if np.mean([barrido(q) for q in tapa]) > _TAPA:
            raise fallo

    def punto(q):
        return gp_Pnt(*(origen + q @ base))

    bordes, lejos = [], []
    for i in (0, -1):
        a, b = p[i] - derecha * nl[i], p[i] + izquierda * nl[i]
        bordes.append(BRepBuilderAPI_MakeEdge(punto(a), punto(b)).Edge())
    for arista, signo, us, puntos, tangentes in aristas:
        pa, ta = (puntos - origen) @ base.T, tangentes @ base.T
        largo = np.linalg.norm(np.diff(pa, axis=0), axis=1)
        for d in (izquierda, -derecha):
            if not d:
                bordes.append(arista)
                continue
            curva, tramos, desfase = _tramos_de_desfase(arista, signo, us, ta, largo, d)
            corrida = _desfasada(curva, float(desfase), gp_Dir(*n))
            if corrida is not None:
                bordes += [BRepBuilderAPI_MakeEdge(corrida, float(a), float(b)).Edge() for a, b in tramos if b - a > 1e-9]
            lejos.append(pa + d * np.c_[-ta[:, 1], ta[:, 0]])
    todo = np.vstack(lejos + [p])
    lo, hi = todo.min(0) - 1, todo.max(0) + 1
    plano = gp_Pln(gp_Ax3(gp_Pnt(*origen), gp_Dir(*n), gp_Dir(*base[0])))
    hoja = BRepBuilderAPI_MakeFace(plano, float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1])).Face()
    argumentos, cortadores = List_TopoDS_Shape(), List_TopoDS_Shape()
    argumentos.Append(hoja)
    for e in bordes:
        cortadores.Append(e)
    corte = BRepAlgoAPI_Splitter()
    corte.SetArguments(argumentos)
    corte.SetTools(cortadores)
    corte.SetFuzzyValue(1e-4)                # sin aristas de micras en los cruces: el prisma salía inválido
    corte.Build()
    if not corte.IsDone():
        raise fallo
    elegidas = [c for c in geo.caras(corte.Shape())
                if (q := _punto_adentro(c)) is not None and barrido((q - origen) @ base.T)]
    if not elegidas:
        raise fallo
    if not tapas:       # tramo de un contorno cerrado: los pedazos se funden con los de los otros tramos
        return geo.compuesto(elegidas)
    cara = geo.caras(geo.unificar_caras(geo.compuesto(elegidas)) if len(elegidas) > 1 else elegidas[0])
    if len(cara) != 1:
        raise fallo
    cara = _sin_sueltas(cara[0])
    if not geo.es_valida(cara):
        raise fallo
    for e in geo._aristas_unicas(cara):    # cada borde tiene la pared de un lado y no del otro
        curva = BRepAdaptor_Curve(e)
        if GCPnts_AbscissaPoint.Length_s(curva) < 10 * _PASO:     # astilla en un cruce: no hay dónde probar
            continue
        q, v = gp_Pnt(), gp_Vec()
        curva.D1((curva.FirstParameter() + curva.LastParameter()) / 2, q, v)
        v = base @ np.array(v.Coord())
        lado = np.array((-v[1], v[0])) / np.linalg.norm(v) * _PASO
        m = (np.array(q.Coord()) - origen) @ base.T
        if all(barrido(m + lado * k) == barrido(m - lado * k) for k in (1, 5)):     # 5: junto a un retroceso hay filos
            raise fallo
    return cara


def _punto_adentro(cara):
    """Centro del triángulo más grande de la malla de la cara: un punto bien adentro (None: una astilla sin malla)."""
    BRepMesh_IncrementalMesh(cara, 0.01)
    malla = BRep_Tool.Triangulation_s(cara, TopLoc_Location())
    if malla is None:
        return None
    p = np.array([malla.Node(i).Coord() for i in range(1, malla.NbNodes() + 1)])
    t = np.array([malla.Triangle(i).Get() for i in range(1, malla.NbTriangles() + 1)]) - 1
    i = np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1).argmax()
    return p[t[i]].mean(0)


def _tramos_del_contorno(alambre, partes):
    """Las aristas del contorno en orden, cada una partida en `partes` cadenas abiertas: [(alambre, (punto, tangente) al
    empezar, (punto, tangente) al terminar)] en el sentido del recorrido."""
    salida, explorador = [], BRepTools_WireExplorer(alambre)
    while explorador.More():
        arista = explorador.Current()
        explorador.Next()
        curva, a, b = BRep_Tool.Curve_s(arista, 0.0, 1.0), *BRep_Tool.Range_s(arista)
        al_reves = arista.Orientation() == TopAbs_REVERSED
        cortes = np.linspace(a, b, partes + 1).tolist()       # en tramos cortos el corte del plano falla menos
        tramos = []
        for u, v in zip(cortes, cortes[1:], strict=False):
            parte = BRepBuilderAPI_MakeEdge(curva, u, v).Edge()
            if al_reves:
                parte = TopoDS.Edge(parte.Reversed())
            extremos = []
            for x in (v, u) if al_reves else (u, v):
                p, d = gp_Pnt(), gp_Vec()
                curva.D1(x, p, d)
                d = np.array(d.Coord()) * (-1 if al_reves else 1)
                extremos.append((np.array(p.Coord()), d / np.linalg.norm(d)))
            tramos.append((BRepBuilderAPI_MakeWire(parte).Wire(), extremos[0], extremos[1]))
        salida += tramos[::-1] if al_reves else tramos
    return salida


def _zona(tramos, n, d):
    """Caras que barre el contorno hacia un lado: `d` mm (positivo = izquierda del recorrido), con esquinas vivas."""
    zonas = [cara_de_pared(w, n, max(d, 0.0), max(-d, 0.0), tapas=False) for w, _, _ in tramos]
    for (_, _, (p, t1)), (_, (_, t2), _) in zip(tramos, tramos[1:] + tramos[:1], strict=False):
        giro = float(np.cross(t1, t2) @ n)
        if t1 @ t2 > 1 - 1e-6 or giro * d > 0:                # suave o cóncava: las dos zonas ya se tocan o se pisan
            continue
        n1, n2 = np.cross(n, t1), np.cross(n, t2)
        puntos = [p, p + d * n1, p + d * n2]
        if 1 + n1 @ n2 > 0.02:                                # punta de hasta ~10 espesores; más aguda, en chaflán
            puntos.insert(2, p + d * (n1 + n2) / (1 + n1 @ n2))
        poligono = BRepBuilderAPI_MakePolygon()
        for q in puntos if giro < 0 else puntos[::-1]:        # antihorario, como las zonas: si no, no se funden
            poligono.Add(gp_Pnt(*q))
        poligono.Close()
        zonas.append(BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*p), gp_Dir(*n)), poligono.Wire()).Face())
    return zonas


def da_prisma(cara):
    """¿La cara sirve para hacer un sólido? Algunas pasan por válidas y dan un prisma roto."""
    n = geo.plano_de_cara(cara).normal
    copia = geo.transformar(cara, np.identity(4))                   # la copia movida es la que extruye Extruir
    return geo.es_valida(BRepPrimAPI_MakePrism(copia, gp_Vec(*map(float, n))).Shape())


def _banda(tramos, n, lados, cara):
    """La cara de la pared con el contorno cortado en `tramos`: lo barrido hacia cada lado, fuera o dentro de `cara`."""
    medias = []
    for d, operacion in lados:
        if not d:
            continue
        zona = geo.unir_todos(_zona(tramos, n, d))
        medias.append(geo.booleano(zona, cara, operacion))
        if operacion == "intersecar" and not geo.caras(geo.booleano(cara, zona, "cortar")):
            raise geo.ErrorGeometria(MUY_CERRADA)
    banda = medias[0] if len(medias) == 1 else geo.booleano(medias[0], medias[1], "unir")
    banda = geo.caras(geo.unificar_caras(banda))
    if len(banda) != 1:
        raise geo.ErrorGeometria(MUY_CERRADA)
    return banda


def banda_cerrada(alambre, normal, adentro, afuera):
    """Caras de la pared de un contorno cerrado y plano: `adentro` y `afuera` mm a cada lado, esquinas vivas. Lanza
    ErrorGeometria si hacia adentro no queda hueco o la pared no sale en una pieza."""
    fallo = geo.ErrorGeometria(MUY_CERRADA)
    n = np.asarray(normal, float) / np.linalg.norm(normal)
    cara = BRepBuilderAPI_MakeFace(alambre, True).Face()
    puntos = np.vstack([a[3][:-1] for a in _muestrear(alambre) or []])
    giro = float(np.cross(puntos, np.roll(puntos, -1, axis=0)).sum(0) @ n)      # > 0: antihorario, afuera = derecha
    hacia_afuera = -1.0 if giro > 0 else 1.0
    ejes = np.linalg.svd(puntos - puntos.mean(0), full_matrices=False)[2][:2]
    if 2 * adentro >= np.ptp(puntos @ ejes.T, axis=0).min():     # no entra seguro; cortar el plano así tarda minutos
        raise fallo
    if max(adentro, afuera) > max(5.0, np.ptp(puntos @ ejes.T, axis=0).min() / 4):   # gruesa: tarda minutos y falla
        raise fallo
    lados = [(hacia_afuera * afuera, "cortar"), (-hacia_afuera * adentro, "intersecar")]
    largo = np.linalg.norm(np.diff(np.vstack([puntos, puntos[:1]]), axis=0), axis=1).sum()
    minima = 0.4 * largo * (adentro + afuera)       # menos área: el corte perdió pedazos (un disco lleno da 0,5)
    for partes in _PARTES:
        try:
            banda = _banda(_tramos_del_contorno(alambre, partes), n, lados, cara)
            arreglo = ShapeFix_Shape(_sin_sueltas(banda[0]))       # junto a los cruces queda alguna tolerancia corta
            arreglo.Perform()
            banda = geo.caras(arreglo.Shape())
            # por malla: la integral exacta de estas curvas erra hasta 20 %
            malla = geo._por_malla(banda[0], BRepGProp.SurfaceProperties_s, 0.01, False)
            if len(banda) == 1 and malla is not None and malla.Mass() >= minima and da_prisma(banda[0]):
                return banda
        except geo.ErrorGeometria:
            if partes == _PARTES[-1]:
                raise
    raise fallo
