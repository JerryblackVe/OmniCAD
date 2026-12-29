# -*- coding: utf-8 -*-
"""
Cuerpos de superficie: la pestaña SUPERFICIE de Fusion 360 (Design > Surface).

Un cuerpo de superficie es una cara o un cascarón ABIERTO (sin volumen). Se crean desde aristas o
alambres (extruir, revolver, barrer, solevar, parche, reglada), se modifican (recortar, destrimar,
extender, empalme/chaflán, invertir normal) y se convierten en sólidos (coser, engrosar).

Entradas de "aristas": `TopoDS_Edge`, `TopoDS_Wire`, una cara (se usan sus contornos), un compuesto
de aristas, o una lista de cualquiera de esas cosas. Las aristas sueltas que se tocan en los extremos
se encadenan solas en alambres.
"""
import functools
import math

import numpy as np


def _iniciar_opencascade():
    global Array1_double, Array1_gp_Pnt, BRepAdaptor_CompCurve, BRepAdaptor_Curve, BRepAdaptor_Curve2d
    global BRepAdaptor_Surface, BRepAlgoAPI_Splitter, BRepBuilderAPI_Copy, BRepBuilderAPI_MakeEdge
    global BRepBuilderAPI_FindPlane, BRepBuilderAPI_GTransform, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid
    global BRepBuilderAPI_MakeVertex
    global BRepBuilderAPI_MakeWire, BRepBuilderAPI_RightCorner, BRepBuilderAPI_Sewing, BRepBuilderAPI_Transform
    global BRepExtrema_DistShapeShape
    global BRepClass_FaceClassifier, BRepFill, BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
    global BRepLib, BRepOffsetAPI_MakeDraft
    global BRepOffsetAPI_MakeFilling, BRepOffsetAPI_MakeOffsetShape, BRepOffsetAPI_MakePipeShell
    global BRepOffsetAPI_ThruSections, BRepOffset_MakeOffset, BRepOffset_Skin, BRepPrimAPI_MakePrism
    global BRepPrimAPI_MakeRevol, BRepTools, BRep_Tool, GCPnts_AbscissaPoint, GeomAPI_PointsToBSpline
    global GCPnts_UniformAbscissa, GeomAPI_ProjectPointOnSurf, Law_Linear
    global GeomAbs_Arc, GeomAbs_BezierSurface, GeomAbs_BSplineSurface, GeomAbs_C0, GeomAbs_C1, GeomAbs_C2, GeomAbs_Cylinder, GeomAbs_G1, GeomAbs_Intersection, GeomAbs_SurfaceOfExtrusion
    global GeomAbs_Line, GeomAbs_Plane, IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher
    global GC_MakeCircle, List_TopoDS_Shape, ShapeAnalysis_Surface, ShapeFix_Edge, ShapeFix_Face, TopAbs_COMPOUND, TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD
    global TopAbs_IN, TopAbs_ON, TopAbs_REVERSED, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX, TopAbs_WIRE, TopExp
    global BOPAlgo_Builder, TopLoc_Location, TopoDS, TopoDS_Face
    global TopoDS_Iterator, TopoDS_Shape, TopoDS_Vertex, _CAST, _CONTINUIDAD, gp_Ax1, gp_Ax2, gp_Dir, gp_Pln
    global gp_GTrsf, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec
    from OCP.BOPAlgo import BOPAlgo_Builder
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    from OCP.BRepAdaptor import BRepAdaptor_CompCurve, BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Splitter
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_Copy, BRepBuilderAPI_FindPlane, BRepBuilderAPI_GTransform,
                                    BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid,
                                    BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire, BRepBuilderAPI_RightCorner,
                                    BRepBuilderAPI_Sewing, BRepBuilderAPI_Transform)
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepFill import BRepFill
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
    from OCP.BRepLib import BRepLib
    from OCP.BRepOffset import BRepOffset_MakeOffset, BRepOffset_Skin
    from OCP.BRepOffsetAPI import (BRepOffsetAPI_MakeDraft, BRepOffsetAPI_MakeFilling, BRepOffsetAPI_MakeOffsetShape,
                                   BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_ThruSections)
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
    from OCP.BRepTools import BRepTools
    from OCP.GC import GC_MakeCircle
    from OCP.GCPnts import GCPnts_AbscissaPoint, GCPnts_UniformAbscissa
    from OCP.GeomAbs import (GeomAbs_Arc, GeomAbs_BezierSurface, GeomAbs_BSplineSurface, GeomAbs_C0, GeomAbs_C1,
                             GeomAbs_C2, GeomAbs_Cylinder, GeomAbs_G1,
                             GeomAbs_Intersection, GeomAbs_Line, GeomAbs_Plane, GeomAbs_SurfaceOfExtrusion)
    from OCP.GeomAPI import GeomAPI_PointsToBSpline, GeomAPI_ProjectPointOnSurf
    from OCP.Law import Law_Linear
    from OCP.OCP.collections import (Array1_double, Array1_gp_Pnt, IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher,
                                     List_TopoDS_Shape)
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    from OCP.ShapeFix import ShapeFix_Edge, ShapeFix_Face
    from OCP.TopAbs import (TopAbs_COMPOUND, TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_IN, TopAbs_ON,
                            TopAbs_REVERSED, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX, TopAbs_WIRE)
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS, TopoDS_Face, TopoDS_Iterator, TopoDS_Shape, TopoDS_Vertex
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_GTrsf, gp_Pln, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec
    _CAST = {TopAbs_COMPOUND: TopoDS.Compound, TopAbs_SOLID: TopoDS.Solid, TopAbs_SHELL: TopoDS.Shell,
             TopAbs_FACE: TopoDS.Face, TopAbs_WIRE: TopoDS.Wire, TopAbs_EDGE: TopoDS.Edge, TopAbs_VERTEX: TopoDS.Vertex}
    # BRepFill recibe la continuidad como entero 0..2 (G0, G1, G2): el valor 2 es GeomAbs_C1, no GeomAbs_G2 (3),
    # que el kernel rechaza con «The continuity is not G0 G1 or G2» (SUP-1).
    _CONTINUIDAD = {"G0": GeomAbs_C0, "G1": GeomAbs_G1, "G2": GeomAbs_C1}


_iniciar_opencascade()

from . import geometria as geo

_TOL = 1e-6        # tolerancia de costura "exacta" (piezas que ya comparten aristas)
_TOL_EXTREMO = 1e-4  # mm: dos aristas se encadenan si sus extremos están a menos de esto
# Superficies que se evalúan fuera de los límites de la cara (infinitas o periódicas); el resto hay que prolongarlo.
_SUPERFICIES_SIN_LIMITE = {"Geom_Plane", "Geom_CylindricalSurface", "Geom_ConicalSurface", "Geom_SphericalSurface",
                           "Geom_ToroidalSurface"}



# ---------------------------------------------------------------- utilidades
def _tipado(forma):
    """Devuelve la forma con su clase concreta (TopoDS_Face, TopoDS_Shell…). Una forma nula es un error: el kernel a
    veces da IsDone y una forma nula (desfase de una caja de 10 mm de alto, 6 mm hacia adentro) y `ShapeType()` sobre
    ella tiraba la app entera (fallo de segmentación)."""
    if forma is None or forma.IsNull():
        raise geo.ErrorGeometria("No salió ninguna forma con estos valores.")
    return _CAST.get(forma.ShapeType(), lambda s: s)(forma)


def _simplificar(forma):
    """Un compuesto con un único hijo se reemplaza por ese hijo."""
    forma = _tipado(forma)
    if forma.ShapeType() == TopAbs_COMPOUND:
        hijos = []
        it = TopoDS_Iterator(forma)
        while it.More():
            hijos.append(it.Value())
            it.Next()
        if len(hijos) == 1:
            return _simplificar(hijos[0])
    return forma


def _juntar(formas):
    formas = [f for f in formas if f is not None]
    if not formas:
        raise geo.ErrorGeometria("La operación no produjo geometría.")
    return _tipado(formas[0]) if len(formas) == 1 else geo.compuesto(formas)


def _coser_caras(caras, tolerancia=_TOL):
    """Une caras en un cascarón (cara suelta si es una sola; compuesto si quedan separadas)."""
    caras = list(caras)
    if len(caras) == 1:
        return _tipado(caras[0])
    cos = BRepBuilderAPI_Sewing(tolerancia)
    for c in caras:
        cos.Add(c)
    cos.Perform()
    return _simplificar(cos.SewedShape())


def _formas(entrada):
    if isinstance(entrada, TopoDS_Shape):
        return [entrada]
    salida = []
    for x in entrada:
        salida.extend(_formas(x))
    return salida


def _pnt(p):
    return gp_Pnt(*map(float, p))


def _np(p):
    return np.array([p.X(), p.Y(), p.Z()], float)


def _unitario(v, que="La dirección"):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    if n < 1e-12:
        raise geo.ErrorGeometria(f"{que} no puede ser nula.")
    return v / n


def _extremos(arista):
    a, b = TopExp.FirstVertex_s(arista), TopExp.LastVertex_s(arista)
    return _np(BRep_Tool.Pnt_s(a)), _np(BRep_Tool.Pnt_s(b))


def alambres(entrada):
    """Convierte aristas/alambres/caras en una lista de alambres; las aristas sueltas que se tocan en
    los extremos se encadenan (Fusion lo llama "encadenar" — Chaining)."""
    salida, sueltas = [], []
    pila = _formas(entrada)
    while pila:
        s = pila.pop(0)
        t = s.ShapeType()
        if t == TopAbs_WIRE:
            salida.append(TopoDS.Wire(s))
        elif t == TopAbs_EDGE:
            sueltas.append(TopoDS.Edge(s))
        elif t == TopAbs_FACE:
            salida.extend(TopoDS.Wire(w) for w in geo._explorar(s, TopAbs_WIRE))
        elif t == TopAbs_COMPOUND:
            it = TopoDS_Iterator(s)
            while it.More():
                pila.append(it.Value())
                it.Next()
        else:
            raise geo.ErrorGeometria("Se esperaban aristas, alambres o caras.")
    # Agrupa las aristas sueltas por contacto de extremos (unión-búsqueda) y arma un alambre por grupo.
    padre = list(range(len(sueltas)))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    ext = [_extremos(e) for e in sueltas]
    for i in range(len(sueltas)):
        for j in range(i + 1, len(sueltas)):
            if min(np.linalg.norm(p - q) for p in ext[i] for q in ext[j]) < _TOL_EXTREMO:
                padre[raiz(i)] = raiz(j)
    grupos = {}
    for i, e in enumerate(sueltas):
        grupos.setdefault(raiz(i), []).append(e)
    for grupo in grupos.values():
        lista = List_TopoDS_Shape()
        for e in grupo:
            lista.Append(e)
        mw = BRepBuilderAPI_MakeWire()
        mw.Add(lista)
        if not mw.IsDone():
            raise geo.ErrorGeometria("No se pudo armar un alambre con las aristas.")
        salida.append(mw.Wire())
    if not salida:
        raise geo.ErrorGeometria("No hay aristas para operar.")
    return salida


def _alambre_unico(entrada, que):
    ws = alambres(entrada)
    if len(ws) != 1:
        raise geo.ErrorGeometria(f"{que}: una sola cadena (hay {len(ws)}).")
    return ws[0]


def _mapa_aristas(forma):
    m = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapesAndAncestors_s(forma, TopAbs_EDGE, TopAbs_FACE, m)
    return m


def _caras_de(mapa, arista):
    if not mapa.Contains(arista):
        return []
    return [TopoDS.Face(f) for f in geo.lista_occ(mapa.FindFromKey(arista))]


def _orientacion_en(cara, arista):
    """Orientación de la arista dentro de la cara (tomada como FORWARD)."""
    for e in geo._explorar(cara.Oriented(TopAbs_FORWARD), TopAbs_EDGE):
        if e.IsSame(arista):
            return e.Orientation()
    raise geo.ErrorGeometria("La arista no pertenece a la cara.")


def _cara_plana_grande(plano, tam):
    pln = gp_Pln(_pnt(plano.origen), gp_Dir(*map(float, plano.normal)))
    return BRepBuilderAPI_MakeFace(pln, -tam, tam, -tam, tam).Face()


def _tam_referencia(forma):
    cj = geo.caja_envolvente(forma)
    if cj is None:
        return 1e3
    (x0, y0, z0), (x1, y1, z1) = cj
    centro = np.array([(x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2])
    return 4.0 * (math.dist((x0, y0, z0), (x1, y1, z1)) + float(np.linalg.norm(centro))) + 100.0


# ---------------------------------------------------------------- crear
LADOS_EXTRUSION = ("un_lado", "dos_lados", "simetrica")


def _rango_sobre(caja, origen, n):
    """(mínimo, máximo) de la caja `((x0, y0, z0), (x1, y1, z1))` medida desde `origen` a lo largo de `n`."""
    (x0, y0, z0), (x1, y1, z1) = caja
    esquinas = np.array([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
    t = (esquinas - origen) @ n
    return float(t.min()), float(t.max())


def _altos(lados, distancia, distancia2, medida):
    """(alto hacia +n, alto hacia -n) de una extrusión por distancias. Un lado: el signo da el sentido."""
    if lados not in LADOS_EXTRUSION:
        raise geo.ErrorGeometria(f"Dirección de extrusión desconocida: {lados}")
    geo.exigir_longitud(distancia, "La distancia de extrusión")
    if lados == "un_lado":
        return (distancia, 0.0) if distancia > 0 else (0.0, -distancia)
    if lados == "dos_lados":
        geo.exigir_longitud(distancia2 if distancia2 is not None else 0.0, "La distancia del lado 2")
        return abs(distancia), abs(distancia2)
    if medida not in ("mitad", "total"):
        raise geo.ErrorGeometria(f"Medida simétrica desconocida: {medida}")
    h = abs(distancia) / 2 if medida == "total" else abs(distancia)
    return h, h


def _hacia_afuera(pieza, n):
    """SUP-23 (Fusion real): el tubo de un contorno cerrado tiene la normal hacia afuera. El lateral encierra área:
    por el teorema de la divergencia, ∑ (p − c)·normal dA medido a lo ancho de `n` es positivo si apunta afuera."""
    tris = np.concatenate([t for _, t in geo.teselar_por_cara(pieza)])
    relativos = tris.mean(axis=1) - tris.reshape(-1, 3).mean(axis=0)
    a_lo_ancho = relativos - np.outer(relativos @ n, n)
    areas = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    return pieza if float(np.sum(a_lo_ancho * areas)) >= 0 else _tipado(pieza.Reversed())


def _extruir_tramos(ws, n, arriba, abajo, conicidad, afuera=False):
    """Extrusión de los alambres `arriba` hacia +n y `abajo` hacia -n (superficies sin coser entre sí si no hay
    conicidad: un solo prisma que atraviesa la base). `afuera`: ver `_hacia_afuera`."""
    piezas = []
    for w in ws:
        if abs(conicidad) < 1e-9:
            if arriba == 0:       # solo hacia -n: se extruye hacia abajo (la normal de siempre con distancia negativa)
                piezas.append(BRepPrimAPI_MakePrism(w, gp_Vec(*map(float, -n * abajo))).Shape())
                continue
            base = geo.trasladar(w, -n * abajo) if abajo else w
            piezas.append(BRepPrimAPI_MakePrism(base, gp_Vec(*map(float, n * (arriba + abajo)))).Shape())
            continue
        caras = []
        cara = plano = None
        if BRep_Tool.IsClosed_s(w):
            mk = BRepBuilderAPI_MakeFace(w, True)
            if mk.IsDone():
                candidata = mk.Face()
                plano = geo.plano_de_cara(candidata)
                if plano is not None and 1e-9 < abs(float(plano.normal @ n)) < 1 - 1e-9:
                    cara = candidata
        for d, alto in ((n, arriba), (-n, abajo)):
            if alto <= 0:
                continue
            if cara is not None:
                # Inicio oblicuo: compartir los planos límite y el lateral con Extruir sólido.
                from .solidos_crear import _prisma
                forma = _prisma(cara, d, alto, conicidad)
                caras.extend(c for c in geo.caras(forma) if (p := geo.plano_de_cara(c)) is None
                             or abs(float(p.normal @ plano.normal)) < 1 - 1e-9)
                continue
            ang = math.radians(abs(conicidad))
            if conicidad < 0 and BRep_Tool.IsClosed_s(w):    # B-508: como el sólido, recorta en el vértice
                from .solidos_crear import _recorte_en_vertice
                mk = BRepBuilderAPI_MakeFace(w, True)
                if mk.IsDone() and (recortado := _recorte_en_vertice(mk.Face(), d, alto, conicidad)) is not None:
                    caras.extend(c for c in geo.caras(recortado) if (p := geo.plano_de_cara(c)) is None
                                 or abs(abs(float(p.normal @ geo.plano_de_cara(mk.Face()).normal)) - 1) > 1e-9)
                    continue
            try:
                dr = BRepOffsetAPI_MakeDraft(w, gp_Dir(*map(float, d)), ang)
                dr.SetDraft(conicidad < 0)   # "interno" = hacia adentro del contorno
                dr.Perform(alto / math.cos(ang))
                hecho = dr.IsDone()
            except Exception:  # noqa: BLE001 — OCC lanza gp_VectorWithNullMagnitude, sin texto, con algunas rectas
                hecho = False
            if hecho:
                caras.extend(geo.caras(dr.Shape()))
            elif (t := _direccion_recta(w)) is not None:
                caras.extend(geo.caras(_prisma_inclinado(w, t, d, alto, conicidad)))
            else:
                raise geo.ErrorGeometria("Conicidad imposible acá: probá con 0.")
        piezas.append(_coser_caras(caras))
    if afuera:
        piezas = [_hacia_afuera(p, n) if BRep_Tool.IsClosed_s(w) else p for p, w in zip(piezas, ws, strict=True)]
    return _simplificar(_juntar(piezas))


def extruir_superficie(aristas_o_alambre, direccion, distancia, *, simetrica=False, conicidad=0.0, lados=None,
                       distancia2=None, medida="total", desfase_inicio=0.0, hasta=None, hasta_desfase=0.0,
                       caja=None, afuera=False, hasta_modo="cara", hasta_dueno=None):
    """Extrusión de curvas en superficie [SFC-EXTRUDE]. Distancia negativa = sentido contrario.

    `lados`: "un_lado" (por defecto), "dos_lados" (`distancia` hacia +dirección y `distancia2` hacia -dirección) o
    "simetrica" (`medida` "total": la distancia es la longitud total; "mitad": es la de cada lado). `simetrica=True`
    equivale a lados="simetrica" con medida "total". `desfase_inicio`: la extrusión parte de las curvas movidas esa
    distancia según `direccion` (Start = Offset Plane / From Object).
    `conicidad` (grados, Taper Angle): positivo abre la superficie hacia afuera de un contorno cerrado,
    negativo la cierra; en una curva abierta, positivo inclina hacia la derecha del recorrido mirando
    desde `direccion`. La altura medida sobre `direccion` es siempre `distancia`.
    Extensión «A objeto» (Extent = To Object): `hasta` (superficie, `geo.Plano` o cuerpo) corta el lado 1, que va
    hasta el objeto movido `hasta_desfase`. «Todo» (Extent = All): `caja` = caja envolvente de los cuerpos.
    `hasta_modo` (Fusion «Extend Faces / Chain Faces»): «cara» solo la cara elegida, «extender» el plano de una
    cara plana (una cara curva queda como está), «cadena» la cara y las que comparten arista con ella en `hasta_dueno`
    (su cuerpo).
    `afuera=True`: un contorno cerrado da un tubo con la normal hacia afuera, como Fusion; `False`, el lado que da el
    sentido del recorrido (las recetas viejas)."""
    if abs(conicidad) > 89.0:
        raise geo.ErrorGeometria("Conicidad: entre -89° y 89°.")
    n = _unitario(direccion)
    lados = lados or ("simetrica" if simetrica else "un_lado")
    ws = alambres(aristas_o_alambre)
    if desfase_inicio:
        ws = [geo.trasladar(w, n * float(desfase_inicio)) for w in ws]
    if hasta is None and caja is None:
        return _extruir_tramos(ws, n, *_altos(lados, distancia, distancia2, medida), conicidad, afuera)
    if lados not in LADOS_EXTRUSION:
        raise geo.ErrorGeometria(f"Dirección de extrusión desconocida: {lados}")
    reunidas = _juntar(ws)
    origen = np.mean([_extremos(TopoDS.Edge(e))[0] for e in geo._explorar(reunidas, TopAbs_EDGE)], axis=0)
    if caja is not None:                                  # extensión «Todo»
        lo, hi = _rango_sobre(caja, origen, n)
        margen = 1.0 + 0.05 * (hi - lo)
        if lados == "un_lado":
            from .solidos_crear import lado_todo
            arriba = lado_todo(lo, hi, 1.0 if distancia >= 0 else -1.0) > 0      # P-160: hacia donde hay cuerpos
            alto = (hi if arriba else -lo) + margen
            return _extruir_tramos(ws, n, *((alto, 0.0) if arriba else (0.0, alto)), conicidad, afuera)
        return _extruir_tramos(ws, n, max(hi, 0.0) + margen, max(-lo, 0.0) + margen, conicidad, afuera)
    if lados == "simetrica":
        raise geo.ErrorGeometria("«A objeto» no va con dirección simétrica.")
    if hasta_modo not in ("cara", "extender", "cadena"):
        raise geo.ErrorGeometria(f"Modo de límite desconocido: {hasta_modo}")
    if hasta_modo != "cara" and (isinstance(hasta, geo.Plano) or hasta.ShapeType() != TopAbs_FACE):
        raise geo.ErrorGeometria("⚠ Extender o encadenar necesita una cara.")
    if hasta_modo == "extender" and (plano := geo.plano_de_cara(TopoDS.Face(hasta))) is not None:
        hasta = plano
    elif hasta_modo == "cadena":
        if hasta_dueno is None:
            raise geo.ErrorGeometria("⚠ Encadenar necesita el cuerpo de la cara.")
        from .solidos_crear_extrusion import _limite_adyacente
        hasta = _limite_adyacente(hasta, hasta_dueno)
    tool = _herramienta(hasta, reunidas)
    signo = 1.0
    lo, hi = _rango_sobre(geo.caja_envolvente(tool), origen, n)
    if distancia < 0 or (hi <= 0 < -lo):
        signo = -1.0
    if hasta_desfase:
        tool = geo.trasladar(tool, n * signo * float(hasta_desfase))
        lo, hi = _rango_sobre(geo.caja_envolvente(tool), origen, n)
    alcance = (hi if signo > 0 else -lo) + 1.0 + 0.05 * (hi - lo)
    if alcance <= 1.0:
        raise geo.ErrorGeometria("Objeto del otro lado: invertí la distancia.")
    larga = _extruir_tramos(ws, n, *((alcance, 0.0) if signo > 0 else (0.0, alcance)), conicidad, afuera)
    regiones = regiones_recorte(larga, tool)
    toca = [r for r in regiones if BRepExtrema_DistShapeShape(r, reunidas).Value() < 1e-5]
    if len(regiones) < 2 or not toca:
        raise geo.ErrorGeometria("La extrusión no llega al objeto.")
    caras = [c for r in toca for c in geo.caras(r)]
    if lados == "dos_lados":
        otro = _extruir_tramos(ws, n, *((0.0, abs(distancia2)) if signo > 0 else (abs(distancia2), 0.0)), conicidad)
        caras += geo.caras(otro)
    return _coser_caras(caras)


def _direccion_recta(alambre):
    """Dirección unitaria del alambre (de su primer vértice al último) si es un tramo recto: aristas rectas y
    alineadas. None si no lo es (o si es cerrado)."""
    v1, v2 = TopoDS_Vertex(), TopoDS_Vertex()
    TopExp.Vertices_s(alambre, v1, v2)
    if v1.IsNull() or v2.IsNull():
        return None
    a, b = _np(BRep_Tool.Pnt_s(v1)), _np(BRep_Tool.Pnt_s(v2))
    largo = float(np.linalg.norm(b - a))
    if largo < _TOL:
        return None
    t = (b - a) / largo
    for e in geo._explorar(alambre, TopAbs_EDGE):
        e = TopoDS.Edge(e)
        if BRepAdaptor_Curve(e).GetType() != GeomAbs_Line or \
                any(np.linalg.norm(np.cross(p - a, t)) > _TOL for p in _extremos(e)):
            return None
    return t


def _prisma_inclinado(alambre, t, d, alto, conicidad):
    """Superficie de un tramo recto (dirección `t`) extruido `alto` según `d` e inclinado `conicidad` grados hacia
    t × d (la derecha del recorrido mirando desde `d`): la misma cara plana que da MakeDraft cuando la resuelve."""
    lateral = np.cross(t, d)
    if np.linalg.norm(lateral) < 1e-9:
        raise geo.ErrorGeometria("La curva es paralela a la extrusión.")
    v = (np.asarray(d, float) + lateral * math.tan(math.radians(conicidad))) * alto
    return BRepPrimAPI_MakePrism(alambre, gp_Vec(*map(float, v))).Shape()


def _revolver_hasta(ws, punto, d, objeto):
    """Revolución «A objeto» [SFC-REVOLVE]: gira hasta un vértice (`("punto", xyz)`), un plano o cara plana
    (`("plano", geo.Plano)`) o un cuerpo (`("forma", forma)`, primer contacto por bisección)."""
    tipo, dato = objeto
    if tipo in ("punto", "plano"):
        from . import solidos_crear
        return solidos_crear.revolver_hasta(ws, punto, d, objeto)
    if tipo != "forma":
        raise geo.ErrorGeometria(f"Objeto de revolución desconocido: {tipo}")
    eje = gp_Ax1(_pnt(punto), gp_Dir(*map(float, d)))

    def girado(grados):
        return _juntar([BRepPrimAPI_MakeRevol(w, eje, math.radians(grados)).Shape() for w in ws])

    def toca(grados):
        medida = BRepExtrema_DistShapeShape(girado(grados), dato)
        return medida.IsDone() and medida.Value() < 1e-6

    if not toca(360.0):
        raise geo.ErrorGeometria("El perfil, al girar, no llega a ese cuerpo.")
    bajo, alto = 0.0, 360.0
    for _ in range(25):
        medio = (bajo + alto) / 2
        bajo, alto = (bajo, medio) if toca(medio) else (medio, alto)
    if alto < 1e-5:
        raise geo.ErrorGeometria("El cuerpo ya toca el perfil: elegí otro.")
    return _simplificar(girado(alto))


def revolver_superficie(aristas, punto_eje, dir_eje, angulo, *, direccion="un_lado", angulo2=None, hasta=None,
                        hasta2=None):
    """Revolución de curvas en superficie [SFC-REVOLVE] (Partial; ±360 = Full).

    `direccion`: "un_lado" (`angulo` con signo), "dos_lados" (`angulo` hacia un lado y `angulo2` hacia el otro) o
    "simetrica" (`angulo` es el total, mitad para cada lado). `hasta`: Extent = To Object, `("punto", xyz)`,
    `("plano", geo.Plano)` o `("forma", cuerpo)`; con "dos_lados", `hasta2` es el objeto del otro lado (B-384, H-88)."""
    if direccion not in LADOS_EXTRUSION:
        raise geo.ErrorGeometria(f"Dirección de revolución desconocida: {direccion}")
    d = _unitario(dir_eje, "La dirección del eje")
    ws = alambres(aristas)
    if hasta is not None:
        if direccion == "simetrica":
            raise geo.ErrorGeometria("«A objeto»: usá «Un lado» o «Dos lados».")
        if direccion == "un_lado":
            return _revolver_hasta(ws, punto_eje, d, hasta)
        if hasta2 is None:
            raise geo.ErrorGeometria("Elegí el objeto del lado 2.")
        piezas = [_revolver_hasta(ws, punto_eje, d, hasta), _revolver_hasta(ws, punto_eje, -d, hasta2)]
        eje = gp_Ax1(_pnt(punto_eje), gp_Dir(*map(float, d)))
        vuelta = geo.area(_juntar([BRepPrimAPI_MakeRevol(w, eje, 2 * math.pi).Shape() for w in ws]))
        if sum(geo.area(pieza) for pieza in piezas) > vuelta * (1 + 1e-6):     # el área crece con el ángulo (Pappus)
            raise geo.ErrorGeometria("Los dos lados pasan de 360°.")
        return _coser_caras([c for pieza in piezas for c in geo.caras(pieza)])
    a2 = (angulo2 or 0.0) if direccion == "dos_lados" else 0.0
    if abs(angulo) < 1e-9:
        raise geo.ErrorGeometria("El ángulo de revolución no puede ser cero.")
    if abs(angulo) > 360.0 + 1e-6 or abs(a2) > 360.0 + 1e-6 or abs(angulo) + abs(a2) > 360.0 + 1e-6:
        raise geo.ErrorGeometria("El ángulo no puede pasar de 360°.")
    tramos = {"un_lado": [(0.0, angulo)], "simetrica": [(-angulo / 2, angulo)],
              "dos_lados": [(0.0, abs(angulo))] + ([(0.0, -abs(a2))] if abs(a2) > 1e-9 else [])}[direccion]
    if abs(angulo) + abs(a2) >= 360.0 - 1e-9 and direccion != "dos_lados":
        tramos = [(0.0, math.copysign(360.0, angulo))]
    eje = gp_Ax1(_pnt(punto_eje), gp_Dir(*map(float, d)))
    piezas = []
    for inicio, grados in tramos:
        for w in ws:
            base = geo.rotar(w, np.asarray(punto_eje, float), d, inicio) if inicio else w
            rev = BRepPrimAPI_MakeRevol(base, eje, math.radians(grados))
            if not rev.IsDone():
                raise geo.ErrorGeometria("El perfil debe quedar de un lado del eje.")
            piezas.append(rev.Shape())
    if len(tramos) == 1:
        return _simplificar(_juntar(piezas))
    return _coser_caras([c for pieza in piezas for c in geo.caras(pieza)])


def _marcos_ruta(ruta, n):
    """n marcos (punto, tangente, normal) equiespaciados en longitud a lo largo del alambre, con normal
    de rotación mínima (doble reflexión de Wang et al.): no gira alrededor de la tangente."""
    curva = BRepAdaptor_CompCurve(ruta)
    largo = GCPnts_AbscissaPoint.Length_s(curva)
    paso = max(8, math.ceil(64 / max(n - 1, 1)))   # muestras finas por tramo entre marcos
    m = paso * max(n - 1, 1)
    pts, tgs = [], []
    for i in range(m + 1):
        u = GCPnts_AbscissaPoint(curva, largo * i / m, curva.FirstParameter()).Parameter()
        p, v = gp_Pnt(), gp_Vec()
        curva.D1(u, p, v)
        pts.append(_np(p))
        tgs.append(_unitario(_np(v), "La tangente de la ruta"))
    t0 = tgs[0]
    r = np.cross(t0, (0.0, 0.0, 1.0) if abs(t0[2]) < 0.9 else (1.0, 0.0, 0.0))
    normales = [r / np.linalg.norm(r)]
    for i in range(m):
        v1 = pts[i + 1] - pts[i]
        c1 = float(v1 @ v1)
        ri, ti = normales[-1], tgs[i]
        if c1 < 1e-18:
            normales.append(ri)
            continue
        r_l = ri - (2 / c1) * float(v1 @ ri) * v1
        t_l = ti - (2 / c1) * float(v1 @ ti) * v1
        v2 = tgs[i + 1] - t_l
        c2 = float(v2 @ v2)
        r_n = r_l if c2 < 1e-18 else r_l - (2 / c2) * float(v2 @ r_l) * v2
        normales.append(r_n / np.linalg.norm(r_n))
    return [(pts[i * paso], tgs[i * paso], normales[i * paso]) for i in range(n)], largo


def _trsf_marco(p0, t0, r0, p1, t1, r1):
    """Transformación rígida que lleva el marco (p0, t0, r0) al marco (p1, t1, r1)."""
    f0 = np.column_stack([t0, r0, np.cross(t0, r0)])
    f1 = np.column_stack([t1, r1, np.cross(t1, r1)])
    rot = f1 @ f0.T
    tras = p1 - rot @ p0
    tr = gp_Trsf()
    tr.SetValues(*[float(x) for fila in np.column_stack([rot, tras]) for x in fila])
    return tr


# Torsión máxima del barrido de superficie: 50 vueltas. Lleva una sección cada ≤10° y el tiempo crece más que los
# grados (ruta de 200 mm: 3600° 0,8 s; 7200° 3,9 s; 18.000° 49 s; 36.000° 115 s y el kernel falla). Es otro tope que el
# del barrido sólido (TORSION_MAXIMA de solidos_crear) porque cuesta otra cosa: hasta 18.000° andaba y sigue andando.
TORSION_MAXIMA_SUPERFICIE = 18000.0


def _radio_conicidad(perfil, punto):
    """Distancia con la que el ángulo de conicidad se pasa a escala. Contorno cerrado: la del barrido sólido. Abierto: la
    del punto más lejano del perfil a la ruta, así ese punto se aparta de ella exactamente con el ángulo pedido."""
    from . import solidos_crear as sc
    if BRep_Tool.IsClosed_s(perfil):
        return sc._radio_referencia(perfil, punto)
    return max(float(np.linalg.norm(q - punto)) for q in _muestras(perfil, 33))


def _muestras(alambre, n):
    """n puntos equiespaciados en longitud a lo largo del alambre, en el sentido en que se recorre."""
    curva = BRepAdaptor_CompCurve(alambre)
    u = GCPnts_UniformAbscissa(curva, int(n), 1e-7)
    if not u.IsDone() or u.NbPoints() != n:
        raise geo.ErrorGeometria("No se pudo recorrer la curva.")
    return np.array([_np(curva.Value(u.Parameter(i + 1))) for i in range(n)])


def _primer_cruce(funcion):
    """Primera fracción 0..1 en la que `funcion` pasa de negativa a positiva (o llega a cero); None si no lo hace."""
    fs = np.linspace(0.0, 1.0, 129)
    valores = [funcion(f) for f in fs]
    for i in range(len(fs) - 1):
        if valores[i] < 0 <= valores[i + 1]:
            bajo, alto = fs[i], fs[i + 1]
            for _ in range(40):
                medio = (bajo + alto) / 2
                bajo, alto = (bajo, medio) if funcion(medio) >= 0 else (medio, alto)
            return float(alto)
    return None


def _recortar_perpendicular(ruta, riel):
    """Extent › Perpendicular To Path: el barrido termina en el plano perpendicular a la ruta en su final. El riel se
    corta en ese plano; si no llega, es la ruta la que se corta en el plano que pasa por el final del riel."""
    from . import solidos_crear as sc
    p, t = sc._punto_en(ruta, 1.0)
    f = _primer_cruce(lambda x: float((sc._punto_en(riel, x)[0] - p) @ t))
    if f is not None:
        return ruta, sc._recortar_alambre(riel, f)
    fin = sc._punto_en(riel, 1.0)[0]
    if float((fin - p) @ t) > 0:              # el riel pasa de largo sin cruzar: no hay nada que cortar
        return ruta, riel

    def altura(x):
        q, d = sc._punto_en(ruta, x)
        return float((q - fin) @ d)

    f = _primer_cruce(altura)
    if f is None:
        raise geo.ErrorGeometria("El riel no sigue la ruta: probá «Completa».")
    return sc._recortar_alambre(ruta, f), riel


def _ruta_sobre(espina, guia):
    """Copia de la ruta con sus curvas sobre las caras de `guia`: MakePipeShell las necesita para seguir la normal, y una
    curva de boceto apoyada en la superficie no las trae."""
    copia = TopoDS.Wire(BRepBuilderAPI_Copy(espina).Shape())
    caras = geo.caras(guia)
    arreglo = ShapeFix_Edge()
    for e in geo._explorar(copia, TopAbs_EDGE):
        e = TopoDS.Edge(e)
        curva = BRepAdaptor_Curve(e)
        puntos = [BRepBuilderAPI_MakeVertex(curva.Value(curva.FirstParameter() + (curva.LastParameter() - curva.FirstParameter()) * k / 2)).Vertex()
                  for k in range(3)]
        cara = next((c for c in caras if all(BRepExtrema_DistShapeShape(v, c).Value() < 1e-4 for v in puntos)), None)
        if cara is None:
            raise geo.ErrorGeometria("La ruta debe apoyarse en la superficie guía.")
        arreglo.FixAddPCurve(e, cara, False, 1e-4)
    return copia


def _estirar(alambre, matriz):
    """Alambre deformado por una matriz 4x4 cualquiera (BRepBuilderAPI_Transform solo acepta giro y escala uniforme)."""
    g = gp_GTrsf()
    for fila in range(3):
        for col in range(4):
            g.SetValue(fila + 1, col + 1, float(matriz[fila, col]))
    return TopoDS.Wire(BRepBuilderAPI_GTransform(alambre, g, True).Shape())


# Secciones del barrido estirado: la superficie pasa por ellas; entre medio la ley ruta-riel se aproxima.
_SECCIONES_ESTIRADO = 33


def _barrido_estirado(perfiles, espina, riel, solido=False):
    """Profile Scaling › Stretch: el perfil se agranda solo en la dirección ruta-riel y conserva la altura. No existe
    en OCC: se arman secciones deformadas (cada una en el plano perpendicular a la ruta) y se soleva entre ellas.
    Con `solido` las tapas de los extremos las pone ThruSections (lo que pide el Barrido de Fusion)."""
    from . import solidos_crear as sc
    marcos, _ = _marcos_ruta(espina, _SECCIONES_ESTIRADO)

    def base(i):
        """(punto, ejes en columnas (hacia el riel, altura, tangente), distancia al riel) de la sección i."""
        p, t, _r = marcos[i]
        v = sc._punto_en(riel, i / (len(marcos) - 1))[0] - p
        x = v - t * float(v @ t)
        d = float(np.linalg.norm(x))
        if d < 1e-6:
            raise geo.ErrorGeometria("«Estirar»: el riel no puede tocar la ruta.")
        return p, np.column_stack([x / d, np.cross(t, x / d), t]), d

    p0, f0, d0 = base(0)
    piezas = []
    for perfil in perfiles:
        ts = BRepOffsetAPI_ThruSections(solido, False)
        for i in range(len(marcos)):
            p, f, d = base(i)
            m = np.identity(4)
            m[:3, :3] = f @ np.diag((d / d0, 1.0, 1.0)) @ f0.T
            m[:3, 3] = p - m[:3, :3] @ p0
            ts.AddWire(_estirar(perfil, m))
        ts.CheckCompatibility(False)            # copias de un mismo perfil: ya son compatibles
        ts.Build()
        if not ts.IsDone():
            raise geo.ErrorGeometria("No se pudo estirar: probá «Escalar».")
        piezas.append(ts.Shape())
    return _simplificar(_juntar(piezas))


ESCALAS_RIEL = ("escalar", "estirar", "ninguna")
EXTENSIONES_RIEL = ("perpendicular", "completa")


def barrer_superficie(aristas_perfil, ruta, *, orientacion="perpendicular", torsion=0.0, distancia=1.0, conicidad=0.0,
                      carril=None, escala="escalar", extension="perpendicular", distancia_carril=1.0,
                      superficie_guia=None):
    """Barrido de curvas a lo largo de una ruta [SFC-SWEEP].

    Single Path. `orientacion`: "perpendicular" (el perfil acompaña a la ruta) o "paralela" (el perfil no rota).
    `torsion` (grados, Twist Angle): giro total del perfil alrededor de la ruta; solo con perpendicular.
    La torsión se construye con secciones intermedias cada ≤10° (aproximación muy fina, no exacta) y admite como
    máximo ±TORSION_MAXIMA_SUPERFICIE grados. `conicidad` (grados, Taper Angle): el perfil se abre (positivo) o se
    cierra de la ruta a lo largo del barrido; solo con perpendicular.
    `distancia` (Distance): hasta dónde llega el barrido sobre la ruta, de 0 (excluido) a 1 (toda la ruta).

    Path + Guide Rail: `carril` (el riel) orienta el perfil y `escala` dice cómo lo sigue: "escalar" (Scale), "estirar"
    (Stretch: solo en la dirección ruta-riel) o "ninguna" (None). `extension`: "perpendicular" (Perpendicular To Path:
    `distancia` y el barrido termina en un plano perpendicular a la ruta) o "completa" (Full Extents: `distancia` sobre
    la ruta y `distancia_carril` sobre el riel, cada uno en su fracción).

    Path + Guide Surface: `superficie_guia` (caras sobre las que va la ruta): el perfil sigue su normal."""
    if orientacion not in ("perpendicular", "paralela"):
        raise geo.ErrorGeometria(f"Orientación de barrido desconocida: {orientacion}")
    if not math.isfinite(torsion) or abs(torsion) > TORSION_MAXIMA_SUPERFICIE:
        raise geo.ErrorGeometria(f"Torsión máx. ±{TORSION_MAXIMA_SUPERFICIE:g}° (pediste {torsion:g}°).")
    if abs(torsion) > 1e-9 and orientacion != "perpendicular":
        raise geo.ErrorGeometria("La torsión pide orientación perpendicular.")
    if not math.isfinite(conicidad) or abs(conicidad) >= 89.0:
        raise geo.ErrorGeometria(f"Conicidad: menos de 89° (pediste {conicidad:g}°).")
    if abs(conicidad) > 1e-9 and orientacion != "perpendicular":
        raise geo.ErrorGeometria("La conicidad pide orientación perpendicular.")
    for valor in (distancia, distancia_carril):
        if not math.isfinite(valor) or not 0 < valor <= 1:
            raise geo.ErrorGeometria(f"Distancia: más de 0 hasta 1 (pediste {valor:g}).")
    if carril is not None and superficie_guia is not None:
        raise geo.ErrorGeometria("Riel o superficie guía, no los dos.")
    guiado = carril is not None or superficie_guia is not None
    if guiado and (abs(torsion) > 1e-9 or abs(conicidad) > 1e-9):
        raise geo.ErrorGeometria("Torsión y conicidad no van con riel ni guía.")
    espina = _alambre_unico(ruta, "La ruta")
    from . import solidos_crear as sc      # diferido: solidos_crear importa este módulo
    if distancia < 1:
        espina = sc._recortar_alambre(espina, distancia)
    perfiles = alambres(aristas_perfil)
    if superficie_guia is not None:
        guia = _juntar(_formas(superficie_guia))
        return _simplificar(sc.barrer(perfiles, _ruta_sobre(espina, guia), superficie_guia=guia, solido=False))
    if carril is not None:
        if escala not in ESCALAS_RIEL:
            raise geo.ErrorGeometria(f"Escala del perfil desconocida: {escala}")
        if extension not in EXTENSIONES_RIEL:
            raise geo.ErrorGeometria(f"Extensión del barrido desconocida: {extension}")
        riel = _alambre_unico(carril, "El riel guía")
        if extension == "perpendicular":
            espina, riel = _recortar_perpendicular(espina, riel)
        elif distancia_carril < 1:
            riel = sc._recortar_alambre(riel, distancia_carril)
        if escala == "estirar":
            return _barrido_estirado(perfiles, espina, riel)
        return _simplificar(sc.barrer(perfiles, espina, carril=riel, escala_carril=escala, solido=False))
    largo = sc._longitud(espina)
    piezas = []
    for perfil in perfiles:
        ps = BRepOffsetAPI_MakePipeShell(espina)
        if orientacion == "paralela":
            ps.SetMode(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)))
        ps.SetTransitionMode(BRepBuilderAPI_RightCorner)     # SUP-3: la esquina viva no aplasta el perfil
        final = 1.0
        if abs(conicidad) > 1e-9:
            final = 1.0 + largo * math.tan(math.radians(conicidad)) / _radio_conicidad(perfil, sc._punto_en(espina, 0.0)[0])
            if conicidad > 0:                  # B-372: el perfil que crece no puede pasar la curvatura de la ruta
                sc._exigir_conicidad_en_curvas(perfil, espina, sc._punto_en(espina, 0.0)[0], conicidad, final)
            if final <= 0.01:
                raise geo.ErrorGeometria("Con esa conicidad el perfil desaparece.")
        ts = None
        try:
            if abs(torsion) < 1e-9 and final != 1.0:
                ley = Law_Linear()
                ley.Set(0.0, 1.0, 1.0, final)
                ps.SetLaw(perfil, ley, False, False)
            elif abs(torsion) < 1e-9:
                ps.Add(perfil, False, False)
            else:
                n = max(3, math.ceil(abs(torsion) / 10.0) + 1)
                marcos, _ = _marcos_ruta(espina, n)
                p0, t0, r0 = marcos[0]
                # Torsión con conicidad: MakePipeShell no resuelve contornos cerrados que cambian de tamaño entre secciones.
                ts = BRepOffsetAPI_ThruSections(False, False) if final != 1.0 else None
                for i, (p, t, r) in enumerate(marcos):
                    tr = _trsf_marco(p0, t0, r0, p, t, r)
                    giro = gp_Trsf()
                    giro.SetRotation(gp_Ax1(_pnt(p), gp_Dir(*map(float, t))), math.radians(torsion) * i / (n - 1))
                    esc = gp_Trsf()
                    esc.SetScale(_pnt(p), 1.0 + (final - 1.0) * i / (n - 1))
                    seccion = BRepBuilderAPI_Transform(perfil, esc.Multiplied(giro.Multiplied(tr)), True).Shape()
                    if ts is not None:
                        ts.AddWire(TopoDS.Wire(seccion))
                    else:
                        ps.Add(seccion, BRepBuilderAPI_MakeVertex(_pnt(p)).Vertex(), False, False)
            if ts is not None:
                ts.CheckCompatibility(False)
                ts.Build()
                if ts.IsDone():
                    piezas.append(ts.Shape())
                    continue
                hecho = False
            else:
                ps.Build()
                hecho = ps.IsDone()
        except geo.ErrorGeometria:
            raise
        except Exception:  # noqa: BLE001 — OCC crudo («PipeShell : uncompatible wires»): SUP-22
            hecho = False
        if not hecho:
            raise geo.ErrorGeometria(
                (f"No se pudo calcular el barrido con una torsión de {torsion:g}°: las secciones giradas no encajan "
                 "(la ruta es corta para tantas vueltas). Probá con menos torsión o con una ruta más larga."
                 if abs(torsion) > 1e-9 else
                 "No se pudo barrer el perfil por la ruta: revisá que el perfil no se autointersecte y que la ruta no "
                 "tenga quiebres muy cerrados."))
        piezas.append(ps.Shape())
    return _simplificar(_juntar(piezas))


def _es_punto(s):
    if isinstance(s, gp_Pnt):
        return True
    if isinstance(s, TopoDS_Shape):
        return s.ShapeType() == TopAbs_VERTEX
    try:
        return np.asarray(s, float).shape == (3,)
    except (TypeError, ValueError):
        return False


def _interpolar(puntos, periodica=False, pareja=False):
    """Arista por `puntos`; recta si son dos."""
    from .curvas3d import arista_recta, arista_spline
    return arista_recta(*puntos) if len(puntos) == 2 else arista_spline(puntos, cerrada=periodica, pareja=pareja)


def _auxiliar_puntos(w, direccion, delta, superficie=None):
    """Sección auxiliar de un perfil: cada punto `q` (a la fracción `s`, con tangente `t`) va a q + delta · direccion(s, q,
    t); con `superficie` se proyecta además sobre ella. Conserva las aristas del perfil; en una esquina, las dos aristas
    se encuentran donde se cruzan sus bordes corridos. Un círculo corrido que sigue siendo círculo sale exacto: una
    spline por sus puntos ondularía la solevación."""
    from . import solidos_crear as sc
    largos = [sc._longitud(e) for e in sc._aristas_de(w)]
    cortes = np.cumsum([0.0, *largos]) / sum(largos)
    cerrado = BRep_Tool.IsClosed_s(w)
    tramos, esquinas = [], []
    for a, b in zip(cortes[:-1], cortes[1:], strict=True):
        puntos = []
        for s in np.linspace(a, b, 17):
            q = sc._punto_en(w, s)[0]
            p = q + delta * direccion(s, q, sc._punto_en(w, min(max(s, a + 1e-6), b - 1e-6))[1])   # la tangente de ESTA arista
            if superficie is not None:
                proy = GeomAPI_ProjectPointOnSurf(_pnt(p), superficie)
                if proy.NbPoints() == 0:
                    raise geo.ErrorGeometria("La cara no se prolonga para «Suave».")
                p = _np(proy.NearestPoint())
            puntos.append(p)
        tramos.append(puntos)
        esquinas.append(sc._punto_en(w, b)[0])
    if len(tramos) == 1 and cerrado:
        puntos = tramos[0][:-1]
        circulo = GC_MakeCircle(_pnt(puntos[0]), _pnt(puntos[4]), _pnt(puntos[8]))
        if circulo.IsDone() and all(circulo.Value().Circ().Distance(_pnt(p)) < 1e-6 for p in puntos):
            return "alambre", sc._alambre([BRepBuilderAPI_MakeEdge(circulo.Value()).Edge()])
        return "alambre", sc._alambre([_interpolar(puntos, True)])
    for i in range(len(tramos) if cerrado else len(tramos) - 1):
        siguiente = tramos[(i + 1) % len(tramos)]
        a, b = tramos[i][-1] - esquinas[i], siguiente[0] - esquinas[i]
        coseno = float(a @ b) / max(float(np.linalg.norm(a) * np.linalg.norm(b)), 1e-12)
        tramos[i][-1] = siguiente[0] = esquinas[i] + (a + b) / max(1.0 + coseno, 0.1)
    return "alambre", sc._alambre([_interpolar(p) for p in tramos])


def _direccion_alineada(w, cara, alineacion):
    """direccion(s, q, t) de un perfil sobre el borde de `cara`, hacia afuera de ella. Free Edges: perpendicular al perfil
    en el plano tangente. Align Edges (perfil abierto): en cada extremo sigue a la arista de la cara que llega ahí y no es
    tangente al perfil. Align to Surface: sigue a la curva paramétrica de la superficie que más se aparta del perfil.
    Entre los extremos, la corrección se reparte en línea recta."""
    from . import solidos_crear as sc
    if alineacion not in ("libre", "alinear", "superficie"):
        raise geo.ErrorGeometria(f"Alineación de bordes desconocida: {alineacion}")
    uv = ShapeAnalysis_Surface(BRep_Tool.Surface_s(cara))

    def libre(q, t):
        p = uv.ValueOfUV(_pnt(q), 1e-6)
        return _unitario(np.cross(sc._normal_orientada(cara, p.X(), p.Y())[1], t), "La tangente del perfil")

    q, t = sc._punto_en(w, 0.5)
    adentro = BRepClass_FaceClassifier(cara, uv.ValueOfUV(_pnt(q + 1e-3 * libre(q, t)), 1e-6), 1e-7).State() == TopAbs_IN
    signo = -1.0 if adentro else 1.0

    def del_extremo(q, t):
        afuera = signo * libre(q, t)
        if alineacion == "superficie":
            p, du, dv = uv.ValueOfUV(_pnt(q), 1e-6), gp_Vec(), gp_Vec()
            BRepAdaptor_Surface(cara).D1(p.X(), p.Y(), gp_Pnt(), du, dv)
            d = min((_unitario(_np(x)) for x in (du, dv)), key=lambda x: abs(float(x @ t)))
            return d if float(d @ afuera) > 0 else -d
        for e in geo._explorar(cara, TopAbs_EDGE):
            e = TopoDS.Edge(e)
            if BRep_Tool.Degenerated_s(e) or BRep_Tool.IsClosed_s(e, cara):
                continue
            a, b = _extremos(e)
            if min(np.linalg.norm(a - q), np.linalg.norm(b - q)) > 1e-5:
                continue
            curva = BRepAdaptor_Curve(e)
            u0, u1 = curva.FirstParameter(), curva.LastParameter()
            cerca = np.linalg.norm(_np(curva.Value(u0)) - q) < np.linalg.norm(_np(curva.Value(u1)) - q)
            p, v = gp_Pnt(), gp_Vec()
            curva.D1(u0 if cerca else u1, p, v)
            d = _unitario(_np(v)) * (-1.0 if cerca else 1.0)        # sale de la arista por este extremo
            if abs(float(d @ t)) < math.cos(math.radians(1.0)):      # no tangente al perfil
                return d
        return afuera                                               # Align Edges sin esa arista: queda libre

    correccion = {}
    if alineacion != "libre":
        if BRep_Tool.IsClosed_s(w):
            raise geo.ErrorGeometria("Solo los perfiles abiertos se alinean.")
        for s in (0.0, 1.0):
            q, t = sc._punto_en(w, s)
            correccion[s] = del_extremo(q, t) - signo * libre(q, t)

    def direccion(s, q, t):
        d = signo * libre(q, t)
        if correccion:
            d = d + (1.0 - s) * correccion[0.0] + s * correccion[1.0]
        return _unitario(d, "La dirección de la condición de borde")
    return direccion


def _normal_seccion(w, hacia):
    """Normal del plano de un perfil, hacia `hacia`. Una recta no define plano: la perpendicular a ella que va a `hacia`."""
    plano = BRepBuilderAPI_FindPlane(w, 1e-6)
    if plano.Found():
        d = plano.Plane().Axis().Direction()
        n = np.array([d.X(), d.Y(), d.Z()])
    else:
        (a, b) = _extremos(TopoDS.Edge(next(iter(geo._explorar(w, TopAbs_EDGE)))))
        recta = _unitario(b - a, "El perfil")
        n = _unitario(hacia - recta * float(hacia @ recta), "La dirección entre los perfiles")
    return n if float(n @ hacia) >= 0 else -n


def _domo(punto, w, peso):
    """Secciones auxiliares de Point Tangent, de la más cercana al punto a la más lejana: copias del perfil `w` achicadas
    como una elipse hacia `punto`, para que la superficie llegue en forma de cúpula. `peso` (Tangency Weight) la llena."""
    from . import solidos_crear as sc
    c, salida = sc._centro_alambre(w), []
    for f in (0.98, 0.93, 0.85, 0.72, 0.5):
        escala = (1.0 - f * f) ** (0.5 / peso)
        m = np.identity(4)
        m[:3, :3] *= escala
        m[:3, 3] = c + (punto - c) * f - escala * c
        salida.append(("alambre", TopoDS.Wire(geo.transformar(w, m))))
    return salida


def _cupula(secs, inicio, fin, solido):
    """B-464: Point Tangent de Fusion exacto entre un perfil y un punto, sin otras condiciones ni guías; None si no es
    ese caso. Cada punto X del perfil llega a la punta P por la Bézier cuadrática X → P + peso/2·(X − Q) → P (Q: P
    proyectado en el plano del perfil), tangente en P al plano del perfil. Una cara B-spline por arista del perfil.
    Medido contra Fusion (círculo r10 → punto a 100 mm): peso 0,2 / 0,5 / 1 / 2 / 5 dan 11352,4 / 12828,8 / 15708,3 /
    23037,5 / 57588,1 mm³, como esta fórmula."""
    if len(secs) != 2:
        return None
    (ta, a), (tb, b) = secs[0][:2], secs[1][:2]
    punta, perfil, cond, otra = (a, b, inicio, fin) if ta == "vertice" else (b, a, fin, inicio)
    if (ta, tb) not in (("vertice", "alambre"), ("alambre", "vertice")) or not cond or \
            cond.get("tipo") != "punto_tangente" or (otra and otra.get("tipo", "libre") != "libre"):
        return None
    from OCP.Geom import Geom_BSplineSurface, Geom_TrimmedCurve
    from OCP.GeomConvert import GeomConvert
    from OCP.OCP.collections import Array1_double, Array1_int, Array2_double, Array2_gp_Pnt
    from . import solidos_crear as sc
    peso, p = float(cond.get("peso", 1.0)), _np(BRep_Tool.Pnt_s(punta))
    _exigir_peso("punto_tangente", peso)
    c = sc._centro_alambre(perfil)
    n = _normal_seccion(perfil, p - c)
    q = p - float((p - c) @ n) * n
    caras = []
    for e in geo._aristas_unicas(perfil):
        f0, f1 = BRep_Tool.Range_s(e)
        curva = GeomConvert.CurveToBSplineCurve_s(Geom_TrimmedCurve(BRep_Tool.Curve_s(e, 0.0, 0.0), f0, f1))
        nu, nk = curva.NbPoles(), curva.NbKnots()
        polos, pesos = Array2_gp_Pnt(1, nu, 1, 3), Array2_double(1, nu, 1, 3)
        for i in range(1, nu + 1):
            x = _np(curva.Pole(i))
            for j, y in enumerate((x, p + peso / 2 * (x - q), p), 1):
                polos.SetValue(i, j, _pnt(y))
                pesos.SetValue(i, j, curva.Weight(i))
        ku, mu, kv, mv = Array1_double(1, nk), Array1_int(1, nk), Array1_double(1, 2), Array1_int(1, 2)
        curva.Knots(ku)
        curva.Multiplicities(mu)
        for k, (nudo, mult) in enumerate(((0.0, 3), (1.0, 3)), 1):
            kv.SetValue(k, nudo)
            mv.SetValue(k, mult)
        sup = Geom_BSplineSurface(polos, pesos, ku, kv, mu, mv, curva.Degree(), 2, curva.IsPeriodic(), False)
        caras.append(BRepBuilderAPI_MakeFace(sup, 1e-7).Face())
    if not solido:
        return _coser_caras(caras)
    r = coser(caras + [BRepBuilderAPI_MakeFace(perfil, True).Face()], 1e-6)
    if not r["es_solido"]:
        raise geo.ErrorGeometria("Perfil cerrado necesario para la cúpula.")
    return r["forma"]


def _derivada_libre(c, d, largo, peso, al_reves=False):
    """Derivada del extremo libre de una solevación de dos perfiles con «Dirección» en el otro, como Fusion: c va del primer perfil
    al último (por punto), d es la derivada del extremo con condición por unidad del parámetro, que mide `largo`; `al_reves` si la
    condición está en el último. D1 = 2c + (1 − w)·L·u − (c·u)/w·u, con u la dirección de salida y w = máx(peso, 1). Sacada de los
    polos de Fusion (H-91, 2026-12-07): círculos, cuadrado, rectángulo y triángulo, ángulos 15–60°, pesos 0,5–3, alturas 30 y 60."""
    if al_reves:
        return -_derivada_libre(-c, -d, largo, peso)
    u = d / np.maximum(np.linalg.norm(d, axis=-1, keepdims=True), 1e-12)
    w = max(peso, 1.0)
    cu = np.sum(c * u, axis=-1, keepdims=True)
    return (2.0 * c + (1.0 - w) * largo * u - cu / w * u) / largo


def _rectos(puntos):
    """Por tramo de un contorno muestreado (tramo, punto, xyz): ¿es un segmento recto?"""
    salida = []
    for t in puntos:
        cuerda = t[-1] - t[0]
        largo = float(np.linalg.norm(cuerda))
        lejos = np.linalg.norm(np.cross(t - t[0], cuerda / max(largo, 1e-12)), axis=1).max() if largo > 1e-9 else 1.0
        salida.append(bool(lejos < 1e-3 * max(largo, 1.0)))       # el remuestreo corre los vértices ~0,05 mm
    return salida


def _lineal(valores, rectos, fr):
    """En los tramos rectos, `valores` (tramo, punto, xyz) pasa a ser la interpolación lineal de sus dos puntas, como en Fusion:
    sus caras son regladas entre vértice y vértice."""
    salida = valores.copy()
    for j, recto in enumerate(rectos):
        if recto:
            salida[j] = (1.0 - fr)[:, None] * valores[j][0] + fr[:, None] * valores[j][-1]
    return salida


def _inglete(puntos, avance, angulo, peso, rectos, fr):
    """«Dirección» en un perfil con vértices, como Fusion (H-91, 2026-12-07): la salida por unidad de avance es
    peso·normalizar(cos a·f + sin a·ν), con f el avance de la solevación y ν la normal del contorno hacia afuera; en cada
    vértice ν es el inglete (ν1 + ν2)/(1 + ν1·ν2) de los dos lados, y en los lados rectos la salida va en línea recta de
    vértice a vértice. Fusion no mira el signo del ángulo. Sacado de sus polos: cuadrado, rectángulo y triángulo."""
    a = math.radians(abs((float(angulo) + 180.0) % 360.0 - 180.0))
    vueltas = sum(np.cross(t[0], s[0]) for t, s in zip(puntos, np.roll(puntos, -1, axis=0), strict=True)) @ avance
    nu = np.cross(np.gradient(puntos, axis=1), avance) * (1.0 if vueltas > 0 else -1.0)
    nu /= np.maximum(np.linalg.norm(nu, axis=-1, keepdims=True), 1e-12)
    for j in range(len(puntos)):
        n1, n2 = nu[j - 1][-1].copy(), nu[j][0].copy()
        nu[j][0] = nu[j - 1][-1] = (n1 + n2) / max(1.0 + float(n1 @ n2), 1e-6)
    d = math.cos(a) * avance + math.sin(a) * nu
    return _lineal(peso * d / np.maximum(np.linalg.norm(d, axis=-1, keepdims=True), 1e-12), rectos, fr)


def _sigue_al_cilindro(cara, circulo, hacia):
    """¿`cara` es un cilindro que termina en `circulo`, coaxial y del lado contrario a `hacia`? Ahí seguirla (tangente o
    suave) es salir derecho por el eje."""
    superficie = BRepAdaptor_Surface(cara)
    if superficie.GetType() != GeomAbs_Cylinder:
        return False
    cilindro = superficie.Cylinder()
    eje, centro = _np(cilindro.Axis().Direction()), _np(circulo.Location())
    return (abs(cilindro.Radius() - circulo.Radius()) <= _TOL
            and np.linalg.norm(np.cross(eje, _np(circulo.Axis().Direction()))) <= 1e-9
            and np.linalg.norm(np.cross(centro - _np(cilindro.Location()), eje)) <= _TOL
            and (np.mean(geo.caja_envolvente(cara), axis=0) - centro) @ hacia < -_TOL)


DIRECCION_VIEJA = "«Dirección» como en la versión anterior."   # `Documento.reemplazar` la busca: al editar cambia


def _producto_bezier(p, q):
    """Polos del producto de dos polinomios en Bernstein (por unos, sube el grado)."""
    m, n = len(p) - 1, len(q) - 1
    salida = np.zeros((m + n + 1, *np.shape(p)[1:]))
    for i in range(m + 1):
        for j in range(n + 1):
            salida[i + j] += math.comb(m, i) * math.comb(n, j) / math.comb(m + n, i + j) * p[i] * q[j]
    return salida


def _pared_por_cuartos(centro, ejes, radios, alto, extremos):
    """La pared de Fusion entre dos círculos coaxiales con «Dirección» (B-1077, medida en 14 casos): en cada cuarto de
    vuelta es una cúbica a lo largo entre los dos círculos, cuya derivada de borde no gira con el meridiano. `extremos`:
    (a, b, z) por borde; la derivada radial es a·campo(π/2) + b·campo(1) y la axial z, con campo(m, t) la Hermite de
    (1, 0) a (0, 1) con pendiente m en las puntas y t = ángulo / 90°. `ejes`: (radial, a 90°, eje)."""
    from OCP.Geom import Geom_BSplineSurface
    from OCP.OCP.collections import Array1_int, Array2_double, Array2_gp_Pnt

    k = math.sqrt(0.5)
    arco, peso = np.array([(1.0, 0.0), (k, k), (0.0, 1.0)]), np.array([1.0, k, 1.0])      # el cuarto de círculo, exacto
    liso = np.array([1.0, 2.0 - k, 1.0])      # 1 + (2−√2)·s·(1−s): sin él OCC ve C0 entre cuartos y no la desfasa

    def campo(m):
        """Polos del numerador (sobre las masas) de campo(m, t(s)), con s el parámetro del arco racional: ajuste de
        grado 5, error ≤ 0,0003 y puntas exactas."""
        e, a, b = m * 2 * math.sqrt(2) / math.pi / 5, 0.7217224 + 0.0794270 * m, 0.2439631 + 0.2223541 * m
        return np.array([(1, 0), (1, e), (a, b), (b, a), (e, 1), (0, 1)], float)

    masas = _producto_bezier(_producto_bezier(peso, liso), np.ones(2))                    # grado 5
    posicion = _producto_bezier(_producto_bezier(arco, liso), np.ones(2))
    (d0, z0), (d1, z1) = [(a * campo(math.pi / 2) + b * campo(1.0), z) for a, b, z in extremos]
    r0, r1 = radios
    filas = [np.column_stack([r0 * posicion, 0 * masas]), np.column_stack([r0 * posicion + d0 / 3, z0 / 3 * masas]),
             np.column_stack([r1 * posicion - d1 / 3, (alto - z1 / 3) * masas]), np.column_stack([r1 * posicion, alto * masas])]
    medio = np.array([math.comb(5, i) for i in range(6)]) / 32 @ np.array(filas)[:, :, 0].T   # a 45°, donde más se aparta
    v = np.linspace(0, 1, 400)[:, None]
    if np.any(np.hstack([(1 - v) ** 3, 3 * v * (1 - v) ** 2, 3 * v ** 2 * (1 - v), v ** 3]) @ medio <= _TOL):
        raise geo.ErrorGeometria("La pared toca el eje: bajá el peso.")
    red, masa = Array2_gp_Pnt(1, 21, 1, 4), Array2_double(1, 21, 1, 4)
    giro, x, y, n = np.eye(2), *ejes
    for q in range(4):
        for i in range(6):
            for j, fila in enumerate(filas):
                u, w = giro @ (fila[i][:2] / masas[i])
                red.SetValue(5 * q + i + 1, j + 1, _pnt(centro + u * x + w * y + fila[i][2] / masas[i] * n))
                masa.SetValue(5 * q + i + 1, j + 1, masas[i])
        giro = np.array([(0.0, -1.0), (1.0, 0.0)]) @ giro

    def lista(valores, tipo):
        salida = tipo(1, len(valores))
        for i, valor in enumerate(valores, 1):
            salida.SetValue(i, valor)
        return salida

    superficie = Geom_BSplineSurface(red, masa, lista([0.0, 1.0, 2.0, 3.0, 4.0], Array1_double),
                                     lista([0.0, 1.0], Array1_double), lista([6, 5, 5, 5, 6], Array1_int),
                                     lista([4, 4], Array1_int), 5, 3)
    for i in (4, 3, 2):
        superficie.RemoveUKnot(i, 4, 1e-7)      # ya es C1 entre cuartos: que el kernel lo sepa
    return BRepBuilderAPI_MakeFace(superficie, 1e-7).Face()


def _solevar_coaxial(secs, inicio, fin, medias, solido, seguir=False, version=6, notas=None):
    """Solevación [SFC-LOFT] entre círculos coaxiales: girar el meridiano sin volver a muestrearlo. Con `seguir` (pasos
    nuevos), Tangente y Suave a un cilindro coaxial salen por acá y el borde queda el círculo mismo (B-1955: muestreado
    dejaba caras astilla al unir). Desde la `version` 3, si con el peso pedido la curva vuelve para atrás, se usa el peso
    más grande que no lo hace y se dice en `notas` (B-2034). Desde la 6, entre dos círculos con «Dirección» la pared es
    la de Fusion (`_pared_por_cuartos`, B-1077). La 1 con «Dirección» no sale por acá: en la 0.4.0 no existía (B-2162)."""
    from OCP.Geom import Geom_BSplineCurve
    from OCP.OCP.collections import Array1_gp_Pnt, Array1_int
    from scipy.interpolate import CubicHermiteSpline, CubicSpline, make_interp_spline

    bordes = (inicio, fin)
    guiados = ("direccion", "tangente", "suave") if seguir else ("direccion",)
    if any(c and c.get("tipo", "libre") not in ("libre", *guiados) for c in bordes):
        return None
    if medias or (len(secs) < 4 and not any(c and c.get("tipo") in guiados for c in bordes)):
        return None
    if version < 2 and any(c and c.get("tipo") == "direccion" for c in bordes):
        return None
    circulos = _circulos_de(secs)
    if circulos is None:
        return None
    c = _np(circulos[0].Location())
    eje = circulos[0].Axis().Direction()
    n = _np(eje)
    radial = _np(circulos[0].XAxis().Direction())
    centros = np.array([_np(q.Location()) - c for q in circulos])
    if centros[-1] @ n < 0:
        n = -n
    z = centros @ n
    if (np.any(np.diff(z) <= _TOL) or np.any(np.linalg.norm(centros - z[:, None] * n, axis=1) > _TOL)
            or any(not eje.IsParallel(q.Axis().Direction(), 1e-9) for q in circulos)):
        return None
    datos = np.column_stack(([q.Radius() for q in circulos], z))
    for i, cond, hacia in ((0, inicio, n), (-1, fin, -n)):
        if (cond and cond.get("tipo") in ("tangente", "suave")
                and not (cond.get("cara") is not None and _sigue_al_cilindro(cond["cara"], circulos[i], hacia))):
            return None
    # Suave además sin curvatura (la del cilindro a lo largo): grado 4. shortcut: con más de dos secciones, camino general
    suaves = [bool(c and c.get("tipo") == "suave") for c in bordes]
    if any(suaves) and len(secs) > 2:
        return None

    def condicion(cond, usado):
        """La condición de borde de un extremo, con la parte `usado` (0 = peso 1, 1 = todo) del peso pedido."""
        if not cond or cond.get("tipo", "libre") == "libre":
            return "not-a-knot"
        angulo = float(cond.get("angulo", 0)) if cond["tipo"] == "direccion" else 0.0
        angulo, peso = (angulo + 180) % 360 - 180, float(cond.get("peso", 1))
        _exigir_peso(cond["tipo"], peso)
        peso = 1 + usado * (peso - 1)
        if not -90 < angulo < 90:
            raise geo.ErrorGeometria("El ángulo de despegue va de −90° a 90°.")
        a = math.radians(abs(angulo))      # Fusion no mira el signo, y en los dos extremos inclina hacia afuera al avanzar
        return 1, peso * np.array([math.sin(a), math.cos(a)])

    def meridiano(usado):
        bc = condicion(inicio, usado), condicion(fin, usado)
        curva = CubicSpline(z, datos, bc_type=bc)
        if len(z) == 2 and sum(isinstance(b, str) for b in bc) == 1:
            derivadas = curva(z, 1)
            libre = 0 if isinstance(bc[0], str) else 1
            peso = 1 + usado * (float((fin if libre == 0 else inicio).get("peso", 1)) - 1)
            derivadas[libre] = _derivada_libre(datos[1] - datos[0], derivadas[1 - libre], z[-1], peso, libre == 0)
            if derivadas[libre][1] > 0:        # shortcut: con peso > ~3 el libre volvería atrás; Fusion medido solo hasta 3
                curva = CubicHermiteSpline(z, datos, derivadas)
        if len(z) == 2 and np.any(curva(z, 1)[:, 1] <= 0):
            # Con un extremo libre, la parábola puede volver hacia atrás. Darle al libre la dirección de la cuerda.
            derivadas = curva(z, 1)
            cuerda = (datos[-1] - datos[0]) / z[-1]
            for i, borde in enumerate(bc):
                if isinstance(borde, str):
                    derivadas[i] = cuerda
            curva = CubicHermiteSpline(z, datos, derivadas)
        extremos = [[(1, curva(h, 1))] + ([(2, np.zeros(2))] if s else []) for h, s in zip(z[[0, -1]], suaves, strict=True)]
        spline = make_interp_spline(z, datos, k=3 + any(suaves) + all(suaves), bc_type=tuple(extremos))
        return spline

    def retrocede(spline):
        return np.any(spline.derivative()(np.linspace(z[0], z[-1], 4001))[:, 1] < -1e-9)

    spline = meridiano(1.0)
    # B-2034: peso alto = la pared se pasaba del plano final y volvía. shortcut: desde el tope la forma ya no cambia
    if version >= 3 and retrocede(spline) and not retrocede(meridiano(0.0)):
        bueno, malo = 0.0, 1.0
        for _ in range(30):
            medio = (bueno + malo) / 2
            bueno, malo = (bueno, medio) if retrocede(meridiano(medio)) else (medio, malo)
        spline = meridiano(bueno)
        _avisar_peso(notas, bordes, bueno)
    if np.any(spline(np.linspace(z[0], z[-1], 400))[:, 0] <= _TOL):
        if len(z) == 2 and any(c and c.get("tipo", "libre") != "libre" for c in bordes):   # el general no clava el ángulo
            raise geo.ErrorGeometria("La pared toca el eje: bajá el peso.")
        return None  # no girar un meridiano que corta el eje
    if len(z) == 2 and all(not c or c.get("tipo", "libre") in ("libre", "direccion") for c in bordes):
        derivadas, vano = spline.derivative()(z) * z[-1], datos[1, 0] - datos[0, 0]
        extremos = [(d[0], 0.0, d[1]) if c and c.get("tipo") == "direccion" else (vano, d[0] - vano, d[1])
                    for c, d in zip(bordes, derivadas, strict=True)]
        if any(abs(a) > 1e-7 or abs(b) > 1e-7 for a, b, _z in extremos):      # si no, es de revolución (abajo)
            if version >= 6:
                ejes = radial, np.cross(n, radial), n
                pared = _pared_por_cuartos(c, ejes, datos[:, 0], z[-1], extremos)
                return _con_tapas(pared, secs) if solido else pared
            if notas is not None:
                notas.append(DIRECCION_VIEJA)
    if np.ptp(spline.c[:, 0]) < 1e-9 and not retrocede(spline):
        # B-1451: es un cilindro; con peso 3 el meridiano frenaba a media altura y el kernel integraba −1,7 % de volumen
        spline = make_interp_spline(z[[0, -1]], datos[[0, -1]], k=1)
    nudos, multiplicidades = np.unique(spline.t, return_counts=True)
    puntos = Array1_gp_Pnt(1, len(spline.c))
    ks, ms = Array1_double(1, len(nudos)), Array1_int(1, len(nudos))
    for i, (r, h) in enumerate(spline.c, 1):
        puntos.SetValue(i, _pnt(c + r * radial + h * n))
    for i, (k, m) in enumerate(zip(nudos, multiplicidades, strict=True), 1):
        ks.SetValue(i, float(k))
        ms.SetValue(i, int(m))
    perfil = BRepBuilderAPI_MakeEdge(Geom_BSplineCurve(puntos, ks, ms, spline.k)).Edge()
    pared = BRepPrimAPI_MakeRevol(perfil, gp_Ax1(_pnt(c), gp_Dir(*n)), True).Shape()
    return _con_tapas(pared, secs) if solido else pared


def _circulos_de(secs):
    """Los gp_Circ de los perfiles si cada uno es un círculo entero; si no, None."""
    from OCP.GeomAbs import GeomAbs_Circle
    salida = []
    for tipo, perfil in secs:
        if tipo != "alambre" or not BRep_Tool.IsClosed_s(perfil):
            return None
        aristas = geo._aristas_unicas(perfil)
        if len(aristas) != 1 or BRepAdaptor_Curve(aristas[0]).GetType() != GeomAbs_Circle:
            return None
        salida.append(BRepAdaptor_Curve(aristas[0]).Circle())
    return salida


def _planos_inclinados(circulos):
    return any(not circulos[0].Axis().Direction().IsParallel(q.Axis().Direction(), 1e-9) for q in circulos)


def _con_tope_inclinado(armar, circulos, condiciones, notas):
    """B-2062: el tope de peso de B-2034 entre planos inclinados. `armar(inicio, fin, notas)` da la forma con esas
    condiciones. Ahí no hay un eje para medir: «volver para atrás» es pasarse del plano del primer o del último perfil.
    Si con peso 1 también se pasa, la forma queda como se pidió."""
    centros = [_np(q.Location()) for q in circulos]
    planos = []
    for i, j in ((0, 1), (-1, -2)):                                             # la normal, mirando hacia adentro
        normal = _np(circulos[i].Axis().Direction())
        planos.append((centros[i], normal if (centros[j] - centros[i]) @ normal > 0 else -normal))

    def con(usado):
        avisos = []
        cond = [c if not c or c.get("tipo", "libre") == "libre" else
                {**c, "peso": 1 + usado * (float(c.get("peso", 1)) - 1)} for c in condiciones]
        return armar(*cond, avisos), avisos

    def pasa(forma):
        for cara in geo.caras(forma):
            s = BRepAdaptor_Surface(cara)
            if s.GetType() == GeomAbs_Plane:
                continue
            puntos = np.array([_np(s.Value(u, v)) for u in np.linspace(s.FirstUParameter(), s.LastUParameter(), 73)
                               for v in np.linspace(s.FirstVParameter(), s.LastVParameter(), 73)])
            if any(np.any((puntos - c) @ n < -_TOL_PASA) for c, n in planos):
                return True
        return False

    def sin_pasarse(usado):
        try:
            forma, avisos = con(usado)
        except geo.ErrorGeometria:                                              # con ese peso no sale: no sirve
            return None
        return None if pasa(forma) else (forma, avisos)

    elegida, avisos = con(1.0)
    con_peso = any(c and c.get("tipo", "libre") != "libre" and float(c.get("peso", 1)) != 1 for c in condiciones)
    if con_peso and pasa(elegida) and (bien := sin_pasarse(0.0)):
        bueno, malo = 0.0, 1.0
        for _ in range(10):                                                     # el peso, con error de 1/1024
            medio = (bueno + malo) / 2
            if prueba := sin_pasarse(medio):
                bien, bueno = prueba, medio
            else:
                malo = medio
        elegida, avisos = bien
        _avisar_peso(avisos, condiciones, bueno)
    if notas is not None:
        notas.extend(x for x in avisos if x not in notas)
    return elegida


_TOL_PASA = 0.01     # mm: cuánto puede asomar la pared del plano de un perfil sin contar como que se pasó (B-2062)


def _con_tapas(pared, secs):
    """El sólido que cierran la pared y las tapas planas del primer y el último perfil, o None."""
    tapas = [BRepBuilderAPI_MakeFace(secs[i][1], True).Face() for i in (0, -1)]
    resultado = coser([pared, *tapas], _TOL)
    return resultado["forma"] if resultado["es_solido"] else None


def _pared_de_circulos(circulos, muestras, x, bordes, condiciones, notas):
    """B-2038 / B-2009: la misma superficie que la solevación exacta muestreada, armada con los polos de cada círculo: el
    borde es el círculo mismo (muestreado, al unir quedaban 27-48 caras y sin Vaciado). `muestras` (perfil, punto, xyz) va a
    ángulos iguales y cierra la vuelta; `bordes` son las derivadas (primera, segunda o None) de cada extremo en esos puntos,
    o None si es libre, calculadas con el peso de `condiciones`. El extremo libre de dos perfiles sale como en
    `_solevar_coaxial`, y con planos paralelos un peso que haría volver la pared se usa en parte (B-2034). Vale si cada derivada es α·(punto − centro) + un vector fijo, que pasa tal cual a los polos (cilindro,
    cono, plano o ángulo alrededor de su círculo); si no, None."""
    from OCP.Geom import Geom_BSplineSurface
    from OCP.OCP.collections import Array1_int, Array2_double, Array2_gp_Pnt
    from scipy.interpolate import CubicSpline, make_interp_spline

    centros = [_np(q.Location()) for q in circulos]
    cuarto = (muestras.shape[1] - 1) // 4
    # la vuelta entera en un solo tramo racional de grado 5 (Chou 1995): con 4 arcos OCC la ve C0 y no la desfasa
    pesos = [5.0, 1.0, 1.0, 1.0, 1.0, 5.0]
    molde = np.array([(1, 0), (1, 4), (-3, 2), (-3, -2), (1, -4), (1, 0)], float)
    polos = np.array([c + molde @ (muestras[i][[0, cuarto]] - c) for i, c in enumerate(centros)])

    def en_polos(d, i):
        q = muestras[i] - centros[i]
        a = np.column_stack([q.ravel(), np.tile(np.eye(3), (len(q), 1))])
        sol = np.linalg.lstsq(a, d.ravel(), rcond=None)[0]
        if np.abs(a @ sol - d.ravel()).max() > 1e-4 * max(1.0, float(np.abs(d).max())):
            raise ValueError("la derivada no sale del círculo")
        return (polos[i] - centros[i]) * sol[0] + sol[1:]

    eje = _np(circulos[0].Axis().Direction())
    eje = eje if (centros[-1] - centros[0]) @ eje > 0 else -eje
    paralelos = (all(circulos[0].Axis().Direction().IsParallel(q.Axis().Direction(), 1e-9) for q in circulos)
                 and bool(np.all(np.diff([c @ eje for c in centros]) > _TOL)))
    pedidos = [1.0 if b is None else float(c.get("peso", 1)) for b, c in zip(bordes, condiciones, strict=True)]
    cero = np.zeros_like(polos[0])

    def curva_con(usado):
        w = [1 + usado * (p - 1) for p in pedidos]     # la primera derivada va con el peso; la segunda, con su cuadrado
        ext = [None if b is None else (b[0][0] * (q / p), None if b[1] is None else b[1][0] * (q / p) ** 2)
               for b, q, p in zip(bordes, w, pedidos, strict=True)]
        if len(x) == 2 and sum(b is None for b in ext) == 1:
            j = 0 if ext[0] is None else 1
            vano, largo = muestras[1] - muestras[0], x[1] - x[0]
            libre = _derivada_libre(vano, ext[1 - j][0], largo, w[1 - j], j == 0)
            if np.all(np.sum(libre * vano, axis=-1) > 0):
                ext[j] = (libre, None)
            else:
                prueba = CubicSpline(x, polos, axis=0, bc_type=tuple(
                    "not-a-knot" if b is None else (1, en_polos(b[0], i)) for i, b in zip((0, -1), ext, strict=True)))
                if np.any(prueba(x, 1) @ eje <= 0):
                    ext[j] = (vano / largo, None)
        extremos = [None if b is None else [None if d is None else en_polos(d, i) for d in b]
                    for i, b in zip((0, -1), ext, strict=True)]
        if any(b is not None and b[1] is not None for b in extremos):
            bc = [[(1, b[0]), (2, cero if b[1] is None else b[1])] if b is not None else [(2, cero), (3, cero)]
                  for b in extremos]
            return make_interp_spline(x, polos, k=5, bc_type=(bc[0], bc[1]), axis=0)
        cubica = CubicSpline(x, polos, axis=0, bc_type=tuple("not-a-knot" if b is None else (1, b[0]) for b in extremos))
        return make_interp_spline(x, polos, k=3, bc_type=tuple([(1, cubica(h, 1))] for h in (x[0], x[-1])), axis=0)

    def retrocede(curva):
        return paralelos and np.any(curva.derivative()(np.linspace(x[0], x[-1], 2001)) @ eje < -1e-9)

    try:
        curva = curva_con(1.0)
        if retrocede(curva) and not retrocede(curva_con(0.0)):
            bueno, malo = 0.0, 1.0
            for _ in range(20):
                medio = (bueno + malo) / 2
                bueno, malo = (bueno, medio) if retrocede(curva_con(medio)) else (medio, malo)
            curva = curva_con(bueno)
            _avisar_peso(notas, condiciones, bueno)
    except ValueError:
        return None
    nudos, veces = np.unique(curva.t, return_counts=True)
    red, masa = Array2_gp_Pnt(1, 6, 1, len(curva.c)), Array2_double(1, 6, 1, len(curva.c))
    for j, fila in enumerate(curva.c, 1):
        for i, (p, w) in enumerate(zip(fila, pesos, strict=True), 1):
            red.SetValue(i, j, _pnt(p))
            masa.SetValue(i, j, w)

    def lista(valores, tipo):
        salida = tipo(1, len(valores))
        for i, v in enumerate(valores, 1):
            salida.SetValue(i, v)
        return salida

    superficie = Geom_BSplineSurface(red, masa, lista([0.0, 1.0], Array1_double),
                                     lista([float(v) for v in nudos], Array1_double), lista([6, 6], Array1_int),
                                     lista([int(v) for v in veces], Array1_int), 5, curva.k)
    return BRepBuilderAPI_MakeFace(superficie, 1e-7).Face()


def _avisar_peso(notas, condiciones, usado):
    """B-2034: el aviso de que un peso alto se usó solo en parte (`usado`, de 0 = peso 1 a 1 = todo)."""
    for cond in (c for c in condiciones if c and c.get("tipo", "libre") != "libre"):
        pedido = float(cond.get("peso", 1))
        if pedido != 1 and notas is not None:
            a, b = (f"{x:g}".replace(".", ",") for x in (pedido, math.floor((1 + usado * (pedido - 1)) * 100) / 100))
            notas.append(f"{_nombre_peso(cond['tipo'])} {a} hacía volver la pared hacia atrás: se usó {b}.")
            return


def _nombre_peso(tipo):
    """El campo del peso, como lo llama el panel."""
    return "El peso de despegue" if tipo == "direccion" else "El peso de tangencia"


def _exigir_peso(tipo, peso):
    if not peso > 0:
        raise geo.ErrorGeometria(f"{_nombre_peso(tipo)} tiene que ser mayor que 0.")


def _auxiliares(sec, otra, cond, signo, exacta=False):
    """Secciones auxiliares de la condición `cond` del perfil `sec` hacia su vecino `otra`, de la más cercana a la más
    lejana. La solevación pasa por ellas: así sale con la dirección pedida (aproximación, como en la solevación sólida).
    Con `exacta` un perfil cerrado también se corre punto por punto, y el ángulo vale en todo el contorno."""
    from . import solidos_crear as sc
    tipo, peso = cond["tipo"], float(cond.get("peso", 1.0))
    _exigir_peso(tipo, peso)

    def centro(s):
        return _np(BRep_Tool.Pnt_s(s[1])) if s[0] == "vertice" else sc._centro_alambre(s[1])

    if tipo == "punto_tangente":
        if sec[0] != "vertice" or otra[0] != "alambre":
            raise geo.ErrorGeometria("«Punto tangente» pide punto y contorno.")
        return _domo(centro(sec), otra[1], peso)
    if sec[0] != "alambre":
        raise geo.ErrorGeometria("La condición pide un perfil con contorno.")
    w, c = sec[1], centro(sec)
    hacia = centro(otra) - c
    delta = peso * 0.15 * float(np.linalg.norm(hacia))
    if tipo == "direccion":
        # P-147d: como Fusion, se mide desde la normal (0 = perpendicular) y da vueltas; acá, desde el plano del perfil
        angulo = (90.0 - float(cond.get("angulo", 0.0))) % 360.0
        if not 0 < angulo < 180:
            raise geo.ErrorGeometria("El ángulo de borde va entre −90° y 90°.")
        n = _normal_seccion(w, hacia)
        if BRep_Tool.IsClosed_s(w) and not exacta:
            return [sc._auxiliar_direccion(w, n, delta, angulo, signo)]
        inclinacion = 1.0 / math.tan(math.radians(angulo))
        if BRep_Tool.IsClosed_s(w):                # hacia afuera del contorno, recorra para donde recorra
            q, t = sc._punto_en(w, 0.25)
            signo = signo * (1.0 if float(np.cross(t, n) @ (q - c)) > 0 else -1.0)
        return [_auxiliar_puntos(w, lambda _s, _q, t: _unitario(n + np.cross(t, n) * inclinacion * signo), delta)]
    if tipo not in ("tangente", "suave"):
        raise geo.ErrorGeometria(f"Condición de borde desconocida: {tipo}")
    cara = cond.get("cara")
    if cara is None:
        raise geo.ErrorGeometria("Tangente o Suave: elegí la cara vecina.")
    direccion = _direccion_alineada(w, cara, cond.get("alineacion", "libre"))
    if tipo == "tangente":
        return [_auxiliar_puntos(w, direccion, delta)]
    return [_auxiliar_puntos(w, direccion, k * delta, BRep_Tool.Surface_s(cara)) for k in (0.5, 1.5)]


def _con_condiciones(secs, inicio, fin, medias):
    """`secs` con las secciones auxiliares de las condiciones de borde del primer perfil, del último y («Dirección») de
    los de en medio (`medias`: {posición: condición}), cada una junto a su perfil y por el lado que corresponde."""
    n = len(secs)
    delante, detras = {}, {}
    for pos, cond in [(0, inicio), (n - 1, fin)] + sorted((int(k), v) for k, v in (medias or {}).items()):
        if not cond or cond.get("tipo", "libre") == "libre":
            continue
        if not 0 <= pos < n:
            raise geo.ErrorGeometria(f"No hay perfil en la posición {pos + 1}.")
        extremo = pos in (0, n - 1)
        if not extremo and cond["tipo"] != "direccion":
            raise geo.ErrorGeometria("Del primero al último: solo «Dirección».")
        if pos < n - 1:
            delante[pos] = _auxiliares(secs[pos], secs[pos + 1], cond, 1.0)
        if pos > 0:
            detras[pos] = _auxiliares(secs[pos], secs[pos - 1], cond, 1.0 if extremo else -1.0)
    salida = []
    for i, sec in enumerate(secs):
        salida += reversed(detras.get(i, []))
        salida.append(sec)
        salida += delante.get(i, [])
    return salida


def _tangente_de(e, al_final):
    """Tangente unitaria de la arista `e` en su punta de salida o de llegada, según su sentido. De la arista misma: con
    `_punto_en` a ±1e-5 una spline caía antes de la unión por los dos lados."""
    curva, al_reves = BRepAdaptor_Curve(e), e.Orientation() == TopAbs_REVERSED
    p, v = gp_Pnt(), gp_Vec()
    curva.D1(curva.LastParameter() if al_final != al_reves else curva.FirstParameter(), p, v)
    return _unitario(_np(v) * (-1.0 if al_reves else 1.0), "El perfil")


def _esquinas(alambre, n, vieja=False):
    """Índices de las `n` muestras de `alambre` donde la tangente salta más de 5° entre dos aristas."""
    from . import solidos_crear as sc
    aristas = sc._aristas_de(alambre)
    largos = np.array([sc._longitud(e) for e in aristas])
    salida = [0] if BRep_Tool.IsClosed_s(alambre) and len(aristas) > 1 else []

    for i, f in enumerate(np.cumsum(largos)[:-1] / largos.sum()):
        a, b = ((sc._punto_en(alambre, f - 1e-5)[1], sc._punto_en(alambre, f + 1e-5)[1]) if vieja
                else (_tangente_de(aristas[i], True), _tangente_de(aristas[i + 1], False)))
        if float(a @ b) < math.cos(math.radians(5.0)):
            salida.append(int(round(f * (n - 1))))
    return salida


_MUESTRAS_PERFIL = 721    # puntos por perfil para ubicar los rieles y repartir el contorno
_SECCIONES_TRAMO = 6      # secciones por las que pasa la superficie entre dos perfiles
_BANDA_RIEL = 0.1         # fracción del contorno, a cada lado de un riel, donde la superficie vuelve a él
_ESQUINAS_JUNTAS = 0.02   # fracción de un tramo entre rieles: esquinas de dos perfiles más cerca que esto son la misma
# Reparto entre rieles: sobre el riel sigue una spline periódica (sin quiebre: con uno leve el Empalme fallaba, B-2016) y
# a mitad de camino baja este tanto hacia la recta. Ajustado con tres volúmenes de Fusion (2026-12-22: 4 rieles 15208,7;
# dos desparejos 11886,7; tres a 120° 15229,5 mm³), los tres a menos de 1 %; fuera de ellos sin comprobar.
_BAJA_ENTRE_RIELES = 0.47
ESQUINAS_REDONDEADAS = "Las esquinas salieron redondeadas."
_GIRO_QUE_AVISA = math.radians(30)
TORCIDA_POR_RIEL = "El riel tuerce la sección y la angosta."


def _avance(f):
    """B-1964 y B-2139: con un riel y la sección girando, Fusion no avanza parejo sino un tercio parejo y dos tercios suave
    (medido 2026-12-24: círculo girado, 9007,61 mm³ y 0,186 a un cuarto del camino; codo, sección a 22,5°)."""
    return (f + 2.0 * f * f * (3.0 - 2.0 * f)) / 3.0


def _derivadas(q, auxiliares, sentido, peso):
    """(primera, segunda) derivada de la superficie en los puntos `q` de un perfil, a partir de sus secciones auxiliares: una da la
    dirección; dos (Suave) además la curvatura de la cara, que se lee de la parábola por los tres. `sentido` -1 en el último perfil,
    que se recorre llegando. El peso es la velocidad con que sale: 1 es la de avanzar a lo largo de la solevación."""
    v1 = auxiliares[0] - q
    t1 = np.maximum(np.linalg.norm(v1, axis=-1, keepdims=True), 1e-12)
    if len(auxiliares) == 1:
        return sentido * peso * v1 / t1, None
    v2 = auxiliares[1] - q
    t2 = np.maximum(np.linalg.norm(v2, axis=-1, keepdims=True), 1e-12)
    curva = 2.0 * (v2 / t2 - v1 / t1) / np.maximum(t2 - t1, 1e-12)
    d = v1 / t1 - curva * t1 / 2.0
    return sentido * peso * d / np.maximum(np.linalg.norm(d, axis=-1, keepdims=True), 1e-12), peso * peso * curva


def _solevar_con_rieles(secs, rieles, inicio=None, fin=None, medias=None, cerrada=False, exacta=False, *, solido=False,
                        derivas=None, arrastre=None, con_esquinas=True, vieja=False, version=3, notas=None, tope=True):
    """Rails de la solevación [SFC-REF-LOFT-DLG]: cualquier cantidad de rieles, que tocan cada perfil y terminan en el
    primero y el último (o más allá). OCC admite uno solo y con perfiles lisos, así que se arman secciones intermedias:
    cada una es la interpolación de los perfiles más un corrimiento que la lleva hasta los rieles, repartido entre ellos
    a lo largo del contorno, y se soleva entre todas. Las esquinas se conservan si en todos los perfiles caen entre los
    mismos rieles; si no, el contorno queda liso entre riel y riel. `secs` son los perfiles como ("alambre" o "vertice",
    forma): un punto en un extremo vale si los rieles llegan a él. Con `cerrada` los rieles son lazos que pasan por todos.

    Las condiciones de borde mandan en el contorno y los rieles en sus puntos: entre un riel y otro la salida es la de la
    condición (la interpolación pasa por las secciones auxiliares y ahí el corrimiento no cuenta), y en la franja `_BANDA_RIEL`
    que rodea a cada riel la superficie vuelve a él, que la superficie tiene que seguir.

    Con `exacta` Dirección, Tangente y Suave no pasan por las auxiliares: de ellas sale la derivada con que la interpolación deja
    el perfil (la segunda en Suave), y así se cumplen en el perfil, con el peso como velocidad de salida. También sirve sin rieles,
    si los perfiles son compatibles (`_exacta_posible`). `solido` agrega las tapas sobre las mismas secciones reconstruidas.

    Agujeros: en `derivas` (lista) queda `(giro, f, rumbo)`: el giro de los planos (o None), `f(i, t)`, cuánto corren en
    promedio los rieles la sección a la fracción `t` del tramo `i`, y (desde la `version` 6) hacia dónde queda el primer
    riel en cada perfil; pasado como `arrastre`, otra solevación (la de un agujero, sin rieles) se mueve y gira con esta.

    B-1967 (desde la `version` 5): con un solo riel y perfiles en planos distintos la sección gira de un plano al otro a
    medida que avanza por el riel (`_giro_de_planos`), como en Fusion; antes solo se trasladaba y un codo perdía el 14 %.
    B-2139 (desde la `version` 6): con dos o más rieles también.

    B-1964 (desde la `version` 6): con un solo riel entre dos perfiles, como en Fusion, el giro va al paso de `_avance`.
    De un plano al otro (hasta 90°), así avanza el ángulo. Si el riel da vuelta la sección en su plano, así pasa la forma
    de un perfil al otro, salvo que cada esquina siga todavía a la suya (cuadrado hasta 44°): ahí avanza parejo. Desde los
    45° cada esquina sigue a la que tiene enfrente (antes todas giraban con el riel); una esquina suelta se corre según
    cuánto quedó girado el par (ajustado con cuadrados de 45 a 135°, todos a menos de 1 %).

    `vieja` (B-2015, recetas sin `version_solevacion`, o `version` 1): el reparto de antes de B-1965 y B-1967 y la
    «Dirección» de la 0.4.0 (con signo y sin inglete ni extremo libre de Fusion, B-2162), para que un diseño guardado
    abra con la misma pieza. Desde la `version` 3, entre círculos y sin rieles la pared exacta no se muestrea
    (`_pared_de_circulos`)."""
    from scipy.interpolate import CubicSpline, make_interp_spline

    from . import solidos_crear as sc
    vieja = vieja or version < 2      # el sólido sin rieles no la pasa
    if (tope and exacta and version >= 6 and not (rieles or cerrada or vieja or medias or derivas is not None or arrastre is not None)
            and (circulos := _circulos_de(secs)) is not None and _planos_inclinados(circulos)):
        def armar(a, b, avisos):
            return _solevar_con_rieles(secs, rieles, a, b, medias, cerrada, exacta, solido=solido, version=version,
                                       notas=avisos, tope=False)
        return _con_tope_inclinado(armar, circulos, (inicio, fin), notas)
    if all(t == "vertice" for t, _f in secs):
        raise geo.ErrorGeometria("Con rieles falta un perfil que sea curva.")
    anillo = BRep_Tool.IsClosed_s(next(f for t, f in secs if t == "alambre"))
    if any(t == "alambre" and BRep_Tool.IsClosed_s(f) != anillo for t, f in secs):
        raise geo.ErrorGeometria("Perfiles todos abiertos o todos cerrados.")
    if cerrada and not all(BRep_Tool.IsClosed_s(r) for r in rieles):
        raise geo.ErrorGeometria("Los rieles deben ser lazos que cruzan todo.")
    fin_muestras = -1 if anillo else None
    m = _MUESTRAS_PERFIL - (1 if anillo else 0)
    contornos = [_muestras(f, _MUESTRAS_PERFIL)[:fin_muestras] if t == "alambre" else np.tile(_np(BRep_Tool.Pnt_s(f)), (m, 1))
                 for t, f in secs]
    for contorno, (t, f) in () if vieja else zip(contornos, secs, strict=True):   # la muestra de cada esquina, justo en el vértice
        vertices = np.array([_np(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) for v in geo._explorar(f, TopAbs_VERTEX)]) if t == "alambre" else None
        for q in _esquinas(f, _MUESTRAS_PERFIL, vieja) if t == "alambre" else ():
            contorno[q % len(contorno)] = vertices[np.argmin(np.linalg.norm(vertices - contorno[q % len(contorno)], axis=1))]
    originales = list(contornos)
    n = len(secs)
    toques, en_riel = np.empty((len(rieles), n), int), np.empty((len(rieles), n))
    for j, riel in enumerate(rieles):
        denso = _muestras(riel, 1441)
        for i, (_t, f) in enumerate(secs):
            d = BRepExtrema_DistShapeShape(f, riel)
            if not d.IsDone() or d.Value() > 0.01:
                raise geo.ErrorGeometria(f"El riel {j + 1} no toca el perfil {i + 1}.")
            q = _np(d.PointOnShape1(1))
            toques[j, i] = np.argmin(np.linalg.norm(contornos[i] - q, axis=1))
            en_riel[j, i] = np.argmin(np.linalg.norm(denso - q, axis=1)) / (len(denso) - 1)
    if cerrada:                                    # cada riel da una vuelta entera: la fracción sigue creciendo (o bajando)
        en_riel = np.unwrap(np.column_stack([en_riel, en_riel[:, 0]]) * 2 * math.pi, axis=1) / (2 * math.pi)
        if np.any(np.abs(np.abs(en_riel[:, -1] - en_riel[:, 0]) - 1.0) > 1e-3):
            raise geo.ErrorGeometria("Cada riel debe pasar por todos los perfiles.")
    giro = arrastre[0] if arrastre is not None else None
    rumbo = arrastre[2] if arrastre is not None else None    # B-1964: el agujero arranca hacia donde va el riel
    condicionado = any(c and c.get("tipo", "libre") != "libre" for c in (inicio, fin, *(medias or {}).values()))
    if rieles and version >= (5 if len(rieles) == 1 else 6) and not (cerrada or vieja or condicionado):
        giro = _giro_de_planos(secs, rieles[0], en_riel[0])
    quieto = [np.eye(3)] * n if giro is None else [giro(i, 0.0) for i in range(n)]     # cuánto hay girado en cada perfil
    # Cada perfil se recorre desde el primer riel y en el sentido en que más se parece al anterior.
    esquinas, ordenes = [], []
    for i, (t, f) in enumerate(secs):
        if t == "vertice":
            esquinas.append(set())
            ordenes.append(None)
            continue
        arranque = toques[0, i] if rieles else 0
        if rumbo:
            radios = contornos[i] - contornos[i].mean(axis=0)
            arranque = int(np.argmax(radios @ rumbo[0][i] / np.maximum(np.linalg.norm(radios, axis=1), 1e-12)))
        elif i and not rieles:                       # empieza en la esquina más cercana al arranque del perfil anterior: así se emparejan
            lugares = sorted({q % m for q in _esquinas(f, _MUESTRAS_PERFIL, vieja)}) or list(range(m))
            arranque = lugares[int(np.argmin(np.linalg.norm(contornos[i][lugares] - contornos[i - 1][0], axis=1)))]
        candidatos = [np.roll(o, -int(np.nonzero(o == arranque)[0][0])) if anillo else o for o in (np.arange(m), np.arange(m)[::-1])]

        def parecido(o, i=i):
            a, b = contornos[i][o], contornos[i - 1]
            return float(np.linalg.norm((a - a.mean(axis=0)) @ quieto[i] - (b - b.mean(axis=0)) @ quieto[i - 1]))

        orden = min(candidatos, key=parecido) if i else candidatos[0]
        if i and (rieles or rumbo) and anillo and version >= 6 and not (cerrada or vieja) and secs[i - 1][0] == "alambre":
            # B-1964: un perfil cerrado se recorre en el mismo sentido que el anterior. Girado más de 90°, el recorrido «más
            # parecido» era el contrario y la pieza salía sin volumen (Fusion la hace a 120° y 135°).
            normales = [_area_vector(c @ q) for c, q in ((contornos[i - 1], quieto[i - 1]), (contornos[i][candidatos[0]], quieto[i]))]
            coincide = float(normales[0] @ normales[1]) / max(float(np.linalg.norm(normales[0]) * np.linalg.norm(normales[1])), 1e-12)
            if abs(coincide) > 0.9:                # de canto no se sabe: queda el más parecido
                orden = candidatos[int(coincide < 0)]
        if cerrada and not rieles and i:
            orden = _sin_retorcer(secs, contornos, i, anillo, sorted({q % m for q in _esquinas(f, _MUESTRAS_PERFIL)}))
        lugar = np.empty(m, int)
        lugar[orden] = np.arange(m)
        contornos[i] = contornos[i][orden]
        toques[:, i] = lugar[toques[:, i]]
        ordenes.append(orden)
        esquinas.append({int(lugar[q % m]) for q in _esquinas(f, _MUESTRAS_PERFIL, vieja)})
    for i, (t, _f) in enumerate(secs):
        if t == "vertice":                         # un punto se reparte igual que el perfil de al lado
            vecino = 1 if i == 0 else i - 1
            toques[:, i], esquinas[i] = toques[:, vecino], esquinas[vecino]
    # B-1964: un riel que da vuelta la sección. Giro de cada perfil respecto del anterior, mirando qué punto quedó
    # emparejado con cuál.
    gira = (rieles or rumbo) and anillo and not cerrada and any(
        abs(_torsion(contornos[i] @ quieto[i], contornos[i + 1] @ quieto[i + 1])) > _GIRO_QUE_AVISA
        for i in range(n - 1) if secs[i][0] == secs[i + 1][0] == "alambre")
    # shortcut: solo como se midió en Fusion (un riel, dos perfiles curvos, sin condiciones); el resto, como antes
    medido = (version >= 6 and (len(rieles) == 1 or bool(rumbo and rumbo[1])) and n == 2 and not (cerrada or vieja or condicionado)
              and all(t == "alambre" for t, _f in secs))
    vuelta_suave = medido and gira
    if vuelta_suave and abs(_torsion(contornos[0] @ quieto[0], contornos[1] @ quieto[1])) > math.pi - 0.02:
        raise geo.ErrorGeometria("A 180° la sección se cierra sobre sí misma.")    # Fusion tampoco la hace
    enfrentadas, resto = [], 0.0
    if vuelta_suave:
        enfrentadas = _esquinas_enfrentadas(contornos[0] @ quieto[0], contornos[1] @ quieto[1], *esquinas)
        if enfrentadas and all(sorted(esquinas[0]).index(a) == sorted(esquinas[1]).index(b) for a, b in enfrentadas):
            vuelta_suave = False                   # nadie cambia de esquina: como Fusion, avanza parejo
        elif enfrentadas:                          # cuánto quedó girado cada par, en vueltas
            x, y = (c @ q - (c @ q).mean(axis=0) for c, q in zip(contornos, quieto, strict=True))
            normal = _area_vector(x) / _area_contorno(x)
            resto = float(np.mean([math.atan2(float(np.cross(x[a], y[b]) @ normal), float(x[a] @ y[b]))
                                   for a, b in enfrentadas])) / (2 * math.pi)
    # shortcut: el ángulo, solo en codos de hasta 90° (la mitad del giro, 45°): más allá sin medir, avanza parejo
    if medido and arrastre is None and giro is not None and np.trace(giro(0, 0.5)) >= 1.0 + 2.0 * math.cos(math.radians(45.5)):
        parejo = giro

        def giro(i, f):
            return parejo(i, _avance(f))

    def marcas(con_esquinas):
        """Índices que parten cada contorno en los toques (y las esquinas), o None si no se pueden emparejar así."""
        salida = []
        for i in range(n):
            cortes = {int(x) for x in toques[:, i]} | (esquinas[i] if con_esquinas else set())
            salida.append(sorted(cortes | ({0, m} if anillo else {0, m - 1})))
        lugares = {tuple(c.index(int(x)) for x in toques[:, i]) for i, c in enumerate(salida)}
        return salida if len(lugares) == 1 and len({len(c) for c in salida}) == 1 else None

    def marcas_por_fraccion():
        """Índices que parten cada contorno en tramos, o None si los rieles no tienen el mismo orden en todos los perfiles.
        Entre riel y riel se emparejan las esquinas en orden; si un perfil tiene menos (un círculo frente a una estrella),
        se lo parte a la misma fracción del tramo, como Fusion (B-1965: ninguna esquina se redondea)."""
        base = marcas(False)
        if base is None:
            return None
        if not con_esquinas:
            return base
        base = [sorted([*c, *(par[i] for par in enfrentadas)]) for i, c in enumerate(base)]
        salida = [c[:1] for c in base]
        for j in range(len(base[0]) - 1):
            propias = [sorted(q for q in esquinas[i] if c[j] < q < c[j + 1]) for i, c in enumerate(base)]
            if len({len(p) for p in propias}) > 1:
                grupos = []                    # [fracción del tramo, {perfil: índice de su esquina}]
                corre = [0.0] * n                  # B-1964: solo una esquina suelta por perfil; con dos, a 135°, sin correr
                if resto and max(len(p) for p in propias) == 1:
                    corre[1] = resto
                for f, i, q in sorted(((q - base[i][j]) / (base[i][j + 1] - base[i][j]) - corre[i], i, q)
                                      for i, p in enumerate(propias) for q in p):
                    if grupos and f - grupos[-1][0] < _ESQUINAS_JUNTAS and i not in grupos[-1][1]:
                        grupos[-1][1][i] = q
                    else:
                        grupos.append([f, {i: q}])
                margen = 0.02 if any(corre) else 0.0       # sin correr no se topa: una esquina a 1° del riel queda donde está
                propias = [[de.get(i, c[j] + min(max(f + corre[i], margen), 1.0 - margen) * (c[j + 1] - c[j])) for f, de in grupos]
                           for i, c in enumerate(base)]
            for i in range(n):
                salida[i] += [*propias[i], base[i][j + 1]]
        return salida

    tramos = (marcas(True) or marcas(False)) if vieja else marcas_por_fraccion()
    if tramos is None:
        raise geo.ErrorGeometria("Los rieles se cruzan: mantené el orden.")
    k = len(tramos[0]) - 1
    fr = np.linspace(0.0, 1.0, max(9, math.ceil(49 / k)))

    def tramo(contorno, marcas_perfil, j):
        a, b = marcas_perfil[j], marcas_perfil[j + 1]
        base = np.vstack([contorno, contorno[:1]]) if anillo else contorno
        return np.column_stack([np.interp(a + (b - a) * fr, np.arange(len(base)), base[:, c]) for c in range(3)])

    def centro(sec):
        return _np(BRep_Tool.Pnt_s(sec[1])) if sec[0] == "vertice" else sc._centro_alambre(sec[1])

    def de_auxiliar(sec):
        """(contorno de una sección auxiliar, en el orden del perfil más cercano; ese perfil)."""
        p = min((i for i, (t, _f) in enumerate(secs) if t == "alambre"), key=lambda i: np.linalg.norm(centro(secs[i]) - centro(sec)))
        a = _muestras(sec[1], _MUESTRAS_PERFIL)[:fin_muestras]
        if anillo:
            a0, b0 = a - a.mean(axis=0), originales[p] - originales[p].mean(axis=0)
            a0 = a0 * np.linalg.norm(b0[0]) / max(float(np.linalg.norm(a0, axis=1).mean()), 1e-9)
            a = np.roll(a, -int(np.argmin(np.linalg.norm(a0 - b0[0], axis=1))), axis=0)
        return a[ordenes[p]], p

    completo = _con_condiciones(secs, inicio, fin, medias) if (inicio or fin or medias) and not exacta else list(secs)
    reales = [i for i, sec in enumerate(completo) if any(sec is r for r in secs)]
    centros = np.array([centro(sec) for sec in completo])
    x = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(centros, axis=0), axis=1))])
    x_reales = x[reales]
    if cerrada:
        x_reales = np.r_[x_reales, x_reales[-1] + np.linalg.norm(centros[reales[-1]] - centros[reales[0]])]
    if np.any(np.diff(x_reales) < 1e-9):
        raise geo.ErrorGeometria("Hay dos perfiles en el mismo lugar.")
    grilla = np.array([[tramo(contornos[i], tramos[i], j) for j in range(k)] for i in range(n)])     # perfil, tramo, punto, xyz
    enderezada = grilla if giro is None else np.array([g @ m for g, m in zip(grilla, quieto, strict=True)])
    if cerrada and not rieles and version >= 6:
        sin_condicion = _vuelta_catmull_rom(x_reales, enderezada)
    else:
        sin_condicion = CubicSpline(x_reales, np.concatenate([enderezada, enderezada[:1]]) if cerrada else enderezada, axis=0,
                                    bc_type="periodic" if cerrada else "not-a-knot")

    def en_tramo(i, f):
        """La sección a la fracción `f` del tramo `i`, sin condiciones ni corrimiento (girada, si los planos giran)."""
        base = sin_condicion(x_reales[i] + (x_reales[i + 1] - x_reales[i]) * (_avance(f) if vuelta_suave else f))
        return base if giro is None else base @ giro(i, f).T
    con_condicion = None

    def contorno_aux(sec):
        contorno, p = de_auxiliar(sec)
        return np.array([tramo(contorno, tramos[p], j) for j in range(k)])

    if exacta:
        lados = [(0, 1, 1.0, inicio), (n - 1, n - 2, -1.0, fin)]

        def como_fusion(c, final):
            """(condición, signo): en un perfil cerrado Fusion no mira el signo del ángulo y, al avanzar, inclina hacia afuera
            en los dos extremos (en el último la pared llega desde adentro)."""
            if vieja or c.get("tipo") != "direccion" or not anillo:
                return c, 1.0
            return {**c, "angulo": abs((float(c.get("angulo", 0.0)) + 180.0) % 360.0 - 180.0)}, -1.0 if final else 1.0

        bordes = [None if not c or c.get("tipo", "libre") == "libre" else _derivadas(
            grilla[i], [contorno_aux(a) for a in _auxiliares(secs[i], secs[v], *como_fusion(c, i == n - 1), True)], sentido,
            float(c.get("peso", 1.0))) for i, v, sentido, c in lados]
        dirigida = any(c and c.get("tipo") == "direccion" for c in (inicio, fin))
        if version < 2 and notas is not None and dirigida and DIRECCION_VIEJA not in notas:
            notas.append(DIRECCION_VIEJA)
        rectos = [_rectos(g) if anillo and not (rieles or vieja) and k > 1 else [False] * k for g in (grilla[0], grilla[-1])]   # cada extremo, sus lados
        for (i, v, sentido, c), b in zip(lados, bordes, strict=True):
            if b is not None and any(rectos[i > 0]) and c.get("tipo") == "direccion":
                avance = sentido * _normal_seccion(secs[i][1], centro(secs[v]) - centro(secs[i]))
                b[0][:] = _inglete(grilla[i], avance, c.get("angulo", 0.0), float(c.get("peso", 1.0)), rectos[i > 0], fr)
        solos = version >= 3 and not (rieles or cerrada or vieja or derivas is not None or arrastre is not None)
        if solos and (circulos := _circulos_de(secs)) is not None:
            # B-1077: el anillo entra por acá (su agujero va aparte) y lleva la misma pared que el círculo solo
            eje = _np(circulos[0].Axis().Direction())
            if (n == 2 and dirigida and all(not c or c.get("tipo", "libre") in ("libre", "direccion") for c in (inicio, fin))
                    and np.linalg.norm(np.cross(_np(circulos[1].Location()) - _np(circulos[0].Location()), eje)) <= _TOL
                    and not _planos_inclinados(circulos)):
                if version >= 6:
                    if (forma := _solevar_coaxial(secs, inicio, fin, None, solido, True, version, notas)) is not None:
                        return forma
                elif notas is not None:
                    notas.append(DIRECCION_VIEJA)
            pared = _pared_de_circulos(circulos, grilla[:, 0], x_reales, bordes, (inicio, fin), notas)
            forma = pared if pared is None or not solido else _con_tapas(pared, secs)
            if forma is not None:
                return forma
        libres = [b is None for b in bordes]
        otro = fin if libres[0] else inicio
        if n == 2 and not (rieles or vieja) and sum(libres) == 1 and otro.get("tipo") == "direccion":
            j = libres.index(True)                 # Fusion: el extremo libre sale de la condición del otro (_derivada_libre)
            libre = _lineal(_derivada_libre(grilla[1] - grilla[0], bordes[1 - j][0], x_reales[1] - x_reales[0],
                                            float(otro.get("peso", 1.0)), j == 0), rectos[j > 0], fr)
            if np.all(np.sum(libre * (grilla[1] - grilla[0]), axis=-1) > 0):   # shortcut: como en _solevar_coaxial
                bordes[j] = (libre, None)
        if any(b is not None and b[1] is not None for b in bordes):
            cero = np.zeros_like(grilla[0])
            bc = [[(1, b[0]), (2, b[1] if b[1] is not None else cero)] if b is not None else [(2, cero), (3, cero)] for b in bordes]
            con_condicion = make_interp_spline(x_reales, grilla, k=5, bc_type=(bc[0], bc[1]), axis=0)
        else:
            con_condicion = CubicSpline(x_reales, grilla, axis=0, bc_type=tuple("not-a-knot" if b is None else (1, b[0]) for b in bordes))
    elif len(completo) > n:
        filas = []
        for sec in completo:
            if any(sec is r for r in secs):
                filas.append(grilla[next(i for i, r in enumerate(secs) if r is sec)])
            else:
                filas.append(contorno_aux(sec))
        con_condicion = CubicSpline(x, np.array(filas), axis=0)
    # A lo largo del contorno cada punto tiene una coordenada 0..1; cada riel, la del tramo donde empieza.
    coordenada = (np.arange(k)[:, None] + fr) / k
    donde = [tramos[0].index(int(a)) for a in toques[:, 0]]
    orden = np.argsort(donde)
    gs = np.array(donde, float)[orden] / k
    lejos = np.abs(coordenada[..., None] - gs)
    lejos = np.minimum(lejos, 1.0 - lejos) if anillo else lejos
    libre = np.clip(lejos.min(axis=-1, initial=1.0) / _BANDA_RIEL, 0.0, 1.0)
    libre = libre * libre * (3.0 - 2.0 * libre)                 # 0 sobre el riel, 1 lejos: ahí manda la condición

    def en_condicion(s):
        """1 en un perfil con condición, 0 desde el perfil vecino: el corrimiento de los rieles no le cambia la salida."""
        salida = 0.0
        for i, cond in [(0, inicio), (n - 1, fin), *sorted((int(a), b) for a, b in (medias or {}).items())]:
            if cond and cond.get("tipo", "libre") != "libre":
                vecino = i + (1 if s >= x_reales[i] else -1)
                if 0 <= vecino < n:
                    t = min(abs(s - x_reales[i]) / abs(x_reales[vecino] - x_reales[i]), 1.0)
                    salida = max(salida, (1.0 - t) ** 2 * (1.0 + 2.0 * t))
        return salida

    def correr(base, i, f):
        """Cuánto falta, en cada riel, para que la sección `base` (fracción `f` del tramo `i`) llegue hasta él."""
        return np.array([sc._punto_en(riel, (en_riel[j, i] + (en_riel[j, i + 1] - en_riel[j, i]) * f) % 1.0 if cerrada
                                      else en_riel[j, i] + (en_riel[j, i + 1] - en_riel[j, i]) * f)[0]
                         - (base[donde[j], 0] if donde[j] < k else base[k - 1, -1])
                         for j, riel in enumerate(rieles)])

    pasos = _SECCIONES_TRAMO * (3 if con_condicion else 1)
    # donde todos los perfiles ya tienen esquina en el riel no hay quiebre que suavizar: la mezcla solo abombaba los
    # lados y el Vaciado dejaba de andar (B-2016)
    en_esquina = all(int(toques[j, i]) % m in esquinas[i] for j in range(len(rieles)) for i in range(n))
    ts = BRepOffsetAPI_ThruSections(solido, False)
    primera = None
    torcido = notas is not None and gira      # B-1964: si además angosta, se dice (Fusion también angosta)
    areas = [_area_contorno(c) for c in contornos] if torcido else []
    angosta = False
    # B-2017: cada sección por largo de cuerda dejaba nudos apenas distintos y el kernel los juntaba todos (403 polos a lo
    # ancho en vez de 48): revisar las autointersecciones tardaba de 6 a 30 s. Los puntos ya vienen parejos.
    pareja = cerrada and not rieles and version >= 4      # la forma se mueve hasta 0,013 mm: lo guardado queda igual
    tramos_x = n if cerrada else n - 1
    for i in range(tramos_x):
        for paso in range(pasos + (i == tramos_x - 1 and not cerrada)):
            f = paso / pasos
            indice = i + 1 if paso == pasos else i
            if paso in (0, pasos) and secs[indice][0] == "vertice":
                ts.AddVertex(secs[indice][1])
                continue
            s = x_reales[i] + (x_reales[i + 1] - x_reales[i]) * f
            base = en_tramo(i, f)
            reparto = 0.0
            if rieles:
                corrimiento = correr(base, i, f)
                reparto = np.stack([np.interp(coordenada, gs, corrimiento[orden, c], period=1.0 if anillo else None) for c in range(3)], axis=-1)
                # B-1967: en línea recta entre riel y riel se perdía empuje (ver _MEZCLA_RIEL). Dos rieles en el mismo punto: recta.
                if not (vieja or en_esquina) and anillo and len(gs) > 1 and np.all(np.diff(gs) > 0):
                    vuelta = CubicSpline(np.r_[gs, gs[0] + 1.0], corrimiento[np.r_[orden, orden[0]]], bc_type="periodic", axis=0)
                    x = gs[0] + (coordenada - gs[0]) % 1.0
                    entre = np.interp(x, np.r_[gs, gs[0] + 1.0], np.arange(len(gs) + 1.0)) % 1.0    # 0 en un riel
                    reparto += (1.0 - _BAJA_ENTRE_RIELES * np.sin(np.pi * entre) ** 2)[..., None] * (vuelta(x) - reparto)
            if con_condicion is None:
                puntos = base + reparto
            else:
                peso = libre[..., None]
                puntos = base + peso * (con_condicion(s) - base) + reparto * (1.0 - peso * en_condicion(s))
            if arrastre is not None:
                puntos = puntos + arrastre[1](i, f)
            if torcido:
                angosta = angosta or _area_contorno(np.concatenate(list(puntos[:, :-1]))) < 0.9 * min(areas[i], areas[i + 1])
            # sin esquinas, una sola cara lisa: partida en los rieles, el quiebre leve rompía Vaciado y Empalme (B-2016)
            if (k == 1 or (rieles and not vieja and not any(esquinas))) and anillo:
                w = sc._alambre([_interpolar(np.concatenate(list(puntos[:, :-1])), True, pareja)])
            else:
                w = sc._alambre([_interpolar(t, pareja=pareja) for t in puntos])
            ts.AddWire(w)
            primera = primera or w
    if cerrada:
        ts.AddWire(primera)
    ts.CheckCompatibility(False)              # todas tienen las mismas aristas, en el mismo orden
    ts.Build()
    if not ts.IsDone():
        if con_esquinas and any(esquinas):      # partido por esquinas no cerró: liso entre riel y riel, como antes de B-1965
            lisa = _solevar_con_rieles(secs, rieles, inicio, fin, medias, cerrada, exacta, solido=solido, derivas=derivas,
                                       arrastre=arrastre, con_esquinas=False, version=version, notas=notas)
            if notas is not None and ESQUINAS_REDONDEADAS not in notas:     # B-2006
                notas.append(ESQUINAS_REDONDEADAS)
            return lisa
        raise geo.ErrorGeometria("No se pudo crear con esos rieles.")
    if angosta and TORCIDA_POR_RIEL not in notas:
        notas.append(TORCIDA_POR_RIEL)
    if derivas is not None:
        hacia = None
        if version >= 6 and rieles and anillo and not (cerrada or vieja):
            hacia = ([c[0] - c.mean(axis=0) for c in contornos], medido)    # cada perfil arranca en el primer riel
        derivas.append((giro, lambda i, f: correr(en_tramo(i, f), i, f).mean(axis=0), hacia))
    return ts.Shape()


def _vuelta_catmull_rom(x, valores):
    """B-1956: interpolación del solevado cerrado como en Fusion (Catmull-Rom): en cada sección la tangente sale solo de las
    dos vecinas, pesadas por la distancia a cada una. `x` son las posiciones de las secciones, con la vuelta al final.
    Cuatro círculos r5 a radio 30 dan 4100·π mm³ y, a 45°, centro en 26,52 y ancho 8,84, lo medido en Fusion (la spline
    periódica daba 29,17 y 14 373 mm³). Con separaciones desiguales el peso por distancia no está medido en Fusion."""
    from scipy.interpolate import CubicHermiteSpline

    h = np.diff(x).reshape(-1, *[1] * (valores.ndim - 1))
    sale = np.diff(np.concatenate([valores, valores[:1]]), axis=0) / h          # pendiente hacia la siguiente
    antes, llega = np.roll(h, 1, axis=0), np.roll(sale, 1, axis=0)
    tangentes = (h * llega + antes * sale) / (antes + h)
    return CubicHermiteSpline(x, np.concatenate([valores, valores[:1]]), np.concatenate([tangentes, tangentes[:1]]), axis=0)


def _giro_de_planos(secs, riel, en_riel):
    """B-1967: `giro(i, f)`, la rotación desde el primer perfil hasta la fracción `f` del tramo `i`, llevando el plano de
    cada perfil al del siguiente; None si son paralelos o no se sabe (perfil punto o no plano, riel acostado sobre uno)."""
    from scipy.spatial.transform import Rotation

    from . import solidos_crear as sc
    avance = 1.0 if en_riel[-1] >= en_riel[0] else -1.0      # el riel puede ir al revés
    normales, toques = [], []
    for (tipo, forma), f in zip(secs, en_riel, strict=True):
        plano = BRepBuilderAPI_FindPlane(forma, 1e-6) if tipo == "alambre" else None
        if plano is None or not plano.Found():
            return None
        d = plano.Plane().Axis().Direction()
        normal = np.array([d.X(), d.Y(), d.Z()])
        punto, tangente = sc._punto_en(riel, f)
        sentido = float(normal @ tangente) * avance
        if abs(sentido) < 0.1:
            return None
        normales.append(normal if sentido > 0 else -normal)
        toques.append(np.asarray(punto, float))
    vueltas, hechas = [], [np.eye(3)]
    for i in range(len(secs) - 1):
        a, b = normales[i], normales[i + 1]
        eje = np.cross(a, b)
        angulo = math.atan2(float(np.linalg.norm(eje)), float(a @ b))
        if angulo > math.pi - 1e-3:                    # codo en U: el eje lo da hacia dónde avanza el riel
            eje = np.cross(a, toques[i + 1] - toques[i])
        largo = float(np.linalg.norm(eje))
        if angulo > 1e-6 and largo > 1e-9:
            vuelta = eje / largo * angulo
            medio = sc._punto_en(riel, (en_riel[i] + en_riel[i + 1]) / 2)[1] * avance
            if float(Rotation.from_rotvec(vuelta / 2).apply(a) @ medio) < -0.5:    # más de 180°: el riel va por el otro lado
                vuelta = eje / largo * (angulo - 2 * math.pi)
        else:
            vuelta = np.zeros(3)
        vueltas.append(vuelta)
        hechas.append(Rotation.from_rotvec(vueltas[i]).as_matrix() @ hechas[i])
    if not any(np.any(v) for v in vueltas):
        return None

    def giro(i, f):
        if i == len(vueltas):
            return hechas[i]
        return Rotation.from_rotvec(vueltas[i] * f).as_matrix() @ hechas[i]

    return giro


def _area_contorno(puntos):
    """Área que encierra un contorno de puntos en orden (su vector área, para planos en cualquier dirección)."""
    return float(np.linalg.norm(_area_vector(puntos)))


def _area_vector(puntos):
    """La normal de un contorno, según en qué sentido se lo recorre, con el largo del área que encierra."""
    c = puntos - puntos.mean(axis=0)
    return 0.5 * np.cross(c, np.roll(c, -1, axis=0)).sum(axis=0)


def _torsion(a, b):
    """Cuánto gira (radianes) el contorno `b` respecto de `a`, punto con su pareja, en el plano de `a`."""
    a, b = a - a.mean(axis=0), b - b.mean(axis=0)
    normal = np.cross(a, np.roll(a, -1, axis=0)).sum(axis=0)
    normal = normal / max(float(np.linalg.norm(normal)), 1e-12)
    a, b = a - np.outer(a @ normal, normal), b - np.outer(b @ normal, normal)
    return math.atan2(float(np.cross(a, b).sum(axis=0) @ normal), float(np.sum(a * b)))


def _esquinas_enfrentadas(a, b, de_a, de_b):
    """B-1964: pares (índice en `a`, índice en `b`) de las esquinas que quedan una frente a la otra sin girar nada, en
    orden de contorno. El índice 0 de los dos es el riel: ese par ya lo pone él. En un empate (45° en un cuadrado) gana la
    de atrás en el sentido del giro, como Fusion. Si dos pares se cruzan, sobra el que dio la vuelta por el riel (cuadrado a
    más de 135°); [] si aun así se cruzan."""
    sentido, medio = 1 if _torsion(a, b) >= 0 else -1, len(a) // 2

    def adelante(q, j):                            # cuántas muestras queda `j` adelante de `q`, en el sentido del giro
        return ((j - q) * sentido + medio) % len(a) - medio

    def cruzados(pares):
        return any(x[1] >= y[1] for x, y in zip(pares, pares[1:], strict=False))
    a, b, de_b = a - a.mean(axis=0), b - b.mean(axis=0), sorted(de_b)
    pares = []
    for q in sorted(de_a - {0}) if de_b else ():
        lejos = np.linalg.norm(b[de_b] - a[q], axis=1)
        j = min((j for j, d in zip(de_b, lejos, strict=True) if d <= lejos.min() * 1.01), key=lambda j, q=q: adelante(q, j))
        if j:
            pares.append((q, j))
    if cruzados(pares):
        pares = [(q, j) for q, j in pares if (j - q) * sentido <= 0]
    return [] if cruzados(pares) else pares


def _sin_retorcer(secs, contornos, i, anillo, esquinas):
    """Cerrada sin rieles (B-1956): en qué orden recorrer el perfil `i` para que no se tuerza respecto del anterior. Se gira el
    anterior con el plano de los perfiles (un anillo da 90° por tramo) y se busca el arranque más cercano, entre las
    esquinas si las tiene. Comparar posiciones sin girar daba una pieza retorcida."""
    from . import solidos_crear as sc
    n, m = len(secs), len(contornos[i])

    def normal(j):
        centros = [sc._centro_alambre(secs[q % n][1]) for q in (j - 1, j + 1)]
        return _normal_seccion(secs[j][1], centros[1] - centros[0])

    a, b = normal(i - 1), normal(i)
    if float(a @ b) < -0.99:
        b = -b
    v, c = np.cross(a, b), float(a @ b)
    antisim = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    giro = np.eye(3) + antisim + antisim @ antisim / (1.0 + c)
    previo = (contornos[i - 1] - contornos[i - 1].mean(axis=0)) @ giro.T
    actual = contornos[i] - contornos[i].mean(axis=0)
    if anillo:
        lugares = esquinas or list(range(m))
        s = lugares[int(np.argmin(np.linalg.norm(actual[lugares] - previo[0], axis=1)))]
        candidatos = [np.roll(np.arange(m), -s), np.roll(np.arange(m)[::-1], s + 1)]
    else:
        candidatos = [np.arange(m), np.arange(m)[::-1]]
    return min(candidatos, key=lambda o: float(np.linalg.norm(actual[o] - previo)))


def _exacta_posible(secs, condiciones):
    """¿Las condiciones se pueden cumplir con derivadas? Hace falta que sean de los extremos, que no haya perfiles punto y que los
    perfiles se puedan emparejar: todos abiertos o todos cerrados y con las mismas esquinas. Si no, quedan las secciones auxiliares."""
    if any(t == "vertice" for t, _f in secs) or any(c and c.get("tipo") == "punto_tangente" for c in condiciones):
        return False
    return len({(BRep_Tool.IsClosed_s(f), len(_esquinas(f, _MUESTRAS_PERFIL))) for _t, f in secs}) == 1


def _sin_mover_la_pared(solevar):
    """B-1959: «Fusionar» solo vale si deja la forma de «Mantener». Unir cambia qué punto de un perfil se junta con cuál
    cuando los tramos cambian mucho de largo (40×10 → 10×40: −10 %); si lo encerrado (o el área, abierta) se aparta más de
    0,1 %, queda la de «Mantener». Las recetas viejas (`avisos`, versión < 6) siguen como estaban."""
    @functools.wraps(solevar)
    def envuelta(secciones, *, fusionar_tangentes=False, **kw):
        forma = solevar(secciones, fusionar_tangentes=fusionar_tangentes, **kw)
        if not fusionar_tangentes or kw.get("avisos") is not None or kw.get("version", 6) < 6:
            return forma
        try:
            suelta = solevar(secciones, fusionar_tangentes=False, **kw)
        except geo.ErrorRecursos:
            raise
        except geo.ErrorGeometria:
            return forma            # sin «Mantener» no hay con qué comparar
        medir = geo.volumen if geo.solidos(suelta) else geo.area      # no `volumen_exacto`: yerra con B-splines
        return suelta if abs(medir(forma) - medir(suelta)) > 1e-3 * abs(medir(suelta)) else forma
    return envuelta


@_sin_mover_la_pared
def solevar_superficie(secciones, *, cerrada=False, reglada=False, rieles=(), linea_central=None, condicion_inicio=None,
                       condicion_fin=None, condiciones_medias=None, fusionar_tangentes=False, condicion_exacta=False,
                       avisos=None, version=6, notas=None):
    """Solevado (loft) de superficie entre secciones [SFC-LOFT, SFC-REF-LOFT-DLG].

    Cada sección es una curva/alambre o un punto (numpy (3,), gp_Pnt o vértice) — los puntos solo
    pueden ir primero o último (End condition Sharp). `cerrada` une la última sección con la primera;
    `reglada` usa tramos rectos entre secciones.

    `condicion_inicio`, `condicion_fin` (End Condition): {"tipo": "libre"}; {"tipo": "direccion", "angulo": grados desde
    la normal del perfil (0 = perpendicular, como Fusion; da vueltas), "peso": 1} (Direction, Takeoff Angle y Takeoff Weight); {"tipo": "tangente"
    o "suave", "cara": cara cuyo borde es el perfil, "peso": 1, "alineacion": "libre", "alinear" o "superficie"} (Tangent
    G1 o Smooth G2, Tangency Weight y Free Edges, Align Edges o Align to Surface, que son de los perfiles abiertos);
    {"tipo": "punto_tangente", "peso": 1} en un perfil que es un punto (Point Tangent: cúpula; sin condición es Sharp).
    `condiciones_medias`: {posición: condición Dirección} en los perfiles de en medio.
    Las condiciones se aproximan con secciones auxiliares por las que pasa la superficie; con `condicion_exacta` Dirección, Tangente
    y Suave de los extremos fijan la derivada con que sale (ver `_exacta_posible`), sin línea central y sin perfiles de en medio.
    `rieles` (Rail): cualquier cantidad, ver `_solevar_con_rieles`. `linea_central` (Centerline): las secciones se
    mantienen normales a ella. Las dos guías se combinan con las condiciones. `fusionar_tangentes` (Tangent Edges › Merge)."""
    secciones = list(secciones)
    if len(secciones) < 2:
        raise geo.ErrorGeometria("El solevado necesita al menos dos secciones.")
    secs = []
    for i, s in enumerate(secciones):
        es_punto = isinstance(s, gp_Pnt) or (isinstance(s, TopoDS_Shape) and s.ShapeType() == TopAbs_VERTEX) \
            or (not isinstance(s, (TopoDS_Shape, list, tuple)) or
                (isinstance(s, (list, tuple)) and len(s) == 3 and all(isinstance(c, (int, float)) for c in s)))
        if es_punto:
            if 0 < i < len(secciones) - 1 or cerrada:
                raise geo.ErrorGeometria("Un punto solo va al inicio o al final.")
            if isinstance(s, TopoDS_Shape):
                v = TopoDS.Vertex(s)
            else:
                v = BRepBuilderAPI_MakeVertex(s if isinstance(s, gp_Pnt) else _pnt(s)).Vertex()
            secs.append(("vertice", v))
        else:
            secs.append(("alambre", _alambre_unico(s, f"La sección {i + 1}")))
    if cerrada and len(secciones) < 3:
        raise geo.ErrorGeometria("Un solevado cerrado pide 3 secciones o más.")
    rieles = list(rieles)
    if rieles and linea_central is not None:
        raise geo.ErrorGeometria("Elegí rieles o una línea central, no los dos.")
    guiada = bool(rieles) or linea_central is not None
    from .solidos_crear_solevacion import _exigir_puntos_utiles
    if any(t == "alambre" for t, _ in secs):      # solo puntos: lo dice su propio error más abajo
        _exigir_puntos_utiles(secs)       # B-514: un punto en el plano del perfil daba un disco, no un error
    if not (guiada or cerrada):
        from .solidos_crear import _exigir_ida
        _exigir_ida(secs)
    condiciones = any(c and c.get("tipo", "libre") != "libre"
                      for c in (condicion_inicio, condicion_fin, *(condiciones_medias or {}).values()))
    if (guiada or condiciones) and reglada:
        raise geo.ErrorGeometria("Tramos rectos: sin rieles ni condiciones.")
    if cerrada and (condiciones or linea_central is not None):
        raise geo.ErrorGeometria("Cerrada: sin condiciones ni línea central.")
    if fusionar_tangentes and avisos is None and version >= 6 and linea_central is None:      # B-1959
        from .solidos_crear_solevacion import _fundir_tangentes
        secs = _fundir_tangentes(secs)
    exacta = (condicion_exacta and condiciones and not condiciones_medias and linea_central is None
              and _exacta_posible(secs, (condicion_inicio, condicion_fin)))
    forma = None
    if condicion_exacta and not (guiada or cerrada or reglada):
        from . import solidos_crear_solevacion as sl
        forma = _solevar_coaxial(secs, condicion_inicio, condicion_fin, condiciones_medias, False, avisos is None,
                                 version, notas)
        if (forma is None and not condiciones and len(secs) == 2 and all(t == "alambre" for t, _ in secs)
                and not sl._planos_paralelos(secs)):
            forma = sl._loft_liso(secs, False, False, False, version)  # codo: la pared tampoco debe cruzar su borde
    if forma is not None:
        forma = _simplificar(forma)
        return _simplificar(geo.unificar_caras(forma)) if fusionar_tangentes else forma
    if rieles or exacta:
        forma = _solevar_con_rieles(secs, [_alambre_unico(r, "El riel") for r in rieles], condicion_inicio, condicion_fin,
                                    condiciones_medias, cerrada, exacta, vieja=avisos is not None, version=version, notas=notas)
    elif linea_central is not None:
        from . import solidos_crear as sc
        secs = _con_condiciones(secs, condicion_inicio, condicion_fin, condiciones_medias) if condiciones else secs
        forma = sc.solevar([x[1] for x in secs], linea_central=_alambre_unico(linea_central, "La línea central"), solido=False,
                           avisos=avisos, version=max(version, 6))     # antes no la pasaba: lo guardado iba con la 6
    elif condiciones and (cupula := _cupula(secs, condicion_inicio, condicion_fin, False)) is not None:
        forma = cupula
    else:
        if condiciones:
            secs = _con_condiciones(secs, condicion_inicio, condicion_fin, condiciones_medias)
        from . import solidos_crear as sc
        # SUP-4: con secciones de distinto tipo (rectángulo + círculos) el ajuste de compatibilidad es imprescindible;
        # B-419: con la misma cantidad de aristas puede correr la costura y plegarla: _loft prueba sin el ajuste.
        # B-243: con condiciones de borde no se suaviza (la lisa no reproduce el volumen de la seta).
        try:
            forma = sc._loft(secs, False, bool(reglada), cerrada, _suavizar=not condiciones, version=version)
        except geo.ErrorGeometria:
            raise geo.ErrorGeometria("No se pudo crear: revisá orden y forma.") from None
        from .solidos_crear_solevacion import ANGOSTADA, _anillo_quebrado, _estrangulada
        if notas is not None and not reglada and _estrangulada(forma, secs):
            notas.append(ANGOSTADA)
        if cerrada and not reglada and avisos is None and _anillo_quebrado(forma, secs):
            forma = _solevar_con_rieles(secs, [], cerrada=True, notas=notas,       # B-1956
                                        version=version if version >= 6 else 3)    # guardada antes: la lámina de entonces
    forma = _simplificar(forma)
    return _simplificar(geo.unificar_caras(forma)) if fusionar_tangentes else forma


def _parche_imposible(continuidad):
    """Error claro cuando el kernel no puede cumplir la continuidad pedida (SUP-1: antes salía el texto crudo
    «Geom_RectangularTrimmedSurface::V1==V2» o «BRepFill : The continuity is not G0 G1 or G2»)."""
    que = {"G1": "tangente (G1)", "G2": "de curvatura (G2)"}.get(continuidad, "de conexión (G0)")
    return geo.ErrorGeometria(
        f"Parche {que} imposible: probá G0.")


def parche(aristas_contorno, *, continuidad="G0", interior=(), soporte=None, por_arista=()):
    """Parche que cierra un contorno [SFC-PATCH].

    Contorno plano, G0 y sin guías interiores → cara plana exacta. Si no, superficie de relleno
    (BRepOffsetAPI_MakeFilling). G1/G2 necesita `soporte`: el cuerpo al que pertenecen las aristas
    (de ahí salen las caras vecinas para la tangencia). `interior`: puntos (numpy) o aristas guía
    (Interior Rails/Points). `por_arista`: pares (arista, continuidad) que reemplazan a `continuidad` en esa
    arista (Group Edges desmarcado: cada arista con la suya)."""
    por_arista = list(por_arista)
    pedidas = [continuidad] + [c for _, c in por_arista]
    for c in pedidas:
        if c not in _CONTINUIDAD:
            raise geo.ErrorGeometria(f"Continuidad desconocida: {c} (G0, G1, G2).")
    if any(c != "G0" for c in pedidas) and soporte is None:
        raise geo.ErrorGeometria("G1 y G2 piden aristas de un cuerpo.")
    if any(not BRep_Tool.IsClosed_s(w) for w in alambres(aristas_contorno)):
        raise geo.ErrorGeometria("El contorno debe ser cerrado.")   # B-66: antes, crudo del kernel
    interior = list(interior)
    if all(c == "G0" for c in pedidas) and not interior:
        ws = alambres(aristas_contorno)
        if len(ws) == 1 and BRep_Tool.IsClosed_s(ws[0]):
            mf = BRepBuilderAPI_MakeFace(ws[0], True)
            if mf.IsDone():
                return mf.Face()
        elif len(ws) > 1:                 # B-527: un anillo llega como dos lazos: el grande es el borde y el resto, huecos
            caras = [BRepBuilderAPI_MakeFace(w, True) for w in ws]
            if all(c.IsDone() for c in caras):
                grande = max(range(len(ws)), key=lambda i: geo.area(caras[i].Face()))
                mf = BRepBuilderAPI_MakeFace(ws[grande], True)
                for i, w in enumerate(ws):
                    if i != grande:
                        mf.Add(w)
                arreglo = ShapeFix_Face(mf.Face())      # deja los huecos con el sentido contrario al borde
                arreglo.Perform()
                cara = arreglo.Face()
                if geo.area(cara) < geo.area(caras[grande].Face()) - 1e-9:
                    return cara
    mapa = _mapa_aristas(soporte) if soporte is not None else None
    rel = BRepOffsetAPI_MakeFilling()
    for w in alambres(aristas_contorno):
        for e in geo._explorar(w, TopAbs_EDGE):
            e = TopoDS.Edge(e)
            vecinas = _caras_de(mapa, e) if mapa is not None else []
            cont = next((c for a, c in por_arista if a.IsSame(e)), continuidad)
            try:
                if cont != "G0":
                    if not vecinas:
                        raise geo.ErrorGeometria(
                            f"{cont}: falta la cara vecina de una arista.")
                    rel.Add(e, vecinas[0], _CONTINUIDAD[cont], True)
                else:
                    rel.Add(e, GeomAbs_C0, True)
            except geo.ErrorGeometria:
                raise
            except Exception as exc:  # noqa: BLE001 — OCC crudo («continuity is not G0 G1 or G2»): SUP-22
                raise _parche_imposible(cont) from exc
    for g in interior:
        if isinstance(g, TopoDS_Shape):
            for e in geo._explorar(g, TopAbs_EDGE):
                rel.Add(TopoDS.Edge(e), GeomAbs_C0, False)
        else:
            rel.Add(_pnt(g))
    try:
        rel.Build()
    except Exception as exc:  # noqa: BLE001 — OCC crudo («V1==V2», «continuity is not…»): SUP-1
        raise _parche_imposible(continuidad) from exc
    if not rel.IsDone():
        raise _parche_imposible(continuidad)
    return _simplificar(rel.Shape())


_rotar = geo._rotar       # rotación de Rodrigues: compartida con nucleo/construccion.py


def _extremo_de_curva(muestras, fin):
    """(punto, tangente hacia afuera, vector de curvatura) de una curva muestreada en uno de sus extremos (0 = inicio,
    1 = fin): ajuste polinómico de las últimas muestras, parametrizado por la longitud de cuerda."""
    q = (muestras[::-1] if fin == 0 else muestras)[-6:]
    sigma = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
    sigma -= sigma[-1]
    grado = min(4, len(q) - 1)
    coef = [np.polyfit(sigma, q[:, k], grado) for k in range(3)]
    d1 = np.array([c[-2] for c in coef])
    d2 = np.array([2 * c[-3] if grado >= 2 else 0.0 for c in coef])
    t = d1 / np.linalg.norm(d1)
    return q[-1], t, (d2 - np.dot(d2, t) * t) / np.dot(d1, d1)


def _en_arco(extremo, s):
    """Punto a longitud de arco `s` del extremo por su circunferencia osculatriz (exacta en rectas y arcos; s < 0 vuelve
    sobre la curva) y la derivada del punto respecto de `s`."""
    p, t, c = extremo
    k = np.linalg.norm(c)
    if k < 1e-9:
        return p + s * t, t
    n = c / k
    return p + np.sin(k * s) / k * t + (1 - np.cos(k * s)) / k * n, np.cos(k * s) * t + np.sin(k * s) * n


def _cruce_de_extremos(ei, ej):
    """(si, sj): largos de arco con que dos curvas se encuentran, cada una prolongada (>0) o recortada (<0) por su
    circunferencia osculatriz. Newton desde el cruce de las tangentes. None si las tangentes son paralelas o las curvas
    no se cruzan (no están en un mismo plano)."""
    if np.linalg.norm(np.cross(ei[1], ej[1])) <= 1e-6:
        return None
    s = np.linalg.lstsq(np.column_stack([ei[1], -ej[1]]), ej[0] - ei[0], rcond=None)[0]
    for _ in range(30):
        (pi, di), (pj, dj) = _en_arco(ei, s[0]), _en_arco(ej, s[1])
        paso = np.linalg.lstsq(np.column_stack([di, -dj]), pj - pi, rcond=None)[0]
        s = s + paso
        if np.linalg.norm(paso) < 1e-12:
            break
    resto = np.linalg.norm(_en_arco(ei, s[0])[0] - _en_arco(ej, s[1])[0])
    return (s[0], s[1]) if resto < 1e-6 * (1 + np.linalg.norm(ei[0] - ej[0])) else None


def _mover_extremo(muestras, extremo, s, fin):
    """La curva muestreada con su extremo `fin` llevado a longitud de arco `s` del actual: prolongada por el arco
    osculatriz o recortada (se descartan las muestras que quedan más allá)."""
    q = muestras[::-1] if fin == 0 else muestras
    if len(q) == 2:
        if s <= -np.linalg.norm(q[1] - q[0]):
            raise geo.ErrorGeometria("Ingletes: usá una distancia menor.")
        q = np.array([q[0], _en_arco(extremo, s)[0]])
    elif s >= 0:
        q = np.vstack([q, [_en_arco(extremo, s * k / 4)[0] for k in range(1, 5)]])
    else:
        largo = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        quedan = largo < largo[-1] + s - 0.25 * largo[-1] / (len(q) - 1)
        if quedan.sum() < 3:
            raise geo.ErrorGeometria("Ingletes: usá una distancia menor.")
        q = np.vstack([q[quedan], _en_arco(extremo, s)[0]])
    return q[::-1] if fin == 0 else q


def _lejanos_ingleteados(registros, distancia):
    """Bordes lejanos de las caras regladas con las esquinas ingleteadas (Mitered Corners): en cada vértice donde se
    tocan dos aristas (rectas, arcos o curvas), los bordes lejanos de las dos caras se prolongan o se recortan por su
    propia curva hasta cortarse, y la esquina queda en ángulo vivo. Devuelve ({registro: puntos del borde lejano} solo de
    los registros que cambian, [vértices que quedaron sin cortar]): una esquina queda sin cortar si sus bordes lejanos no
    coinciden y no se cruzan (curvas que no están en un plano, tangentes paralelas) o si en ella se juntan más de dos aristas."""
    lejos = [puntos + distancia * dirs for _, _, dirs, puntos, _ in registros]
    extremos = [(_extremo_de_curva(f, 0), _extremo_de_curva(f, 1)) for f in lejos]
    por_vertice = {}
    for i, (_, _, _, puntos, _) in enumerate(registros):
        for fin in (0, 1):
            por_vertice.setdefault(tuple(np.round(puntos[-fin], 5)), []).append((i, fin))
    movidos, sin_cortar = {}, []
    for lista in por_vertice.values():
        if len(lista) < 2:
            continue
        largos = _cruce_de_extremos(extremos[lista[0][0]][lista[0][1]], extremos[lista[1][0]][lista[1][1]])             if len(lista) == 2 else None
        if largos is None:
            lejanos = np.array([extremos[k][fin][0] for k, fin in lista])
            if np.max(np.linalg.norm(lejanos - lejanos[0], axis=1)) > 1e-6:
                sin_cortar.append(registros[lista[0][0]][3][-lista[0][1]])
            continue
        for (k, fin), s in zip(lista, largos, strict=True):
            movidos[k] = _mover_extremo(movidos.get(k, lejos[k]), extremos[k][fin], s, fin)
    return movidos, sin_cortar


def _borde_por_puntos(puntos, params):
    """Arista por `puntos` con parámetros crecientes `params`: un segmento si son dos, si no una B-spline cúbica."""
    if len(puntos) == 2:
        return BRepBuilderAPI_MakeEdge(_pnt(puntos[0]), _pnt(puntos[1])).Edge()
    n_m = len(puntos)
    arr, par = Array1_gp_Pnt(1, n_m), Array1_double(1, n_m)
    for k, (pt, u) in enumerate(zip(puntos, params, strict=True)):
        arr.SetValue(k + 1, _pnt(pt))
        par.SetValue(k + 1, float(u))
    return BRepBuilderAPI_MakeEdge(GeomAPI_PointsToBSpline(arr, par, 3, 8, GeomAbs_C2, 1e-6).Curve()).Edge()


def reglada(aristas, distancia, angulo=0.0, *, tipo="normal", direccion=None, referencia=None, ingletear=False,
            alternas=False, avisos=None):
    """Superficie reglada desde aristas [SFC-RULED].

    `distancia` negativa invierte el lado en todos los tipos; se rechaza si la inversión se cruza.
    `tipo`: "normal" (sale perpendicular a la cara de la arista), "tangente" (sigue a la cara, hacia
    afuera del material) o "direccion" (hacia `direccion`). `angulo` (grados) gira la dirección
    alrededor de la arista. `referencia`: el cuerpo que contiene las aristas (para hallar su cara) o
    un `geo.Plano` si son curvas de boceto; con plano, "tangente" va a la derecha del recorrido.
    `ingletear` (Mitered Corners): las caras de aristas (rectas, arcos o curvas) que se tocan en una esquina se cortan
    en ángulo vivo en vez de dejar cada una su borde; donde las dos curvas siguen tangentes no hay esquina que cortar. `alternas` (Alternate Faces): con una arista compartida por dos caras, usa la
    otra cara para la dirección. Sin `ingletear`, cada arista da su propia cara. `avisos`: lista donde se anota el texto
    de lo que quedó a medias (hoy, las esquinas que no se pudieron cortar)."""
    if tipo not in ("normal", "tangente", "direccion"):
        raise geo.ErrorGeometria(f"Tipo reglado desconocido: {tipo}")
    if abs(distancia) < 1e-9:
        raise geo.ErrorGeometria("La distancia no puede ser cero.")
    d_fija = None
    if tipo == "direccion":
        d_fija = _unitario(direccion if direccion is not None else (0, 0, 0), "La dirección")
    plano = referencia if isinstance(referencia, geo.Plano) else None
    mapa = _mapa_aristas(referencia) if isinstance(referencia, TopoDS_Shape) else None
    ang = math.radians(angulo)
    registros = []
    for w in alambres(aristas):
        for e in geo._explorar(w, TopAbs_EDGE):
            e = TopoDS.Edge(e)
            if BRep_Tool.Degenerated_s(e):
                continue
            ef = _copia_adelante(e)
            cara = None
            if tipo != "direccion" and plano is None:
                vecinas = _caras_de(mapa, e) if mapa is not None else []
                if not vecinas:
                    raise geo.ErrorGeometria("Normal/tangente: indicá la referencia.")
                cara = vecinas[1] if alternas and len(vecinas) > 1 else vecinas[0]
                invertida = _orientacion_en(cara, e) == TopAbs_REVERSED
            else:
                invertida = False
            curva = BRepAdaptor_Curve(e)
            u0, u1 = curva.FirstParameter(), curva.LastParameter()
            recta = curva.GetType() == GeomAbs_Line
            n_m = 2 if recta and (cara is None or BRepAdaptor_Surface(cara).GetType() == GeomAbs_Plane) else 41
            params = [u0 + (u1 - u0) * i / (n_m - 1) for i in range(n_m)]
            c2d = BRepAdaptor_Curve2d(e, cara) if cara is not None else None
            sup = BRepAdaptor_Surface(cara) if cara is not None else None
            dirs, puntos = [], []
            for u in params:
                p, v = gp_Pnt(), gp_Vec()
                curva.D1(u, p, v)
                t = _unitario(_np(v), "La tangente de la arista") * (-1 if invertida else 1)
                if cara is not None:
                    uv = c2d.Value(u)
                    ps, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
                    sup.D1(uv.X(), uv.Y(), ps, du, dv)
                    n_sup = _unitario(np.cross(_np(du), _np(dv)), "La normal de la cara")
                    n_cara = -n_sup if cara.Orientation() == TopAbs_REVERSED else n_sup
                    afuera = np.cross(t, n_sup)
                elif plano is not None:
                    n_cara = plano.normal
                    afuera = np.cross(t, n_cara)
                else:
                    n_cara = afuera = None
                d0 = {"normal": n_cara, "tangente": afuera, "direccion": d_fija}[tipo]
                dirs.append(_rotar(_unitario(d0), t, ang))
                puntos.append(_np(p))
            registros.append((ef, params, np.array(dirs), np.array(puntos), recta))
    lejos, sin_cortar = _lejanos_ingleteados(registros, distancia) if ingletear else ({}, [])
    if sin_cortar and avisos is not None:
        donde = ", ".join(str([round(float(c), 3) for c in q]) for q in sin_cortar[:3]) + ("…" if len(sin_cortar) > 3 else "")
        avisos.append(f"{len(sin_cortar)} {'esquina quedó' if len(sin_cortar) == 1 else 'esquinas quedaron'} sin cortar en "
                      f"ángulo vivo (en {donde} mm): los bordes de sus caras no se cruzan en un plano, o ahí se juntan más "
                      "de dos aristas, y cada cara conserva su borde.")
    caras = []
    for i, (ef, params, dirs, puntos, _) in enumerate(registros):
        if i in lejos:
            cuerda = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(lejos[i], axis=0), axis=1))])
            otra = _borde_por_puntos(lejos[i], cuerda)
        elif np.max(np.linalg.norm(dirs - dirs[0], axis=1)) < 1e-9:
            otra = TopoDS.Edge(geo.trasladar(ef, dirs[0] * distancia))
        else:
            otra = _borde_por_puntos(puntos + distancia * dirs, params)
        caras.append(BRepFill.Face_s(ef, otra))
    if len(caras) > 1:
        # B-392: la fusión general hace compartir el vértice a las caras que solo se tocan en una esquina (sin él,
        # cada esquina contaba como autointersección); si además parte alguna cara, es que se cruzan.
        gf = BOPAlgo_Builder()
        for c in caras:
            gf.AddArgument(c)
        gf.Perform()
        if not gf.HasErrors():
            unidas = geo.caras(gf.Shape())
            if len(unidas) != len(caras):
                raise geo.ErrorGeometria("Las caras de la superficie reglada se cruzan entre sí. "
                                         + ("C" if ingletear else "Activá Esquinas en inglete, c")
                                         + "ambiá el ángulo o la distancia, o hacé cada arista en una superficie aparte.")
            caras = unidas
    resultado = _coser_caras(caras)
    if resultado.IsNull() or not geo.es_valida(resultado):
        raise geo.ErrorGeometria("Reglada inválida: cambiá distancia o ángulo.")
    if distancia < 0:
        _exigir_sin_cruces(resultado, 5.0, "La reglada se cruza: reducí la distancia.", avisos)
    elif avisos is not None and len(caras) == 1 and geo.es_forma_libre(resultado):    # solo el comando Reglada (`avisos`), no Extender
        # B-1403: ángulo fuerte sobre una arista curva. Una cara sola (con varias, las vecinas se tocan y cuentan de más).
        # shortcut: pasando de 10 m no se revisa (B-1400: una reglada enorme tardaba 2 s más al guardar y reabrir); avisa.
        if distancia < 1e4:
            _exigir_sin_cruces(resultado, 2.0, "La reglada se cruza: bajá ángulo o distancia.", avisos)
        else:
            avisos.append(SIN_REVISAR_CRUCES)
    return resultado


SIN_REVISAR_CRUCES = "No se comprobó si la reglada se cruza."
_POLOS_REGLADA_CHICA = 200      # B-1697: la del caso tiene 78 y se analiza en 0,4 s
_PLAZO_REGLADA_CHICA = 10.0     # s, con el arranque del proceso aparte (varios segundos en una máquina lenta)


def _exigir_sin_cruces(forma, plazo, mensaje, avisos):
    """Rechaza la reglada que se cruza sola. B-1697: con 2 s, contando el arranque del proceso aparte, en una máquina
    lenta o cargada no había conteo y la reglada cruzada se aceptaba sin decir nada: una chica espera más, una grande
    sigue con `plazo` (BOPAlgo puede tardar minutos aun en caras chicas: el tope no se saca). Sin conteo, se avisa."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_BSplineSurface
    from . import aislado, revision
    sups = [BRepAdaptor_Surface(c) for c in geo.caras(forma)]
    polos = sum(s.BSpline().NbUPoles() * s.BSpline().NbVPoles() for s in sups if s.GetType() == GeomAbs_BSplineSurface)
    if polos <= _POLOS_REGLADA_CHICA:
        plazo = max(plazo, _PLAZO_REGLADA_CHICA)
    cantidad, _, completo = revision._autointersecciones_seguras(forma, 1, plazo)
    if cantidad:
        raise geo.ErrorGeometria(mensaje)
    if not completo and avisos is not None and not aislado.EN_PREVIA:     # B-644: la previa no analiza; avisa Aceptar
        avisos.append(SIN_REVISAR_CRUCES)


def direccion_reglada(arista, referencia, tipo, angulo=0.0):
    """Dirección unitaria con la que `reglada` sale de `arista` en su punto medio (la flecha de distancia del comando).
    None si `tipo` es «direccion» (la fija el usuario) o la arista no tiene cara vecina ni plano."""
    if tipo not in ("normal", "tangente"):
        return None
    plano = referencia if isinstance(referencia, geo.Plano) else None
    arista = TopoDS.Edge(arista)
    cara, invertida = None, False
    if plano is None:
        vecinas = _caras_de(_mapa_aristas(referencia), arista) if isinstance(referencia, TopoDS_Shape) else []
        if not vecinas:
            return None
        cara = vecinas[0]
        invertida = _orientacion_en(cara, arista) == TopAbs_REVERSED
    curva = BRepAdaptor_Curve(arista)
    u = (curva.FirstParameter() + curva.LastParameter()) / 2
    p, v = gp_Pnt(), gp_Vec()
    curva.D1(u, p, v)
    t = _unitario(_np(v), "La tangente de la arista") * (-1 if invertida else 1)
    if cara is not None:
        uv = BRepAdaptor_Curve2d(arista, cara).Value(u)
        ps, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
        BRepAdaptor_Surface(cara).D1(uv.X(), uv.Y(), ps, du, dv)
        n_sup = _unitario(np.cross(_np(du), _np(dv)), "La normal de la cara")
        n_cara, afuera = (-n_sup if cara.Orientation() == TopAbs_REVERSED else n_sup), np.cross(t, n_sup)
    else:
        n_cara = plano.normal
        afuera = np.cross(t, n_cara)
    return _rotar(_unitario(n_cara if tipo == "normal" else afuera), t, math.radians(angulo))


def _desfase_imposible(original, resultado, distancia, *, engrosado=False):
    """True si el kernel no dejó cada cara desfasada a `distancia` de `original`. Pasa cuando la distancia supera el
    radio de curvatura del lado del desfase: la superficie se da vuelta por el centro (un cilindro de radio 10
    desfasado 12 mm hacia adentro quedaba de radio 2, a 8 mm del original) o se reduce a una línea (desfasado 10 mm).
    En un engrosado también valen las caras que tocan el original (la de partida y los bordes)."""
    d = abs(distancia)
    # B-1033: solo es un descarte de área ~0, vale la integral sin la malla de control de `geo.area`: sobre la piel mal
    # formada que a veces da la unión afilada de una solevación, la malla tardaba 6,6 s de los 12 s de este chequeo.
    from OCP.BRepGProp import BRepGProp
    if geo._integral(resultado, BRepGProp.SurfaceProperties_s) <= 1e-9 * geo._integral(original, BRepGProp.SurfaceProperties_s):
        return True             # B-514: una esfera de radio 0,01 (-9,99 mm) es válida, como el toroide
    if not engrosado and geo.solidos(original) and \
            geo.volumen_exacto(resultado) <= 1e-9 * abs(geo.volumen_exacto(original)):
        return True             # un cuerpo desfasado hasta la mitad de su grosor queda chato (o «al revés»)
    borde = geo.compuesto(geo.caras(original))     # la superficie, no el sólido: adentro de un sólido la distancia es 0
    medida = BRepExtrema_DistShapeShape()
    medida.LoadS2(borde)
    medida.SetMultiThread(engrosado and geo.PARALELO)
    for cara in geo.caras(resultado):
        try:        # B-984: con la esquina redondeada de un perno con ranura el constructor ya tira StdFail_NotDone
            medida.LoadS1(cara)
            medida.Perform()
        except Exception:  # noqa: BLE001 — la medida no llegó: igual que `not IsDone`
            continue
        if not medida.IsDone():
            continue
        x = medida.Value()
        if x < d * (1 - 1e-3) - 1e-6 and not (engrosado and x <= 1e-4 * max(1.0, d)):
            return True
    return False


def _piel_desfasada(forma, distancia, junta):
    """La piel desfasada del kernel (MakeOffsetShape), o None si no salió."""
    off = BRepOffsetAPI_MakeOffsetShape()
    try:
        off.PerformByJoin(forma, float(distancia), 1e-6, BRepOffset_Skin, False, False, junta)
    except Exception:  # noqa: BLE001 — fallos de OCC sin texto útil: rige el mensaje del desfase
        return None
    return _simplificar(off.Shape()) if off.IsDone() and not off.Shape().IsNull() else None


def _se_pliega(forma, distancia):
    """B-1780: True si en algún punto la lámina se curva hacia el lado del desfase con un radio menor que la distancia:
    ahí el desfase se da vuelta sobre sí mismo (el kernel tardaba 112 s en decirlo). Una muestra de 21 × 21 por cara."""
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.gp import gp_Pnt2d
    from OCP.TopAbs import TopAbs_OUT
    for cara in geo.caras(forma):
        superficie = BRepAdaptor_Surface(cara)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        hacia = -distancia if cara.Orientation() == TopAbs_REVERSED else distancia
        for u in np.linspace(u0, u1, 21):
            for v in np.linspace(v0, v1, 21):
                # En una cara recortada no vale lo que se quitó.
                if BRepClass_FaceClassifier(cara, gp_Pnt2d(float(u), float(v)), 1e-9).State() == TopAbs_OUT:
                    continue
                punto = BRepLProp_SLProps(superficie, float(u), float(v), 2, 1e-9)
                if punto.IsCurvatureDefined() and max(hacia * punto.MaxCurvature(), hacia * punto.MinCurvature()) > 1.001:
                    return True
    return False


def _por_banda(forma, armar):
    """B-1780: en una lámina con aristas tangentes en un tramo y vivas en otro (`_arista_mixta`: la solevación de un
    círculo a un polígono) la unión afilada del kernel tarda de 2 s a minutos y da una piel inválida o cruzada; ahí
    `armar(engrosar_reglada, copia)` la construye parche por parche. None (no salió): sigue el kernel."""
    try:
        from . import engrosar_reglada
        return armar(engrosar_reglada, BRepBuilderAPI_Copy(forma).Shape())
    except Exception:  # noqa: BLE001 — vía rápida: el camino de siempre conserva el error útil
        return None


def desfasar_superficie(forma, distancia, *, tipo="agudo", avisos=None):
    """Superficie desfasada [SFC-OFFSET] (BRepOffsetAPI_MakeOffsetShape). Distancia positiva = hacia
    la normal. `tipo`: "agudo" (Sharp Offset) o "redondeado" (Rounded Offset)."""
    if abs(distancia) < 1e-9:
        raise geo.ErrorGeometria("La distancia de desfase no puede ser cero.")
    junta = {"agudo": GeomAbs_Intersection, "redondeado": GeomAbs_Arc}.get(tipo)
    if junta is None:
        raise geo.ErrorGeometria(f"Tipo de desfase desconocido: {tipo}")
    if _punta_de_cono(forma):
        raise geo.ErrorGeometria("El desfase falló: " + _PUNTA_DE_CONO)
    from . import revision                  # local: revision carga medio núcleo
    from .solidos_modificar import _arista_mixta    # local: solidos_modificar carga medio núcleo
    if tipo == "agudo" and _arista_mixta(forma):
        banda = _por_banda(forma, lambda er, f: er.desfasar_banda(f, distancia))
        if banda is not None and not _desfase_imposible(forma, banda, distancia):
            cantidad, problemas, completo = revision._autointersecciones_seguras(banda, 1, 5.0)
            if not cantidad:
                if not completo and avisos is not None and problemas:
                    avisos.append(problemas[0]["mensaje"])
                return banda
        # En un sólido las tapas podrían recortar el pliegue: ahí decide el kernel.
        if not geo.solidos(forma) and _se_pliega(forma, distancia):
            raise geo.ErrorGeometria(f"Desfase de {abs(distancia):g} mm: se cruza sola.")
    resultado = _piel_desfasada(forma, distancia, junta)
    mal = resultado is None or _desfase_imposible(forma, resultado, distancia)
    if mal:
        # B-984: con la cara cerrada de un cilindro cortado (perno con ranura) el kernel no sale; partida en dos, sí
        from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideClosed
        partir = ShapeUpgrade_ShapeDivideClosed(forma)
        partir.SetNbSplitPoints(1)
        if partir.Perform():
            resultado = _piel_desfasada(partir.Result(), distancia, junta)
            mal = resultado is None or _desfase_imposible(forma, resultado, distancia)
    # B-171: un desfase enorme puede cruzarse consigo mismo sin que lo vea _desfase_imposible.
    # B-855: si el análisis no llega (frío), no se rechaza (una operación que hoy anda no puede fallar porque la
    # compuerta no llegó a contar): con `avisos` queda el aviso de 1 renglón, igual frío y caliente.
    if mal:
        raise geo.ErrorGeometria(f"Desfase de {abs(distancia):g} mm: se cruza sola.")
    cantidad, problemas, completo = revision._autointersecciones_seguras(resultado, 1, 5.0)
    if cantidad:
        raise geo.ErrorGeometria(f"Desfase de {abs(distancia):g} mm: se cruza sola.")
    if not completo and avisos is not None and problemas:   # el abortado sin problemas no deja mensaje
        avisos.append(problemas[0]["mensaje"])
    return resultado


def primitiva_superficie(solido):
    """Primitivas de superficie [SFC-BOX … SFC-COIL]: el cascarón (caras) de un sólido primitivo
    (geo.caja, geo.cilindro, geo.esfera, geo.toroide o una espiral sólida)."""
    cascarones = [TopoDS.Shell(BRepBuilderAPI_Copy(s).Shape()) for s in geo._explorar(solido, TopAbs_SHELL)]
    if not cascarones:
        raise geo.ErrorGeometria("La forma no tiene cascarones.")
    return _juntar(cascarones)


def _filetear_cantos(forma, aristas, valor, clase_api, sustantivo, parametro, grupo=None, cadena_tangente=False,
                     solo_elegidas=False):
    """Empalme (MakeFillet) o chaflán (MakeChamfer) de aristas: misma mecánica, cambia la clase OCC [SFC-FILLET-CHAMFER].
    SUP-28: con `grupo` (tipo de radio o de chaflán, esquina…) o `cadena_tangente`, pasados los chequeos de superficie lo
    hace el empalme o el chaflán del sólido, que ya tienen esas opciones (Fusion usa el mismo diálogo)."""
    if valor <= 0:
        raise geo.ErrorGeometria(f"El {parametro} del {sustantivo} debe ser positivo.")
    op = clase_api(forma)
    mapa = _mapa_aristas(forma)
    for e in _formas(aristas):
        if len(_caras_de(mapa, TopoDS.Edge(e))) < 2:
            raise geo.ErrorGeometria(f"Para el {sustantivo}: arista de dos caras.")
        # con cuerda o variable `valor` no es EL radio: esos los revisa el empalme del sólido
        if clase_api is BRepFilletAPI_MakeFillet and (grupo or {}).get("tipo", "constante") == "constante":
            from .solidos_modificar import _rechazar_cara_justa
            geo.rechazar_radio_de_arco(TopoDS.Edge(e), float(valor))
            _rechazar_cara_justa(forma, TopoDS.Edge(e), float(valor))
        op.Add(float(valor), TopoDS.Edge(e))
    solo_elegidas = solo_elegidas and not cadena_tangente
    if grupo is not None or cadena_tangente or solo_elegidas:
        from . import solidos_modificar as sm
        g = dict(grupo or {}, aristas=[TopoDS.Edge(e) for e in _formas(aristas)])
        if clase_api is BRepFilletAPI_MakeFillet:
            avisos = g.pop("avisos", None)
            return _simplificar(sm.empalme(forma, [dict({"radio": float(valor)}, **g)], cadena_tangente=cadena_tangente,
                                           avisos=avisos, solo_elegidas=solo_elegidas))
        esquina = g.pop("esquina", "chaflan")
        return _simplificar(sm.chaflan(forma, [dict({"distancia": float(valor)}, **g)],
                                       cadena_tangente=cadena_tangente, esquina=esquina, solo_elegidas=solo_elegidas))
    # OCC lanza Standard_Failure con mensajes poco útiles
    try:
        op.Build()
    except Exception as exc:  # noqa: BLE001
        raise geo.ErrorGeometria(f"El {sustantivo} falló (¿{parametro} demasiado grande?).") from exc
    if not op.IsDone():
        raise geo.ErrorGeometria(f"El {sustantivo} falló: ¿{parametro} muy grande?")
    return _simplificar(op.Shape())


def empalme_superficie(forma, aristas, radio, grupo=None, cadena_tangente=False, solo_elegidas=False):
    """Empalme (Fillet) de aristas compartidas por dos caras de un cuerpo de superficie [SFC-FILLET-CHAMFER].
    `grupo`: tipo de radio (constante, cuerda, variable con `radios`) y esquina, como un conjunto de
    `solidos_modificar.empalme`; `cadena_tangente` suma las aristas tangentes. `solo_elegidas`: con la cadena apagada,
    solo lo elegido (B-2154; sin él OpenCascade se la lleva entera)."""
    return _filetear_cantos(forma, aristas, radio, BRepFilletAPI_MakeFillet, "empalme", "radio", grupo, cadena_tangente,
                            solo_elegidas)


def chaflan_superficie(forma, aristas, distancia, grupo=None, cadena_tangente=False, solo_elegidas=False):
    """Chaflán en aristas de un cuerpo de superficie [SFC-FILLET-CHAMFER]. `grupo`: tipo (distancia igual, dos
    distancias, distancia y ángulo), `distancia2`, `angulo`, `voltear` y `esquina` (chaflan, inglete, mezcla), como
    `solidos_modificar.chaflan`; `cadena_tangente` suma las aristas tangentes; `solo_elegidas`, como en el empalme."""
    return _filetear_cantos(forma, aristas, distancia, BRepFilletAPI_MakeChamfer, "chaflán", "distancia", grupo,
                            cadena_tangente, solo_elegidas)


# ---------------------------------------------------------------- modificar
def _herramienta(herramienta, forma):
    if isinstance(herramienta, geo.Plano):
        return _cara_plana_grande(herramienta, _tam_referencia(forma))
    if isinstance(herramienta, TopoDS_Shape):
        return herramienta
    return geo.compuesto(_formas(herramienta))


def regiones_recorte(forma, herramienta):
    """Parte la superficie con la herramienta (superficie, `geo.Plano` o aristas) y devuelve las
    regiones resultantes, cada una como cara o cascarón (para elegir cuál quitar)."""
    tool = _herramienta(herramienta, forma)
    sp = BRepAlgoAPI_Splitter()
    args, tools = List_TopoDS_Shape(), List_TopoDS_Shape()
    args.Append(forma)
    tools.Append(tool)
    sp.SetArguments(args)
    sp.SetTools(tools)
    sp.Build()
    if not sp.IsDone():
        raise geo.ErrorGeometria("No se pudo partir la superficie.")
    caras = geo.caras(sp.Shape())
    # Regiones = caras conectadas por aristas que NO están sobre la herramienta (las del corte separan).
    mapa = _mapa_aristas(sp.Shape())
    padre = list(range(len(caras)))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    def pos(cara):
        return next(i for i in range(len(caras)) if caras[i].IsSame(cara))

    for k in range(1, mapa.Extent() + 1):
        arista = TopoDS.Edge(mapa.FindKey(k))
        vecinas = [TopoDS.Face(f) for f in geo.lista_occ(mapa.FindFromIndex(k))]
        if len(vecinas) < 2:
            continue
        curva = BRepAdaptor_Curve(arista)
        medio = curva.Value((curva.FirstParameter() + curva.LastParameter()) / 2)
        dist = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(medio).Vertex(), tool)
        if dist.IsDone() and dist.Value() < 1e-5:
            continue
        a = pos(vecinas[0])
        for f in vecinas[1:]:
            padre[raiz(pos(f))] = raiz(a)
    grupos = {}
    for i, c in enumerate(caras):
        grupos.setdefault(raiz(i), []).append(c)
    return [_coser_caras(g) for g in grupos.values()]


def recortar(forma, herramienta, punto_a_quitar):
    """Recorte [SFC-TRIM]: parte la superficie con la herramienta y quita la región más cercana a
    `punto_a_quitar` (el clic del usuario sobre la parte a eliminar)."""
    regiones = regiones_recorte(forma, herramienta)
    if len(regiones) < 2:
        raise geo.ErrorGeometria("La herramienta no corta la superficie.")
    v = BRepBuilderAPI_MakeVertex(_pnt(punto_a_quitar)).Vertex()
    distancias = [BRepExtrema_DistShapeShape(v, r).Value() for r in regiones]
    quitar = int(np.argmin(distancias))
    return _coser_caras([c for i, r in enumerate(regiones) if i != quitar for c in geo.caras(r)])


def _limites_naturales(cara):
    """Límites UV de la superficie; donde es infinita (plano, cilindro en v) se usan los de la cara."""
    sup = BRep_Tool.Surface_s(cara)
    nu0, nu1, nv0, nv1 = sup.Bounds()
    cu0, cu1, cv0, cv1 = BRepTools.UVBounds_s(cara)
    infinito = 1e50
    return (cu0 if nu0 < -infinito else nu0, cu1 if nu1 > infinito else nu1,
            cv0 if nv0 < -infinito else nv0, cv1 if nv1 > infinito else nv1), sup


def cara_original(cara, antes):
    """La cara del cuerpo `antes` (previo a un recorte) que contiene a `cara`; None si no está.

    Destrimar necesita los límites de la cara SIN recortar: en una superficie infinita la cara recortada
    ya no los guarda (SUP-5). Se busca con un punto del medio UV de la cara recortada."""
    if antes is None:
        return None
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    p = BRep_Tool.Surface_s(cara).Value((u0 + u1) / 2, (v0 + v1) / 2)
    for otra in geo.caras(antes):
        if BRepClass_FaceClassifier(otra, p, 1e-6).State() in (TopAbs_IN, TopAbs_ON):
            return otra
    return None


def _misma_arista(a, b):
    """Dos aristas que son la misma curva aunque vengan de formas distintas (la cara original y la recortada)."""
    ca, cb = BRepAdaptor_Curve(a), BRepAdaptor_Curve(b)
    pa = _np(ca.Value((ca.FirstParameter() + ca.LastParameter()) / 2))
    pb = _np(cb.Value((cb.FirstParameter() + cb.LastParameter()) / 2))
    return bool(np.linalg.norm(pa - pb) < 1e-5)


def destrimar(cara, *, contornos="exteriores", aristas=(), extension=0.0, original=None):
    """Destrimado [SFC-UNTRIM]: rehace la cara con los límites naturales de su superficie.

    "exteriores" (External Edges): el borde exterior vuelve al límite natural, se conservan agujeros.
    "interiores" (Internal Edges): solo se tapan los agujeros. "todos" (All Edges): ambas cosas.
    "manual" (Manual): solo los contornos de la cara a los que pertenece alguna de `aristas` (un agujero se tapa; el
    exterior vuelve al límite natural). `extension` (Extend, mm): estira los bordes exteriores del resultado.
    En superficies infinitas (plano; cilindro a lo largo del eje) el límite natural es el rectángulo
    UV que encierra la cara. `original`: la cara antes de un recorte; de ella salen los límites naturales (los
    contornos y las aristas elegidas siguen siendo los de `cara`)."""
    if contornos not in ("exteriores", "interiores", "todos", "manual"):
        raise geo.ErrorGeometria(f"Tipo de destrimado desconocido: {contornos}")
    if extension < 0:
        raise geo.ErrorGeometria("La distancia no puede ser negativa.")
    cara = TopoDS.Face(cara)
    adelante = TopoDS.Face(cara.Oriented(TopAbs_FORWARD))
    exterior = BRepTools.OuterWire_s(adelante)
    interiores = [TopoDS.Wire(w) for w in geo._explorar(adelante, TopAbs_WIRE) if not w.IsSame(exterior)]
    (u0, u1, v0, v1), sup = _limites_naturales(adelante if original is None else TopoDS.Face(original.Oriented(TopAbs_FORWARD)))
    natural = contornos != "interiores"
    if contornos == "manual":
        elegidas = [TopoDS.Edge(a) for a in _formas(aristas)]
        if not elegidas:
            raise geo.ErrorGeometria("Modo manual: elegí las aristas a destrimar.")

        def elegido(w):
            return any(_misma_arista(TopoDS.Edge(e), a) for e in geo._explorar(w, TopAbs_EDGE) for a in elegidas)

        natural = elegido(exterior)
        tapados = [w for w in interiores if elegido(w)]
        if not natural and not tapados:
            raise geo.ErrorGeometria("Ninguna arista elegida es borde de la cara.")
        quedan = [w for w in interiores if not any(w.IsSame(t) for t in tapados)]
    else:
        quedan = interiores if contornos == "exteriores" else []
    mf = BRepBuilderAPI_MakeFace(sup, u0, u1, v0, v1, 1e-7) if natural else BRepBuilderAPI_MakeFace(sup, exterior, True)
    if not mf.IsDone():
        raise geo.ErrorGeometria("No se pudo rehacer la cara.")

    def arreglada(c):
        arreglo = ShapeFix_Face(c)
        arreglo.Perform()
        return arreglo.Face()

    nueva = arreglada(mf.Face())
    if extension > 1e-9:               # se estira sin agujeros: `extender` rehace la cara y se los llevaría puestos
        mapa = _mapa_aristas(nueva)           # la costura de un cilindro pertenece dos veces a la misma cara: no es un borde libre
        libres = [e for e in geo._explorar(BRepTools.OuterWire_s(nueva), TopAbs_EDGE)
                  if len(_caras_de(mapa, TopoDS.Edge(e))) == 1]
        nueva = extender(nueva, libres, extension)
    if quedan:
        mf = BRepBuilderAPI_MakeFace(TopoDS.Face(nueva))
        for w in quedan:
            mf.Add(w)
        nueva = arreglada(mf.Face())
    return TopoDS.Face(nueva.Reversed()) if cara.Orientation() == TopAbs_REVERSED else TopoDS.Face(nueva)


def _copia_adelante(e):
    """Copia FORWARD de una arista con su ubicación horneada en la geometría, para BRepFill.Face_s: la ubicación
    (TopLoc) la aplicaba dos veces (B-392), una arista REVERSED le da vuelta el recorrido (B-448) y SUP-24 pide no tocar
    la arista del documento."""
    return TopoDS.Edge(BRepBuilderAPI_Transform(e.Located(TopLoc_Location()).Oriented(TopAbs_FORWARD),
                                               e.Location().Transformation(), True).Shape())


def _franja_de_reglas(cara, e, lado, distancia, muestras=41):
    """B-448: extensión natural de una cara reglada (grado 1 en la dirección que se extiende): sus reglas siguen en
    línea recta, la continuación exacta. BRepLib.ExtendFace la curvaba (un anillo r5→r15 extendido 5 mm daba
    1160 mm² en vez de 1178,1). Franja entre el borde y sus puntos corridos `distancia` a lo largo de la regla."""
    sup, curva, c2d = BRepAdaptor_Surface(cara), BRepAdaptor_Curve(e), BRepAdaptor_Curve2d(e, cara)
    u0, u1 = curva.FirstParameter(), curva.LastParameter()
    params = [u0 + (u1 - u0) * i / (muestras - 1) for i in range(muestras)]
    lejos = []
    for u in params:
        uv, p, du, dv = c2d.Value(u), gp_Pnt(), gp_Vec(), gp_Vec()
        sup.D1(uv.X(), uv.Y(), p, du, dv)
        regla = _np(dv if lado[0] == "v" else du) * (1.0 if lado[1] == "max" else -1.0)
        lejos.append(_np(p) + distancia * _unitario(regla, "La dirección de la regla"))
    return BRepFill.Face_s(_copia_adelante(e), _borde_por_puntos(np.array(lejos), params))


def _lado_iso(cara, arista, limites):
    """Qué borde iso-paramétrico de la cara es la arista: ("u"|"v", "min"|"max") o None."""
    u0, u1, v0, v1 = limites
    c2d = BRepAdaptor_Curve2d(arista, cara)
    pts = [c2d.Value(c2d.FirstParameter() + (c2d.LastParameter() - c2d.FirstParameter()) * k / 4) for k in range(5)]
    tol = 1e-6 * max(1.0, abs(u1 - u0), abs(v1 - v0))
    for lado, val, comp in (("u", u0, "min"), ("u", u1, "max"), ("v", v0, "min"), ("v", v1, "max")):
        if all(abs((p.X() if lado == "u" else p.Y()) - val) < tol for p in pts):
            return lado, comp
    return None


def _extension_libre(cara, arista, distancia, pasos=8, muestras=41):
    """Franja de `distancia` mm, medida sobre la superficie, más allá de un borde libre de una cara que no es plana
    (Extend › Natural › Free Edges, G0): de cada punto del borde se avanza por la superficie, hacia afuera de la cara y
    perpendicular al borde, siguiendo la geodésica (paso de punto medio; en cada paso la dirección se proyecta al plano
    tangente nuevo). Los puntos están sobre la superficie de la cara, así que la franja la prolonga con borde lateral
    libre. Una superficie acotada (B-spline) se prolonga antes con `BRepLib.ExtendFace`; si aun así se pliega (la de un
    parche de relleno), la franja es plana y tangente a la cara. Se arma con secciones (la primera es la arista real,
    para que cosa con la cara) y devuelve una forma."""
    ef = TopoDS.Edge(arista.Oriented(TopAbs_FORWARD))
    curva, c2d = BRepAdaptor_Curve(ef), BRepAdaptor_Curve2d(ef, cara)
    params = np.linspace(curva.FirstParameter(), curva.LastParameter(), muestras)
    surf = BRep_Tool.Surface_s(cara)
    marcha = surf
    if surf.DynamicType().Name() not in _SUPERFICIES_SIN_LIMITE:
        ampliada = TopoDS_Face()
        BRepLib.ExtendFace_s(cara, 2.0 * distancia, True, True, True, True, ampliada)
        if ampliada.IsNull():
            raise geo.ErrorGeometria("No se pudo prolongar la superficie.")
        marcha = BRep_Tool.Surface_s(ampliada)          # conserva la parametrización: los (u, v) de la cara valen

    def marco(s, u, v):
        p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
        s.D1(float(u), float(v), p, du, dv)
        return _np(p), np.column_stack([_np(du), _np(dv)])

    def normal(j):
        return _unitario(np.cross(j[:, 0], j[:, 1]), "La normal de la cara")

    def por_mm(j, w):                         # el desplazamiento (u, v) que mueve el punto 1 mm en la dirección w
        return np.linalg.lstsq(j, w, rcond=None)[0]

    arranques = []
    for u in params:
        uv = c2d.Value(float(u))
        p, j = marco(surf, uv.X(), uv.Y())
        v, t = gp_Pnt(), gp_Vec()
        curva.D1(float(u), v, t)
        w = _unitario(np.cross(normal(j), _np(t)), "La tangente de la arista")
        arranques.append((np.array([uv.X(), uv.Y()]), p, w, por_mm(j, w)))
    uv_c, _, _, desplazo = arranques[len(arranques) // 2]
    hacia_adentro = BRepClass_FaceClassifier(cara, gp_Pnt2d(*(uv_c + 1e-3 * distancia * desplazo)), 1e-7).State() == TopAbs_IN
    filas = [[a[1] for a in arranques]]
    estados = [(a[0], a[2] * (-1 if hacia_adentro else 1)) for a in arranques]
    for _ in range(pasos):
        fila = []
        for k, (uv, w) in enumerate(estados):
            h = distancia / pasos
            _, j = marco(marcha, *uv)
            _, j_medio = marco(marcha, *(uv + por_mm(j, w) * h / 2))        # punto medio: paso de segundo orden
            w_medio = _unitario(w - np.dot(w, normal(j_medio)) * normal(j_medio), "La dirección de la extensión")
            uv = uv + por_mm(j_medio, w_medio) * h
            p, j = marco(marcha, *uv)
            estados[k] = (uv, _unitario(w_medio - np.dot(w_medio, normal(j)) * normal(j), "La dirección de la extensión"))
            fila.append(p)
        paso = np.linalg.norm(np.array(fila) - np.array(filas[-1]), axis=1)
        if not np.all((paso > 0.8 * distancia / pasos) & (paso < 1.2 * distancia / pasos)):
            # shortcut: franja plana tangente si la B-spline de relleno se pliega fuera de sus límites, prolongar su relleno.
            return reglada([arista], distancia, tipo="tangente", referencia=cara)
        filas.append(fila)
    ts = BRepOffsetAPI_ThruSections(False, False)
    ts.AddWire(BRepBuilderAPI_MakeWire(ef).Wire())
    for fila in filas[1:]:
        ts.AddWire(BRepBuilderAPI_MakeWire(_borde_por_puntos(np.array(fila), params)).Wire())
    ts.Build()
    if not ts.IsDone():
        raise geo.ErrorGeometria("No se pudo extender: probá menos distancia.")
    return ts.Shape()


def extender(forma, aristas, distancia, *, tipo="natural", alineacion="alinear"):
    """Extensión de bordes libres de una superficie [SFC-EXTEND].

    "natural": agranda la misma cara (plano y cilindro exactos; una cara reglada sigue sus reglas en línea recta con una
    franja aparte; otras superficies con BRepLib.ExtendFace). Solo bordes iso-paramétricos de caras rectangulares en UV.
    "tangente": agrega caras planas tangentes a la cara (como reglada tangente).
    "perpendicular": agrega caras perpendiculares a la cara (como reglada normal).
    `alineacion` (Edge Alignment, solo "natural"): "alinear" (Align Edges, G1) exige que la extensión siga los lados de
    la cara (borde iso-paramétrico de una cara rectangular en UV); "libre" (Free Edges, G0) además admite una cara que
    no es rectangular: plana, el borde se extiende con una cara plana tangente de bordes laterales libres; curva, con una
    franja sobre su propia superficie (`_extension_libre`)."""
    if alineacion not in ("libre", "alinear"):
        raise geo.ErrorGeometria(f"Alineación desconocida: {alineacion}.")
    if distancia <= 0:
        raise geo.ErrorGeometria("La distancia de extensión debe ser positiva.")
    if tipo in ("tangente", "perpendicular"):
        nuevas = reglada(aristas, distancia, tipo="tangente" if tipo == "tangente" else "normal", referencia=forma)
        return _coser_caras(geo.caras(forma) + geo.caras(nuevas))
    if tipo != "natural":
        raise geo.ErrorGeometria(f"Tipo de extensión desconocido: {tipo}")
    mapa = _mapa_aristas(forma)
    pedidos = {}   # índice de cara → (cara, set de lados)
    caras = geo.caras(forma)
    sueltas = []   # alineación libre: bordes de caras planas no rectangulares, extendidos con caras tangentes
    curvas = []    # alineación libre: (cara, borde) de caras curvas no rectangulares, extendidos sobre su superficie
    for e in _formas(aristas):
        e = TopoDS.Edge(e)
        vecinas = _caras_de(mapa, e)
        if len(vecinas) != 1:
            raise geo.ErrorGeometria("Solo se extienden aristas libres.")
        cara = vecinas[0]
        limites = BRepTools.UVBounds_s(cara)
        lado = _lado_iso(cara, e, limites)
        rectangular = lado is not None and all(
            _lado_iso(cara, TopoDS.Edge(otra), limites) is not None
            for otra in geo._explorar(BRepTools.OuterWire_s(cara), TopAbs_EDGE))
        if not rectangular:
            if alineacion == "libre":
                if BRepAdaptor_Surface(cara).GetType() == GeomAbs_Plane:
                    sueltas.append(e)
                else:
                    curvas.append((cara, e))
                continue
            raise geo.ErrorGeometria(
                "La cara no se extiende en forma natural.")
        if lado[0] == "u" and BRepAdaptor_Surface(cara).GetType() == GeomAbs_SurfaceOfExtrusion:
            curvas.append((cara, e))        # B-1392: ExtendFace no extiende una extrusión de curva; la franja la prolonga
            continue
        k = next(i for i, c in enumerate(caras) if c.IsSame(cara))
        pedidos.setdefault(k, (cara, []))[1].append((e, lado))
    reemplazos, extra = {}, []
    for k, (cara, bordes) in pedidos.items():
        sup = BRepAdaptor_Surface(cara)
        lados = {lado for _e, lado in bordes}
        direcciones = {d for d, _ in lados}
        # B-448: ExtendFace curva las reglas si la otra dirección es curva; con una sola dirección no quedan esquinas
        if sup.GetType() in (GeomAbs_BSplineSurface, GeomAbs_BezierSurface) and len(direcciones) == 1:
            grado, d = {"u": sup.UDegree(), "v": sup.VDegree()}, next(iter(direcciones))
            if grado[d] == 1 and grado["v" if d == "u" else "u"] > 1:
                extra += [_franja_de_reglas(cara, e, lado, distancia) for e, lado in bordes]
                continue
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        if sup.GetType() in (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_SurfaceOfExtrusion):
            du = distancia / sup.Cylinder().Radius() if sup.GetType() == GeomAbs_Cylinder else distancia
            dv = distancia
            u0 -= du if ("u", "min") in lados else 0.0
            u1 += du if ("u", "max") in lados else 0.0
            v0 -= dv if ("v", "min") in lados else 0.0
            v1 += dv if ("v", "max") in lados else 0.0
            if u1 - u0 > 2 * math.pi + 1e-9 and sup.GetType() == GeomAbs_Cylinder:
                raise geo.ErrorGeometria("La extensión pasa de una vuelta.")
            nueva = BRepBuilderAPI_MakeFace(BRep_Tool.Surface_s(cara), u0, u1, v0, v1, 1e-7).Face()
        else:
            nueva = TopoDS_Face()
            BRepLib.ExtendFace_s(cara, float(distancia), ("u", "min") in lados, ("u", "max") in lados,
                                 ("v", "min") in lados, ("v", "max") in lados, nueva)
            if nueva.IsNull():
                raise geo.ErrorGeometria("No se pudo extender la cara.")
        if cara.Orientation() == TopAbs_REVERSED:
            nueva = TopoDS.Face(nueva.Reversed())
        reemplazos[k] = nueva
    extra += geo.caras(reglada(sueltas, distancia, tipo="tangente", referencia=forma)) if sueltas else []
    for cara, e in curvas:
        try:
            extra += geo.caras(_extension_libre(cara, e, distancia))
        except geo.ErrorGeometria:
            raise
        except Exception as exc:  # noqa: BLE001 — OCC crudo («out of range»…) o numérico: se dice qué probar
            raise geo.ErrorGeometria(
                "No se pudo extender: probá otra extensión.") from exc
    return _coser_caras([reemplazos.get(i, c) for i, c in enumerate(caras)] + extra)


def _tolerancia_costura(formas, tolerancia):
    """Rechaza una tolerancia ≤ 0 o tan grande como la pieza (B-504): OpenCascade junta los vértices que quedan a menos
    de la tolerancia, así que un tubo de 20 mm de alto salía «sólido» desde 45 mm y con 1e6 quedaba una forma vacía."""
    if not math.isfinite(tolerancia) or tolerancia <= 0:
        raise geo.ErrorGeometria(f"Tolerancia: mayor que 0 mm (pediste {tolerancia:g}).")
    cajas = [c for c in (geo.caja_envolvente(f) for f in _formas(formas)) if c]
    if not cajas:
        return
    medidas = np.max([c[1] for c in cajas], axis=0) - np.min([c[0] for c in cajas], axis=0)
    # shortcut: el tope es la mitad de la medida más chica (sin las planas); con el tubo colapsaba al doble de eso.
    tope = min((m for m in medidas if m > 1e-3 * max(medidas)), default=math.inf) / 2   # plana: menos del 0,1 %
    if tolerancia >= tope:
        raise geo.ErrorGeometria(f"⚠ Tolerancia demasiado grande para estas piezas: usá menos de "
                                 f"{tope:.3g}".replace(".", ",") + " mm.")


def coser(formas, tolerancia=0.01):
    """Coser superficies [SFC-STITCH] (BRepBuilderAPI_Sewing). Si el resultado queda cerrado
    (estanco) se convierte en sólido, como Fusion. Devuelve {"forma", "es_solido", "aristas_libres", "libres_en",
    "aristas_cosidas"}; `libres_en` son los puntos medios (mm) de los bordes que quedaron libres (hasta 20), para saber
    cuáles son, y `aristas_cosidas` cuántas aristas entraron en la tolerancia."""
    _tolerancia_costura(formas, tolerancia)
    cos = BRepBuilderAPI_Sewing(float(tolerancia))
    for f in _formas(formas):
        cos.Add(f)
    cos.Perform()
    cosido = _simplificar(cos.SewedShape())
    if not geo.caras(cosido):
        raise geo.ErrorGeometria("Sin caras tras coser: menos tolerancia.")
    libres, cosidas = cos.NbFreeEdges(), cos.NbContigousEdges()
    cascarones = [TopoDS.Shell(s) for s in geo._explorar(cosido, TopAbs_SHELL)]
    if libres == 0 and cascarones and all(BRep_Tool.IsClosed_s(s) for s in cascarones):
        solidos = []
        for s in cascarones:
            sol = BRepBuilderAPI_MakeSolid(s).Solid()
            BRepLib.OrientClosedSolid_s(sol)
            solidos.append(sol)
        return {"forma": _juntar(solidos), "es_solido": True, "aristas_libres": 0, "libres_en": [],
                "aristas_cosidas": cosidas}
    return {"forma": cosido, "es_solido": False, "aristas_libres": libres, "libres_en": _bordes_libres(cosido)[:20],
            "aristas_cosidas": cosidas}


def coser_previa(formas, tolerancia=0.01):
    """Lo que daría `coser`, sobre copias: no toca las formas del documento (sirve para mostrar los bordes libres)."""
    return coser([BRepBuilderAPI_Copy(f).Shape() for f in _formas(formas)], tolerancia)


def _polilinea(arista, n=25):
    curva = BRepAdaptor_Curve(arista)
    a, z = curva.FirstParameter(), curva.LastParameter()
    return np.array([_np(curva.Value(a + (z - a) * i / (n - 1))) for i in range(n)])


def _distancia_a_tramos(puntos, a, b):
    """Para cada punto, la distancia al segmento más cercano de los segmentos a[i]-b[i]."""
    ab = b - a
    t = np.clip(np.einsum("ijk,jk->ij", puntos[:, None] - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-18), 0.0, 1.0)
    return np.min(np.linalg.norm(puntos[:, None] - (a + t[..., None] * ab), axis=2), axis=1)


# Tope de filas de la tabla de bordes.
BORDES_MAXIMOS = 200


def bordes_de_costura(formas, tolerancia=0.01):
    """Lo que dibuja y lista el comando Coser [SFC-STITCH], sobre copias de `formas`:
    {"es_solido", "libres": [{"punto", "largo", "hueco", "polilinea"}], "total_libres", "cosidas": [polilíneas],
    "aristas_cosidas"}. `libres` (Unstitched Edges, hasta BORDES_MAXIMOS): cada borde abierto con su punto medio, su largo
    y su hueco: cuánto se aleja, en el peor punto, de los demás bordes libres que no se tocan con él (la tolerancia que
    haría falta para cerrarlo; None si no hay otro). `cosidas`: las aristas dentro de la tolerancia (verde en Fusion)."""
    _tolerancia_costura(formas, tolerancia)
    cos = BRepBuilderAPI_Sewing(float(tolerancia))
    for f in _formas(formas):
        cos.Add(BRepBuilderAPI_Copy(f).Shape())
    cos.Perform()
    cosido = cos.SewedShape()
    mapa = _mapa_aristas(cosido)
    aristas = [TopoDS.Edge(mapa.FindKey(k)) for k in range(1, mapa.Extent() + 1)
               if len(geo.lista_occ(mapa.FindFromIndex(k))) == 1 and not BRep_Tool.Degenerated_s(TopoDS.Edge(mapa.FindKey(k)))]
    polilineas = [_polilinea(e) for e in aristas[:BORDES_MAXIMOS]]
    libres = []
    for i, poli in enumerate(polilineas):
        otras = [o for j, o in enumerate(polilineas) if j != i and min(np.linalg.norm(o[[0, -1]] - x, axis=1).min() for x in poli[[0, -1]]) > 1e-6]
        hueco = None
        if otras:
            a, b = np.vstack([o[:-1] for o in otras]), np.vstack([o[1:] for o in otras])
            hueco = float(np.max(_distancia_a_tramos(poli[::4], a, b)))
        libres.append({"punto": [round(float(x), 3) for x in poli[len(poli) // 2]], "polilinea": poli, "hueco": hueco,
                       "largo": float(np.sum(np.linalg.norm(np.diff(poli, axis=0), axis=1)))})
    cosidas = [_polilinea(TopoDS.Edge(cos.ContigousEdge(i))) for i in range(1, cos.NbContigousEdges() + 1)]
    cascarones = [TopoDS.Shell(s) for s in geo._explorar(cosido, TopAbs_SHELL)]
    return {"es_solido": not aristas and bool(cascarones) and all(BRep_Tool.IsClosed_s(s) for s in cascarones),
            "libres": libres, "total_libres": len(aristas), "cosidas": cosidas, "aristas_cosidas": len(cosidas)}


def _bordes_libres(forma):
    """Puntos medios de las aristas de `forma` que pertenecen a una sola cara (los bordes abiertos)."""
    mapa = _mapa_aristas(forma)
    medios = []
    for k in range(1, mapa.Extent() + 1):
        if len(geo.lista_occ(mapa.FindFromIndex(k))) == 1:
            curva = BRepAdaptor_Curve(TopoDS.Edge(mapa.FindKey(k)))
            medios.append([round(float(x), 3) for x in _np(curva.Value((curva.FirstParameter() + curva.LastParameter()) / 2))])
    return medios


def descoser(forma):
    """Descoser [SFC-UNSTITCH]: separa un cuerpo (de superficie o sólido) en caras sueltas
    independientes (cada una con sus propias aristas)."""
    return [TopoDS.Face(BRepBuilderAPI_Copy(c).Shape()) for c in geo.caras(forma)]


def descoser_caras(forma, caras):
    """Descoser caras elegidas [SFC-UNSTITCH]: (resto, sueltas). `sueltas` son las caras de `caras` que pertenecen a
    `forma`, cada una por separado; `resto` es lo que queda del cuerpo cosido (None si no queda nada)."""
    todas = geo.caras(forma)
    elegidas = [c for c in todas if any(c.IsSame(x) for x in caras)]
    if not elegidas:
        raise geo.ErrorGeometria("Las caras elegidas no pertenecen al cuerpo.")
    resto = [c for c in todas if not any(c.IsSame(x) for x in elegidas)]
    return (_coser_caras(resto) if resto else None), [TopoDS.Face(BRepBuilderAPI_Copy(c).Shape()) for c in elegidas]


def invertir_normal(forma):
    """Invertir normal [GUID-3B2D0A04-B93C-4F63-9512-00D91F042C2D]: cambia el lado positivo de una
    superficie (no aplica a sólidos: su normal siempre apunta afuera)."""
    if any(True for _ in geo._explorar(forma, TopAbs_SOLID)):
        raise geo.ErrorGeometria("Invertir normal: solo superficies.")
    return _tipado(forma.Reversed())


def normal_muestra(forma):
    """(punto, normal) sobre la primera cara de una superficie: la normal apunta al lado positivo (hacia donde van
    Desfase y Engrosar con distancia positiva). El punto está sobre la cara aunque esté recortada."""
    caras = geo.caras(forma)
    if not caras:                                       # B-504: un cuerpo vacío rompía get_scene_info
        raise geo.ErrorGeometria("La superficie no tiene caras.")
    cara = caras[0]
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    sup = BRepAdaptor_Surface(cara)
    ps, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    for k in range(25):                                 # el medio UV primero; si cae fuera de la cara, una grilla
        u = (u0 + u1) / 2 if k == 0 else u0 + (u1 - u0) * ((k % 5) + 0.5) / 5
        v = (v0 + v1) / 2 if k == 0 else v0 + (v1 - v0) * ((k // 5) + 0.5) / 5
        if BRepClass_FaceClassifier(cara, BRep_Tool.Surface_s(cara).Value(u, v), 1e-6).State() == TopAbs_IN:
            break
    sup.D1(u, v, ps, du, dv)
    n = _unitario(np.cross(_np(du), _np(dv)), "La normal de la cara")
    return _np(ps), -n if cara.Orientation() == TopAbs_REVERSED else n


def _punta_de_cono(forma):
    """B-493: True si alguna cara tiene un polo en punta (el perfil llega al eje sin cruzarlo en ángulo recto: la cúpula
    de un arco con centro fuera del eje, un cono). Ahí la normal no está definida y el desfase de OpenCascade cerraba el
    programa (access violation) en vez de fallar. Se miran las normales junto a cada arista degenerada (el polo): en
    un polo liso, como el de una esfera, todas apuntan por el eje. Se mira a 1e-6 del
    rango UV: más lejos, un polo liso de radio chico en un perfil largo (elipsoide 1000 × 40) parecía punta."""
    for cara in geo.caras(forma):
        sup = BRepAdaptor_Surface(cara)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        medio = np.array([(u0 + u1) / 2, (v0 + v1) / 2])
        for e in geo._explorar(cara, TopAbs_EDGE):
            e = TopoDS.Edge(e)
            if not BRep_Tool.Degenerated_s(e):
                continue
            c2 = BRepAdaptor_Curve2d(e, cara)
            normales = []
            for k in range(4):
                p = c2.Value(c2.FirstParameter() + (c2.LastParameter() - c2.FirstParameter()) * (k + 0.5) / 4)
                u, v = np.array([p.X(), p.Y()]) + 1e-6 * (medio - np.array([p.X(), p.Y()]))
                ps, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
                sup.D1(float(u), float(v), ps, du, dv)
                normales.append(_unitario(np.cross(_np(du), _np(dv)), "La normal junto al polo"))
            if min(float(n @ normales[0]) for n in normales) < math.cos(math.radians(1.0)):
                return True
    return False


_PUNTA_DE_CONO = "la superficie termina en punta. Dibujá el arco con el centro sobre el eje."


PLAZO_AUTOINTERSECCIONES_ENGROSAR = 120.0   # s al aceptar: la cadena de una rosca M8 tarda 34 s (medido 26/11, 2 corridas)


def _offset_del_kernel(base, espesor, junta):
    op = BRepOffset_MakeOffset()
    op.Initialize(base, float(espesor), 1e-6, BRepOffset_Skin, False, False, junta, True, False)
    op.MakeOffsetShape()
    return _simplificar(op.Shape()) if op.IsDone() and not op.Shape().IsNull() else None


def _offset_en_el_origen(base, espesor, junta):
    """`_offset_del_kernel` con `base` centrada en el origen (B-982); None si no sale."""
    caja = geo.caja_envolvente(base)
    if caja is None:
        return None
    (x0, y0, z0), (x1, y1, z1) = caja
    ida = gp_Trsf()
    ida.SetTranslation(gp_Vec(-(x0 + x1) / 2, -(y0 + y1) / 2, -(z0 + z1) / 2))
    try:
        movida = BRepBuilderAPI_Transform(BRepBuilderAPI_Copy(base).Shape(), ida, True).Shape()
        resultado = _offset_del_kernel(movida, espesor, junta)
        return None if resultado is None else BRepBuilderAPI_Transform(resultado, ida.Inverted(), True).Shape()
    except Exception:  # noqa: BLE001 — respaldo: rige el resultado del camino normal
        return None


def _volumen_de_pared(base, resultado, espesor):
    """¿El resultado tiene el material de una pared (área × espesor, con holgura por la curvatura) y ningún sólido
    vacío? Lejos del origen el kernel devolvía el cuerpo tal cual más un sólido de volumen ~0 (B-982)."""
    pared = geo.area(base) * abs(espesor)
    return (geo.volumen_exacto(resultado) >= 0.1 * pared
            and all(abs(geo.volumen_exacto(c)) > 1e-6 * pared for c in geo.solidos(resultado)))


def engrosar_superficie(forma, espesor, *, simetrica=False, tipo="agudo", diferir_libres=False, avisos=None):
    """Engrosar [GUID-471827A2-EDAE-411B-A1F5-C87B54615D53]: sólido a partir de una superficie.

    Espesor positivo crece hacia la normal, negativo hacia el otro lado. `simetrica`: mitad del
    espesor para cada lado. `tipo`: "agudo" (Sharp Thicken) o "redondeado" (Rounded Thicken).
    `diferir_libres` (solo la vista previa): en una forma libre (B-spline) no espera el análisis de autointersecciones;
    lo hace Aceptar, que no lo difiere.
    `avisos` (un paso guardado): lista donde avisar en vez de rechazar el sólido macizo de B-2457."""
    if abs(espesor) < 1e-9:
        raise geo.ErrorGeometria("El espesor no puede ser cero.")
    geo.exigir_longitud(espesor, "El espesor")
    junta = {"agudo": GeomAbs_Intersection, "redondeado": GeomAbs_Arc}.get(tipo)
    if junta is None:
        raise geo.ErrorGeometria(f"Tipo de engrosado desconocido: {tipo}")
    if simetrica and tipo == "redondeado":
        # Desfasar −t/2 con juntas en arco y engrosar t después invierte esos arcos y OCC no da un sólido: se
        # engrosa cada mitad por su lado (esquina de afuera redondeada con radio t/2) y se unen.
        mitades = [engrosar_superficie(forma, s * abs(espesor) / 2, tipo=tipo, diferir_libres=diferir_libres, avisos=avisos)
                   for s in (1, -1)]
        return _simplificar(geo.booleano(mitades[0], mitades[1], "unir"))
    base = _simplificar(forma)
    if base.ShapeType() == TopAbs_COMPOUND:
        base = _coser_caras(geo.caras(base))
    if base.ShapeType() == TopAbs_FACE:     # B-1782: una cara suelta se saltaba la banda y la vía exacta (piden un cascarón)
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Shell
        cascaron, armar = TopoDS_Shell(), BRep_Builder()
        armar.MakeShell(cascaron)
        armar.Add(cascaron, base)
        base = cascaron
    if _punta_de_cono(base):
        raise geo.ErrorGeometria("No se pudo engrosar: " + _PUNTA_DE_CONO)
    # B-850: BRepOffset agranda IN PLACE las tolerancias de lo que recibe; la superficie de un boceto comparte
    # topología con los perfiles cacheados y lo que se dibuje después nace degenerado (el Vaciado del loft
    # rectángulo → círculo fallaba tras Engrosar en el mismo proceso). Sobre una copia, como ShapeFix (B-39).
    base = BRepBuilderAPI_Copy(base).Shape()
    from .solidos_modificar import _arista_mixta
    if simetrica and tipo == "agudo" and _arista_mixta(base):
        mitad = abs(espesor) / 2
        banda = _por_banda(base, lambda er, f: er.engrosar_banda(f, mitad, desde=-mitad))
        if banda is not None and geo.volumen_exacto(banda) > 0 \
                and not _desfase_imposible(base, banda, mitad, engrosado=True):
            if diferir_libres:
                return banda
            from . import revision
            cantidad, _, completo = revision._autointersecciones_seguras(banda, 1, PLAZO_AUTOINTERSECCIONES_ENGROSAR)
            if completo and not cantidad:
                return banda
    if simetrica:
        base = desfasar_superficie(base, -abs(espesor) / 2, tipo=tipo)
        espesor = abs(espesor)
    # B-853: el offset de abajo envenena IN PLACE la copia que recibe (B-850: los vértices de esta pieza pasan de 0 a
    # ~1e76); la banda de repuesto se cose sobre OTRA copia, tomada antes de que la suya se envenene: sobre la
    # envenenada BOPAlgo le cuenta 190 autointersecciones (medido 24/11, loft rectángulo → círculo).
    banda = BRepBuilderAPI_Copy(base).Shape() if junta == GeomAbs_Intersection and base.ShapeType() == TopAbs_SHELL else None
    # B-846: una cara lisa usa su offset exacto; cualquier fallo cae al kernel sin cambiar su diagnóstico.
    if banda is not None and len(geo.caras(banda)) == 1:
        try:
            from .engrosar_reglada import _engrosar_cara_lisa
            resultado = _engrosar_cara_lisa(banda, espesor, revisar=not diferir_libres)
            if resultado is not None:
                return resultado
        except geo.ErrorRecursos:
            raise
        except Exception:  # noqa: BLE001 — vía rápida: el camino de siempre conserva el error útil
            pass
    vistos = []                 # B-1033: el mismo resultado se juzgaba hasta 3 veces (3 × 0,34 s); se recuerda el último

    def aceptable(resultado):
        if vistos and vistos[0] is resultado:
            return vistos[1]
        veredicto = (geo.es_valida(resultado) and geo.volumen_exacto(resultado) > 0
                     and not _desfase_imposible(base, resultado, espesor, engrosado=True))
        vistos[:] = [resultado, veredicto]
        return veredicto

    resultado = None
    if banda is not None:
        try:
            # En bandas regladas cerradas el desfase general puede dedicar un segundo a fallar antes de llegar acá.
            from .engrosar_reglada import engrosar_banda
            candidato = engrosar_banda(banda, espesor)
            if candidato is not None and aceptable(candidato):
                resultado = candidato
        except Exception:  # noqa: BLE001 — construcción opcional: conservar el diagnóstico del kernel
            pass
    if resultado is None:
        resultado = _offset_del_kernel(base, espesor, junta)
        # B-982: lejos del origen el kernel da a veces un «sólido» de volumen ~0 o una forma que no pasa `aceptable`
        # (perno con ranura en x=440); se repite con la superficie centrada en el origen y vuelve a su lugar.
        if resultado is None or not geo.solidos(resultado) or not _volumen_de_pared(base, resultado, espesor) \
                or not aceptable(resultado):
            centrado = _offset_en_el_origen(base, espesor, junta)
            if centrado is not None and geo.solidos(centrado) and _volumen_de_pared(base, centrado, espesor) \
                    and aceptable(centrado):
                resultado = centrado
        # B-982: una superficie CERRADA (todas las caras de un cuerpo) con juntas agudas: el kernel da el cuerpo al
        # revés con cualquier espesor; culpar al espesor engaña, se dice la causa y la salida.
        if tipo == "agudo" and (resultado is None or not geo.solidos(resultado) or not aceptable(resultado)) \
                and not _bordes_libres(base):
            # p158: 1 renglón (≤ 45); la causa va en el comentario de arriba.
            raise geo.ErrorGeometria("Superficie cerrada y aguda: usá «redondeado».")
        if resultado is None or not geo.solidos(resultado):
            fallo = "El engrosado no produjo un sólido." if resultado is not None else "No se pudo engrosar con ese espesor."
            raise geo.ErrorGeometria(fallo)
        # El kernel puede producir un sólido inválido si el espesor supera el radio de curvatura.
        if not aceptable(resultado):
            raise geo.ErrorGeometria(f"Espesor {abs(espesor):g} mm: probá menos.")
    # B-2457: con todas las caras de una pieza roscada el kernel rellenaba el hueco, «ok». El volumen de una pared es
    # espesor × su área / 2 (tiene dos lados); con 0,75 de margen. El eje macizo daba 11 y la tuerca tapada, 5,7.
    tope = 0.75 * abs(espesor) * geo.area(resultado)
    if geo.volumen_exacto(resultado) > tope and geo.volumen(resultado) > tope:     # el exacto erra en B-spline (B-1204)
        if avisos is None:
            raise geo.ErrorGeometria("⚠ Sale macizo: elegí menos caras")
        avisos.append("⚠ El engrosado sale macizo: revisalo")
    from . import revision                  # local: revision carga medio núcleo
    # B-394: tres caras de una caja abierta (borde + dos paredes) daban «ok» con 6 autointersecciones en las esquinas.
    # B-853: con 5 s el análisis de la banda (B-633) no llegaba ni con el trabajador caliente (6–10 s): el veredicto
    # dependía de si el trabajador venía frío o caliente y el que no llegaba aprobaba en silencio. Ahora espera como
    # un plazo largo y, si no llega, no aprueba sin revisar. La cadena de una rosca M8 termina en 34 s (no en «nunca»):
    # Aceptar corre aparte con tope de 900 s; la previa (30 s) no la espera y lo deja para Aceptar (`diferir_libres`).
    if diferir_libres and geo.es_forma_libre(resultado):
        return resultado
    cantidad, problemas, completo = revision._autointersecciones_seguras(resultado, 1, PLAZO_AUTOINTERSECCIONES_ENGROSAR)
    if cantidad:
        raise geo.ErrorGeometria("No se pudo engrosar: probá menos espesor.")
    if not completo:
        revision.exigir_sin_corte(problemas, "No se pudo comprobar")
        raise geo.ErrorGeometria("No se pudo comprobar: probá menos espesor.")
    return resultado
