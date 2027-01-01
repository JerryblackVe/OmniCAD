# -*- coding: utf-8 -*-
"""
SÓLIDO › MODIFICAR de Fusion sobre OpenCascade: empalme, chaflán, vaciado, desmoldeo, escala,
desfase / reemplazo / división de caras, división de cuerpo, división por silueta, mover/alinear y
supresión de caras (modelado directo).

Funciones puras: reciben formas OCC, numpy, `geo.Plano` o números y devuelven formas OCC (o
matrices 4x4 numpy). Milímetros y grados. Los errores salen como `geo.ErrorGeometria`.

Límites del kernel (no los tiene OpenCascade, no se emulan):
- Empalme: sin esquina "Setback", sin continuidad G2, sin radio asimétrico ni "Full Round".
  OpenCascade SIEMPRE propaga el empalme/chaflán por la cadena tangente de la arista: el de un solo tramo
  (`solo_elegidas`) se arma aparte con `_empalme_por_perfil`.
- Chaflán: el kernel solo hace la esquina "Chamfer" (cara triangular); "Miter" se arma con `_ingletear` y "Blend"
  con `_mezclar` (el inglete con las aristas entre chaflanes redondeadas).
- Desmoldeo: solo caras planas, cilíndricas o cónicas (BRepOffsetAPI_DraftAngle); sin "Parting Line".
"""
import functools
import math
import os
import tempfile
import time
from contextvars import ContextVar
from typing import NamedTuple

import numpy as np


def _iniciar_opencascade():
    global Array1_gp_Pnt2d, BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
    global BRepAlgoAPI_Defeaturing, BRepAlgoAPI_Section, BRepAlgoAPI_Splitter, BRepBuilderAPI_Copy
    global BRepBuilderAPI_GTransform, BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid
    global BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire
    global BRepBuilderAPI_Sewing
    global BRepBuilderAPI_Transform, BRepExtrema_DistShapeShape, BRepFeat_SplitShape, BRepFilletAPI_MakeChamfer
    global BRepFilletAPI_MakeFillet, BRepGProp_Face, BRepIntCurveSurface_Inter, BRepLib
    global BRepOffsetAPI_DraftAngle, BRepOffsetAPI_MakeOffsetShape, BRepOffsetAPI_MakeThickSolid
    global BRepOffset_Analyse, BRepOffset_MakeOffset, BRepOffset_Skin, BRepPrimAPI_MakePrism, BRepTools
    global BRep_Builder, TopoDS_Shell, TopoDS_Solid
    global BOPAlgo_MakerVolume
    global BRep_Tool, ChFiDS_Concave, ChFiDS_Convex, ChFiDS_Tangential, Geom2dAPI_PointsToBSpline
    global GeomAPI_ProjectPointOnSurf, GeomAbs_Arc, GeomAbs_C2, GeomAbs_Cone, GeomAbs_Cylinder
    global GeomAbs_BSplineSurface, GeomAbs_BezierSurface
    global GeomAbs_SurfaceOfExtrusion
    global GeomAbs_Circle, GeomAbs_Intersection, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
    global IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher
    global IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, List_TopoDS_Shape, ShapeFix_Face, ShapeFix_Shape
    global GeomAbs_C1, ShapeCustom, ShapeCustom_RestrictionParameters
    global ShapeAnalysis_ShapeTolerance, ShapeFix_ShapeTolerance, ShapeFix_Solid
    global ShapeUpgrade_UnifySameDomain, TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX, TopExp, TopExp_Explorer
    global TopAbs_WIRE, TopAbs_IN, TopAbs_ON, BRepClass3d_SolidClassifier, BRepExtrema_IsInFace
    global TopoDS, TopoDS_Edge, TopoDS_Face, TopoDS_Shape, gp_Ax3, gp_Cylinder, gp_Dir, gp_GTrsf, gp_Lin
    global gp_Mat, gp_Pln, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec, gp_XYZ
    global GeomProjLib
    from OCP.BOPAlgo import BOPAlgo_MakerVolume
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing, BRepAlgoAPI_Section, BRepAlgoAPI_Splitter
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_Copy, BRepBuilderAPI_GTransform, BRepBuilderAPI_MakeEdge,
                                    BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeVertex,
                                    BRepBuilderAPI_MakeWire, BRepBuilderAPI_Sewing, BRepBuilderAPI_Transform)
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepFeat import BRepFeat_SplitShape
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
    from OCP.BRepLib import BRepLib
    from OCP.BRepOffset import BRepOffset_Analyse, BRepOffset_MakeOffset, BRepOffset_Skin
    from OCP.BRepOffsetAPI import (BRepOffsetAPI_DraftAngle, BRepOffsetAPI_MakeOffsetShape,
                                   BRepOffsetAPI_MakeThickSolid)
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.BRepTools import BRepTools
    from OCP.ChFiDS import ChFiDS_Concave, ChFiDS_Convex, ChFiDS_Tangential
    from OCP.Geom2dAPI import Geom2dAPI_PointsToBSpline
    from OCP.GeomAbs import (GeomAbs_Arc, GeomAbs_BezierSurface, GeomAbs_BSplineSurface, GeomAbs_C1, GeomAbs_C2,
                             GeomAbs_Circle, GeomAbs_Cone,
                             GeomAbs_Cylinder, GeomAbs_Intersection, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Sphere,
                             GeomAbs_SurfaceOfExtrusion, GeomAbs_Torus)
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.OCP.collections import (Array1_gp_Pnt2d, IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher,
                                     IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, List_TopoDS_Shape)
    from OCP.ShapeAnalysis import ShapeAnalysis_ShapeTolerance
    from OCP.ShapeCustom import ShapeCustom, ShapeCustom_RestrictionParameters
    from OCP.ShapeFix import ShapeFix_Face, ShapeFix_Shape, ShapeFix_ShapeTolerance, ShapeFix_Solid
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.TopAbs import (TopAbs_EDGE, TopAbs_FACE, TopAbs_IN, TopAbs_ON, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX,
                            TopAbs_WIRE)
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepExtrema import BRepExtrema_IsInFace
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Edge, TopoDS_Face, TopoDS_Shape, TopoDS_Shell, TopoDS_Solid
    from OCP.GeomProjLib import GeomProjLib
    from OCP.gp import (gp_Ax3, gp_Cylinder, gp_Dir, gp_GTrsf, gp_Lin, gp_Mat, gp_Pln, gp_Pnt, gp_Pnt2d, gp_Trsf,
                        gp_Vec, gp_XYZ)


_iniciar_opencascade()

from . import geometria as geo
from . import holgura_rosca

TOL = 1e-6
TOPE_ROCE = 0.2      # mm: hasta esta tolerancia de vértice un cruce entre aristas y vértices es un contacto (B-2478)


# ---------------------------------------------------------------- utilidades internas
def _np(p):
    return np.array([p.X(), p.Y(), p.Z()], float)


def _unicos(forma, tipo):
    mapa = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(forma, tipo, mapa)
    return [mapa.FindKey(i) for i in range(1, mapa.Size() + 1)]


def _aristas(forma):
    return [TopoDS.Edge(e) for e in _unicos(forma, TopAbs_EDGE)]


def _ancestros(forma, tipo_hijo, tipo_padre):
    mapa = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapesAndAncestors_s(forma, tipo_hijo, tipo_padre, mapa)
    return mapa


def _padres(mapa, hijo):
    """Padres únicos (sin repetir la cara de una arista de costura) en el orden del mapa."""
    if not mapa.Contains(hijo):
        return []
    salida = []
    for p in geo.lista_occ(mapa.FindFromKey(hijo)):
        if not any(p.IsSame(q) for q in salida):
            salida.append(p)
    return salida


def _contiene(lista, forma):
    return any(forma.IsSame(x) for x in lista)


def _primera_vez(vistas, forma):
    """Agrega `forma` al IndexedMap `vistas`; True si no estaba."""
    if vistas.Contains(forma):
        return False
    vistas.Add(forma)
    return True


def _lista_occ(formas):
    lista = List_TopoDS_Shape()
    for f in formas:
        lista.Append(f)
    return lista


def _diagonal(forma):
    caja = geo.caja_envolvente(forma)
    if caja is None:
        raise geo.ErrorGeometria("La forma está vacía.")
    return float(np.linalg.norm(np.subtract(caja[1], caja[0]))) or 1.0


def _centro(forma):
    p0, p1 = geo.caja_envolvente(forma)
    return (np.array(p0) + np.array(p1)) / 2


def _unificar(forma):
    """Junta caras y aristas coplanares que dejan los booleanos (como Fusion, que no deja costuras)."""
    u = ShapeUpgrade_UnifySameDomain(forma, True, True, False)
    u.Build()
    return u.Shape()


def _fusionar_costuras(forma):
    """Tras partir caras periódicas (cilindro, toro) la costura del kernel deja una cara de más:
    se vuelven a unir las piezas de la misma superficie SOLO a través de aristas de costura."""
    u = ShapeUpgrade_UnifySameDomain(forma, True, True, False)
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    for e in _aristas(forma):
        if not any(BRep_Tool.IsClosed_s(e, TopoDS.Face(f)) for f in _padres(arista_caras, e)):
            u.KeepShape(e)
    u.Build()
    return u.Shape()


def _solo_roces(forma, cantidad, vistos=()):
    """B-2478: True si los `cantidad` cruces de `forma` son solo entre aristas y vértices y caen dentro de la tolerancia
    de un vértice. Un empalme que termina en una astilla de 0,00015 mm (dos caras casi coplanares) deja al kernel
    contactos así: BOPAlgo los cuenta como cruces y ninguna cara atraviesa a otra. `vistos`: los problemas que ya
    devolvió otro conteo; si uno no es un roce no se vuelve a contar (B-2491: eran 2 s más)."""
    from . import revision                  # local: revision carga medio núcleo
    roces = {f"Autointersección entre {a} y {b}." for a in ("arista", "vértice") for b in ("arista", "vértice")}
    if any(p["mensaje"] not in roces for p in vistos):
        return False
    n, problemas, completo = revision._autointersecciones_seguras(forma, cantidad, 5.0)
    if not completo or len(problemas) != n or any(p["mensaje"] not in roces or p["punto"] is None for p in problemas):
        return False
    vertices = [(np.array(_np(BRep_Tool.Pnt_s(v))), min(BRep_Tool.Tolerance_s(v), TOPE_ROCE))
                for v in (TopoDS.Vertex(x) for x in _unicos(forma, TopAbs_VERTEX))]
    return all(any(np.linalg.norm(np.asarray(p["punto"]) - q) <= t for q, t in vertices) for p in problemas)


def _cruza_mas_que(entrada, resultado, avisos=None, roces=False):
    """B-157: True si `resultado` tiene más autointersecciones que `entrada`. Un cuerpo que ya venía cruzado (p. ej. un
    compuesto de cajas superpuestas) no bloquea el empalme o el chaflán; la entrada se mide solo si el resultado cruza.
    B-571: se miden solo las caras cerca de las que cambiaron (un cruce nuevo toca una cara nueva); una rosca modelada
    lejos esperaba el tope entero de 5 s en cada recálculo. Si la zona falla, se mide todo como antes.
    B-855: si alguno de los conteos no llega (frío), NO se rechaza (principio de Gerardo: una operación que hoy anda
    en una pieza real no puede fallar porque la compuerta no llegó a contar; medido 24/11: el desfase de la cara plana
    de un cuerpo roscado sale en 0,13 s y su zona analiza en 19,5 s con n=0); con `avisos` queda el aviso de siempre.
    `roces` (empalme y chaflán): los contactos dentro de la tolerancia no cuentan (`_solo_roces`)."""
    from . import revision                  # local: revision carga medio núcleo
    try:
        resultado, entrada = _zona_cambiada(entrada, resultado)
    except Exception:  # noqa: BLE001 — vía rápida: si falla, el camino de siempre
        pass
    if resultado is None:
        return False
    n, problemas, completo = revision._autointersecciones_seguras(resultado, 1, 5.0)
    if not completo:
        if avisos is not None and problemas:      # el abortado sin problemas no deja mensaje: pasa callado, como antes
            avisos.append(problemas[0]["mensaje"])
        return False
    if not n:
        return False
    cruces = problemas
    n_antes, problemas, completo = revision._autointersecciones_seguras(entrada, 1, 5.0)
    if not completo:
        if avisos is not None and problemas:
            avisos.append(problemas[0]["mensaje"])
        return False
    return n > (n_antes or 0) and not (roces and _solo_roces(resultado, n, cruces))


def _zona_cambiada(entrada, resultado):
    """B-571: (resultado, entrada) recortados a las caras que tocan la caja de las caras nuevas del resultado, como
    compuestos; (None, None) si ninguna cambió."""
    previas = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(entrada, TopAbs_FACE, previas)
    nuevas = [c for c in _unicos(resultado, TopAbs_FACE) if not previas.Contains(c)]
    if not nuevas:
        return None, None
    aristas_antes, aristas_despues = (IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher() for _ in range(2))
    TopExp.MapShapes_s(entrada, TopAbs_EDGE, aristas_antes)
    TopExp.MapShapes_s(resultado, TopAbs_EDGE, aristas_despues)
    cajas = [geo.caja_aproximada(a) for a in _unicos(entrada, TopAbs_EDGE) if not aristas_despues.Contains(a)]
    for c in nuevas:
        # F11-C: una cara plana que conserva aristas solo cambió entre sus aristas nuevas y las que se fueron; la caja
        # entera de la tapa de un prisma de 200 caras empalmado en una arista metía todas las caras (0,3 s)
        aristas = _unicos(c, TopAbs_EDGE)
        cambiadas = [a for a in aristas if not aristas_antes.Contains(a)]
        if 0 < len(cambiadas) < len(aristas) and BRepAdaptor_Surface(TopoDS.Face(c)).GetType() == GeomAbs_Plane:
            cajas += [geo.caja_aproximada(a) for a in cambiadas]
        else:
            cajas.append(geo.caja_aproximada(c))
    zona = (tuple(min(c[0][i] for c in cajas) for i in range(3)), tuple(max(c[1][i] for c in cajas) for i in range(3)))
    return tuple(geo.compuesto([c for c in _unicos(f, TopAbs_FACE)
                                if geo.cajas_se_tocan(geo.caja_aproximada(c), zona, 1e-3)]) for f in (resultado, entrada))


def _volumen_al_reves(entrada, resultado, aristas, vecinas):
    """B-301: True si el volumen cambió al revés de lo posible. Un empalme o chaflán en aristas solo convexas saca
    material y en solo cóncavas lo agrega; el kernel a veces devuelve un sólido válido y sin cruces que rellena
    la cavidad (radio 29 en la esquina de una caja vaciada a 1 mm: 11 424 → 112 781 mm³). `vecinas`: el mapa
    `_ancestros(entrada, TopAbs_EDGE, TopAbs_FACE)`."""
    from OCP.ChFi3d import ChFi3d
    if not (geo.solidos(entrada) and geo.solidos(resultado)):
        return False
    antes = geo.volumen_exacto(entrada)
    cambio = geo.volumen_exacto(resultado) - antes
    if abs(cambio) <= 1e-4 * max(abs(antes), 1.0):     # la integración por defecto erra en B-spline (B-249)
        return False
    tipos = set()
    for e in aristas:                   # solo las elegidas: analizar toda la pieza cuesta más que el chequeo
        caras = _padres(vecinas, e)
        tipos.add(ChFi3d.DefineConnectType_s(e, TopoDS.Face(caras[0]), TopoDS.Face(caras[1]),
                                             math.sin(math.radians(1.0)), False) if len(caras) == 2 else None)
    # Mezcladas, casi tangentes o desconocidas: no se puede juzgar el signo.
    return (tipos == {ChFiDS_Convex} and cambio > 0) or (tipos == {ChFiDS_Concave} and cambio < 0)


def _validar(forma, operacion):
    if forma is None or forma.IsNull() or geo.esta_vacia(forma):
        raise geo.ErrorGeometria(f"{operacion}: el kernel devolvió una forma vacía.")
    if not geo.es_valida(forma):
        arreglo = ShapeFix_Shape(forma)
        arreglo.Perform()
        forma = arreglo.Shape()
        if not geo.es_valida(forma):
            raise geo.ErrorGeometria(f"{operacion}: el resultado no es un sólido válido.")
    return forma


def _normal_en(cara, u, v):
    """Punto y normal unitaria (respeta la orientación de la cara: apunta hacia afuera del material)."""
    p, n = gp_Pnt(), gp_Vec()
    BRepGProp_Face(cara).Normal(float(u), float(v), p, n)
    m = n.Magnitude()
    return _np(p), (_np(n) / m if m > 1e-12 else np.zeros(3))


def _punto_normal(cara):
    """Punto representativo de la cara (proyección del centroide) y su normal hacia afuera."""
    c = geo.centro_masa(cara, superficie=True)
    proy = GeomAPI_ProjectPointOnSurf(gp_Pnt(*c), BRep_Tool.Surface_s(cara))
    if proy.NbPoints() > 0:
        u, v = proy.LowerDistanceParameters()
    else:
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        u, v = (u0 + u1) / 2, (v0 + v1) / 2
    return _normal_en(cara, u, v)


def _normal_en_arista(arista, cara, t):
    uv = BRepAdaptor_Curve2d(arista, cara).Value(t)
    return _normal_en(cara, uv.X(), uv.Y())[1]


def _plano_de_cara(cara):
    """geo.Plano de una cara plana con la normal hacia afuera del material (None si no es plana)."""
    if BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane:
        return None
    p, n = _punto_normal(cara)
    return geo.Plano.desde_marco(p, n, (1.0, 0.0, 0.0))


def _cara_plana(plano, centro, semilado):
    """Cara rectangular grande sobre `plano`, centrada en la proyección de `centro`."""
    c = np.asarray(centro, float)
    c = c - plano.normal * float((c - plano.origen) @ plano.normal)
    ax3 = gp_Ax3(gp_Pnt(*c), gp_Dir(*plano.normal), gp_Dir(*plano.u))
    s = float(semilado)
    return BRepBuilderAPI_MakeFace(gp_Pln(ax3), -s, s, -s, s).Face()


def _cara_extendida(cara, valor):
    salida = TopoDS_Face()
    try:
        BRepLib.ExtendFace_s(cara, float(valor), True, True, True, True, salida)
    except Exception:  # noqa: BLE001 — superficies que no admiten extensión: se usa la original
        return cara
    return cara if salida.IsNull() else salida


def _herramienta_corte(herramienta, forma, extender):
    """Plano → cara grande; cara → cara (extendida si se pide); aristas/cuerpo → tal cual."""
    diag = _diagonal(forma)
    if isinstance(herramienta, geo.Plano):
        return _cara_plana(herramienta, _centro(forma), 2 * diag)
    if isinstance(herramienta, (list, tuple)):
        return geo.compuesto(list(herramienta))
    if isinstance(herramienta, TopoDS_Shape):
        if herramienta.ShapeType() == TopAbs_FACE:
            cara = TopoDS.Face(herramienta)
            if extender:
                if BRepAdaptor_Surface(cara).GetType() == GeomAbs_Plane:
                    return _cara_plana(_plano_de_cara(cara), _centro(forma), 2 * diag)
                return _cara_extendida(cara, 2 * diag)
            return cara
        return herramienta
    raise geo.ErrorGeometria("⚠ Herramienta de división no reconocida")


def _partir(forma, herramientas):
    """BRepAlgoAPI_Splitter: parte `forma` con las herramientas (General Fuse)."""
    sp = BRepAlgoAPI_Splitter()
    sp.SetArguments(_lista_occ([forma]))
    sp.SetTools(_lista_occ(herramientas))
    sp.Build()
    if not sp.IsDone():
        raise geo.ErrorGeometria("La división falló en el kernel.")
    return sp.Shape()


def _tangente_en_vertice(arista, vertice):
    t = BRep_Tool.Parameter_s(TopoDS.Vertex(vertice), arista)
    p, v = gp_Pnt(), gp_Vec()
    BRepAdaptor_Curve(arista).D1(t, p, v)
    m = v.Magnitude()
    return _np(v) / m if m > 1e-12 else np.zeros(3)


def _analisis(forma, tol_ang):
    try:
        return BRepOffset_Analyse(forma, math.radians(tol_ang))
    except Exception as e:  # noqa: BLE001 — OCC corta en inglés con una curva sin dirección en la punta (B-1861)
        raise geo.ErrorGeometria("Curva sin dirección en la punta: redibujala.") from e


def _tipos_arista(analisis, arista):
    intervalos = analisis.Type(arista)
    if intervalos.Size() == 1:      # B-963: recorrer la lista de OCP cuesta 0,5 ms por arista; casi siempre trae uno
        return {intervalos.First().Type()}
    return {iv.Type() for iv in intervalos}


# ---------------------------------------------------------------- selección (cadenas tangentes)
def aristas_cadena_tangente(forma, arista, tol_ang=1.0):
    """Aristas unidas a `arista` con continuidad tangente en sus vértices (opción "Tangent Chain")."""
    if BRep_Tool.IsClosed_s(arista):       # La costura de una curva cerrada no es un extremo libre.
        return [arista]
    vert_aristas = _ancestros(forma, TopAbs_VERTEX, TopAbs_EDGE)
    cadena, pendientes = [arista], [arista]
    sen_tol = math.sin(math.radians(tol_ang))
    while pendientes:
        e = pendientes.pop(0)
        for v in _unicos(e, TopAbs_VERTEX):
            te = _tangente_en_vertice(e, v)
            for otra in _padres(vert_aristas, v):
                otra = TopoDS.Edge(otra)
                if _contiene(cadena, otra) or BRep_Tool.Degenerated_s(otra) or BRep_Tool.IsClosed_s(otra):
                    continue
                if np.linalg.norm(np.cross(te, _tangente_en_vertice(otra, v))) < sen_tol:
                    cadena.append(otra)
                    pendientes.append(otra)
    return cadena


def _vecinas_tangentes(analisis, arista_caras, cara):
    """Caras pegadas a `cara` por una arista tangente (puede incluir a `cara` misma)."""
    for e in _unicos(cara, TopAbs_EDGE):
        e = TopoDS.Edge(e)
        if ChFiDS_Tangential in _tipos_arista(analisis, e):
            for otra in _padres(arista_caras, e):
                yield TopoDS.Face(otra)


def caras_tangentes(forma, cara, tol_ang=1.0, *, coplanares=True):
    """Cara + todas las caras unidas a ella por aristas tangentes (cadena de caras tangentes).
    coplanares=False no pasa de una cara plana a otra (la otra mitad de una cara partida), como el desfase de Fusion,
    que solo arrastra las vecinas tangentes curvas."""
    return caras_en_cadena(forma, [cara], tol_ang, coplanares=coplanares)


def _vecina_coplanar_suelta(forma, caras):
    """True si una cara plana de `caras` sigue, en el mismo plano, en una vecina que no está en `caras`."""
    if all(_plano_de_cara(f) is None for f in caras):     # B-973: sin planas, el análisis del cuerpo (0,4 s) sobra
        return False
    analisis = _analisis(forma, 1.0)
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    return any(_plano_de_cara(otra) is not None and not _contiene(caras, otra)
               for f in caras if _plano_de_cara(f) is not None
               for otra in _vecinas_tangentes(analisis, arista_caras, f))


@geo.sin_perder_validez
def caras_en_cadena(forma, caras, tol_ang=1.0, *, coplanares=True):
    """Las `caras` y las tangentes a ellas, sin repetir (Tangent Chain / Chain Selection de una lista de caras).
    FL-16: un solo análisis del cuerpo para toda la lista (uno por cara tardaba 7 s con las 164 paredes de un texto).
    B-973: primero se analizan solo las caras y sus vecinas (el tipo de una arista depende de sus dos caras): sin tangentes
    hacia afuera de la lista la cadena es la lista, sin el análisis del cuerpo entero (0,4 s en una placa de 1000 caras)."""
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    entorno = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    for cara in caras:
        entorno.Add(cara)
        for arista in _unicos(cara, TopAbs_EDGE):
            for vecina in _padres(arista_caras, arista):
                entorno.Add(vecina)
    analisis = _analisis(geo.compuesto([entorno.FindKey(i) for i in range(1, entorno.Size() + 1)]), tol_ang)
    if any(not _contiene(caras, otra) for cara in caras for otra in _vecinas_tangentes(analisis, arista_caras, cara)):
        analisis = _analisis(forma, tol_ang)
    vistas = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    cadena = []
    for cara in caras:
        if vistas.Contains(cara):
            continue
        vistas.Add(cara)
        cadena.append(cara)
        pendientes = [cara]
        while pendientes:
            f = pendientes.pop(0)
            plana = not coplanares and _plano_de_cara(f) is not None
            for otra in _vecinas_tangentes(analisis, arista_caras, f):
                if not vistas.Contains(otra) and not (plana and _plano_de_cara(otra) is not None):
                    vistas.Add(otra)
                    cadena.append(otra)
                    pendientes.append(otra)
    return cadena


def _ampliar_tangentes(forma, aristas, activo):
    if not activo:
        return list(aristas)
    salida = []
    for a in aristas:
        if _contiene(salida, a):      # FL-16: su cadena ya entró (es la misma desde cualquiera de sus aristas)
            continue
        for e in aristas_cadena_tangente(forma, a):
            if not _contiene(salida, e):
                salida.append(e)
    return salida


# ---------------------------------------------------------------- empalme
def _angulo_entre_caras(forma, arista, mapa=None):
    """Ángulo (rad) entre las normales de las dos caras de la arista, en su punto medio. `mapa`: el de
    `_ancestros(forma, TopAbs_EDGE, TopAbs_FACE)` si ya está hecho (armarlo cuesta en un cuerpo grande)."""
    caras = _padres(_ancestros(forma, TopAbs_EDGE, TopAbs_FACE) if mapa is None else mapa, arista)
    if len(caras) != 2:
        raise geo.ErrorGeometria("La arista no separa exactamente dos caras.")
    c = BRepAdaptor_Curve(arista)
    t = (c.FirstParameter() + c.LastParameter()) / 2
    n1 = _normal_en_arista(arista, TopoDS.Face(caras[0]), t)
    n2 = _normal_en_arista(arista, TopoDS.Face(caras[1]), t)
    return math.acos(max(-1.0, min(1.0, float(n1 @ n2))))


def _aristas_con_caja(cara, cajas):
    """[(arista, Bnd_Box, vértices)] de la cara, guardadas en `cajas` (hash → [(cara, lista)]) para no rehacerlas
    cuando muchas aristas empalmadas comparten una cara grande (una placa con 100 agujeros)."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    clave = hash(cara)                  # el hash no distingue orientación; IsSame confirma
    for otra_cara, lista in cajas.get(clave, ()):
        if otra_cara.IsSame(cara):
            return lista
    lista = []
    for e in _aristas(cara):
        caja = Bnd_Box()
        BRepBndLib.Add_s(e, caja, False)    # geometría exacta, no la malla de pantalla
        lista.append((e, caja, _unicos(e, TopAbs_VERTEX)))
    cajas.setdefault(clave, []).append((cara, lista))
    return lista


def _rechazar_cara_justa(forma, arista, radio, mapa=None, cajas=None):
    """Lanza el error de B-159 si el empalme se come justo una cara vecina (ver `_come_cara_justa`)."""
    if _come_cara_justa(forma, arista, radio, mapa, cajas):
        raise geo.ErrorGeometria(f"Empalme de {radio:g} mm: borra una cara.")


def _come_cara_justa(forma, arista, radio, mapa=None, cajas=None):
    """B-159: si el empalme se come JUSTO una cara vecina (la línea donde toca coincide con otra arista de esa cara,
    p. ej. radio 1 en el borde de una pared vaciada de 1 mm), `BRepFilletAPI_MakeFillet.Build` hace caer el proceso
    (access violation). Un poco más chico anda y un poco más grande da error: solo se frena la coincidencia.
    `mapa` (el de `_ancestros(forma, TopAbs_EDGE, TopAbs_FACE)`) y `cajas` (un dict) se pasan para no rehacerlos
    por arista."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE) if mapa is None else mapa
    caras = _padres(mapa, arista)
    if len(caras) != 2:
        return False
    retiro = radio * math.tan(_angulo_entre_caras(forma, arista, mapa) / 2)   # del borde a la línea de contacto
    propios = _unicos(arista, TopAbs_VERTEX)
    zona = Bnd_Box()
    BRepBndLib.Add_s(arista, zona, False)
    zona.Enlarge(retiro + 1e-3)
    for cara in caras:
        for otra, caja, vertices in _aristas_con_caja(cara, {} if cajas is None else cajas):
            if zona.IsOut(caja) or any(v.IsSame(w) for v in vertices for w in propios):
                continue
            if abs(BRepExtrema_DistShapeShape(arista, otra).Value() - retiro) <= 1e-6 * max(1.0, retiro):
                return True
    return False


def _perfil_de_empalme(c, p1, p2, continuidad, peso_tangencia=1.0):
    """Arista de la sección de un empalme por perfil: de `p1` a `p2` con la esquina `c` como punto de control.
    G1 (tangente): arco cónico (racional de grado 2), un círculo si las dos distancias a la esquina son iguales. G2 (curvatura):
    Bézier de grado 5 con los tres primeros y los tres últimos puntos de control en línea con las caras, así la curvatura
    es cero donde empalma con ellas. El peso escala los pesos interiores sin cambiar el contacto con las caras."""
    from OCP.Geom import Geom_BezierCurve
    from OCP.OCP.collections import Array1_double, Array1_gp_Pnt
    c, p1, p2 = (np.asarray(x, float) for x in (c, p1, p2))
    if continuidad == "g2":
        puntos = [p1, p1 + 0.3 * (c - p1), p1 + 0.55 * (c - p1), p2 + 0.55 * (c - p2), p2 + 0.3 * (c - p2), p2]
        pesos = [1.0, *([peso_tangencia] * 4), 1.0]
    else:
        u1, u2 = (p1 - c) / np.linalg.norm(p1 - c), (p2 - c) / np.linalg.norm(p2 - c)
        alfa = math.acos(max(-1.0, min(1.0, float(u1 @ u2))))
        puntos, pesos = [p1, c, p2], [1.0, math.sin(alfa / 2) * peso_tangencia, 1.0]
    arr, w = Array1_gp_Pnt(1, len(puntos)), Array1_double(1, len(puntos))
    for i, (q, k) in enumerate(zip(puntos, pesos, strict=True), 1):
        arr.SetValue(i, gp_Pnt(*map(float, q)))
        w.SetValue(i, k)
    return BRepBuilderAPI_MakeEdge(Geom_BezierCurve(arr, w)).Edge()


def plano_de_extremo(formas, direccion, extremo, nombre="Plano neutro"):
    """Plano de normal `direccion` que pasa por el vértice de `formas` más atrás (extremo "min") o más adelante ("max")
    en esa dirección: la bisagra de un desmoldeo con «Mover línea de partición» (el borde de la cara del lado contrario)."""
    d = np.asarray(direccion, float)
    d = d / np.linalg.norm(d)
    puntos = [np.array([q.X(), q.Y(), q.Z()]) for f in formas for q in (BRep_Tool.Pnt_s(TopoDS.Vertex(v)) for v in _unicos(f, TopAbs_VERTEX))]
    if not puntos:
        raise geo.ErrorGeometria("⚠ Las caras no tienen vértices")
    k = [float(p @ d) for p in puntos]
    p = puntos[k.index(min(k) if extremo == "min" else max(k))]
    return geo.Plano.desde_marco(p, d, (1.0, 0.0, 0.0), nombre)


def _reubicar_arista(forma, ref):
    """La arista de `forma` que ocupa el lugar de `ref` (una arista de la forma original, antes de un corte o relleno)."""
    c = BRepAdaptor_Curve(ref)
    q = c.Value((c.FirstParameter() + c.LastParameter()) / 2)
    medio, largo = np.array([q.X(), q.Y(), q.Z()]), geo.longitud(ref)
    for e in _aristas(forma):
        k = BRepAdaptor_Curve(e)
        r = k.Value((k.FirstParameter() + k.LastParameter()) / 2)
        if abs(r.X() - medio[0]) + abs(r.Y() - medio[1]) + abs(r.Z() - medio[2]) < 1e-6 and abs(geo.longitud(e) - largo) < 1e-6:
            return e
    raise geo.ErrorGeometria("Empalme asimétrico: hacelos en pasos aparte.")


def _separar_sueltas(forma, grupos):
    """([(grupo, arista)], grupos): aparte las aristas cuya cadena tangente sigue en otras NO elegidas, que
    OpenCascade se llevaría igual."""
    pedidas = [e for g in grupos for e in g.get("aristas") or []]
    sueltas, resto = [], []
    for g in grupos:
        demas = []
        for e in g.get("aristas") or []:
            if all(_contiene(pedidas, o) for o in aristas_cadena_tangente(forma, e)):
                demas.append(e)
            else:
                sueltas.append((g, e))
        if demas:
            resto.append(dict(g, aristas=demas))
    return sueltas, resto


def _ubicar_tramo(forma, e):
    """La arista `e` en la forma ya cortada: el tramo anterior pudo acortar una que lo toca en una esquina viva."""
    try:
        return _reubicar_arista(forma, e)
    except geo.ErrorGeometria as err:
        raise geo.ErrorGeometria("Sin cadena: las que se tocan, por separado.") from err


def _empalmar_tramos(forma, grupos):
    """B-2070: «Cadena tangente» apagada. Las aristas cuya cadena sigue en otras NO elegidas se redondean solas, con el
    extremo plano como en Fusion (OpenCascade se llevaría la cadena entera). Devuelve (forma, grupos para el kernel)."""
    sueltas, resto = _separar_sueltas(forma, grupos)
    for g, e in sueltas:
        tipo = g.get("tipo", "constante")
        if tipo not in ("constante", "cuerda") or g.get("esquina") == "setback":
            raise geo.ErrorGeometria("Sin cadena: solo radio fijo o de cuerda.")
        actual = _ubicar_tramo(forma, e)
        if tipo == "cuerda":
            phi, c = _angulo_entre_caras(forma, actual), float(g.get("cuerda", 0))
            if c <= 0 or phi < 1e-6:
                raise geo.ErrorGeometria("⚠ Cuerda positiva y arista no tangente")
            r = c / (2 * math.sin(phi / 2))
        else:
            r = float(g.get("radio", 0))
        if r <= 0:
            raise geo.ErrorGeometria("El radio del empalme debe ser positivo.")
        forma = _empalme_por_perfil(forma, actual, r, r, "g1", tramo=True)
    return forma, [dict(g, aristas=[_ubicar_tramo(forma, e) for e in g["aristas"]]) for g in resto]


def _lados_de_chaflan(grupo):
    """lados(alfa) -> (distancia sobre la cara elegida, sobre la otra) de un conjunto de `chaflan`, en una esquina de
    ángulo `alfa` entre las caras."""
    tipo, d1 = grupo.get("tipo", "distancia_igual"), float(grupo.get("distancia", 0))
    if d1 <= 0:
        raise geo.ErrorGeometria("La distancia del chaflán debe ser positiva.")
    if tipo == "distancia_igual":
        return lambda alfa: (d1, d1)
    if tipo == "dos_distancias":
        d2 = float(grupo.get("distancia2", 0))
        if d2 <= 0:
            raise geo.ErrorGeometria("⚠ La segunda distancia debe ser positiva")
        return lambda alfa: (d1, d2)
    if tipo != "distancia_angulo":
        raise geo.ErrorGeometria(f"Tipo de chaflán desconocido: {tipo}")
    ang = float(grupo.get("angulo", 45.0))
    if not 0 < ang < 90:
        raise geo.ErrorGeometria("⚠ El ángulo del chaflán va de 0 a 90")

    def lados(alfa):
        a = math.radians(ang)
        if alfa + a >= math.pi - 1e-6:
            raise geo.ErrorGeometria("⚠ Chaflán: el ángulo no cierra ahí")
        return d1, d1 * math.sin(a) / math.sin(alfa + a)
    return lados


def _chaflanar_tramos(forma, sueltas, resto, esquina, avisos):
    """B-2142: como `_empalmar_tramos`, con la sección recta del chaflán. Primero `resto` con el kernel (igual que
    siempre) y después cada arista suelta."""
    resultado = chaflan(forma, resto, cadena_tangente=False, esquina=esquina, avisos=avisos) if resto else forma
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    for g, e in sueltas:
        lados = _lados_de_chaflan(g)
        actual = _ubicar_tramo(resultado, e)
        vecinas = _padres(mapa, e)
        if len(vecinas) != 2:
            raise geo.ErrorGeometria("La arista del chaflán no separa dos caras.")
        cara = g.get("cara")
        if cara is None or not _contiene(vecinas, cara):
            cara = vecinas[0]
        if g.get("voltear"):
            cara = vecinas[1] if cara.IsSame(vecinas[0]) else vecinas[0]
        resultado = _empalme_por_perfil(resultado, actual, 0, 0, "g1", tramo=True, bisel=(TopoDS.Face(cara), lados))
    return resultado


def _seccion_de_bisel(p1, p2):
    return BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, p1)), gp_Pnt(*map(float, p2))).Edge()


def _empalme_de_arco(forma, arista, caras, radio, bisel=None):
    """El tramo de `_empalmar_tramos` sobre un arco entre una cara plana y el cilindro de su mismo eje: la sección de la
    esquina girada lo que mide el arco. `bisel`, como en `_empalme_por_perfil`."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.gp import gp_Ax1
    curva = BRepAdaptor_Curve(arista)
    circ = curva.Circle()
    o = np.array(_np(circ.Location()))
    eje = np.array(_np(circ.Axis().Direction()))
    t0, t1 = curva.FirstParameter(), curva.LastParameter()

    def radial(p):
        v = p - o - float((p - o) @ eje) * eje
        return v / np.linalg.norm(v)
    a, m = (np.array(_np(curva.Value(t))) for t in (t0, (t0 + t1) / 2))
    plana = cilindro = None
    for f in caras:
        sup = BRepAdaptor_Surface(f)
        plano = _plano_de_cara(f)
        if plano is not None and abs(float(np.asarray(plano.normal) @ eje)) > 1 - 1e-7:
            plana = f
        elif (sup.GetType() == GeomAbs_Cylinder and abs(sup.Cylinder().Radius() - circ.Radius()) < 1e-6
              and abs(float(np.asarray(_np(sup.Cylinder().Axis().Direction())) @ eje)) > 1 - 1e-7):
            cilindro = f
    if plana is None or cilindro is None:
        raise geo.ErrorGeometria("Sin cadena: solo arcos de plano a cilindro.")
    d_plana = d_cil = radio
    if bisel:
        cara, lados = bisel
        d_plana, d_cil = lados(math.pi / 2)
        if _plano_de_cara(cara) is None:
            d_plana, d_cil = d_cil, d_plana
    no_entra = "⚠ Chaflán: distancia muy grande. Achicala." if bisel else "⚠ El radio no entra: achicalo"
    eps = min(1e-3, min(d_plana, d_cil) / 10)
    s_r = 1.0 if geo.punto_toca(plana, tuple(m + eps * radial(m)), 1e-6) else -1.0
    s_z = 1.0 if geo.punto_toca(cilindro, tuple(m + eps * eje), 1e-6) else -1.0
    u1m, u2 = s_r * radial(m), s_z * eje
    if ((s_r < 0 and d_plana >= circ.Radius() - 1e-7)
            or not geo.punto_toca(plana, tuple(m + d_plana * u1m), 1e-6)
            or not geo.punto_toca(cilindro, tuple(m + d_cil * u2), 1e-6)):
        raise geo.ErrorGeometria(no_entra)
    convexa = geo.punto_toca(forma, tuple(m + eps * (u1m + u2) / math.sqrt(2)), 1e-9)
    p1, p2 = a + d_plana * s_r * radial(a), a + d_cil * u2
    perfil = BRepBuilderAPI_MakeWire()
    for e in (BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, a)), gp_Pnt(*map(float, p1))).Edge(),
              _seccion_de_bisel(p1, p2) if bisel else _perfil_de_empalme(a, p1, p2, "g1"),
              BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, p2)), gp_Pnt(*map(float, a))).Edge()):
        perfil.Add(e)
    vuelta = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(perfil.Wire()).Face(),
                                   gp_Ax1(circ.Location(), circ.Axis().Direction()), t1 - t0).Shape()
    return _recortar_esquina(forma, vuelta, convexa, "Chaflán" if bisel else "Empalme")


def _empalme_por_perfil(forma, arista, radio1, radio2, continuidad, peso_tangencia=1.0, desborde=False, tramo=False,
                        bisel=None, por_centro=False, avisos=None):
    """Empalme de una arista recta entre dos caras planas con la sección que se pide (`_perfil_de_empalme`): radio
    asimétrico (`radio1` sobre la primera cara, `radio2` sobre la segunda) y/o continuidad G2. OpenCascade no los tiene:
    se corta (arista convexa) o se rellena (cóncava) con el prisma de la esquina, de la sección a lo largo de la arista.
    El «radio» de cada lado es el del círculo con esa distancia a la esquina (tangente = r / tan(α/2)); con radios iguales
    y G1 sale el empalme circular de siempre con peso 1; otro peso ajusta el grosor de tangencia (Tangency Weight).
    `bisel` = (cara, lados) lo vuelve el chaflán de un tramo: sección recta, a `lados(alfa)` sobre esa cara y la otra
    (los radios no se usan). `por_centro`: receta anterior a B-2143, que se orienta por el centro de la cara (en el borde
    de un hueco queda del lado contrario: sale igual que entonces y deja un aviso)."""
    caras = [TopoDS.Face(f) for f in _padres(_ancestros(forma, TopAbs_EDGE, TopAbs_FACE), arista)]
    curva = BRepAdaptor_Curve(arista)
    if tramo and len(caras) == 2 and curva.GetType() == GeomAbs_Circle:
        return _empalme_de_arco(forma, arista, caras, radio1, bisel)
    if len(caras) != 2 or curva.GetType() != GeomAbs_Line or any(_plano_de_cara(f) is None for f in caras):
        raise geo.ErrorGeometria("Sin cadena tangente: solo rectas entre planos y arcos." if tramo else
                                 "Tangencia: solo en aristas rectas y planas.")
    if bisel:       # la cara elegida primero; los cortes anteriores no le cambian la normal
        normal = np.asarray(_plano_de_cara(bisel[0]).normal, float)
        caras.sort(key=lambda f: -float(np.asarray(_plano_de_cara(f).normal, float) @ normal))
    a, b = (np.array([q.X(), q.Y(), q.Z()]) for q in (curva.Value(curva.FirstParameter()), curva.Value(curva.LastParameter())))
    largo = float(np.linalg.norm(b - a))
    t = (b - a) / largo
    direcciones, lado_viejo = [], False
    for f in caras:
        n = np.asarray(_plano_de_cara(f).normal, float)
        u = np.cross(n, t)
        u /= np.linalg.norm(u)
        # B-2070, B-2143: con un agujero en la cara, su centro puede quedar del otro lado de la arista
        toca = [geo.punto_toca(f, tuple((a + b) / 2 + s * min(1e-3, largo / 10) * u), 1e-6) for s in (1, -1)]
        centro = float((geo.centro_masa(f, True) - a) @ u) < 0
        al_reves = not toca[0] and (toca[1] or centro)
        if por_centro:
            lado_viejo, al_reves = lado_viejo or centro != al_reves, centro
        if al_reves:
            u = -u
        direcciones.append(u)
    u1, u2 = direcciones
    alfa = math.acos(max(-1.0, min(1.0, float(u1 @ u2))))
    if alfa < 1e-3 or alfa > math.pi - 1e-3:
        raise geo.ErrorGeometria("⚠ Las caras son tangentes: no hay esquina")
    d1, d2 = bisel[1](alfa) if bisel else (radio1 / math.tan(alfa / 2), radio2 / math.tan(alfa / 2))
    no_entra = "⚠ Chaflán: distancia muy grande. Achicala." if bisel else "⚠ El radio no entra: achicalo"
    centro = (a + b) / 2
    convexa = geo.punto_toca(forma, tuple(centro + 1e-3 * (u1 + u2) / np.linalg.norm(u1 + u2)), 1e-9)
    p1, p2 = a + d1 * u1, a + d2 * u2
    medidas = [(u, d, max(float((np.array([q.X(), q.Y(), q.Z()]) - a) @ u)
                          for q in (BRep_Tool.Pnt_s(TopoDS.Vertex(v)) for v in _unicos(cara, TopAbs_VERTEX))))
               for cara, u, d in ((caras[0], u1, d1), (caras[1], u2, d2))]
    # B-400: igual al ancho se come la cara entera, como Fusion. B-460 (`desborde`): Fusion también deja que se coma
    # entera UNA cara convexa y siga hasta la cara siguiente, que lo recorta, si entra holgado en la otra.
    excesos = [m for m in medidas if m[1] > m[2] * (1 + 1e-9)]
    if excesos and not (desborde and convexa and len(excesos) == 1
                        and all(m[1] < m[2] * (1 - 1e-9) for m in medidas if m is not excesos[0])):
        raise geo.ErrorGeometria(no_entra)
    # el prisma recto de la esquina sobraría (o dejaría una astilla) si las caras de los extremos no fueran perpendiculares
    por_vertice = _ancestros(forma, TopAbs_VERTEX, TopAbs_FACE)
    sigue = _ancestros(forma, TopAbs_VERTEX, TopAbs_EDGE) if tramo else None
    for v in _unicos(arista, TopAbs_VERTEX):
        # B-2070: donde la cadena sigue tangente, el extremo plano del prisma es el corte que corresponde
        if tramo and any(not o.IsSame(arista) and np.linalg.norm(np.cross(t, _tangente_en_vertice(TopoDS.Edge(o), v))) < 0.02
                         for o in _padres(sigue, v)):
            continue
        for f in _padres(por_vertice, v):
            plano = _plano_de_cara(TopoDS.Face(f))
            if not any(f.IsSame(c) for c in caras) and (plano is None or abs(abs(float(np.asarray(plano.normal) @ t)) - 1) > 1e-6):
                raise geo.ErrorGeometria("Sin cadena tangente: las caras de los extremos no dejan cortar." if tramo else
                                         "Tangencia: caras planas y perpendiculares.")
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire
    perfil = BRepBuilderAPI_MakeWire()
    for e in (BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, a)), gp_Pnt(*map(float, p1))).Edge(),
              _seccion_de_bisel(p1, p2) if bisel else _perfil_de_empalme(a, p1, p2, continuidad, peso_tangencia),
              BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, p2)), gp_Pnt(*map(float, a))).Edge()):
        perfil.Add(e)
    prisma = geo.extruir([BRepBuilderAPI_MakeFace(perfil.Wire()).Face()], tuple(t), largo)
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    for u, d, ancho in excesos:           # lo que pasa del borde de la cara no puede tocar otra parte del cuerpo
        borde = geo.Plano.desde_marco(a + ancho * u, u, t)
        mas_alla = geo.extruir([_cara_plana(borde, centro, largo + 2 * d)], tuple(u), d)
        if geo.volumen(BRepAlgoAPI_Common(BRepAlgoAPI_Common(prisma, mas_alla).Shape(), forma).Shape()) > 1e-6:
            raise geo.ErrorGeometria(no_entra)
    resultado = _recortar_esquina(forma, prisma, convexa, "Chaflán" if bisel else "Empalme")
    if lado_viejo and avisos is not None:
        avisos.append("⚠ Paso viejo, lado equivocado: rehacelo")
    return resultado


FACTOR_SETBACK = 1.6        # cuánto crece el radio justo en la esquina (en la distancia de setback vuelve al radio pedido)


def _radios_con_setback(arista, radio, setback, esquinas):
    """Puntos (posición 0..1, radio) de una arista con esquina «Setback»: constante salvo en los extremos que tocan una
    esquina (`esquinas`: vértices donde se juntan tres o más aristas empalmadas), donde el radio crece hasta
    `FACTOR_SETBACK` veces en el vértice y baja al radio pedido a `setback` mm de él."""
    largo = geo.longitud(arista)
    vertices = _unicos(arista, TopAbs_VERTEX)
    c = BRepAdaptor_Curve(arista)
    punto = lambda p: (p.X(), p.Y(), p.Z())  # noqa: E731
    en_inicio = any(_contiene(esquinas, v) and np.allclose(punto(BRep_Tool.Pnt_s(TopoDS.Vertex(v))), punto(c.Value(c.FirstParameter())), atol=1e-6)
                    for v in vertices)
    en_final = any(_contiene(esquinas, v) and np.allclose(punto(BRep_Tool.Pnt_s(TopoDS.Vertex(v))), punto(c.Value(c.LastParameter())), atol=1e-6)
                   for v in vertices)
    u = min(0.45, setback / largo)
    n = 8                           # con menos puntos OpenCascade interpola una ley que se hunde bajo el radio pedido

    def rampa(t):                   # radio a la fracción t (0 = en el vértice, 1 = a `setback` mm de él)
        return radio + radio * (FACTOR_SETBACK - 1) * (1 + math.cos(math.pi * t)) / 2
    inicio = [(u * i / n, rampa(i / n)) for i in range(n + 1)] if en_inicio else [(0.0, radio)]
    final = [(1 - u * i / n, rampa(i / n)) for i in range(n, -1, -1)] if en_final else [(1.0, radio)]
    medio = [(0.5, radio)] if inicio[-1][0] < 0.5 < final[0][0] else []
    return inicio + medio + final


def _empalmar_caras_justas(forma, grupos, cadena_tangente, avisos=None):
    """B-400: un radio constante que se come JUSTO una cara vecina (caja de 20 de alto, radio 20) Fusion lo hace y el
    kernel no. Si la arista es recta entre caras planas y no comparte vértice con otra arista elegida, se hace con
    `_empalme_por_perfil` (el prisma de la esquina) y sale de los grupos; si no, sigue al kernel y al error de B-159.
    Devuelve (forma, grupos sin esas aristas ni grupos vacíos, True si ninguna arista de radio constante se come una
    cara justa: así `empalme` no la vuelve a revisar)."""
    vecinas, cajas = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE), {}
    elegidas = [(g, e) for g in grupos for e in _ampliar_tangentes(forma, g.get("aristas") or [], cadena_tangente)]
    candidatas, justas = [], 0
    for g, e in elegidas:
        r = float(g.get("radio", 0))
        if g.get("tipo", "constante") != "constante" or g.get("esquina") == "setback" or r <= 0:
            continue
        if not _come_cara_justa(forma, e, r, vecinas, cajas):
            continue
        justas += 1
        propios = _unicos(e, TopAbs_VERTEX)
        if not any(o is not e and any(v.IsSame(w) for v in propios for w in _unicos(o, TopAbs_VERTEX))
                   for _, o in elegidas):
            candidatas.append((e, r, g.get("por_centro")))
    hechas = []
    for e, r, por_centro in candidatas:
        try:
            forma = _empalme_por_perfil(forma, _reubicar_arista(forma, e), r, r, "g1", por_centro=por_centro,
                                        avisos=avisos)
        except geo.ErrorGeometria:
            continue                # no es recta entre planos (o los extremos no son perpendiculares): error de siempre
        hechas.append(e)
    if not hechas:
        return forma, grupos, justas == 0
    grupos = [dict(g, aristas=[_reubicar_arista(forma, x) for x in g.get("aristas") or []
                               if not any(x.IsSame(h) for h in hechas)]) for g in grupos]
    return forma, [g for g in grupos if g["aristas"]], False


def _empalme_desbordado(forma, grupos, cadena_tangente, avisos=None):
    """B-460: caja de 100×60×40, arista de arriba de 100 mm, r55: el kernel falla porque el radio pasa del alto de la
    cara lateral (40), pero Fusion se la come entera y la base recorta el cilindro. Si todo es radio constante en
    aristas rectas entre caras planas sin vértices compartidos, se hace con el prisma de la esquina
    (`_empalme_por_perfil` con `desborde`). Devuelve la forma, o None para que siga el error de siempre."""
    if any(g.get("tipo", "constante") != "constante" or g.get("esquina") == "setback" for g in grupos):
        return None
    elegidas = [(e, float(g["radio"]), g.get("por_centro")) for g in grupos
                for e in _ampliar_tangentes(forma, g.get("aristas") or [], cadena_tangente)]
    vertices = [v for e, *_ in elegidas for v in _unicos(e, TopAbs_VERTEX)]
    if any(v.IsSame(w) for i, v in enumerate(vertices) for w in vertices[i + 1:]):
        return None
    try:
        for e, r, por_centro in elegidas:
            forma = _empalme_por_perfil(forma, _reubicar_arista(forma, e), r, r, "g1", desborde=True,
                                        por_centro=por_centro, avisos=avisos)
    except geo.ErrorGeometria:
        return None
    return forma


def exigir_radio_empalme(radio, campo="Radio"):
    """Fillet: cada radio debe ser positivo, también en los puntos del radio variable."""
    if radio <= 0:
        raise geo.ErrorGeometria(f"{campo}: {radio:g} mm, debe ser mayor que 0")


def _puntas(forma, aristas):
    """Vértices de `aristas` donde termina una arista degenerada: la punta en que convergen las caras (una solevación
    que cierra en un punto, como la estrella del exprimidor de B-644)."""
    puntas = []
    for e in _aristas(forma):
        if BRep_Tool.Degenerated_s(e):
            for v in _unicos(e, TopAbs_VERTEX):
                if (not any(v.IsSame(p) for p in puntas)
                        and any(v.IsSame(w) for a in aristas for w in _unicos(a, TopAbs_VERTEX))):
                    puntas.append(v)
    return puntas


class _NoEntraEnLaPunta(geo.ErrorGeometria):
    """B-644: el radio no entra junto a la bolita de la punta y el empalme de siempre no termina a tiempo (13 aristas del
    exprimidor con radio 2: más de 600 s). En la previa, el aviso sale y el asa frena en el último radio sano; al Aceptar
    o recalcular, el error (B-1007)."""


_PUNTA_AGOTADA = {}         # B-975: (hash de la forma, aristas) → (forma, menor radio que pasó del tope)
_MAX_PUNTA_AGOTADA = 8
_SIN_PREVIA_PUNTA = "⚠ Sin vista previa cerca de la punta: tarda mucho"
_NO_TERMINA_PUNTA = "⚠ El empalme no termina con este radio cerca de la punta: se cortó por tiempo"


def tope_punta_previa():
    """Segundos del empalme de siempre en la previa (B-975; pirámide de B-644 con radio 2: 2,8 s): menos que la paciencia
    con una previa vieja, así el trabajador corta a su hijo antes de que lo cierren a él (si no, el hijo quedaría huérfano
    hasta que OCC suelte, más de 600 s en el exprimidor)."""
    from . import aislado
    return aislado.PACIENCIA_PREVIA - 2


def _de_siempre_aparte(forma, grupos, cadena_tangente, desde=None):
    """B-975: el empalme de siempre en un proceso aparte con tope (`tope_punta_previa`): si termina, la previa muestra lo
    mismo que Aceptar; si pasa del tope, `_NoEntraEnLaPunta`, y un radio igual o mayor da el aviso sin esperar. B-1007:
    también al Aceptar y al recalcular, que esperaban más de 600 s: con `desde` (cuándo empezó el empalme), el tope es
    lo que queda de `tope_punta_previa`, así el error de 1 renglón sale antes de 10 s (la vía rápida ya gastó hasta 2,3 s).
    shortcut: el aviso de cruces de `avisos` no vuelve del proceso aparte; si hace falta, que `_empalme_aparte` lo devuelva."""
    from . import aislado, intercambio
    aviso = _SIN_PREVIA_PUNTA if aislado.EN_PREVIA else _NO_TERMINA_PUNTA
    todas = _aristas(forma)
    indices = [[next(i for i, t in enumerate(todas) if t.IsSame(e)) for e in g.get("aristas") or []] for g in grupos]
    radio = float(grupos[0].get("radio", 0)) if len(grupos) == 1 and grupos[0].get("tipo", "constante") == "constante" \
        else None
    clave = hash(forma), str(indices)
    previo = _PUNTA_AGOTADA.get(clave)
    if radio is not None and previo is not None and previo[0].IsSame(forma) and radio >= previo[1]:
        raise _NoEntraEnLaPunta(aviso)
    sin_aristas = [{k: v for k, v in g.items() if k != "aristas"} for g in grupos]
    with tempfile.TemporaryDirectory(prefix="omnicad_empalme_", ignore_cleanup_errors=True) as tmp:
        salida = os.path.join(tmp, "empalme.brep")
        try:
            tope = tope_punta_previa() if desde is None else max(1.0, tope_punta_previa() - (time.monotonic() - desde))
            error = aislado.correr("empalme_de_siempre", forma, tope, grupos=sin_aristas, indices=indices,
                                   cadena_tangente=cadena_tangente, salida=salida)
        except aislado.TareaAislada as e:
            if isinstance(e, aislado.TiempoAgotado) and radio is not None:
                _PUNTA_AGOTADA[clave] = (forma, radio)        # guarda la forma: su dirección no se reutiliza mientras esté
                while len(_PUNTA_AGOTADA) > _MAX_PUNTA_AGOTADA:
                    del _PUNTA_AGOTADA[next(iter(_PUNTA_AGOTADA))]
            if isinstance(e, aislado.SinMemoria):
                raise geo.ErrorRecursos(f"Empalme: {e.motivo}.") from e
            raise _NoEntraEnLaPunta(aviso) from e
        if error is not None:
            raise geo.ErrorGeometria(error)           # el mismo error que daría Aceptar
        return intercambio.leer_brep(salida)


def _empalme_aparte(forma, grupos, indices, cadena_tangente, salida):
    """Lo que corre el proceso aparte de `_de_siempre_aparte`: deja el empalme de siempre en `salida` (BREP) y devuelve
    None, o el texto de su error."""
    from . import intercambio
    todas = _aristas(forma)
    grupos = [dict(g, aristas=[todas[i] for i in idx]) for g, idx in zip(grupos, indices, strict=True)]
    try:
        intercambio.escribir_brep_binario(empalme(forma, grupos, cadena_tangente=cadena_tangente, via_punta=False), salida)
    except geo.ErrorGeometria as e:
        return str(e)
    return None


def _par_vecino(forma, aristas):
    """Índices (i, j) de las dos primeras aristas de la lista que bordean la misma cara, o None."""
    vecinas = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    vistas = []
    for j, e in enumerate(aristas):
        for c in _padres(vecinas, e):
            i = next((i for i, v in vistas if c.IsSame(v)), None)
            if i is not None:
                return i, j
            vistas.append((j, c))
    return None


def _empalme_sin_puntas(forma, grupos, cadena_tangente, puntas):
    """B-644: el empalme de OpenCascade que llega a una punta tarda minutos (una arista del exprimidor: 133 s). Se saca
    una bolita chica alrededor de cada punta, se empalma lo demás y se vuelve a pegar la punta tal cual: 0,4 s, y el
    volumen difiere del empalme completo en 0,002 mm³. En la previa, si el radio no entra en lo demás, `_NoEntraEnLaPunta`;
    si algo más falla, quien llama sigue con el empalme de siempre. En la vista previa del trabajador (`aislado.EN_PREVIA`) la
    punta va al lado, sin pegar: se ve igual y pegarla costaba 1,3-2 s por paso del arrastre; Aceptar la pega."""
    from . import aislado
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    lo, hi = geo.caja_envolvente(forma)
    h = min(0.5, 0.005 * float(np.linalg.norm(np.subtract(hi, lo))))     # mm: lo que queda sin redondear junto a la punta
    bolas = geo.unir_todos([BRepPrimAPI_MakeSphere(BRep_Tool.Pnt_s(TopoDS.Vertex(v)), h).Shape() for v in puntas])
    resto, punta = geo.booleano(forma, bolas, "cortar"), geo.booleano(forma, bolas, "intersecar")
    candidatas = _aristas(resto)

    def reubicar(e):            # la misma arista, recortada por la bolita: la que pasa por su punto medio
        c = BRepAdaptor_Curve(e)
        medio = BRepBuilderAPI_MakeVertex(c.Value((c.FirstParameter() + c.LastParameter()) / 2)).Vertex()
        for nueva in candidatas:
            d = BRepExtrema_DistShapeShape(medio, nueva)
            if d.IsDone() and d.Value() < 1e-4:
                return nueva
        raise geo.ErrorGeometria("No se encontró la arista recortada.")

    par = _par_vecino(forma, [e for g in grupos for e in g.get("aristas") or []])
    originales, grupos = grupos, [dict(g, aristas=[reubicar(e) for e in g.get("aristas") or []]) for g in grupos]
    recortadas = [e for g in grupos for e in g["aristas"]]
    if _puntas(resto, recortadas):
        raise geo.ErrorGeometria("La bolita no separó la punta.")     # sin esto, `empalme` volvería a entrar acá
    radios = {float(g.get("radio", 0)) for g in grupos if g.get("tipo", "constante") == "constante"}
    corta = par is not None and aislado.EN_PREVIA      # fuera de la previa, el empalme de siempre: puede lograrlo (pirámide: 3 s)
    if corta and len(radios) == 1 == len(grupos):
        # Si el par vecino no entra, las demás tampoco: 0,2 s en vez de 1,4-1,6 s con las 13 del exprimidor (radio 4 a 10)
        prueba, r = BRepFilletAPI_MakeFillet(resto), radios.pop()
        for k in par:
            prueba.Add(r, recortadas[k])
        try:
            prueba.Build()
        except Exception:  # noqa: BLE001 — StdFail_NotDone
            pass
        if not prueba.IsDone():
            return _de_siempre_aparte(forma, originales, cadena_tangente)
    try:
        # sin el respaldo de B-2487: acá, si el kernel falla, sigue el empalme de siempre (B-644)
        empalmado = empalme(resto, grupos, cadena_tangente=cadena_tangente, respaldo=False)
    except geo.ErrorGeometria:
        if corta:
            return _de_siempre_aparte(forma, originales, cadena_tangente)
        raise
    if aislado.EN_PREVIA:
        return geo.compuesto([empalmado, punta])
    resultado = _validar(geo.booleano(empalmado, punta, "unir"), "Empalme")
    if len(geo.solidos(resultado)) != len(geo.solidos(forma)):
        raise geo.ErrorGeometria("La punta no quedó pegada.")
    return resultado


def _rechazar_arista_compartida(forma, grupos, cadena_tangente, que):
    """Una arista de más de dos caras (dos sólidos unidos que solo se tocan por ella) hace caer el proceso dentro del
    kernel (violación de memoria, sin excepción que atrapar): se rechaza antes."""
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    malas = [mapa.FindKey(i) for i in range(1, mapa.Size() + 1) if mapa.FindFromIndex(i).Size() > 2]
    malas = [e for e in malas if len(_padres(mapa, e)) > 2]
    if malas and any(_contiene(malas, e) for g in grupos
                     for e in _ampliar_tangentes(forma, g.get("aristas") or [], cadena_tangente)):
        raise geo.ErrorGeometria(f"{que}: dos partes solo se tocan ahí.")


def empalme(forma, grupos, **kw):
    """Empalme (ver `_empalme`); B-1404: ningún camino (vía de punta, perfil, aparte) devuelve un sólido de volumen ≤ 0."""
    _rechazar_arista_compartida(forma, grupos or [], kw.get("cadena_tangente", True), "Empalme")
    resultado = _empalme(forma, grupos, **kw)
    if geo.solidos(resultado) and geo.volumen_exacto(resultado) <= 0:
        raise geo.ErrorGeometria("Empalme: el radio no entra.")
    return resultado


def _empalme_sin_planos(forma, grupos, cadena_tangente, avisos):
    """B-2487: junto a caras planas no tangentes (tapas de un perfil de splines y un arco) el kernel termina el empalme
    pero deja una forma inválida; con esas caras como B-spline sale sana (igual que `_chaflan_sin_planos`). Solo se usa
    cuando el camino normal dio una forma inválida. Devuelve None si tampoco así sale un resultado sano."""
    try:
        if not any(geo.plano_de_cara(TopoDS.Face(c)) is not None for c in _unicos(forma, TopAbs_FACE)):
            return None
        copia, modificador = _planos_como_bspline(forma)
        traducidos = [dict(g, aristas=[TopoDS.Edge(modificador.ModifiedShape(e)) for e in g.get("aristas") or []])
                      for g in grupos]
        propios = []
        resultado = _empalme(copia, traducidos, cadena_tangente=cadena_tangente, avisos=propios, via_punta=False,
                             respaldo=False)
        _reponer_planos(resultado)
        if not geo.es_valida(resultado) or len(geo.solidos(resultado)) != len(geo.solidos(forma)) or (
                geo._aristas_defectuosas(resultado)[0] > geo._aristas_defectuosas(forma)[0]):
            return None
    except Exception:  # noqa: BLE001 — respaldo: ante cualquier falla queda el camino normal
        return None
    if avisos is not None:
        avisos.extend(propios)
    return resultado


def _empalme(forma, grupos, *, cadena_tangente=True, peso_tangencia=1.0, avisos=None, via_punta=True,
             solo_elegidas=False, respaldo=True):
    """Empalme (Fillet, tipo Fillet) por conjuntos de selección, cada uno con su tipo de radio.

    grupos: [{"aristas": [TopoDS_Edge], "tipo": "constante" | "variable" | "cuerda",
              "radio": r, "radios": [(posición 0..1, r), ...], "cuerda": c}]
    "cuerda" (Chord Length): radio = c / (2·sen(φ/2)), φ = ángulo entre normales en el medio de la arista.
    "variable": la posición se mide sobre cada arista (0 = inicio, 1 = fin), como los Radius Points.
    "esquina": "bola" (Rolling Ball, por defecto) o "setback" (con "setback" mm): donde se juntan tres o más aristas
    del conjunto, el radio crece hacia el vértice y vuelve al pedido a esa distancia (aproximado con radio variable).
    "asimetrico": `radio` sobre una cara y `radio2` sobre la otra. "continuidad": "g1" (por defecto) o "g2". Estos dos
    se hacen con `_empalme_por_perfil` (aristas rectas entre caras planas, una por una, sin cadena tangente) y van antes
    que el resto de los conjuntos, que se hacen con el kernel.
    `peso_tangencia` (Tangency Weight): positivo, 1 conserva el resultado anterior. Otro peso usa el perfil G1/G2
    en todos los conjuntos (radio constante o asimétrico, sin Setback); mismas limitaciones geométricas que G2.
    """
    if not grupos:
        raise geo.ErrorGeometria("Elegí al menos una arista para empalmar.")
    if not math.isfinite(peso_tangencia) or peso_tangencia <= 0:
        raise geo.ErrorGeometria("⚠ Grosor de tangencia: un número mayor que 0")
    if peso_tangencia != 1 and any(g.get("tipo", "constante") not in ("constante", "asimetrico")
                                  or g.get("esquina") == "setback" for g in grupos):
        raise geo.ErrorGeometria("Tangencia: solo radio constante o asimétrico.")
    por_perfil = [g for g in grupos if peso_tangencia != 1 or g.get("tipo") == "asimetrico" or g.get("continuidad") == "g2"]
    if por_perfil:
        for g in por_perfil:
            if not g.get("aristas"):
                raise geo.ErrorGeometria("Un conjunto de empalme no tiene aristas.")
            if g.get("tipo", "constante") not in ("constante", "asimetrico") or float(g.get("radio", 0)) <= 0 or (
                    g.get("tipo") == "asimetrico" and float(g.get("radio2", 0)) <= 0):
                raise geo.ErrorGeometria("⚠ G2: radio constante o asimétrico, positivo")
            for e in g.get("aristas") or []:
                e = _reubicar_arista(forma, e)
                forma = _empalme_por_perfil(forma, e, float(g["radio"]),
                                            float(g["radio2"]) if g.get("tipo") == "asimetrico" else float(g["radio"]),
                                            g.get("continuidad", "g1"), peso_tangencia,
                                            por_centro=g.get("por_centro"), avisos=avisos)
        grupos = [dict(g, aristas=[_reubicar_arista(forma, e) for e in g.get("aristas") or []])
                  for g in grupos if all(g is not x for x in por_perfil)]
        if not grupos:
            return forma
    if solo_elegidas and not cadena_tangente:
        forma, grupos = _empalmar_tramos(forma, grupos)
        if not grupos:
            return forma
    forma, grupos, sin_justas = _empalmar_caras_justas(forma, grupos, cadena_tangente, avisos)
    if not grupos:
        return forma
    puntas = via_punta and _puntas(forma, [e for g in grupos
                                           for e in _ampliar_tangentes(forma, g.get("aristas") or [], cadena_tangente)])
    if puntas:
        desde = time.monotonic()
        try:
            return _empalme_sin_puntas(forma, grupos, cadena_tangente, puntas)
        except _NoEntraEnLaPunta:
            raise
        except Exception:  # noqa: BLE001 — vía rápida (B-644): ante otra falla, el de siempre, aparte y con tope (B-1007)
            return _de_siempre_aparte(forma, grupos, cadena_tangente, desde)
    mf = BRepFilletAPI_MakeFillet(forma)
    vecinas, cajas, empalmadas, agregadas = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE), {}, [], []
    for grupo in grupos:
        tipo = grupo.get("tipo", "constante")
        aristas = _ampliar_tangentes(forma, grupo.get("aristas") or [], cadena_tangente)
        if not aristas:
            raise geo.ErrorGeometria("Un conjunto de empalme no tiene aristas.")
        empalmadas += aristas
        esquinas = []
        if grupo.get("esquina") == "setback":
            if tipo != "constante" or float(grupo.get("setback", 0)) <= 0:
                raise geo.ErrorGeometria("⚠ Setback pide radio constante y setback > 0")
            incidencia = {}
            for e in aristas:
                for v in _unicos(e, TopAbs_VERTEX):
                    k = next((w for w in incidencia if w.IsSame(v)), v)
                    incidencia[k] = incidencia.get(k, 0) + 1
            esquinas = [v for v, n in incidencia.items() if n >= 3]
        for e in aristas:
            if mf.Contour(e):           # ya está en un contorno (OpenCascade propaga por tangencia)
                continue
            if tipo == "constante":
                r = float(grupo.get("radio", 0))
                if r <= 0:
                    raise geo.ErrorGeometria("El radio del empalme debe ser positivo.")
                geo.rechazar_radio_de_arco(e, r)
                if not sin_justas:
                    _rechazar_cara_justa(forma, e, r, vecinas, cajas)
            if tipo == "constante" and esquinas:
                ley = _radios_con_setback(e, r, float(grupo["setback"]), esquinas)
            elif tipo == "constante":
                ley = r
            elif tipo == "cuerda":
                c = float(grupo.get("cuerda", 0))
                phi = _angulo_entre_caras(forma, e, vecinas)
                if c <= 0 or phi < 1e-6:
                    raise geo.ErrorGeometria("⚠ Cuerda positiva y arista no tangente")
                r = c / (2 * math.sin(phi / 2))
                geo.rechazar_radio_de_arco(e, r)
                _rechazar_cara_justa(forma, e, r, vecinas, cajas)
                ley = r
            elif tipo == "variable":
                puntos = sorted((float(u), float(r)) for u, r in grupo.get("radios", []))
                for u, r in puntos:
                    exigir_radio_empalme(r, "Radio" if u == 0 else "Radio final" if u == 1 else f"Radio en posición {u:g}")
                if len(puntos) < 2:
                    raise geo.ErrorGeometria("Radio variable: hacen falta 2 puntos.")
                if puntos[0][0] < 0 or puntos[-1][0] > 1:
                    raise geo.ErrorGeometria("⚠ Radio variable: cada punto va entre 0 y 1")
                for _, r in puntos:
                    geo.rechazar_radio_de_arco(e, r)
                    _rechazar_cara_justa(forma, e, r, vecinas, cajas)
                ley = puntos
            else:
                raise geo.ErrorGeometria(f"Tipo de radio desconocido: {tipo}")
            _agregar_a_empalme(mf, e, ley)
            agregadas.append((e, ley))
    if mf.NbContours() == 0:
        raise _sin_contorno(forma, empalmadas, "redondear")
    _rechazar_caida(forma, empalmadas, agregadas)
    try:
        mf.Build()
    except Exception:  # noqa: BLE001 — StdFail_NotDone
        pass
    if not mf.IsDone():
        # PL4 (tutorial «Fillet Order of Operations» de Plasticity): el orden de los empalmes es de
        # lo GRANDE a lo chico; un empalme chico hecho primero puede comerse el material del grande.
        desbordado = _empalme_desbordado(forma, grupos, cadena_tangente, avisos)
        if desbordado is not None:
            return desbordado
        raise geo.ErrorGeometria("El radio no entra: achicalo.")
    try:
        resultado = _validar(mf.Shape(), "Empalme")
        # BRepCheck puede dar válido y estanco aunque el empalme atraviese la pared de una cavidad.
        # B-2057: a un resultado roto `_validar` (ShapeFix) a veces le saca el sólido y lo da por válido (cáscara al revés)
        if (len(geo.solidos(resultado)) < len(geo.solidos(forma))
                or (geo.solidos(resultado) and geo.volumen_exacto(resultado) <= 0)
                or _cruza_mas_que(forma, resultado, avisos, roces=True)
                or _volumen_al_reves(forma, resultado, empalmadas, vecinas)):
            raise geo.ErrorGeometria("Empalme: el radio no entra.")
    except geo.ErrorGeometria:
        # B-2487: solo si el kernel dejó una forma inválida; lo que ya salía por el camino normal no cambia
        sin_planos = None
        if respaldo and not geo.es_valida(mf.Shape()):
            sin_planos = _empalme_sin_planos(forma, grupos, cadena_tangente, avisos)
        if sin_planos is None:
            raise
        return sin_planos
    return resultado


def empalme_completo(forma, central, lateral1, lateral2):
    """Redondeo completo (Full Round Fillet): la cara `central` se vuelve un semicírculo tangente a las dos caras laterales.
    Solo para dos caras laterales planas y paralelas, perpendiculares a la central, cuyas aristas con ella son rectas (el
    caso de una pared que se remata con media caña): el radio es la mitad de la distancia entre las laterales. El kernel
    no hace este empalme con un radio exacto (las dos superficies quedan tangentes entre sí), así que se corta la
    esquina con una caja menos un cilindro."""
    pc, p1, p2 = (_plano_de_cara(c) for c in (central, lateral1, lateral2))
    if None in (pc, p1, p2):
        raise geo.ErrorGeometria("⚠ Redondeo completo: elegí tres caras planas")
    n, n1, n2 = (np.asarray(p.normal, float) for p in (pc, p1, p2))
    if abs(float(n1 @ n2) + 1) > 1e-6:
        raise geo.ErrorGeometria("⚠ Las caras laterales deben ser paralelas")
    if abs(float(n @ n1)) > 1e-6:
        raise geo.ErrorGeometria("⚠ Laterales perpendiculares a la central")
    ancho = abs(float((np.asarray(p2.origen, float) - np.asarray(p1.origen, float)) @ n1))
    if ancho < 1e-6:
        raise geo.ErrorGeometria("Las caras laterales coinciden.")
    compartidas = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    aristas = [e for e in _aristas(central) if any(f.IsSame(lateral1) for f in _padres(compartidas, e))]
    if len(aristas) != 1:
        raise geo.ErrorGeometria("⚠ La cara central no toca la primera lateral")
    e1 = aristas[0]
    a, b = (np.array([q.X(), q.Y(), q.Z()]) for q in (BRep_Tool.Pnt_s(TopExp.FirstVertex_s(e1)),
                                                     BRep_Tool.Pnt_s(TopExp.LastVertex_s(e1))))
    largo = float(np.linalg.norm(b - a))
    if largo < 1e-6:
        raise geo.ErrorGeometria("⚠ La arista del redondeo no tiene largo")
    eje = (b - a) / largo
    if abs(float(eje @ n1)) > 1e-6 or abs(float(eje @ n)) > 1e-6 or BRepAdaptor_Curve(e1).GetType() != GeomAbs_Line:
        raise geo.ErrorGeometria("⚠ Aristas rectas y paralelas a las laterales")
    r = ancho / 2
    m = -n1                                                   # de la primera lateral hacia la segunda
    centro = a + m * r - n * r                                # eje del cilindro, r por debajo de la cara central
    esquina = centro - m * r
    marco = np.identity(4)
    marco[:3, 0], marco[:3, 1], marco[:3, 2], marco[:3, 3] = m, eje, n, esquina
    herramienta = geo.booleano(geo.transformar(geo.caja(ancho, largo, r + 1.0), marco),
                               geo.cilindro(r, largo, tuple(centro), tuple(eje)), "cortar")
    if geo.solidos(forma):
        return _validar(geo.unificar_caras(geo.booleano(forma, herramienta, "cortar")), "Redondeo completo")
    return _recortar_esquina(forma, herramienta, True, "Redondeo completo")


def _recortar_esquina(forma, herramienta, convexa, operacion):
    """Corta (arista convexa) o rellena (cóncava) la esquina con `herramienta`. SUP-28: un cuerpo de superficie no tiene
    adentro: se cortan las caras que la herramienta tapa y se cose su cara curva (la del empalme)."""
    if geo.solidos(forma):
        return _validar(geo.booleano(forma, herramienta, "cortar" if convexa else "unir"), operacion)
    costura = BRepBuilderAPI_Sewing(1e-4)
    cortada = geo.booleano(forma, herramienta, "cortar")
    costura.Add(cortada)

    def toca(cuerpo, arista):
        c = BRepAdaptor_Curve(arista)
        return geo.punto_toca(cuerpo, tuple(_np(c.Value((c.FirstParameter() + c.LastParameter()) / 2))), 1e-6)
    for cara in geo.caras(herramienta):
        # Las apoyadas en la superficie (las franjas que se sacaron) no vuelven. Lo curvo entra; lo plano, si se apoya en
        # dos bordes de lo que quedó: B-2154, el bisel del chaflán y la tapa donde la superficie sigue la cadena tangente
        if geo.area(geo.booleano(cara, forma, "intersecar")) > geo.area(cara) / 2:
            continue
        if _plano_de_cara(cara) is None or sum(toca(cortada, a) for a in _aristas(cara)) >= 2:
            costura.Add(cara)
    costura.Perform()
    return _validar(costura.SewedShape(), operacion)


def _agregar_a_empalme(mf, arista, ley):
    """`ley`: el radio, o los puntos (posición 0..1, radio) de un radio variable."""
    if isinstance(ley, (int, float)):
        mf.Add(ley, arista)
        return
    arr = Array1_gp_Pnt2d(1, len(ley))
    for i, (u, r) in enumerate(ley, 1):
        arr.SetValue(i, gp_Pnt2d(u, r))
    mf.Add(arr, arista)


def _probar_empalme_aparte(forma, leyes):
    """Lo que corre el proceso aparte de `_rechazar_caida`: solo el kernel, para ver si sobrevive."""
    mf, todas = BRepFilletAPI_MakeFillet(forma), _aristas(forma)
    for i, ley in leyes:
        if not mf.Contour(todas[i]):
            _agregar_a_empalme(mf, todas[i], ley)
    try:
        mf.Build()
    except Exception:  # noqa: BLE001 — StdFail_NotDone: el camino normal da el error
        pass


class _CaidaEnPrueba(geo.ErrorGeometria):
    """B-2596: el kernel se cayó en el proceso aparte; ningún plan B lo vuelve a intentar."""


def _rechazar_caida(forma, empalmadas, agregadas):
    """B-2596 / B-2510: con varias aristas curvas libres juntas `BRepFilletAPI_MakeFillet.Build` puede hacer caer el proceso
    (violación de memoria, sin excepción que atrapar). Se prueba antes en un proceso aparte, con lo mismo que se le agregó
    al kernel (`agregadas`: pares (arista, ley)), y ahí la caída es un error normal. Rectas y círculos no pagan la prueba.
    Si el proceso aparte no puede arrancar o tarda, sigue el camino normal. Adentro de un proceso aparte no hace falta."""
    from . import aislado
    if aislado.EN_HIJO or len(empalmadas) < 2 or all(
            BRepAdaptor_Curve(e).GetType() in (GeomAbs_Line, GeomAbs_Circle) for e in empalmadas):
        return
    if _puntas(forma, empalmadas):      # va por otro camino (B-644), y la prueba tardaría minutos
        return
    todas = _aristas(forma)
    leyes = [(next(i for i, t in enumerate(todas) if t.IsSame(e)), ley) for e, ley in agregadas]
    try:
        aislado.correr("probar_empalme", forma, TOPE_PROBAR_EMPALME, leyes=leyes)
    except aislado.SinMemoria as e:
        raise geo.ErrorRecursos(f"Empalme: {e.motivo}.") from e
    except aislado.CaidaNativa as e:
        raise _CaidaEnPrueba("El radio no entra: achicalo.") from e
    except aislado.Cancelado:
        raise
    except aislado.TareaAislada:
        pass


TOPE_PROBAR_EMPALME = 30    # s


def empalme_reglas(forma, caras_a, caras_b=None, *, radio, tipo="todas", redondeos="ambos", por_centro=False,
                   avisos=None):
    """Rule Fillet: "todas" = todas las aristas de caras_a; "entre" = aristas compartidas entre
    caras_a y caras_b. redondeos: "ambos" | "redondeos" (solo convexas) | "empalmes" (solo cóncavas)."""
    if tipo not in ("todas", "entre"):
        raise geo.ErrorGeometria(f"Regla desconocida: {tipo}")
    if tipo == "entre" and not caras_b:
        raise geo.ErrorGeometria("⚠ Regla 'entre' necesita dos grupos de caras")
    filtro = {"ambos": {ChFiDS_Convex, ChFiDS_Concave}, "redondeos": {ChFiDS_Convex},
              "empalmes": {ChFiDS_Concave}}.get(redondeos)
    if filtro is None:
        raise geo.ErrorGeometria(f"Opción Rounds/Fillets desconocida: {redondeos}")
    analisis = _analisis(forma, 1.0)
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    elegidas = []
    for e in _aristas(forma):
        caras = _padres(arista_caras, e)
        if len(caras) != 2 or BRep_Tool.Degenerated_s(e) or not (_tipos_arista(analisis, e) & filtro):
            continue
        en_a = [_contiene(caras_a, f) for f in caras]
        if tipo == "todas":
            ok = any(en_a)
        else:
            en_b = [_contiene(caras_b, f) for f in caras]
            ok = (en_a[0] and en_b[1]) or (en_a[1] and en_b[0])
        if ok:
            elegidas.append(e)
    if not elegidas:
        raise geo.ErrorGeometria("La regla no encontró aristas para empalmar.")
    grupo = {"aristas": elegidas, "tipo": "constante", "radio": radio, "por_centro": por_centro}
    try:
        return empalme(forma, [grupo], cadena_tangente=False, avisos=avisos)
    except geo.ErrorGeometria as error:
        # B-2481: se saltean las aristas que solas no entran y se dice cuáles; sin `avisos` nadie se enteraría.
        # shortcut: con más de 64 aristas no se prueba una por una (un empalme por arista); si hace falta, por mitades.
        cortes = geo.ErrorRecursos, _NoEntraEnLaPunta, _CaidaEnPrueba    # ningún plan B se los traga (B-2056)
        if isinstance(error, cortes) or avisos is None or not 1 < len(elegidas) <= 64:
            raise
        entran, fuera = [], []
        for e in elegidas:
            try:
                empalme(forma, [dict(grupo, aristas=[e])], cadena_tangente=False)
                entran.append(e)
            except cortes:
                raise
            except geo.ErrorGeometria:
                fuera.append(e)
        if not entran or not fuera:
            raise
        propios = []
        try:
            resultado = empalme(forma, [dict(grupo, aristas=entran)], cadena_tangente=False, avisos=propios)
        except geo.ErrorGeometria:
            raise error from None
        donde = "; ".join(_medio_de_arista(e) for e in fuera[:3]) + ("…" if len(fuera) > 3 else "")
        cuantas = "1 arista" if len(fuera) == 1 else f"{len(fuera)} aristas"
        avisos.extend(propios + [f"⚠ Empalme por regla: el radio no entra en {cuantas} (en {donde}): sin redondear"])
        return resultado


def _medio_de_arista(arista):
    """«x 15, y 10, z 10»: el punto medio de una arista, para nombrarla en un aviso."""
    c = BRepAdaptor_Curve(arista)
    p = _np(c.Value((c.FirstParameter() + c.LastParameter()) / 2))
    return ", ".join(f"{eje} {round(float(v), 2) + 0:g}" for eje, v in zip("xyz", p, strict=True))


# ---------------------------------------------------------------- chaflán
def caras_entre_semilla_y_limite(forma, semilla, caras_limite=(), aristas_limite=()):
    """Seleccionar › Semilla y límite: las caras de `forma` a las que se llega desde la cara `semilla` pasando de cara
    en cara por las aristas, sin cruzar las aristas límite ni entrar en las caras límite (la semilla va primero)."""
    vecinas = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    vistas, pendientes = [semilla], [semilla]
    while pendientes:
        for a in _aristas(pendientes.pop()):
            if _contiene(aristas_limite, a):
                continue
            for otra in _padres(vecinas, a):
                if not _contiene(vistas, otra) and not _contiene(caras_limite, otra):
                    vistas.append(TopoDS.Face(otra))
                    pendientes.append(vistas[-1])
    return vistas


def _sobre_la_superficie(cara, superficie):
    """¿El centro de la cara está sobre `superficie` (compuesto de caras)? Distingue las caras que ya existían de las
    que creó una operación."""
    p, _ = _punto_normal(cara)
    return BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex(), superficie).Value() < 1e-6


def _ingletear(original, chaflanado, alcance):
    """Esquina «Inglete» (Corner Type › Miter): donde se juntan varios chaflanes el kernel deja una cara chica que los
    une (esquina «Chaflán»); acá las caras de los chaflanes se prolongan hasta cortarse en un punto. En cada una de
    esas caras de unión, se agrega lo que queda entre ella y el vértice: el cuerpo original recortado por los planos
    de los chaflanes que llegan, dentro de una caja de lado `alcance` alrededor. Solo chaflanes planos."""
    superficie = geo.compuesto(geo.caras(original))
    nuevas = [c for c in geo.caras(chaflanado) if not _sobre_la_superficie(c, superficie)]
    arista_caras = _ancestros(chaflanado, TopAbs_EDGE, TopAbs_FACE)

    def vecinas_nuevas(cara):
        salida = []
        for e in _aristas(cara):
            salida += [f for f in _padres(arista_caras, e) if not f.IsSame(cara) and _contiene(nuevas, f)
                       and not _contiene(salida, f)]
        return salida
    resultado, hubo = chaflanado, False
    for union in nuevas:
        lados = vecinas_nuevas(union)
        if len(lados) < 3:               # una cara de unión toca a tres chaflanes; con menos no hay esquina que ingletear
            continue
        centro = geo.centro_masa(union, True)
        local = geo.caja(2 * alcance, 2 * alcance, 2 * alcance, tuple(c - alcance for c in centro))
        local = geo.booleano(original, local, "intersecar")
        for chaflan_ in lados:
            plano = geo.plano_de_cara(TopoDS.Face(chaflan_))
            if plano is None:
                raise geo.ErrorGeometria("⚠ «Inglete» va solo con chaflanes planos")
            # la losa se centra en el origen del plano (proyección del origen del mundo): se suma lo que se aleja la esquina
            tam = 4 * alcance + 4 * _diagonal(original) + float(np.linalg.norm(plano.origen - centro))
            detras = geo.extruir([geo.cara_de_plano(plano, tam)], plano.normal, -tam)
            local = geo.booleano(local, detras, "intersecar")
        resultado, hubo = geo.booleano(resultado, local, "unir"), True
    if not hubo:
        raise geo.ErrorGeometria("⚠ «Inglete»: no hay esquinas de 3 chaflanes")
    return _validar(geo.unificar_caras(resultado), "Chaflán")


def _mezclar(original, chaflanado, alcance, distancia):
    """Esquina «Mezcla» (Corner Type › Blend): el inglete de `_ingletear` con las aristas que unen los chaflanes
    entre sí redondeadas, así los chaflanes se funden en el vértice sin arista viva. Radio: 0,4 de la distancia menor;
    si el kernel no puede, se prueba con la mitad (hasta tres veces)."""
    inglete = _ingletear(original, chaflanado, alcance)
    superficie = geo.compuesto(geo.caras(original))
    nuevas = [c for c in geo.caras(inglete) if not _sobre_la_superficie(c, superficie)]
    arista_caras = _ancestros(inglete, TopAbs_EDGE, TopAbs_FACE)
    entre = []
    for cara in nuevas:
        for e in _aristas(cara):
            padres = _padres(arista_caras, e)
            if len(padres) == 2 and all(_contiene(nuevas, p) for p in padres) and not _contiene(entre, e):
                entre.append(e)
    radio = 0.4 * distancia
    for _ in range(3):
        try:
            return _validar(empalme(inglete, [{"aristas": entre, "tipo": "constante", "radio": radio}]), "Chaflán")
        except geo.ErrorGeometria:
            radio /= 2
    raise geo.ErrorGeometria("⚠ «Mezcla» no pudo redondear: probá «Inglete»")


def _sin_contorno(forma, aristas, que):
    """B-454: el kernel no arma contorno sobre una arista tangente (lisa); decir eso y no «no pertenecen al cuerpo»."""
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)

    def lisa(e):
        try:
            return _angulo_entre_caras(forma, e, mapa) < 1e-3
        except geo.ErrorGeometria:           # no separa dos caras de este cuerpo
            return False
    if aristas and all(map(lisa, aristas)):
        return geo.ErrorGeometria(f"Arista tangente: no hay nada que {que}.")
    # B-1106: la costura de un cilindro pertenece a UNA sola cara (la misma de los dos lados): no hay esquina
    if aristas and all(len(_padres(mapa, e)) == 1 for e in aristas):
        return geo.ErrorGeometria(f"Es una costura sin esquina: nada que {que}.")
    return geo.ErrorGeometria("Las aristas elegidas no pertenecen al cuerpo.")


def _planos_como_bspline(forma):
    """(copia de `forma` con sus caras planas como B-spline, el modificador que traduce sus aristas y caras)."""
    from OCP.BRepTools import BRepTools_Modifier
    from OCP.ShapeCustom import ShapeCustom_ConvertToBSpline
    conversion = ShapeCustom_ConvertToBSpline()
    conversion.SetExtrusionMode(False)
    conversion.SetRevolutionMode(False)
    conversion.SetOffsetMode(False)
    conversion.SetPlaneMode(True)
    modificador = BRepTools_Modifier(forma)
    modificador.Perform(conversion)
    return modificador.ModifiedShape(forma), modificador


def _reponer_planos(forma):
    """Las caras B-spline que son planas vuelven a ser planos (para bocetar sobre ellas, medir y los comandos que
    piden caras planas)."""
    from OCP.Geom import Geom_Plane
    from OCP.GeomLib import GeomLib_IsPlanarSurface
    from OCP.TopLoc import TopLoc_Location
    for cara in _unicos(forma, TopAbs_FACE):
        cara = TopoDS.Face(cara)
        if BRepAdaptor_Surface(cara).GetType() != GeomAbs_BSplineSurface:
            continue
        superficie = BRep_Tool.Surface_s(cara)
        plana = GeomLib_IsPlanarSurface(superficie, 1e-7)
        if not plana.IsPlanar():
            continue
        u0, u1, v0, v1 = superficie.Bounds()
        p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
        superficie.D1((u0 + u1) / 2, (v0 + v1) / 2, p, du, dv)
        normal = du.Crossed(dv)
        if normal.Magnitude() < 1e-12:
            continue
        origen = plana.Plan().Location()
        plano = Geom_Plane(gp_Pln(origen, gp_Dir(normal)))       # la misma normal: la cara no cambia de lado
        BRep_Builder().UpdateFace(cara, plano, TopLoc_Location(), BRep_Tool.Tolerance_s(cara))


def _chaflan_kernel(forma, cortes, factor=1.0):
    """El chaflán del kernel sobre una copia de `forma` con las caras planas como B-spline, con las distancias de
    `cortes` por `factor`. Devuelve el `BRepFilletAPI_MakeChamfer` ya construido."""
    copia, modificador = _planos_como_bspline(forma)
    mc = BRepFilletAPI_MakeChamfer(copia)
    for metodo, args in cortes:
        nuevos = []
        for i, a in enumerate(args):
            if not isinstance(a, float):
                a = modificador.ModifiedShape(a)
                a = TopoDS.Edge(a) if a.ShapeType() == TopAbs_EDGE else TopoDS.Face(a)
            elif not (metodo == "AddDA" and i == 1):      # el ángulo no se achica
                a *= factor
            nuevos.append(a)
        getattr(mc, metodo)(*nuevos)
    try:
        mc.Build()
    except Exception:  # noqa: BLE001 — StdFail_NotDone
        pass
    return mc


def _chaflan_sin_planos(forma, cortes):
    """B-2474: con caras planas junto a otras extruidas o cilíndricas que no son tangentes, el kernel no termina el
    chaflán aunque la distancia entre (un perfil de splines y un arco: ni 0,05 mm en el arco); con esas caras planas
    como B-spline sí. Solo se usa cuando el camino normal falló. Devuelve None si tampoco así sale un resultado sano."""
    try:
        mc = _chaflan_kernel(forma, cortes)
        if not mc.IsDone():
            return None
        resultado = mc.Shape()
        _reponer_planos(resultado)
        resultado = _validar(resultado, "Chaflán")
        if len(geo.solidos(resultado)) != len(geo.solidos(forma)) or (
                geo._aristas_defectuosas(resultado)[0] > geo._aristas_defectuosas(forma)[0]):
            return None
        # el volumen cambia, como mucho, lo de una sección de chaflán (con margen) a lo largo de las aristas
        tope = sum(geo.longitud(args[-2] if len(args) > 2 else args[-1]) * (2 * max(
            a for a in args if isinstance(a, float))) ** 2 for _, args in cortes)
        antes = geo.volumen_exacto(forma, 1e-5)
        if geo.solidos(forma) and abs(geo.volumen_exacto(resultado, 1e-5) - antes) > tope + 2e-3 * abs(antes):
            return None
    except Exception:  # noqa: BLE001 — respaldo: ante cualquier falla queda el error del camino normal
        return None
    return resultado


def _por_que_no_chaflan(forma, cortes):
    """El mensaje de un chaflán que el kernel no hizo: «muy grande» solo si con una distancia mucho más chica sí sale."""
    for factor in (0.05, 0.005):
        try:
            if _chaflan_kernel(forma, cortes, factor).IsDone():
                return "⚠ Chaflán: distancia muy grande. Achicala."
        except Exception:  # noqa: BLE001 — sin diagnóstico, el mensaje que no le echa la culpa a nada
            pass
    return "⚠ Chaflán: no salió. Probá otra medida o menos aristas."


def chaflan(forma, grupos, *, cadena_tangente=True, esquina="chaflan", avisos=None, solo_elegidas=False):
    """Chaflán (Chamfer) por conjuntos de selección.

    grupos: [{"aristas": [TopoDS_Edge], "tipo": "distancia_igual" | "dos_distancias" | "distancia_angulo",
              "distancia": d (d1), "distancia2": d2, "angulo": grados, "cara": TopoDS_Face opcional,
              "voltear": bool}]
    "cara" es el lado donde se mide la primera distancia; si no viene se toma la primera cara vecina
    de la arista (orden estable del kernel) y "voltear" pasa a la otra (botón Flip de Fusion).
    `esquina` (Corner Type): "chaflan" (Chamfer: el kernel une los chaflanes con una cara chica), "inglete"
    (Miter: se cortan en un punto, ver `_ingletear`) o "mezcla" (Blend: inglete con la unión redondeada, `_mezclar`).
    `solo_elegidas`: con la cadena apagada, achaflana de verdad solo lo elegido (B-2142).
    """
    if esquina not in ("chaflan", "inglete", "mezcla"):
        raise geo.ErrorGeometria(f"⚠ Tipo de esquina desconocido: {esquina}")
    if not grupos:
        raise geo.ErrorGeometria("Elegí al menos una arista para el chaflán.")
    _rechazar_arista_compartida(forma, grupos, cadena_tangente, "Chaflán")
    if solo_elegidas and not cadena_tangente:
        sueltas, resto = _separar_sueltas(forma, grupos)
        if sueltas:
            return _chaflanar_tramos(forma, sueltas, resto, esquina, avisos)
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    estanco_antes = geo._aristas_defectuosas(forma)[0] == 0
    mc = BRepFilletAPI_MakeChamfer(forma)
    elegidas, cortes = [], []
    for grupo in grupos:
        tipo = grupo.get("tipo", "distancia_igual")
        d1 = float(grupo.get("distancia", 0))
        if d1 <= 0:
            raise geo.ErrorGeometria("La distancia del chaflán debe ser positiva.")
        aristas = _ampliar_tangentes(forma, grupo.get("aristas") or [], cadena_tangente)
        if not aristas:
            raise geo.ErrorGeometria("Un conjunto de chaflán no tiene aristas.")
        for e in aristas:
            if mc.Contour(e):
                continue
            elegidas.append(e)
            if tipo == "distancia_igual":
                mc.Add(d1, e)
                cortes.append(("Add", (d1, e)))
                continue
            vecinas = _padres(arista_caras, e)
            if len(vecinas) != 2:
                raise geo.ErrorGeometria("La arista del chaflán no separa dos caras.")
            cara = grupo.get("cara")
            if cara is None or not _contiene(vecinas, cara):
                cara = vecinas[0]
            if grupo.get("voltear"):
                cara = vecinas[1] if cara.IsSame(vecinas[0]) else vecinas[0]
            cara = TopoDS.Face(cara)
            if tipo == "dos_distancias":
                d2 = float(grupo.get("distancia2", 0))
                if d2 <= 0:
                    raise geo.ErrorGeometria("⚠ La segunda distancia debe ser positiva")
                mc.Add(d1, d2, e, cara)
                cortes.append(("Add", (d1, d2, e, cara)))
            elif tipo == "distancia_angulo":
                ang = float(grupo.get("angulo", 45.0))
                if not 0 < ang < 90:
                    raise geo.ErrorGeometria("⚠ El ángulo del chaflán va de 0 a 90")
                mc.AddDA(d1, math.radians(ang), e, cara)
                cortes.append(("AddDA", (d1, math.radians(ang), e, cara)))
            else:
                raise geo.ErrorGeometria(f"Tipo de chaflán desconocido: {tipo}")
    if mc.NbContours() == 0:
        raise _sin_contorno(forma, elegidas, "achaflanar")
    try:
        mc.Build()
    except Exception:  # noqa: BLE001 — StdFail_NotDone
        pass
    if mc.IsDone():
        resultado = _validar(mc.Shape(), "Chaflán")
    else:
        resultado = _chaflan_sin_planos(forma, cortes)
        if resultado is None:
            raise geo.ErrorGeometria(_por_que_no_chaflan(forma, cortes))
    # B-162: un chaflán que abre un sólido estanco es un error, no un «ok».
    if estanco_antes and geo._aristas_defectuosas(resultado)[0] > 0:
        raise geo.ErrorGeometria("⚠ Esa distancia abrió el cuerpo: achicala")
    if esquina != "chaflan":
        alcance = 1.5 * max(float(g.get(k, 0) or 0) for g in grupos for k in ("distancia", "distancia2"))
        if esquina == "inglete":
            resultado = _ingletear(forma, resultado, alcance)
        else:
            resultado = _mezclar(forma, resultado, alcance, min(float(g.get(k) or 0) for g in grupos
                                                                for k in ("distancia", "distancia2") if g.get(k)))
    if ((geo.solidos(resultado) and geo.volumen_exacto(resultado) <= 0)
            or _cruza_mas_que(forma, resultado, avisos, roces=True)
            or _volumen_al_reves(forma, resultado, elegidas, arista_caras)):
        raise geo.ErrorGeometria("Chaflán: la distancia no entra.")
    return resultado


# ---------------------------------------------------------------- vaciado
def _cara_sigue_puesta(resultado, cara, espesor):
    """True si la cara quitada sigue tapando el resultado. Se mira el punto central de la cara: en un vaciado bien
    hecho queda en la abertura, lejos de las paredes. Solo se decide si ese punto cae dentro de la cara y a más de
    cuatro espesores de su borde (más cerca, el canto de una pared inclinada puede taparlo con razón)."""
    p, _ = _punto_normal(cara)
    v = BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex()
    if not geo.se_tocan(v, cara, 1e-5) or geo.se_tocan(v, geo.compuesto(_aristas(cara)), 4 * espesor):
        return False
    return geo.se_tocan(v, resultado, 1e-5)


def _medida_minima(forma):
    """La medida más chica de la caja envolvente de `forma` (mm)."""
    (x0, y0, z0), (x1, y1, z1) = geo.caja_envolvente(forma)
    return min(x1 - x0, y1 - y0, z1 - z0)


def _demasiado_grueso(forma, espesor, hueco=False):
    """Mensaje si el espesor no entra en la pieza (None si entra): con caras quitadas, una pared no puede ser más
    gruesa que la medida más chica de la caja envolvente; en un hueco cerrado, ni la mitad (las dos paredes de
    enfrente se tocan y no queda cavidad)."""
    medida = _medida_minima(forma)
    limite = medida / 2 if hueco else medida
    if abs(espesor) < limite - 1e-9:
        return None
    return f"{abs(espesor):g} no entra: usá menos de {limite:g} mm."


def _pared_de_agujero_doble(forma, espesor):
    """¿Algún agujero redondo deja hasta una cara plana, o hasta otro agujero, una pared de exactamente 2 × `espesor`?"""
    ejes, radios, planos = [], [], []
    for cara in geo.caras(forma):
        superficie = BRepAdaptor_Surface(cara)
        if superficie.GetType() == GeomAbs_Plane:
            planos.append(_punto_normal(cara))
        elif superficie.GetType() == GeomAbs_Cylinder and math.isfinite(_radio_saliente(cara, hueco=True)):
            cilindro = superficie.Cylinder()
            ejes.append((_np(cilindro.Location()), _np(cilindro.Axis().Direction())))
            radios.append(cilindro.Radius())
    if not ejes:
        return False
    puntos, rumbos = (np.array(x) for x in zip(*ejes, strict=True))
    radios, pared = np.array(radios), 2 * espesor
    for p, n in planos:
        hueco = np.abs((puntos - p) @ n) - radios
        if np.any((np.abs(rumbos @ n) < 1e-9) & (np.abs(hueco - pared) < 1e-6)):
            return True
    for p, d, r in zip(puntos, rumbos, radios, strict=True):
        entre = puntos - p
        lejos = np.linalg.norm(entre - np.outer(entre @ d, d), axis=1) - radios - r
        if np.any((np.abs(rumbos @ d) > 1 - 1e-9) & (np.abs(lejos - pared) < 1e-6)):
            return True
    return False


# B-2166/B-2168: el vaciado en curso pide la esquina de AFUERA viva (afilado, version_vaciado 3); y, si no salió, si quedó
# redondeada (para avisar). Van por contexto: los lee lo que está 5 llamadas más abajo.
_VIVA = ContextVar("vaciado_viva", default=False)
# True: version_vaciado 3 (B-2170: el labio); False: paso guardado; None: fuera de `vaciado` o en otro proceso
_NUEVO = ContextVar("vaciado_nuevo", default=None)
_REDONDEADO = ContextVar("vaciado_redondeado", default=None)
# B-2337: en la primera pasada de `vaciado`, lista donde `_cascara_con_labio` anota que no cortó las láminas en el radio
_SIN_RECORTE = ContextVar("vaciado_sin_recorte", default=None)


def _anotar_redondeo(forma, exterior):
    """El desfase redondeado agrega caras (una por arista o vértice que sobresale): si hay, quedó redondeado."""
    if (notas := _REDONDEADO.get()) is not None and len(geo.caras(exterior)) > len(geo.caras(forma)):
        notas.append(True)


def _afuera_sin_redondear(forma, espesor):
    """B-2166: cuando el kernel no hace el desfase hacia afuera con unión afilada (dos cilindros cruzados), se hace el
    redondeado y se le sacan las caras de redondeo (las vecinas se prolongan hasta cortarse). None si no queda un sólido
    válido con las mismas caras que el cuerpo."""
    try:
        mo = BRepOffsetAPI_MakeOffsetShape()
        mo.PerformByJoin(forma, float(espesor), TOL, BRepOffset_Skin, False, False, GeomAbs_Arc)
        if not mo.IsDone():
            return None
        redondo = mo.Shape()
        if redondo.IsNull():        # pedirle el tipo a una forma nula cierra el programa (caja con el borde empalmado)
            return None
        if redondo.ShapeType() == TopAbs_SHELL and BRep_Tool.IsClosed_s(redondo):
            redondo = BRepBuilderAPI_MakeSolid(TopoDS.Shell(redondo)).Solid()
        puntas = [c for tipo in (TopAbs_EDGE, TopAbs_VERTEX) for e in _unicos(forma, tipo)
                  for c in mo.Generated(e) if c.ShapeType() == TopAbs_FACE]
        sacar = BRepAlgoAPI_Defeaturing()
        sacar.SetShape(redondo)
        sacar.AddFacesToRemove(_lista_occ(puntas))
        sacar.Build()
        vivo = sacar.Shape()
        if (sacar.IsDone() and len(geo.solidos(vivo)) == len(geo.solidos(forma)) and geo.es_valida(vivo)
                and len(geo.caras(vivo)) == len(geo.caras(forma))
                and geo.volumen_exacto(vivo) > geo.volumen_exacto(redondo)):
            return vivo
    except Exception:  # noqa: BLE001 — plan B: si falla, se redondea y se avisa
        pass
    return None


def _desfase_afuera(forma, espesor, union):
    """`_desfase_cuerpo` hacia afuera que no pierde la esquina viva sin decirlo (B-2166, B-2168)."""
    try:
        exterior = _desfase_cuerpo(forma, espesor, union)
    except geo.ErrorRecursos:
        raise
    except geo.ErrorGeometria:
        if not _VIVA.get():
            raise
        if (vivo := _afuera_sin_redondear(forma, espesor)) is not None:
            return vivo
        union = GeomAbs_Arc
        exterior = _desfase_cuerpo(forma, espesor, union)
    if union == GeomAbs_Arc:
        _anotar_redondeo(forma, exterior)
    return exterior


def _huecos_curvos(forma, quitadas, te):
    """Caras curvas hacia adentro (agujeros, rincones empalmados) de radio ≤ `te`: al desfasar hacia afuera se cierran."""
    try:
        return [c for c in geo.caras(forma) if not _contiene(quitadas, c) and _radio_saliente(c, hueco=True) <= te + 1e-6]
    except Exception:  # noqa: BLE001 — si no se puede medir, el camino de siempre
        return []


def _tapar_huecos(forma, quitadas, huecos, te):
    """(`forma` con `huecos` rellenos, las caras `quitadas` en ella); None si no se pudo. Un bolsillo o agujero ciego
    angosto va entero (pared y fondo)."""
    quitar = list(huecos)
    for grupo, bordes in _lazos(forma):
        planas = [c for c in grupo if _plano_de_cara(c)]
        curvas = [c for c in grupo if not _contiene(planas, c)]
        if (not planas or not curvas or any(_contiene(quitadas, c) for c in grupo)
                or not all(_contiene(huecos, c) for c in curvas)):
            continue
        plano = next((p for p in (_plano_de_cara(h) for h, _w, _a in bordes) if p), _plano_de_cara(planas[0]))
        if _ancho(grupo, np.asarray(plano.normal, float)) <= 2 * te + 1e-6:
            quitar += [c for c in planas if not _contiene(quitar, c)]
    return _suprimir(forma, quitar, list(quitadas))


def _cubre_afuera(forma, huecos, parte, te):
    """¿`parte`, lo de afuera, tiene todo lo que está a menos de `te` adentro de `huecos`? Una cara que se dio vuelta deja
    aire ahí."""
    from .consejos_diseno import _puntos_cara
    try:
        antes = [BRepClass3d_SolidClassifier(x) for x in geo.solidos(forma)]
        despues = [BRepClass3d_SolidClassifier(x) for x in geo.solidos(parte)]
        for cara in huecos:
            hondo = 0.99 * min(_radio_saliente(cara, hueco=True), te)
            for p, n in _puntos_cara(cara):
                q = p + n * hondo
                if _estado(antes, q) == "fuera" and _estado(despues, q) == "fuera":
                    return False
    except Exception:  # noqa: BLE001 — es un control: si no se puede medir, no inventa una falla
        return True
    return True


def _afuera(forma, caras, te, union):
    """La pared de afuera del vaciado (sin `caras`, el cuerpo desfasado). B-2243: un agujero o rincón curvo de radio ≤ `te`
    se cierra; el kernel lo da vuelta, así que se tapa antes de desfasar, como Fusion. Si no queda tapado: error en un paso
    nuevo; lo ya guardado sale como estaba, con aviso."""
    def desfasar(cuerpo, quitadas):
        return _cascara(cuerpo, quitadas, te, union) if quitadas else _desfase_afuera(cuerpo, te, union)

    huecos = _huecos_curvos(forma, caras, te)
    if huecos and _NUEVO.get():
        notas = _REDONDEADO.get()
        previas = len(notas or ())
        try:
            if (tapada := _tapar_huecos(forma, caras, huecos, te)) is not None:
                parte = desfasar(*tapada)
                if caras:      # los tapones de los huecos son parte de la pared; lo de un rincón empalmado, no
                    parte = _unificar(geo.booleano(geo.unir_todos([parte, tapada[0]]), forma, "cortar"))
                # un tapón suelto (agujero ciego con la boca en una cara quitada) no está medido en Fusion: no vale
                if (geo.es_valida(parte) and len(geo.solidos(parte)) <= len(geo.solidos(forma))
                        and _cubre_afuera(forma, huecos, parte, te)):
                    return parte
        except geo.ErrorRecursos:
            raise
        except Exception:  # noqa: BLE001 — vía aparte: si falla, rige el camino de siempre
            pass
        if notas is not None:
            del notas[previas:]      # lo que anotó el intento descartado no es de la pieza que sale
    parte = desfasar(forma, caras)
    if huecos and not _cubre_afuera(forma, huecos, parte, te):
        if _NUEVO.get():
            raise geo.ErrorGeometria("Vaciado: un hueco fino no se tapa.")
        if (notas := _REDONDEADO.get()) is not None:
            notas.append("hueco")
    return parte


def _resultado_imposible(forma, resultado, espesor):
    """True si lo que devolvió el kernel no puede ser el vaciado de `forma`: volumen cero o negativo (un sólido «al
    revés»), o material fuera de donde puede quedar la pared (hacia adentro, dentro de la caja de la pieza y con menos
    volumen que ella; hacia afuera, dentro de la caja agrandada en el espesor). Pasaba sin error: una caja de
    40 × 40 × 10 vaciada 25 mm salía más alta y con más volumen; un prisma con cortes cerca de la cara quitada, con
    volumen negativo."""
    despues = geo.volumen_exacto(resultado)
    if despues <= 0:
        return True
    caja, caja_r = geo.caja_envolvente(forma), geo.caja_envolvente(resultado)
    if caja_r is None:
        return True
    # Una esquina viva sobresale más que el espesor (espesor / sen(ángulo/2)): 20 veces cubre hasta unos 6°.
    holgura = max(0.0, espesor) * (20 if _VIVA.get() else 1) + max(1e-4 * math.dist(*caja), 1e-5)
    if any(r < a - holgura for r, a in zip(caja_r[0], caja[0], strict=True)) or \
            any(r > b + holgura for r, b in zip(caja_r[1], caja[1], strict=True)):
        return True
    return espesor < 0 and despues > geo.volumen_exacto(forma) * (1 + 1e-9)


def _falla_kernel(forma, espesor, hueco=False):
    """Mensaje para un vaciado que el kernel no hizo (o hizo mal) con un espesor que, en principio, entra."""
    return (_demasiado_grueso(forma, espesor, hueco) or _media_pieza(forma, espesor)
            or f"Vaciado: {abs(espesor):g} mm no sale. Probá menos.")


def _media_pieza(forma, espesor):
    """B-2590: hacia adentro (`espesor` < 0), desde la mitad justa las paredes de enfrente se tocan aunque haya una cara
    quitada. Hacia afuera no aplica."""
    return _demasiado_grueso(forma, espesor, hueco=True) if espesor < 0 else None


def _tapa_del_hueco(cavidad, plano, profundidad):
    """Caras de `cavidad` paralelas al plano de una cara quitada y `profundidad` mm por debajo de ella."""
    n = np.asarray(plano.normal, float)
    o = np.asarray(plano.origen, float)
    salida = []
    for cara in geo.caras(cavidad):
        if BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane:
            continue
        p, normal = _punto_normal(cara)
        if float(np.dot(normal, n)) > 1 - 1e-6 and abs(float(np.dot(np.asarray(p) - o, n)) + profundidad) < 1e-4:
            salida.append(cara)
    return salida


def _tapa_curva_del_hueco(cavidad, cara, espesor):
    """Busca la cara desfasada por su superficie base, que conserva los parámetros tras guardar la cavidad en BREP."""
    from OCP.Geom import Geom_OffsetSurface

    original = BRep_Tool.Surface_s(cara)
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    muestras = [(u, v, original.Value(u, v)) for u in (u0, (u0 + u1) / 2, u1) for v in (v0, (v0 + v1) / 2, v1)]
    tapas = []
    for tapa in geo.caras(cavidad):
        superficie = BRep_Tool.Surface_s(tapa)
        if isinstance(superficie, Geom_OffsetSurface) and abs(abs(superficie.Offset()) - espesor) <= TOL:
            base = superficie.BasisSurface()
            if all(base.Value(u, v).Distance(p) <= TOL for u, v, p in muestras):
                tapas.append(tapa)
    return tapas if len(tapas) == 1 else []


_TOPE_ORDENES = 4       # shortcut: órdenes de caras que prueba el plan B; una cavidad de cientos de caras falla igual


def _en_orden_fijo(forma, paso):
    """B-2315: `forma` con las caras de cada cáscara en un orden que sale de su geometría, corrido `paso` lugares. El
    desfase del núcleo las devuelve en un orden que cambia con las direcciones de memoria y las booleanas que siguen dan
    distinto según él: con el mismo óvalo salía el vaciado, la pieza sin abrir o 2 mil mm³ de menos."""
    def clave(cara):
        return (BRepAdaptor_Surface(cara).GetType() == GeomAbs_Plane, -round(geo.area(cara), 4),
                *np.round(np.ravel(geo.caja_envolvente(cara)), 4))

    armar = BRep_Builder()
    solidos = []
    for solido in geo.solidos(forma):
        nuevo = TopoDS_Solid()
        armar.MakeSolid(nuevo)
        for cascara in _unicos(solido, TopAbs_SHELL):
            caras = sorted(geo.caras(cascara), key=clave)
            corte = paso % len(caras)
            orden = TopoDS_Shell()
            armar.MakeShell(orden)
            for cara in caras[corte:] + caras[:corte]:
                armar.Add(orden, cara)
            orden.Closed(True)
            armar.Add(nuevo, orden)
        solidos.append(nuevo)
    return solidos[0] if len(solidos) == 1 else geo.compuesto(solidos)


@geo.sin_contraprueba()
def _cascara_por_desfase(forma, caras, espesor, solapado=True):
    """Plan B de `_cascara` hacia adentro (`espesor` > 0) cuando MakeThickSolid no puede, p. ej. con caras B-spline de una
    solevación (T-04 de la prueba de tortura): se desfasa el cuerpo ENTERO hacia adentro con unión redondeada (la que el
    kernel sostiene en superficies libres), se le suma un prisma que sale por la abertura y se resta del cuerpo."""
    from OCP.Geom import Geom_BSplineSurface

    try:
        planos = [_plano_de_cara(c) for c in caras]
        curva = any(p is None for p in planos)
        if not caras or (curva and (len(caras) != 1 or not isinstance(BRep_Tool.Surface_s(caras[0]), Geom_BSplineSurface))):
            return None
        cavidad = _desfase_cuerpo(forma, -espesor, GeomAbs_Arc)
        ordenes = min(len(geo.caras(cavidad)), _TOPE_ORDENES)
    except geo.ErrorRecursos:
        raise
    except Exception:  # noqa: BLE001 — cualquier fallo del plan B deja el error original del kernel, que es el que se informa
        return None
    # B-2393: cortados por tiempo, con la PC cargada el plan B no salía. Solo formas libres (van aparte): un prisma, en la ventana
    with geo.sin_tope_de_reintentos(geo.es_forma_libre(forma)):
        for paso in range(ordenes):     # B-2315: la misma pieza recorre siempre los mismos órdenes
            resultado = _cortar_desfase(forma, caras, planos, curva, _en_orden_fijo(cavidad, paso), espesor, solapado)
            if resultado is not None:
                return resultado
    return None


def _cavidad_cosida(cavidad, bocas, largo):
    """B-2327: la cavidad con cada boca (tapa, normal) estirada `largo` mm hacia afuera en UN solo sólido: sin la tapa y
    con los costados y la punta del prisma apoyado en ella, que comparten aristas. Así no hay unión de herramientas, que a
    veces no sale (el prisma que arranca adentro cruza casi al ras la pared del hueco). None si no sale un sólido válido
    (p. ej. la cavidad de varias cáscaras): se sigue por la unión."""
    try:
        if len(_unicos(cavidad, TopAbs_SHELL)) != 1:
            return None
        armar = BRep_Builder()
        cascara, solido = TopoDS_Shell(), TopoDS_Solid()
        armar.MakeShell(cascara)
        tapas = [tapa for tapa, _ in bocas]
        for cara in geo.caras(cavidad):
            if not _contiene(tapas, cara):
                armar.Add(cascara, cara)
        for tapa, n in bocas:
            prisma = BRepPrimAPI_MakePrism(tapa, gp_Vec(*(n * largo)))
            base = prisma.FirstShape()
            for cara in geo.caras(prisma.Shape()):
                if not cara.IsSame(base):
                    armar.Add(cascara, cara)
        cascara.Closed(True)
        armar.MakeSolid(solido)
        armar.Add(solido, cascara)
        BRepLib.OrientClosedSolid_s(solido)
        return solido if geo.es_valida(solido) else None
    except Exception:  # noqa: BLE001 — vía aparte: si falla, rige la unión de siempre
        return None


def _cortar_desfase(forma, caras, planos, curva, cavidad, espesor, solapado=True):
    """`forma` menos la `cavidad` de `_cascara_por_desfase` estirada por cada boca; None si no sale creíble."""
    try:
        herramientas = [cavidad]
        prismas = 0.0       # volumen de los prismas
        bocas = []          # (tapa del hueco, normal hacia afuera)
        for cara, plano in zip(caras, planos, strict=True):
            tapas = (_tapa_curva_del_hueco(cavidad, cara, espesor) if curva else _tapa_del_hueco(cavidad, plano, espesor))
            if not tapas:
                return None
            # B-536b: el prisma arranca adentro de la cavidad. Si solo la tocaba por la tapa, la unión de dos
            # cuerpos pegados por una cara perdía el prisma según el estado de memoria del kernel (y el corte salía
            # inválido); con caras B-spline el volumen no lo controla.
            # shortcut: una sola abertura B-spline que se pueda barrer en línea recta; si no alcanza, hace falta
            # extender e intersectar las superficies vecinas en vez de barrer la tapa interior.
            n = _punto_normal(tapas[0])[1] if curva else np.asarray(plano.normal, float)
            solape = min(0.05, espesor * 0.05) if solapado else 0.0
            recorrido = espesor * (3 if curva else 1.5) + solape
            for tapa in tapas:
                prisma = BRepPrimAPI_MakePrism(geo.trasladar(tapa, tuple(-solape * n)), gp_Vec(*(n * recorrido))).Shape()
                if curva and (not geo.es_valida(prisma) or not geo.se_tocan(prisma, cara)
                              or any(geo.se_tocan(prisma, c) for c in geo.caras(forma) if not c.IsSame(cara))):
                    return None
                herramientas.append(prisma)
                prismas += geo.volumen_exacto(prisma)
                bocas.append((tapa, n))
        # B-2327: solo en un paso nuevo (lo guardado conserva sus caras) y con boca plana, lo medido en Windows
        cosida = _cavidad_cosida(cavidad, bocas, espesor * 1.5) if _NUEVO.get() and not curva else None
    except geo.ErrorRecursos:
        raise
    except Exception:  # noqa: BLE001 — cualquier fallo del plan B deja el error original del kernel, que es el que se informa
        return None
    antes = geo.volumen_exacto(forma)
    tope = antes - geo.volumen_exacto(cavidad) + 1e-4 * antes     # el hueco entero: los prismas solo sacan más
    piso = antes - geo.volumen_exacto(cavidad) - prismas - 1e-4 * antes     # y no se puede sacar más que todo eso
    # B-2327: primero la cosida (un solo corte); si no, la unión de las herramientas. B-1014: la unión a veces deja el
    # cuerpo casi entero, válido y sin aviso; entonces, de a una (y de a una a veces da aristas no manifold donde la unión
    # anda: B-855)
    for modo in ("cosida", "juntas", "sueltas"):
        if modo == "cosida" and cosida is None:
            continue
        try:
            resultado = forma
            for herramienta in ([cosida] if modo == "cosida" else
                                [geo.unir_todos(herramientas)] if modo == "juntas" else herramientas):
                resultado = geo.booleano(resultado, herramienta, "cortar")
            if (modo == "cosida" or not solapado) and not geo.es_valida(resultado):
                continue
            if curva and (len(geo.solidos(resultado)) != 1 or len(_unicos(resultado, TopAbs_SHELL)) != 1
                          or not geo.es_valida(resultado)):
                continue
            if any(_cara_sigue_puesta(resultado, c, espesor) for c in caras):
                continue
        except Exception:  # noqa: BLE001 — se prueba la otra forma; si ninguna sirve, rige el error del kernel
            continue
        if piso <= geo.volumen_exacto(resultado) <= tope and not _resultado_imposible(forma, resultado, -espesor):
            return resultado
    return None


def _borde_con_bisel(forma, caras, espesor):
    """True si alguna cara vecina de las quitadas es una franja más angosta que el espesor: un chaflán, un empalme o
    el canto de una pared fina en el borde de la abertura (el kernel no puede desfasarlos hacia adentro y el vaciado
    falla culpando a otra cosa)."""
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    for cara in caras:
        for e in _unicos(cara, TopAbs_EDGE):
            e = TopoDS.Edge(e)
            largo = geo.longitud(e)
            for otra in _padres(arista_caras, e):
                if not _contiene(caras, otra) and largo > 1e-9 and geo.area(otra) / largo < abs(espesor):
                    return True
    return False


def _cascara_exterior_por_desfase(forma, caras, espesor, afilado=False):
    """Plan B de `_cascara` hacia afuera (`espesor` > 0) cuando MakeThickSolid no puede con caras B-spline (T-04): se
    desfasa el cuerpo ENTERO hacia afuera con unión redondeada, se le resta el cuerpo (queda la pared cerrada) y se
    corta todo lo que pasa del plano de cada cara quitada. Solo vale si cada cara quitada es plana y extrema (el
    cuerpo entero queda de su lado de adentro). Las caras degeneradas del desfase B-spline se reparan y recosen
    antes del booleano; solo se acepta un sólido cerrado válido que conserve el volumen del desfase.
    None si no se pudo."""
    if not caras or any(_plano_de_cara(c) is None for c in caras):
        return None
    try:
        a, b = geo.caja_envolvente(forma)
        if all(_plano_de_cara(c) is not None for c in geo.caras(forma)):
            # B-2171: con caras planas mandan los vértices; la caja rechazaba la cara inclinada de una cuña
            esquinas = [_np(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) for v in _unicos(forma, TopAbs_VERTEX)]
        else:
            esquinas = [(x, y, z) for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2])]
        tolerancia = 1e-6 * max(1.0, math.dist(a, b))
        planos = [_plano_de_cara(c) for c in caras]
        if any(max(float((np.asarray(q) - pl.origen) @ pl.normal) for q in esquinas) > tolerancia for pl in planos):
            return None
        exterior = _afuera_sin_redondear(forma, espesor) if _VIVA.get() else None
        if exterior is None:
            exterior = _desfase_cuerpo(forma, espesor, GeomAbs_Arc)
        if not geo.es_valida(exterior):
            volumen = geo.volumen_exacto(exterior)
            costura = BRepBuilderAPI_Sewing(TOL)
            for cara in geo.caras(exterior):
                arreglo = ShapeFix_Face(cara)
                arreglo.Perform()
                costura.Add(arreglo.Face())
            costura.Perform()
            cosida = costura.SewedShape()
            if (cosida.IsNull() or cosida.ShapeType() != TopAbs_SHELL
                    or costura.NbFreeEdges() or costura.NbMultipleEdges()):
                return None
            exterior = BRepBuilderAPI_MakeSolid(TopoDS.Shell(cosida)).Solid()
            if (not geo.es_valida(exterior) or _resultado_imposible(forma, exterior, espesor)
                    or abs(geo.volumen_exacto(exterior) - volumen) > abs(volumen) * 1e-4):
                return None
        pared = geo.booleano(exterior, forma, "cortar")
        semilado = 4.0 * (math.dist(a, b) + espesor)
        sobrante = [BRepPrimAPI_MakePrism(_cara_plana(pl, pl.origen, semilado),
                                          gp_Vec(*(np.asarray(pl.normal, float) * (espesor * 3 + 1.0)))).Shape()
                    for pl in planos]
        resultado = geo.booleano(pared, geo.unir_todos(sobrante), "cortar")
        # La pared es parte del desfase menos el cuerpo: más volumen que eso, o sin sólidos, es una cáscara rota.
        if (not geo.solidos(resultado)
                or geo.volumen_exacto(resultado) > abs(geo.volumen_exacto(exterior)) - geo.volumen_exacto(forma)
                + 1e-6 * abs(geo.volumen_exacto(exterior))):
            return None
    except geo.ErrorRecursos:
        raise
    except Exception:  # noqa: BLE001 — cualquier fallo del plan B deja el error original del kernel, que es el que se informa
        return None
    if not geo.es_valida(resultado) or _resultado_imposible(forma, resultado, espesor):
        return None
    if afilado:
        _anotar_redondeo(forma, exterior)
    return resultado


def _boca_suave(forma, caras):
    """¿Todo el borde de cada cara quitada sigue tangente en una cara que queda (tapa con empalme, media esfera sobre un
    cilindro)? Ahí la pared de afuera sube más allá del borde."""
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    for cara in caras:
        # Solo la boca de arriba de todo: el piso de un rebaje sigue por el camino del kernel, que forra sus paredes.
        normal = np.asarray(_punto_normal(cara)[1], float)
        alcance = [max(float(np.dot((x, y, z), normal)) for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2]))
                   for a, b in (geo.caja_envolvente(cara), geo.caja_envolvente(forma))]
        if alcance[0] < alcance[1] - 1e-4:
            return False
        for arista in _unicos(cara, TopAbs_EDGE):
            arista = TopoDS.Edge(arista)
            if BRep_Tool.Degenerated_s(arista) or BRep_Tool.IsClosed_s(arista, cara):     # costura de la propia cara
                continue
            otras = [TopoDS.Face(c) for c in _padres(mapa, arista) if not c.IsSame(cara)]
            if len(otras) != 1 or _contiene(caras, otras[0]):
                return False
            curva = BRepAdaptor_Curve(arista)
            for t in np.linspace(curva.FirstParameter(), curva.LastParameter(), 5):
                coseno = float(_normal_en_arista(arista, cara, t) @ _normal_en_arista(arista, otras[0], t))
                if coseno < math.cos(math.radians(1.0)):
                    return False
    return bool(caras)


def _lamina(cara, espesor):
    """`cara` engrosada `espesor` mm según su normal (negativo: hacia adentro), con el volumen al derecho."""
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeThickSolid
    gruesa = BRepOffsetAPI_MakeThickSolid()
    gruesa.MakeThickSolidBySimple(cara, espesor)
    solido = gruesa.Shape()
    return solido.Reversed() if geo.volumen_exacto(solido) < 0 else solido


def _quitar(forma, sobrantes):
    """`forma` menos cada uno de `sobrantes`, de a uno."""
    return functools.reduce(lambda r, s: geo.booleano(r, s, "cortar"), sobrantes, forma)


def _pared_de(cara, espesor, recortar=True):
    """La lámina de pared de `cara`, `espesor` (< 0) hacia adentro y sin pasar de su radio si sobresale: en un empalme más
    chico que la pared, engrosar de más cruza el eje y da un sólido plegado o ninguno (lo que queda más allá del eje ya es
    pared de las caras vecinas). Se comprueba de qué lado quedó: el núcleo a veces engrosa al revés (el chaflán cónico
    de un canto redondo). `recortar=False`: entera aunque pase del radio; si salió plegada y no se sabe de qué lado, vale
    la primera."""
    from .consejos_diseno import _puntos_cara
    corto = max(espesor, -0.999 * _radio_saliente(cara))
    fondo = corto if recortar else espesor
    p, n = _puntos_cara(cara)[0]
    adentro = BRepBuilderAPI_MakeVertex(gp_Pnt(*(p + n * (corto / 2)))).Vertex()
    primera = None
    for lado in (fondo, -fondo):
        pared = _lamina(cara, lado)
        if geo.se_tocan(adentro, pared, 1e-5):
            return pared
        primera = primera or pared
    if fondo != corto:
        return primera
    raise geo.ErrorGeometria("Vaciado: no se pudo medir una pared.")


def _come_pared(forma, resultado, testigos):
    """B-2326: ¿a `resultado`, el vaciado hacia adentro de `forma`, le falta algo de los `testigos` (las láminas de pared de
    las caras que se conservan)? La tolerancia va en mm³ y no en proporción, porque en una pieza grande la muesca no pesa
    nada en el total."""
    sacado = geo.booleano(forma, resultado, "cortar")
    return any(geo.volumen_exacto(geo.booleano(t, sacado, "intersecar")) > 1e-3 for t in testigos)


def _recortar_capas(base, capas, paredes):
    """`base` menos lo que las `capas` tienen fuera de las `paredes`."""
    return _quitar(base, [_quitar(capa, paredes) for capa in capas])


def _devolver_paredes(base, capas, paredes):
    """Lo mismo al revés: `base` menos las `capas`, más lo de cada pared que se había ido. Hace falta porque con
    superficies que coinciden (el borde de un agujero) el núcleo a veces no corta nada y no avisa."""
    resultado = _quitar(base, capas)
    for capa in capas:
        quitado = geo.booleano(base, capa, "intersecar")
        for pared in paredes:
            vuelve = geo.booleano(quitado, pared, "intersecar")
            if geo.volumen_exacto(vuelve) > 1e-9:
                resultado = geo.booleano(resultado, vuelve, "unir")
    return resultado


def _cascara_con_labio(forma, caras, espesor, union):
    """B-2170 y B-2171: hacia afuera con la boca suave. El kernel cortaba la pared en el plano de la cara quitada (el
    labio quedaba en punta) o fallaba (media esfera). Es el desfase menos el cuerpo y menos lo que está sobre cada cara
    quitada siguiendo sus normales, así que el labio cierra con una cara de `espesor`. None si no se pudo.
    B-2172: hacia adentro (`espesor` < 0) es el cuerpo menos su desfase y menos lo que está bajo la cara quitada.
    B-2326: con un filo vivo en la boca, «lo que está bajo» se come las paredes vecinas; ahí se le descuentan las láminas
    de las caras que se conservan (de una de dos maneras) y, si igual falta pared, None."""
    try:
        if espesor > 0:
            exterior = _desfase_afuera(forma, espesor, union)
            base = geo.booleano(exterior, forma, "cortar")
            tope = geo.volumen_exacto(exterior) - geo.volumen_exacto(forma)
        else:
            base = geo.booleano(forma, _desfase_cuerpo(forma, espesor, union), "cortar")
            tope = geo.volumen_exacto(forma)

        def sana(r):
            return (len(geo.solidos(r)) == len(geo.solidos(forma)) and geo.es_valida(r)
                    and 0 < geo.volumen_exacto(r) <= tope * (1 + 1e-6))

        tapas = [_lamina(cara, espesor * 1.5) for cara in caras]
        resultado = _quitar(base, tapas)
        if not sana(resultado):
            return None
        if espesor < 0:
            conservadas = [c for c in geo.caras(forma) if not _contiene(caras, c)]
            # B-2337: cortar las láminas en el radio deja sin pared lo de al lado de la cara quitada; en la primera
            # pasada van enteras y sin `_devolver_paredes`, así siguen los otros caminos
            abstenidas = _SIN_RECORTE.get()
            entera = abstenidas is not None and any(_radio_saliente(c) < -espesor for c in conservadas)
            if entera:
                abstenidas.append(True)
            # los testigos, un 1 % más finos que la pared: así no se mide el ruido de la superficie del hueco
            testigos = [_pared_de(c, 0.99 * espesor, not entera) for c in conservadas]
            if _come_pared(forma, resultado, testigos):
                paredes = [_pared_de(c, espesor, not entera) for c in conservadas]
                for armar in (_recortar_capas,) if entera else (_recortar_capas, _devolver_paredes):
                    try:
                        resultado = _unificar(armar(base, tapas, paredes))
                        if sana(resultado) and not _come_pared(forma, resultado, testigos):
                            return resultado
                    except geo.ErrorRecursos:
                        raise
                    except Exception:  # noqa: BLE001 — se prueba la otra manera
                        continue
                return None
        return resultado
    except geo.ErrorRecursos:
        raise
    except Exception:  # noqa: BLE001 — vía aparte: si falla, sigue el camino de siempre
        pass
    return None


def _pared_medida(forma, caras, resultado):
    """La pared más fina de `resultado`, el vaciado de `forma`: distancia de las caras nuevas (las que no apoyan en el
    cuerpo de entrada) a las que se conservan. `caras`: las quitadas."""
    from .consejos_diseno import _puntos_cara
    entrada = geo.compuesto(geo.caras(forma))

    def apoya(p):
        return BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex(), entrada).Value() <= 1e-4

    nuevas = [c for c in geo.caras(resultado) if not all(apoya(p) for p, _ in _puntos_cara(c)[:3])]
    piel = geo.compuesto([c for c in geo.caras(forma) if not _contiene(caras, c)])
    return BRepExtrema_DistShapeShape(geo.compuesto(nuevas), piel).Value()


def _cascara_por_partes(forma, caras, espesor, union):
    """Plan C de `_cascara` hacia adentro (`espesor` < 0, B-1966): el kernel no desfasa un vértice donde se juntan 4 caras
    y la pared entra de un lado y sale del otro (una caja unida a una solevación con un riel). Se parte el cuerpo por el
    plano de esos vértices, se vacía cada parte quitando también la cara del corte y se unen las paredes: en la unión queda
    un escalón de menos de 0,04 × espesor. None si no se pudo.
    shortcut: un solo plano de unión, con sus caras a menos de 15° (más abierto, la pared adelgaza ahí); si hace falta más,
    desfasar cara por cara. Si no se cumple, queda el error del kernel."""
    try:
        de_vertice = _ancestros(forma, TopAbs_VERTEX, TopAbs_FACE)
        puntos = np.array([_np(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) for v in _unicos(forma, TopAbs_VERTEX)
                           if len(_padres(de_vertice, v)) >= 4])
        if len(puntos) < 3:
            return None
        centro = puntos.mean(axis=0)
        n = np.linalg.svd(puntos - centro)[2][-1]
        holgura = 1e-6 * _diagonal(forma)

        def en_el_plano(p):
            return abs(float((p - centro) @ n)) <= holgura

        if not all(map(en_el_plano, puntos)):
            return None
        de_arista = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
        suaves = 0
        for arista in _aristas(forma):
            if BRep_Tool.Degenerated_s(arista):
                continue
            curva = BRepAdaptor_Curve(arista)
            ts = np.linspace(curva.FirstParameter(), curva.LastParameter(), 5)
            if not all(en_el_plano(_np(curva.Value(t))) for t in ts):
                continue
            a, b = (TopoDS.Face(c) for c in _padres(de_arista, arista))
            if any(_normal_en_arista(arista, a, t) @ _normal_en_arista(arista, b, t) < math.cos(math.radians(15)) for t in ts):
                return None
            suaves += 1
        if suaves < 3:
            return None
        corte = _cara_plana(geo.plano_desde_normal(n, centro), centro, 2 * _diagonal(forma))
        partes = geo.solidos(_partir(forma, [corte]))
        if len(partes) < 2:
            return None
        paredes, halladas = [], 0
        for parte in partes:
            quitar = []
            for cara in geo.caras(parte):
                pedida = _contiene(caras, cara)
                halladas += pedida
                plano = _plano_de_cara(cara)
                if pedida or (plano is not None and en_el_plano(plano.origen) and abs(float(plano.normal @ n)) > 1 - 1e-9):
                    quitar.append(cara)
            # la parte curva, con la unión redondeada del kernel (la del plan B): exacta hasta el corte; el plan B la
            # barrería en recto y la pared quedaba de 0,92 a 1,22 mm
            tipo = GeomAbs_Arc if geo.es_forma_libre(parte) else union
            paredes.append(_cascara(parte, quitar, espesor, tipo))
        if halladas != len(caras):      # el corte partió una cara pedida: no se sabe qué quitar
            return None
        resultado = _unificar(geo.unir_todos(paredes))
        if len(geo.solidos(resultado)) != 1 or not geo.es_valida(resultado) or _resultado_imposible(forma, resultado, espesor):
            return None
        # cada parte no ve las caras de la otra: la pared se mide entera (a 15° queda en 0,966 del espesor)
        if _pared_medida(forma, caras, resultado) < 0.96 * abs(espesor):
            return None
    except geo.ErrorRecursos:
        raise
    except Exception:  # noqa: BLE001 — cualquier fallo del plan C deja el error original del kernel, que es el que se informa
        return None
    return resultado


def _secciones(forma):
    """Planos de las secciones curvas de una solevación reglada: cada vuelta de vértices donde se juntan 4 caras o más.
    shortcut: las vueltas se siguen por las aristas curvas (las rectas son las generatrices); secciones poligonales, no."""
    de_vertice = _ancestros(forma, TopAbs_VERTEX, TopAbs_FACE)
    sueltos = [_np(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) for v in _unicos(forma, TopAbs_VERTEX)
               if len(_padres(de_vertice, v)) >= 4]
    extremos = [[_np(BRep_Tool.Pnt_s(v)) for v in (TopExp.FirstVertex_s(a), TopExp.LastVertex_s(a))]
                for a in map(TopoDS.Edge, _aristas(forma))
                if not BRep_Tool.Degenerated_s(a) and BRepAdaptor_Curve(a).GetType() != GeomAbs_Line]
    holgura, planos = 1e-6 * _diagonal(forma), []

    def cerca(p, puntos):
        return any(np.linalg.norm(p - q) <= holgura for q in puntos)

    while sueltos:
        vuelta = [sueltos.pop()]
        for p in vuelta:        # la lista crece mientras se recorre: los vecinos por una arista
            for a, b in extremos:
                for uno, otro in ((a, b), (b, a)):
                    if np.linalg.norm(uno - p) <= holgura and cerca(otro, sueltos):
                        vuelta.append(otro)
                        sueltos = [q for q in sueltos if np.linalg.norm(q - otro) > holgura]
        puntos = np.array(vuelta)
        if len(puntos) < 3:
            return []
        centro = puntos.mean(axis=0)
        n = np.linalg.svd(puntos - centro)[2][-1]
        if np.abs((puntos - centro) @ n).max() > holgura:
            return []
        planos.append((n, centro))
    return planos


def _hueco_por_tramos(forma, espesor):
    """B-2058: el kernel no desfasa entera una solevación reglada de elipses que giran, pero sí cada tramo entre dos
    secciones. Se parte por las secciones, cada tramo se vacía abierto por las dos puntas, se suman las tapas y se une
    todo. En las uniones la pared queda hasta un 3 % más fina (se mide). None si no se pudo."""
    try:
        planos = _secciones(forma)
        if not planos:
            return None
        cortes = [_cara_plana(geo.plano_desde_normal(n, c), c, 2 * _diagonal(forma)) for n, c in planos]
        partes = geo.solidos(_partir(forma, cortes))
        if len(partes) != len(planos) + 1:
            return None
        paredes = []
        for parte in partes:
            puntas = [c for c in geo.caras(parte) if _plano_de_cara(c) is not None]
            if len(puntas) != 2:
                return None
            paredes.append(_cascara(parte, puntas, -espesor, GeomAbs_Arc))
        for cara in geo.caras(forma):
            if (plano := _plano_de_cara(cara)) is not None:    # las tapas del cuerpo: una placa del espesor hacia adentro
                # con un plano aparte: con el prisma de la propia cara el común del kernel daba vacío
                base = _cara_plana(plano, plano.origen, 2 * _diagonal(forma))
                adentro = -espesor * np.asarray(_punto_normal(cara)[1], float)
                paredes.append(geo.booleano(forma, BRepPrimAPI_MakePrism(base, gp_Vec(*adentro)).Shape(), "intersecar"))
        resultado = _unificar(geo.unir_todos(paredes))
        if (not _ahuecado(forma, resultado, 0.0, True) or _resultado_imposible(forma, resultado, -espesor)
                or _pared_medida(forma, [], resultado) < 0.96 * espesor):
            return None
    except geo.ErrorRecursos:
        raise
    except Exception:  # noqa: BLE001 — vía aparte: si falla, rige el error de siempre
        return None
    if (notas := _REDONDEADO.get()) is not None:
        notas.append("fina")
    return resultado


def _cascara(forma, caras, espesor, union):
    if espesor > 0:
        try:
            suave = _boca_suave(forma, caras)
        except Exception:  # noqa: BLE001 — si no se puede medir el borde, el camino de siempre
            suave = False
        if suave:
            if not _NUEVO.get():
                if (notas := _REDONDEADO.get()) is not None:
                    notas.append("labio")
            elif (resultado := _cascara_con_labio(forma, caras, espesor, union)) is not None:
                return resultado
    try:
        return _cascara_sana(forma, caras, espesor, union)
    except geo.ErrorGeometria as e:
        # B-2327: en un paso nuevo, hacia adentro, la unión redondeada del kernel da la misma pared y va antes que el plan B:
        # el recto deja material de más en la boca de una pared inclinada. B-2338: y sin depender de que salga, porque su
        # desfase del cuerpo entero sale o no según las direcciones de memoria (el mismo embudo, 6 veces de 20)
        if espesor < 0 and _NUEVO.get() and union != GeomAbs_Arc and geo.es_forma_libre(forma):
            try:
                redondo = _cascara_sana(forma, caras, espesor, GeomAbs_Arc)
                # B-2330: el núcleo, al azar, lo entrega roto (1,05 mm en una pared de 1): ahí vale el recto
                if not _tolerancia_rota(forma, redondo, abs(espesor)):
                    return redondo
            except geo.ErrorRecursos:
                raise
            except geo.ErrorGeometria:
                pass
        alternativo = (_cascara_por_desfase(forma, caras, -espesor) if espesor < 0
                       else _cascara_exterior_por_desfase(forma, caras, espesor, union == GeomAbs_Intersection))
        if espesor < 0 and alternativo is not None:
            alternativo = _sin_pared_fina(forma, caras, espesor, alternativo)
        de_siempre = alternativo
        if alternativo is None and espesor < 0 and not isinstance(e, geo.ErrorRecursos):
            alternativo = _cascara_por_partes(forma, caras, espesor, union)
        if (alternativo is None and not isinstance(e, geo.ErrorRecursos)
                and all(_plano_de_cara(c) is None for c in caras)):
            # B-2171 (casquetes) y B-2172 (un empalme): se quita una cara curva; la vía del labio sirve aunque la boca no
            # sea tangente
            alternativo = _cascara_con_labio(forma, caras, espesor, union)
        # B-2327: en Windows la unión del prisma solapado no sale, según la corrida; apoyado en la tapa, sí. Va último
        # para no cambiar lo que ya sale por otro camino, y no es «otro camino»: es el plan B de la 0.4.0, igual de hueco
        if alternativo is None and espesor < 0 and not isinstance(e, geo.ErrorRecursos):
            if (alternativo := _cascara_por_desfase(forma, caras, -espesor, solapado=False)) is not None:
                alternativo = de_siempre = _sin_pared_fina(forma, caras, espesor, alternativo)
        if alternativo is not None:
            if alternativo is not de_siempre and (notas := _REDONDEADO.get()) is not None:
                notas.append("otro camino")
            return alternativo
        if isinstance(e, geo.ErrorRecursos):
            raise
        if espesor > 0 and geo.es_forma_libre(forma):
            raise geo.ErrorGeometria(
                f"Vaciado hacia afuera: {espesor:g} mm no entra.") from e
        if not _demasiado_grueso(forma, espesor) and _borde_con_bisel(forma, caras, espesor):    # «muy grueso» manda
            raise geo.ErrorGeometria(
                "⚠ Pared o chaflán más fino que el espesor") from e
        raise


def _cascara_sana(forma, caras, espesor, union):
    """El vaciado del kernel, ya controlado."""
    resultado = _validar(_cascara_del_kernel(forma, caras, espesor, union), "Vaciado")
    # B-470: BRepCheck da por válida una cáscara abierta sin sólido. B-524: ShapeFix «repara» un resultado
    # inválido y le cambia el volumen (un vaciado hacia adentro salía más grande): se vuelve a controlar.
    if not geo.solidos(resultado) or _resultado_imposible(forma, resultado, espesor):
        raise geo.ErrorGeometria(_falla_kernel(forma, espesor))
    return resultado


def _sin_pared_fina(forma, caras, espesor, plan_b):
    """B-2205: el plan B barre en recto la tapa del hueco y en una solevación la pared podía quedar más fina que lo pedido
    (0,9 mm en vez de 1 con rieles; hasta 0,01 en otras), con «ok». Se llega acá cuando el kernel no puede (y en lo ya
    guardado): sale el plan B con aviso, porque convertirlo en error dejaría sin vaciar piezas que hoy se vacían."""
    try:
        # la pared es la distancia de lo sacado a las caras que se conservan: vale con cualquier forma de boca
        sacado = geo.booleano(forma, plan_b, "cortar")
        piel = geo.compuesto([c for c in geo.caras(forma) if not _contiene(caras, c)])
        minima = BRepExtrema_DistShapeShape(sacado, piel).Value()
        if minima >= 0.99 * abs(espesor):
            return plan_b
    except geo.ErrorRecursos:
        raise
    except Exception:  # noqa: BLE001 — si no se puede medir, el resultado de siempre
        return plan_b
    # B-2352: paso nuevo y «Redondeado» del usuario (no la unión de acá: por partes se pide redondeada también en «Afilado»)
    if (_NUEVO.get() and not _VIVA.get() and all(_plano_de_cara(c) is not None for c in caras)
            and any(_radio_saliente(c) < -espesor + 1e-6 for c in geo.caras(forma) if not _contiene(caras, c))):
        if (sano := _cascara_sin_rizos(forma, caras, -espesor)) is not None:
            return sano
        if minima < 0.5 * abs(espesor):     # pared rota; apenas fina sigue como estaba, con su aviso
            raise geo.ErrorGeometria("Vaciado: el espesor no cabe.")
    if (notas := _REDONDEADO.get()) is not None:
        notas.append("fina")
    return plan_b


def _cascara_sin_rizos(forma, caras, grosor):
    """B-2352: con un empalme de radio menor que la pared el desfase del núcleo se cruza a sí mismo (el costado sigue de
    largo y la tapa llega hasta el empalme), `BRepCheck` lo da por válido y el plan B dejaba 0,02 mm de pared junto a la
    boca. Se desfasa el cuerpo con las bocas prolongadas y, de los recintos que cierran esas caras, se quitan solo los que
    quedan a `grosor` de las que se conservan. None si no sale así."""
    try:
        bocas = [(c, np.asarray(_plano_de_cara(c).normal, float)) for c in caras]
        hueco = _desfase_cuerpo(_cavidad_cosida(forma, bocas, 1.5 * grosor), -grosor, GeomAbs_Arc)
        recintos = BOPAlgo_MakerVolume()
        for cara in geo.caras(hueco):
            recintos.AddArgument(cara)
        recintos.Perform()
        piel = geo.compuesto([c for c in geo.caras(forma) if not _contiene(caras, c)])
        buenos = [v for v in geo.solidos(recintos.Shape())
                  if BRepExtrema_DistShapeShape(geo.compuesto(geo.caras(v)), piel).Value() >= 0.99 * grosor]
        if buenos:
            resultado = geo.booleano(forma, geo.compuesto(buenos), "cortar")
            sacado = geo.booleano(forma, resultado, "cortar")
            if (geo.es_valida(resultado) and len(geo.solidos(resultado)) == len(geo.solidos(forma))
                    and BRepExtrema_DistShapeShape(sacado, piel).Value() >= 0.99 * grosor):
                return resultado
    except geo.ErrorRecursos:
        raise
    except Exception:  # noqa: BLE001 — también los crudos del núcleo
        pass
    return None


def _cascara_del_kernel(forma, caras, espesor, union):
    if union == GeomAbs_Intersection and geo.es_forma_libre(forma) and _arista_mixta(forma):
        raise geo.ErrorGeometria(_falla_kernel(forma, espesor))     # B-1015: sigue el plan B sin esperar al kernel
    return _en_el_origen(forma, lambda f, cs: _cascara_una_vez(f, cs, espesor, union), caras)


def _arista_mixta(forma):
    """B-1015: ¿hay una arista entre dos caras curvas que es tangente en una parte y viva en otra (la solevación de un
    círculo a un polígono)? Ahí la unión afilada del kernel falla siempre, y tarda en fallar de 7 s a 2 min (B-1014).
    shortcut: medido en solevaciones círculo → polígono y la tina (sin aristas mixtas, el kernel sí puede); si aparece un
    cuerpo con arista mixta que el kernel vacía bien, afinar la regla."""
    try:
        return _hay_arista_mixta(forma)
    except Exception:  # noqa: BLE001 — si no se puede medir (una arista sin curva en su cara), decide el kernel
        return False


def _hay_arista_mixta(forma):
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    for arista in _aristas(forma):
        caras = [TopoDS.Face(c) for c in _padres(mapa, arista)]
        if len(caras) != 2 or any(BRepAdaptor_Surface(c).GetType() == GeomAbs_Plane for c in caras):
            continue
        curva = BRepAdaptor_Curve(arista)
        t0, t1 = curva.FirstParameter(), curva.LastParameter()
        angulos = [math.degrees(math.acos(max(-1.0, min(1.0, float(
            _normal_en_arista(arista, caras[0], t) @ _normal_en_arista(arista, caras[1], t))))))
            for t in np.linspace(t0, t1, 11)]
        if min(angulos) < 1 and max(angulos) > 5:
            return True
    return False


def _cascara_una_vez(forma, caras, espesor, union):
    """B-981: con unión redondeada, si el kernel no da una cáscara buena se repite con `Intersection` (el perno con ranura
    daba un sólido inválido sin ella); si tampoco sirve, rige el error del primer intento."""
    try:
        return _cascara_intento(forma, caras, espesor, union, False)
    except geo.ErrorGeometria as primero:
        if union != GeomAbs_Arc:
            raise
        try:
            return _cascara_intento(forma, caras, espesor, union, True)
        except geo.ErrorGeometria:
            raise primero from None


def _cascara_intento(forma, caras, espesor, union, interseccion):
    ts = BRepOffsetAPI_MakeThickSolid()
    try:
        ts.MakeThickSolidByJoin(forma, _lista_occ(caras), float(espesor), TOL, BRepOffset_Skin, interseccion, False, union)
        ts.Build()
    except Exception as e:  # noqa: BLE001 — p. ej. Standard_NoSuchObject «BRep_Tool:: no parameter on edge»
        raise geo.ErrorGeometria(_falla_kernel(forma, espesor)) from e
    if not ts.IsDone():
        raise geo.ErrorGeometria(_falla_kernel(forma, espesor))
    resultado = ts.Shape()
    if _resultado_imposible(forma, resultado, espesor):
        raise geo.ErrorGeometria(_falla_kernel(forma, espesor))
    # Con cortes que cruzan la cara quitada, MakeThickSolid puede dar IsDone y devolver el cuerpo tal cual o apenas
    # tocado, con la cara todavía puesta. La historia no sirve para verlo: en un vaciado bien hecho también da la
    # cara quitada por «modificada» y no por borrada.
    antes = geo.volumen_exacto(forma)
    if (abs(geo.volumen_exacto(resultado) - antes) <= 1e-9 * abs(antes)
            or any(_cara_sigue_puesta(resultado, c, abs(espesor)) for c in caras)):
        # B-2590: con la medida entera o la mitad, la causa es el espesor, no la forma
        raise geo.ErrorGeometria(_demasiado_grueso(forma, espesor) or _media_pieza(forma, espesor)
                                 or "No sale: vaciá antes de cortar.")
    return resultado


def _desfase_cuerpo(forma, distancia, union):
    """El cuerpo desfasado `distancia` (negativa = hacia adentro) para un hueco cerrado. Hacia adentro, si el
    espesor no deja cavidad falla antes de llamar al kernel (devolvía el cuerpo sin cambios o un error del corte).
    Hacia adentro, si la unión afilada falla (el kernel es caprichoso con superficies B-spline: con 1 mm sí y con
    1,2 mm no), se reintenta con la redondeada, que ahí es equivalente y más robusta."""
    if distancia < 0 and (mensaje := _demasiado_grueso(forma, distancia, hueco=True)):
        raise geo.ErrorGeometria(mensaje)
    try:
        return _desfase_acotado(forma, distancia, union)
    except geo.ErrorRecursos:
        raise                       # B-1063: ya gastó todo el tope; reintentar con otra unión lo duplicaría
    except geo.ErrorGeometria:
        if distancia < 0 and union != GeomAbs_Arc:
            return _desfase_acotado(forma, distancia, GeomAbs_Arc)
        raise


def agrandar_con_holgura(forma, holgura, rosca_primero=True):
    """P-156: el cuerpo agrandado `holgura` mm por lado (Combinar › Cortar con «Dejar holgura»: el molde queda con juego
    parejo para la pieza impresa). B-609: cada sólido por separado; un prisma recto, por su perfil (aristas de las tapas
    vivas); el resto, con el desfase 3D del kernel (aristas redondeadas). B-2439: un sólido con rosca modelada, con la
    rosca rehecha por fórmula (`holgura_rosca`; aristas vivas en la rosca); `rosca_primero=False` (recetas guardadas)
    solo la usa si el camino de siempre falla."""
    try:
        agrandados = [_agrandar_solido(s, float(holgura), rosca_primero) for s in geo.solidos(forma)]
    except holgura_rosca.HolguraEnRosca:
        raise
    except geo.ErrorRecursos as e:      # el motivo del corte, sin hablar de «vaciar» (error de tarjeta: 45 letras)
        raise geo.ErrorRecursos(f"Holgura de {float(holgura):g} mm: {str(e).rsplit(': ', 1)[-1]}") from e
    except geo.ErrorGeometria as e:     # los avisos del desfase hablan de «vaciar»: acá es la holgura
        raise geo.ErrorGeometria(f"No se pudo dejar {float(holgura):g} mm de holgura.") from e
    return agrandados[0] if len(agrandados) == 1 else geo.compuesto(agrandados)


def _agrandar_liso(solido, holgura):
    return _prisma_agrandado(solido, holgura) or _desfase_cuerpo(solido, holgura, GeomAbs_Arc)


def _agrandar_solido(solido, holgura, rosca_primero):
    if not rosca_primero:
        try:
            return _agrandar_liso(solido, holgura)
        except geo.ErrorGeometria as normal:
            try:
                resultado = holgura_rosca.agrandar_roscado(solido, holgura, _agrandar_liso)
            except holgura_rosca.SinVia:
                raise normal from None
            if resultado is None:
                raise
            return resultado
    try:
        resultado = holgura_rosca.agrandar_roscado(solido, holgura, _agrandar_liso)
    except holgura_rosca.SinVia as e:
        if not e.es_rosca:
            return _agrandar_liso(solido, holgura)
        # sin probar el desfase del kernel: sobre una hélice tarda 26–60 s y falla, y con tope el resultado dependería
        # de la máquina
        raise holgura_rosca.HolguraEnRosca() from e
    return _agrandar_liso(solido, holgura) if resultado is None else resultado


def _en_el_origen(forma, kernel, caras=()):
    """B-966 y B-969: los desfases 3D del kernel (MakeOffsetShape, MakeThickSolid) andan o fallan según DÓNDE está el
    cuerpo (un perno con ranura en x=440 falla y en el origen anda). `kernel(forma, caras)` corre primero donde está
    el cuerpo (lo que ya anda queda igual); si da error, se repite como respaldo con el cuerpo centrado en el origen
    (las caras, las mismas del cuerpo movido) y el resultado vuelve a su lugar. Si el respaldo también falla, rige el
    error del camino normal."""
    try:
        return kernel(forma, list(caras))
    except geo.ErrorRecursos:
        raise                       # B-1063: ya gastó el tope; centrar el cuerpo no lo hace terminar y duplicaría la espera
    except geo.ErrorGeometria as normal:
        caja = geo.caja_envolvente(forma)
        if caja is None:
            raise
        (x0, y0, z0), (x1, y1, z1) = caja
        ida = gp_Trsf()
        ida.SetTranslation(gp_Vec(-(x0 + x1) / 2, -(y0 + y1) / 2, -(z0 + z1) / 2))
        try:
            movida = BRepBuilderAPI_Transform(forma, ida, True)
            resultado = kernel(movida.Shape(), [TopoDS.Face(movida.ModifiedShape(c)) for c in caras])  # B-1014: Surface_s pide cara
            return BRepBuilderAPI_Transform(resultado, ida.Inverted(), True).Shape()
        except Exception:  # noqa: BLE001 — respaldo: cualquier fallo deja el error del camino normal
            raise normal from None


def _prisma_agrandado(solido, holgura):
    """B-609: un prisma recto (cilindro, caja, prisma de n lados, perno con plano) agrandado `holgura` por lado sin el
    desfase 3D del cuerpo entero, que en Windows fallaba con un perno común: el perfil se desfasa en 2D con esquinas
    redondeadas y se extruye con `holgura` de más de cada lado (las aristas de las tapas quedan vivas: ahí el juego es
    algo mayor). None si no es un prisma recto o el atajo sale mal: entonces va el desfase 3D."""
    try:
        planas, ejes = [], []
        for cara in geo.caras(solido):
            sup = BRepAdaptor_Surface(cara)
            if sup.GetType() == GeomAbs_Plane:
                planas.append((cara, *map(np.asarray, _punto_normal(cara))))
            elif sup.GetType() == GeomAbs_Cylinder:
                eje = sup.Cylinder().Axis().Direction()
                ejes.append(np.array([eje.X(), eje.Y(), eje.Z()]))
            else:
                return None
        prismas = []
        for base, p, normal in planas:
            d = -normal       # de la tapa de abajo hacia la de arriba
            tapas = [q for _, q, m in planas if abs(float(m @ d)) > 1 - 1e-9]
            lados = (sum(abs(float(m @ d)) <= 1e-9 for _, _, m in planas)
                     + sum(abs(float(e @ d)) > 1 - 1e-9 for e in ejes))
            if len(tapas) == 2 and len(tapas) + lados == len(planas) + len(ejes):
                prismas.append((max(float((q - p) @ d) for q in tapas), base, d))
        if not prismas:
            return None
        alto, base, d = max(prismas, key=lambda x: x[0])     # el eje más largo: en un perno, el del agujero
        area = geo.area(base)
        if alto <= 0 or abs(area * alto - geo.volumen_exacto(solido)) > 1e-7 * area * alto:
            return None
        from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
        from OCP.TopAbs import TopAbs_WIRE
        mo = BRepOffsetAPI_MakeOffset(TopoDS.Face(base), GeomAbs_Arc)
        mo.Perform(holgura)
        alambres = list(geo._explorar(mo.Shape(), TopAbs_WIRE)) if mo.IsDone() else []
        if len(alambres) != 1:
            return None
        perfil = geo.trasladar(BRepBuilderAPI_MakeFace(TopoDS.Wire(alambres[0]), True).Face(), tuple(-holgura * d))
        resultado = BRepPrimAPI_MakePrism(perfil, gp_Vec(*((alto + 2 * holgura) * d))).Shape()
        largo = geo.longitud(BRepTools.OuterWire_s(TopoDS.Face(base)))
        tope = (area + largo * holgura + math.pi * holgura ** 2) * (alto + 2 * holgura)    # perfil convexo; cóncavo, menos
        if geo.es_valida(resultado) and area * (alto + 2 * holgura) < geo.volumen_exacto(resultado) <= tope * (1 + 1e-7):
            return resultado
    except Exception:  # noqa: BLE001 — el atajo nunca muestra su error: va el desfase 3D
        pass
    return None


class _DesfaseNoTermina(geo.ErrorRecursos):
    """El desfase del kernel pasó de `TOPE_DESFASE` s y se cortó."""


TOPE_DESFASE = 60.0    # s; B-1076: la tina círculo → ranura (pared de 4527 polos) tarda 18–21 s sana y con carga pasaba los 25 s; la de B-1063 no termina (> 75 s)
_NO_TERMINA_DESFASE = "No se pudo vaciar: se cortó por tiempo."
# B-1754: un solo tope para TODO el vaciado de un cuerpo libre (kernel, plan B, booleanas y cruces); uno sano: 14–40 s
TOPE_VACIADO = 90.0
_NO_TERMINA_VACIADO = "No se pudo vaciar: se cortó por tiempo."
# B-1982: con una pared así (solevación con condición de dirección: 14 × 2, 9051 × 3 polos) el desfase del kernel no
# termina; con las superficies bajadas a grado 3, el vaciado entero tarda 7 s
GRADO_PESADO, POLOS_PESADOS = 3, 4000
DESVIO_LIVIANO = 0.001    # mm que puede moverse una superficie al bajar el grado (en la tina: 0,00001)
TOPE_LIVIANO = 60.0
TOPE_AGUJEROS = 100     # con más, ni se tapan
CARAS_PLACA_PRIMERO = 150   # B-2219: con más caras, una placa con relieve va por niveles antes que al núcleo
TOPE_COMPARAR = 12      # lazos: con más, comparar contra el camino de siempre solo si el control lo acusa


def _desfase_acotado(forma, distancia, union):
    """B-1063: `_desfase_una_vez` con tope. `BRepOffsetAPI_MakeOffsetShape` en una solevación de secciones desfasadas no
    termina (más de 280 s, y Aceptar esperaba 900 s): un cuerpo libre se desfasa en un proceso aparte que se corta a los
    `TOPE_DESFASE` s con un error de 1 renglón. Los prismas y primitivas (sin caras libres) siguen en el proceso.
    shortcut: un desfase libre sano que pase de `TOPE_DESFASE` s también se rechaza; subir el tope si aparece."""
    from . import aislado, intercambio
    if aislado.EN_PREVIA or aislado.EN_VACIADO or not geo.es_forma_libre(forma):  # la previa ya tiene su propio corte
        return _desfase_una_vez(forma, distancia, union)
    with tempfile.TemporaryDirectory(prefix="omnicad_desfase_", ignore_cleanup_errors=True) as tmp:
        salida = os.path.join(tmp, "desfase.brep")
        try:
            error = aislado.correr("desfase_de_cuerpo", forma, TOPE_DESFASE, distancia=float(distancia),
                                   redondeada=union == GeomAbs_Arc, salida=salida)
        except aislado.TiempoAgotado as e:
            raise _DesfaseNoTermina(_NO_TERMINA_DESFASE) from e
        except aislado.TareaAislada as e:
            if e.motivo:
                raise geo.ErrorRecursos(f"No se pudo vaciar: {e.motivo}.") from e
            raise geo.ErrorGeometria(_falla_kernel(forma, distancia, hueco=True)) from e
        if error is not None:
            raise geo.ErrorGeometria(error)           # el mismo error que daría el desfase en el proceso
        return intercambio.leer_brep_binario(salida)


def _desfase_aparte(forma, distancia, redondeada, salida):
    """Lo que corre el proceso aparte de `_desfase_acotado`: deja el desfase en `salida` (BREP) y devuelve None, o el
    texto de su error."""
    from . import intercambio
    try:
        union = GeomAbs_Arc if redondeada else GeomAbs_Intersection        # el enum no viaja por JSON
        intercambio.escribir_brep_binario(_desfase_una_vez(forma, distancia, union), salida)
    except geo.ErrorRecursos as e:
        raise MemoryError(str(e)) from e            # solo lo levanta la falta de memoria: el padre lo reconoce
    except geo.ErrorGeometria as e:
        return str(e)
    return None


def _vaciado_acotado(forma, caras, ti, te, union, avisos, liviano=False):
    """B-1063 y B-1754: `_vaciar` de un cuerpo libre en un proceso aparte que se corta a los `TOPE_VACIADO` s con un error de
    1 renglón. El kernel no se corta desde Python, y no termina ni `MakeThickSolid` ni las booleanas del plan B que corre
    cuando falla (spline ondulada de 144 puntos: más de 420 s)."""
    from . import aislado, intercambio
    todas = geo.caras(forma)
    indices = [next(i for i, t in enumerate(todas) if t.IsSame(c)) for c in caras]
    with tempfile.TemporaryDirectory(prefix="omnicad_vaciado_", ignore_cleanup_errors=True) as tmp:
        salida = os.path.join(tmp, "vaciado.brep")
        try:
            hecho = aislado.correr("vaciado_de_cuerpo", forma, TOPE_LIVIANO if liviano else TOPE_VACIADO,
                                   indices=indices, ti=ti, te=te, redondeada=union == GeomAbs_Arc, salida=salida,
                                   liviano=liviano, viva=_VIVA.get(), nuevo=_NUEVO.get())
        except aislado.TiempoAgotado as e:
            raise geo.ErrorGeometria(_NO_TERMINA_VACIADO) from e
        except aislado.TareaAislada as e:
            if e.motivo:
                raise geo.ErrorRecursos(f"No se pudo vaciar: {e.motivo}.") from e
            raise geo.ErrorGeometria(_falla_kernel(forma, -ti if ti else te, hueco=not caras)) from e
        if avisos is not None:
            avisos.extend(hecho["avisos"])
        if hecho["error"] is not None:
            raise (geo.ErrorRecursos if hecho.get("corte") else geo.ErrorGeometria)(hecho["error"])
        return intercambio.leer_brep_binario(salida)


@geo.sin_contraprueba()
def _vaciado_aparte(forma, indices, ti, te, redondeada, salida, liviano=False, viva=False, nuevo=False):
    """Lo que corre el proceso aparte de `_vaciado_acotado`: deja el cuerpo vaciado en `salida` (BREP) y devuelve sus avisos
    y el texto de su error (None si salió)."""
    from . import aislado, intercambio
    todas, avisos = geo.caras(forma), []
    aislado.EN_VACIADO = True
    antes = _VIVA.set(viva), _NUEVO.set(nuevo)
    try:
        union = GeomAbs_Arc if redondeada else GeomAbs_Intersection        # el enum no viaja por JSON
        caras = [todas[i] for i in indices]
        hueco = (_vaciar_liviano if liviano else _vaciar)(forma, caras, ti, te, union, avisos)
        intercambio.escribir_brep_binario(hueco, salida)
    except geo.ErrorGeometria as e:
        return {"error": str(e), "avisos": avisos, "corte": isinstance(e, geo.ErrorRecursos)}
    finally:
        aislado.EN_VACIADO = False      # el trabajador sigue vivo para otras tareas
        _VIVA.reset(antes[0])
        _NUEVO.reset(antes[1])
    return {"error": None, "avisos": avisos}


def _exigir_radio(forma, quitadas, ti, te):
    """B-1754: si buena parte de una cara grande curva más cerrado que la pared, el desfase se cruza consigo mismo y el
    kernel no termina: se avisa enseguida en vez de esperar el tope. `ti` mira las zonas convexas (la pared va hacia
    adentro) y `te` las cóncavas. Solo lo claramente imposible: no cuentan las caras chicas (un empalme de 0,9 mm sí se
    vacía con 1 mm, B-616), las puntas sueltas (menos del 10 % de la cara) ni hasta un 20 % de pared sobre el radio."""
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.TopAbs import TopAbs_REVERSED

    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    def area(cara):     # la integral rápida del kernel: `geo.area` (exacta) tardaba 19 s en la pared ondulada
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(cara, props)
        return props.Mass()

    for cara in geo.caras(forma):
        sup = BRepAdaptor_Surface(cara)
        if _contiene(quitadas, cara) or sup.GetType() not in (GeomAbs_BSplineSurface, GeomAbs_BezierSurface):
            continue
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        hacia_afuera = -1.0 if cara.Orientation() == TopAbs_REVERSED else 1.0
        props = BRepLProp_SLProps(sup, 2, 1e-7)
        curvaturas = []
        for u in np.linspace(u0, u1, 130)[1:-1]:
            for v in np.linspace(v0, v1, 18)[1:-1]:
                props.SetParameters(float(u), float(v))
                if props.IsCurvatureDefined():
                    curvaturas.append(sorted((hacia_afuera * props.MaxCurvature(), hacia_afuera * props.MinCurvature())))
        if not curvaturas:
            continue
        minima, maxima = np.array(curvaturas).T
        for espesor, doblez in ((ti, -minima), (te, maxima)):     # convexa: curvatura negativa con la normal hacia afuera
            percentil = float(np.percentile(doblez, 90))
            if espesor and percentil * espesor > 1.2 and area(cara) >= 0.2 * sum(map(area, geo.caras(forma))):
                radio = math.floor(10 / percentil) / 10 or round(1 / percentil, 2)      # hacia abajo: con ese espesor el aviso no salta
                raise geo.ErrorGeometria(f"Curvas de {radio:g} mm: usá menos espesor.")


def _desfase_una_vez(forma, distancia, union):
    if (distancia < 0 and union == GeomAbs_Arc and geo.es_forma_libre(forma)
            and (hueco := _desfase_por_lugares(forma, distancia)) is not None):
        return hueco
    return _en_el_origen(forma, lambda f, _caras: _desfase_en_su_lugar(f, distancia, union))


def _desfase_por_lugares(forma, distancia):
    """B-2338: el desfase redondeado hacia adentro de un cuerpo libre. El modo Skin da siempre lo mismo para un lugar
    dado, pero sale o no según dónde está el cuerpo; el respaldo con `Intersection` sale o no según las direcciones de
    memoria (el mismo embudo, 6 veces de 20). Antes que él: Skin donde está y sobre copias con el centro, la tapa, la base
    o la esquina en el origen. None si en ninguno: sigue el camino de `_desfase_en_su_lugar`. Se prueban siempre los cinco
    (B-2393: un corte por tiempo, con la PC cargada, cambiaba cuál salía); el proceso aparte tiene su tope (TOPE_DESFASE)."""
    caja = geo.caja_envolvente(forma)
    if caja is None:
        return None
    (x0, y0, z0), (x1, y1, z1) = caja
    cx, cy, cz = (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2
    for lugar in (None, (-cx, -cy, -cz), (-cx, -cy, -z1), (-cx, -cy, -z0), (-x0, -y0, -z0)):
        try:
            movida, ida = forma, gp_Trsf()
            if lugar is not None:
                ida.SetTranslation(gp_Vec(*lugar))
                movida = BRepBuilderAPI_Transform(forma, ida, True).Shape()
            hueco = _desfase_intento(movida, distancia, GeomAbs_Arc, False)
            if geo.es_valida(hueco):
                return hueco if lugar is None else BRepBuilderAPI_Transform(hueco, ida.Inverted(), True).Shape()
        except geo.ErrorRecursos:
            raise
        except Exception:  # noqa: BLE001 — vía aparte: si falla en todos, rige el camino de siempre y su error
            continue
    return None


def _desfase_en_su_lugar(forma, distancia, union):
    """B-981: con unión redondeada, un desfase inválido o fallido se repite con `Intersection` (el perno con ranura daba
    un sólido inválido sin ella); si tampoco sirve, vale lo que dio el primer intento (o su error)."""
    desfasado = error = None
    try:
        desfasado = _desfase_intento(forma, distancia, union, False)
        if union != GeomAbs_Arc or distancia > 0 or geo.es_valida(desfasado):    # solo hacia adentro (lo medido)
            return desfasado
    except geo.ErrorRecursos:
        raise
    except geo.ErrorGeometria as e:
        if union != GeomAbs_Arc:
            raise
        error = e
    try:
        return _desfase_intento(forma, distancia, union, True)
    except geo.ErrorRecursos:
        raise
    except geo.ErrorGeometria:
        if desfasado is None:
            raise error from None
        return desfasado


def _solidos_de_cascaras(forma, desfasado):
    """B-2169: cuando el hueco se parte en varios, el kernel entrega las cáscaras sueltas, sin sólidos, y cortar con eso
    vaciaba un solo lado (cambiaba entre procesos). Cada cáscara cerrada es un hueco: en un cuerpo sin aire adentro
    ninguna queda metida en otra."""
    cascaras = _unicos(desfasado, TopAbs_SHELL)
    if (not cascaras or _unicos(desfasado, TopAbs_SOLID) or not all(map(BRep_Tool.IsClosed_s, cascaras))
            or len(_unicos(forma, TopAbs_SHELL)) != len(geo.solidos(forma))):
        return desfasado
    solidos = [ShapeFix_Solid().SolidFromShell(TopoDS.Shell(c)) for c in cascaras]
    return solidos[0] if len(solidos) == 1 else geo.compuesto(solidos)


def _desfase_intento(forma, distancia, union, interseccion):
    mo = BRepOffsetAPI_MakeOffsetShape()
    try:
        mo.PerformByJoin(forma, float(distancia), TOL, BRepOffset_Skin, interseccion, False, union)
    except Exception as e:  # noqa: BLE001 — fallos de OCC sin texto útil
        if geo.sin_memoria(e):
            raise geo.ErrorRecursos("No se pudo vaciar: faltó memoria.") from e
        raise geo.ErrorGeometria(_falla_kernel(forma, distancia, hueco=True)) from e
    if not mo.IsDone():
        raise geo.ErrorGeometria(_falla_kernel(forma, distancia, hueco=True))
    desfasado = mo.Shape()
    # B-459: con un cuerpo ya cortado o unido el kernel devuelve la cáscara cerrada sola, y cortar con ella fallaba
    if not desfasado.IsNull() and desfasado.ShapeType() == TopAbs_SHELL and BRep_Tool.IsClosed_s(desfasado):
        desfasado = BRepBuilderAPI_MakeSolid(TopoDS.Shell(desfasado)).Solid()
    elif not desfasado.IsNull() and distancia < 0:
        desfasado = _solidos_de_cascaras(forma, desfasado)
    antes, despues = geo.volumen_exacto(forma), geo.volumen_exacto(desfasado)
    if (_resultado_imposible(forma, desfasado, distancia) or (distancia < 0 and despues >= antes)
            or (distancia > 0 and despues <= antes)):
        raise geo.ErrorGeometria(_falla_kernel(forma, distancia, hueco=True))
    return desfasado


@geo.sin_contraprueba()
def vaciado(forma, caras_quitar, *, espesor_interior, espesor_exterior=0.0, direccion="interior",
            tangente=True, tipo="afilado", avisos=None, abierta_es_error=True, rapido=False, esquina_viva=True,
            placas_primero=True):
    """Vaciado (Shell): quita `caras_quitar` y deja paredes de espesor constante.

    direccion: "interior" | "exterior" | "ambos" (usa espesor_interior / espesor_exterior).
    Sin caras = cuerpo hueco cerrado (cavidad interna, opción Body de Fusion).
    tangente: suma las caras tangentes a las elegidas (Tangent Chain); si la cadena se lleva casi todo el cuerpo y así
    no sale, se quitan solo las elegidas y se avisa (B-1755).
    tipo: "afilado" (Sharp Offset) | "redondeado" (Rounded Offset).
    abierta_es_error: un resultado con bordes abiertos es error (B-2115); False, para lo ya guardado, solo avisa.
    rapido: con una pared pesada (B-1982) va primero por la cavidad aproximada; False, para lo ya guardado, solo la usa
    si el camino de siempre falla.
    esquina_viva: con «afilado», hacia afuera las esquinas que no son de 90° quedan vivas (B-2166, B-2168); False, para
    lo ya guardado, las deja como salían (redondeadas o con error) y avisa.
    placas_primero: una placa con relieve de muchas caras va directo por niveles (B-2219); False, para lo ya guardado,
    solo cuando el de siempre falla.
    """
    if direccion not in ("interior", "exterior", "ambos"):
        raise geo.ErrorGeometria(f"Dirección de vaciado desconocida: {direccion}")
    union = {"afilado": GeomAbs_Intersection, "redondeado": GeomAbs_Arc}.get(tipo)
    if union is None:
        raise geo.ErrorGeometria(f"Tipo de vaciado desconocido: {tipo}")
    ti = float(espesor_interior) if direccion in ("interior", "ambos") else 0.0
    te = float(espesor_exterior) if direccion in ("exterior", "ambos") else 0.0
    if ti < 0 or te < 0 or (direccion != "exterior" and ti <= 0) or (direccion != "interior" and te <= 0):
        raise geo.ErrorGeometria("El espesor tiene que ser mayor que 0.")
    elegidas = list(caras_quitar or [])
    if any(map(_es_filete, geo.caras(forma))):   # B-306 (gemelo): el kernel también tarda minutos (M8: 124 s) y falla
        from . import vaciado_resorte                # B-2167: un resorte se vacía aparte, sin el desfase del kernel
        if (resorte := vaciado_resorte.vaciar(forma, elegidas, ti, te)) is None:
            raise geo.ErrorGeometria("Rosca modelada: vaciá antes de roscar.")
        _control_final(forma, resorte, ti, te, not elegidas)
        if not esquina_viva and avisos is not None:      # B-2331: antes un resorte no se vaciaba
            avisos.append(_VACIADO_CAMBIO)
        return resorte
    # B-2587: con el espesor justo en la mitad de la pared de un agujero los dos desfases quedan tangentes y el núcleo
    # falla; un millonésimo menos (nanómetros) los separa. Lo ya guardado, como estaba
    if ti and esquina_viva and not geo.es_forma_libre(forma) and _pared_de_agujero_doble(forma, ti):
        ti *= 1 - 1e-6
    antes = _VIVA.set(bool(esquina_viva) and union == GeomAbs_Intersection), _NUEVO.set(bool(esquina_viva))
    abstenidas = []
    antes_recorte = _SIN_RECORTE.set(abstenidas)
    try:
        copia = BRepBuilderAPI_Copy(forma)      # B-2337: la primera pasada deja tolerancias cambiadas en el cuerpo
        # B-2219: con muchas caras el núcleo tarda minutos (una placa de 616: 207 s) en rendirse
        placa = False       # False: sin intentar; None: intentado y no sale
        if placas_primero and len(geo.caras(forma)) > CARAS_PLACA_PRIMERO:
            placa = _por_niveles(forma, elegidas, ti, te, union, tangente, solo_si_desaparece=True)
            if placa:
                return geo.marcar_vaciado(forma, placa)
        marca = len(avisos) if avisos is not None else 0
        try:
            resultado = _vaciar_controlado(forma, elegidas, ti, te, union, tangente, avisos, rapido, abierta_es_error,
                                           por_niveles=placa is False)
        except geo.ErrorRecursos:
            raise
        except Exception as e:  # noqa: BLE001 — también los crudos del núcleo
            if not abstenidas or not _del_nucleo(e):
                raise
            _SIN_RECORTE.set(None)
            if avisos is not None:
                del avisos[marca:]
            resultado = _vaciar_controlado(copia.Shape(), [geo._cara_copiada(copia, c) for c in elegidas], ti, te, union,
                                           tangente, avisos, rapido, abierta_es_error, por_niveles=placa is False)
        # B-2330: lo que la 0.4.0 dio por bueno abre igual, aunque salga roto
        if not _NUEVO.get() and avisos is not None and _tolerancia_rota(forma, resultado, ti + te):
            avisos.append("Puede fallar al cortar o unir: editá el paso.")
        return geo.marcar_vaciado(forma, resultado)                    # B-2425
    except geo.ErrorRecursos:
        raise
    except geo.ErrorGeometria as e:
        if _ya_hueca(forma):
            raise geo.ErrorGeometria("⚠ La pieza ya está hueca por dentro.") from e
        raise
    finally:
        _VIVA.reset(antes[0])
        _NUEVO.reset(antes[1])
        _SIN_RECORTE.reset(antes_recorte)


def _ya_hueca(forma):
    """B-2175: ¿tiene un hueco cerrado adentro? Ningún camino de respaldo la vacía de nuevo."""
    return len(_unicos(forma, TopAbs_SHELL)) > len(geo.solidos(forma))


def _del_nucleo(e):
    """¿Es un error del núcleo de OpenCascade o de geometría? Uno de programa no: se tiene que ver."""
    return isinstance(e, geo.ErrorGeometria) or type(e).__module__.startswith("OCP")


_VACIADO_CAMBIO = "Este Vaciado cambió: revisalo."
_FINA = "Quedó pared más fina que la pedida."


def _avisar_cambio(avisos):
    """B-2331: un paso guardado que sale por un camino que su versión no tenía ya no es la misma pieza: se dice."""
    if not _NUEVO.get() and avisos is not None and _VACIADO_CAMBIO not in avisos:
        avisos.append(_VACIADO_CAMBIO)


def _vaciar_controlado(forma, elegidas, ti, te, union, tangente, avisos, rapido, abierta_es_error, por_niveles):
    """`_vaciar_como_salga` y el control de que no quedó nada sin vaciar; si no sale, `_por_niveles`."""
    juicio = []     # el de `_juzgar`, si ya se hizo sobre lo que se devuelve: no se mide dos veces
    marca = len(avisos) if avisos is not None else 0
    try:
        resultado = _vaciar_como_salga(forma, elegidas, ti, te, union, tangente, avisos, rapido, abierta_es_error,
                                       juicio)
        if ti:
            _control_hueco(forma, elegidas, ti, union, resultado, avisos, juicio)
            quitadas = caras_en_cadena(forma, elegidas) if tangente else elegidas
            if _NUEVO.get() and _ranura(forma, resultado, quitadas):     # lo guardado con la versión 2 no la tenía
                raise geo.ErrorGeometria("⚠ El vaciado salió mal: probá otro espesor")
    except geo.ErrorRecursos:
        raise
    except Exception as e:  # noqa: BLE001 — también los crudos (linces cerrado: Standard_ConstructionError, V1==V2)
        if not _del_nucleo(e):
            raise
        resultado = _por_niveles(forma, elegidas, ti, te, union, tangente) if por_niveles else None
        if resultado is None:
            raise
        if avisos is not None:
            del avisos[marca:]
        _avisar_cambio(avisos)
    return resultado


def _por_niveles(forma, elegidas, ti, te, union, tangente, solo_si_desaparece=False):
    """B-2218 y B-2219: la placa con relieve donde el espesor hace desaparecer caras, hacia adentro y «afilado». Vía
    aparte y con tope: si no puede o no pasa los controles, None y rige el error de siempre."""
    if not ti or te or union != GeomAbs_Intersection or _ya_hueca(forma):
        return None
    quitadas = caras_en_cadena(forma, elegidas) if tangente else list(elegidas)
    return _respaldo(_armar_niveles, forma, quitadas, ti, solo_si_desaparece)


def _armar_niveles(forma, quitadas, ti, solo_si_desaparece=False):
    """`vaciado_niveles.vaciar` con los controles del Vaciado: el cuerpo, False (no hacía falta) o None."""
    try:
        from . import vaciado_niveles
        hecho = vaciado_niveles.vaciar(forma, quitadas, ti, solo_si_desaparece)
        if not hecho:
            return hecho
        hecho = _validar(_unificar(hecho), "Vaciado")
        _control_final(forma, hecho, ti, 0.0, not quitadas)
        _control_bordes(forma, hecho, True, None)
        if len(geo.solidos(hecho)) != len(geo.solidos(forma)):
            return None             # el centro de una letra cerrada quedaría suelto
        return None if any(_juzgar(forma, quitadas, ti, hecho, True)) else hecho
    except geo.ErrorRecursos:
        raise
    except Exception as e:  # noqa: BLE001 — solo los del núcleo: rige el error del camino de siempre
        if geo.sin_memoria(e):
            raise geo.ErrorRecursos("No se pudo vaciar: faltó memoria.") from e
        if not _del_nucleo(e):
            raise
        return None


_SIN_CADENA = "Sin Cadena tangente: tomaba casi todo."


def _vaciar_como_salga(forma, elegidas, ti, te, union, tangente, avisos, rapido, abierta_es_error, juicio):
    """El camino de siempre con sus controles y, hacia adentro, el de `_sin_lo_fino`: cuando el de siempre falla
    (B-2163, B-2164) o, en un paso nuevo y «afilado», cuando deja hueco un saliente que tenía que quedar macizo
    (B-2165, B-2174; lo ya guardado queda como estaba, con aviso)."""
    avisos = [] if avisos is None else avisos      # B-2315: hace falta saber si la Cadena tangente se aplicó
    marca = len(avisos)
    try:
        resultado = _vaciar_segun_cadena(forma, elegidas, ti, te, union, tangente, avisos, rapido, juicio)
        _control_final(forma, resultado, ti, te, not elegidas)
        _control_bordes(forma, resultado, abierta_es_error, avisos)
    except geo.ErrorRecursos:
        raise
    except geo.ErrorGeometria as error:
        # un corte por tiempo no se reintenta: duplicaría la espera
        reintentar = ti and str(error) != _NO_TERMINA_VACIADO
        fino = _sin_lo_fino(forma, elegidas, ti, te, union, tangente, rapido) if reintentar else None
        if fino is None:
            raise
        if fino.resultado is None:
            if fino.empalme and not _demasiado_grueso(forma, ti, hueco=not elegidas):
                raise geo.ErrorGeometria(f"Vaciado: falla por el empalme de {fino.empalme:g} mm.") from error
            raise
        avisos[marca:] = fino.avisos
        _avisar_cambio(avisos)
        return fino.resultado
    if not ti or juicio:        # `juicio` ya puesto: salió cara por cara con la cadena (B-2219), que ya lo juzgó
        return resultado
    if not _NUEVO.get():        # lo guardado queda como está: alcanza con avisar, sin pagar el otro camino
        if union == GeomAbs_Intersection and _hay_saliente_fino(forma, ti):
            avisos.append("Saliente fino mal vaciado: editá el paso.")
        return resultado
    # con muchos agujeros o caras libres, otro vaciado cuesta segundos: se comparan solo si el control acusa al resultado
    agujeros = True
    if geo.es_forma_libre(forma) or sum(len(_unicos(c, TopAbs_WIRE)) - 1 for c in geo.caras(forma)) > TOPE_COMPARAR:
        juicio.extend(_juzgar(forma, elegidas, ti, resultado, union == GeomAbs_Intersection))
        agujeros = any(juicio)
    fino = _sin_lo_fino(forma, elegidas, ti, te, union, tangente, rapido, comparar=True, agujeros_tambien=agujeros,
                        sin_cadena=_SIN_CADENA in avisos[marca:])
    if fino is None:
        return resultado
    if fino.resultado is None:
        if fino.salientes and _pared_fina(forma, resultado, fino.salientes, ti):
            raise geo.ErrorGeometria("Vaciado: no puedo con el saliente fino.")
        return resultado
    volumen = geo.volumen_exacto(resultado)
    if (abs(geo.volumen_exacto(fino.resultado) - volumen) <= 1e-6 * volumen
            or _juzgar(forma, elegidas, ti, fino.resultado, False)[0]):
        return resultado
    juicio.clear()
    avisos[marca:] = fino.avisos
    return fino.resultado


def _control_bordes(forma, resultado, abierta_es_error, avisos):
    """B-2115: OCC marca la cáscara como cerrada aunque le falten caras (la L que gira, sin las tapas, quedaba con 22
    bordes abiertos). Coserlos no sirve: son rendijas."""
    from . import revision          # local: revision carga medio núcleo
    if not revision._topologia(resultado)["libres"] or revision._topologia(forma)["libres"]:
        return
    if abierta_es_error:
        raise geo.ErrorGeometria("⚠ Pieza abierta: probá otro espesor")
    if avisos is not None:
        avisos.append("El vaciado dejó la pieza abierta: revisala.")


def _vaciar_segun_cadena(forma, elegidas, ti, te, union, tangente, avisos, rapido=False, juicio=None):
    """`_vaciar_elegidas` con las caras tangentes sumadas o, si así no sale, cara por cara (`_por_laminas`) y por último
    solo con las elegidas."""
    caras = [c for i, c in enumerate(elegidas) if not _contiene(elegidas[:i], c)]
    cadena = caras_en_cadena(forma, elegidas) if tangente else caras
    total, sumo = len(geo.caras(forma)), len(cadena) > len(caras)
    limpia, elegidas_limpias, cadena_limpia = forma, caras, cadena
    laminas = _NUEVO.get() and ti and not te and union == GeomAbs_Intersection     # B-2219: lo guardado, como estaba
    if sumo or laminas:  # B-2170: el intento con la cadena deja tolerancias cambiadas en el cuerpo y el reintento fallaba
        copia = BRepBuilderAPI_Copy(forma)
        limpia = copia.Shape()
        elegidas_limpias = [geo._cara_copiada(copia, c) for c in caras]     # B-2263: la base queda invertida
        cadena_limpia = [geo._cara_copiada(copia, c) for c in cadena]
    if len(cadena) < total:
        try:
            return _vaciar_elegidas(forma, cadena, ti, te, union, avisos, rapido)
        except geo.ErrorRecursos:
            raise           # quitar menos caras cambiaría la pieza según la carga
        except Exception as e:  # noqa: BLE001 — solo los del núcleo
            if not _del_nucleo(e):
                raise
            # con una sola cara en pie quedaría una placa suelta: ahí sigue lo decidido en B-1755 (solo la tapa, con aviso)
            if laminas and total - len(cadena) > 1 and (resultado := _por_laminas(limpia, cadena_limpia, ti)) is not None:
                if juicio is not None and sumo:     # las caras que quitó la cadena: el control final no las sabe
                    juicio.extend((False, False))
                return resultado
            if not sumo or 2 * len(cadena) <= total:
                raise
    elif not sumo:
        raise geo.ErrorGeometria("No quedó pared: elegí menos caras.")
    # B-536/B-1755: con empalmes, la cadena de una tapa se lleva el cuerpo (9 de 10 caras) y no queda qué vaciar
    resultado = _vaciar_elegidas(limpia, elegidas_limpias, ti, te, union, avisos, rapido)
    if avisos is not None:
        avisos.append(_SIN_CADENA)
    return resultado


# ---------------------------------------------------------------- B-2219: el vaciado armado cara por cara
_TOPE_LAMINAS = 150     # shortcut: caras que quedan; con más tarda demasiado (las placas con relieve van por otro camino)


def _por_laminas(forma, quitadas, ti):
    """`_armar_laminas` con tope: son cientos de booleanas seguidas (105 caras: 13 s). None también, sin probar, con
    más de `_TOPE_LAMINAS` caras que quedan, en una forma libre (sin medir) y en una pieza ya hueca (B-2175)."""
    if (not 0 < sum(not _contiene(quitadas, c) for c in geo.caras(forma)) <= _TOPE_LAMINAS or geo.es_forma_libre(forma)
            or _ya_hueca(forma)):
        return None
    return _respaldo(_armar_laminas, forma, quitadas, ti)


def _respaldo(camino, forma, quitadas, ti, *extra):
    """`camino(forma, quitadas, ti, *extra)` (`_armar_laminas` o `_armar_niveles`) en un proceso aparte que se corta a
    los `TOPE_VACIADO` s y muere si se cancela el cálculo. La previa y el vaciado ya aislado tienen su propio corte."""
    from . import aislado, intercambio
    if aislado.EN_PREVIA or aislado.EN_VACIADO:
        return camino(forma, quitadas, ti, *extra)
    todas = geo.caras(forma)
    indices = [next(i for i, t in enumerate(todas) if t.IsSame(c)) for c in quitadas]
    with tempfile.TemporaryDirectory(prefix="omnicad_respaldo_", ignore_cleanup_errors=True) as tmp:
        salida = os.path.join(tmp, "respaldo.brep")
        try:
            hecho = aislado.correr("respaldo_de_cuerpo", forma, TOPE_VACIADO, camino=camino.__name__,
                                   indices=indices, ti=ti, extra=list(extra), salida=salida)
        except aislado.TiempoAgotado as e:
            raise geo.ErrorGeometria(_NO_TERMINA_VACIADO) from e
        except aislado.TareaAislada as e:
            if e.motivo:
                raise geo.ErrorRecursos(f"No se pudo vaciar: {e.motivo}.") from e
            if isinstance(e, aislado.FalloInterno):
                raise               # un error de programa se tiene que ver
            return None             # es un respaldo: sale el error del camino de siempre
        if hecho == "cuerpo":
            return intercambio.leer_brep_binario(salida)
        return False if hecho == "sin_intentar" else None


def _respaldo_aparte(forma, camino, indices, ti, extra, salida):
    """Lo que corre el proceso aparte de `_respaldo`: "cuerpo" (queda en `salida`, BREP), "sin_intentar" o "no"."""
    from . import intercambio
    todas = geo.caras(forma)
    funcion = {f.__name__: f for f in (_armar_laminas, _armar_niveles)}[camino]
    try:
        hecho = funcion(forma, [todas[i] for i in indices], ti, *extra)
    except geo.ErrorRecursos as e:
        raise MemoryError(str(e)) from e            # así el padre lo reconoce
    if not hecho:
        return "sin_intentar" if hecho is False else "no"
    intercambio.escribir_brep_binario(hecho, salida)
    return "cuerpo"


def _armar_laminas(forma, quitadas, ti):
    """El vaciado hacia adentro y agudo por su definición, para cuando el desfase del kernel no sale: la franja de espesor
    `ti` de cada cara que queda, más la cuña de cada arista entrante entre dos de ellas y el cubo de cada rincón donde se
    juntan tres, todo recortado con la pieza. Sin caras quitadas es el hueco cerrado.
    Devuelve None si alguna parte no se puede armar o el resultado no convence; también con más de `TOPE_AGUJEROS`
    aristas entrantes: `_rincones` no da las normales de las que sobran y quedaban sin cuña (pared de 0,42 en vez de 1,
    sin que `_juzgar` lo acuse)."""
    from .superficies import engrosar_superficie
    quedan = [c for c in geo.caras(forma) if not _contiene(quitadas, c)]
    try:
        rincones = list(_rincones(forma, quedan))
        if len(rincones) > TOPE_AGUJEROS:
            return None
        partes = []
        for cara in quedan:
            for signo in (-1.0, 1.0):      # hacia adentro: la que cae (casi toda) dentro de la pieza
                franja = engrosar_superficie(cara, signo * ti)
                dentro = geo.booleano(franja, forma, "intersecar")
                if geo.volumen_exacto(dentro) > 0.5 * geo.volumen_exacto(franja):
                    partes.append(dentro)
                    break
            else:
                return None
        entrantes = [arista for arista, _medio, normales in rincones if normales is not None]
        rellenos = [_cuna(a, ti, forma) for a in entrantes] + _cubos(forma, entrantes, ti)
        rellenos += _junto_a_la_boca(forma, quedan, ti)
        partes += [geo.booleano(r, forma, "intersecar") for r in rellenos]
        resultado = _validar(_unificar(geo.unir_todos(partes)), "Vaciado")
        if not _ahuecado(forma, resultado, 0.0, not quitadas) or any(_juzgar(forma, quitadas, ti, resultado, True)):
            return None
    except geo.ErrorRecursos:
        raise
    except Exception as e:  # noqa: BLE001 — solo los del núcleo: sale el error del camino de siempre
        if geo.sin_memoria(e):
            raise geo.ErrorRecursos("No se pudo vaciar: faltó memoria.") from e
        if not _del_nucleo(e):
            raise
        return None
    return resultado


def _cuadrilatero(*puntos):
    """La cara plana con esas cuatro esquinas."""
    contorno = BRepBuilderAPI_MakeWire()
    for q, r in zip(puntos, puntos[1:] + puntos[:1], strict=True):
        contorno.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, q)), gp_Pnt(*map(float, r))).Edge())
    return BRepBuilderAPI_MakeFace(contorno.Wire(), True).Face()


def _cubos(forma, entrantes, ti):
    """El cubo que las cuñas dejan vacío donde se juntan tres aristas entrantes de tres caras planas.
    shortcut: con caras curvas o más de tres queda la muesca; sumarlo si una pieza real la muestra."""
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    vertices = []          # [vértice, cuántas aristas entrantes, sus caras]
    for arista in entrantes:
        for v in _unicos(arista, TopAbs_VERTEX):
            v = TopoDS.Vertex(v)
            nodo = next((x for x in vertices if x[0].IsSame(v)), None)
            if nodo is None:
                nodo = [v, 0, []]
                vertices.append(nodo)
            nodo[1] += 1
            for cara in _padres(mapa, arista):
                if not _contiene(nodo[2], cara):
                    nodo[2].append(TopoDS.Face(cara))
    cubos = []
    for v, cuantas, caras in vertices:
        planos = [_plano_de_cara(c) for c in caras]
        if cuantas != 3 or len(caras) != 3 or None in planos:
            continue
        normales = np.array([pl.normal for pl in planos])
        if abs(np.linalg.det(normales)) < 0.2:
            continue
        a, b, c = (-ti * np.linalg.inv(normales)).T
        q = BRep_Tool.Pnt_s(v)
        p = np.array([q.X(), q.Y(), q.Z()])
        cubos.append(BRepPrimAPI_MakePrism(_cuadrilatero(p, p + a, p + a + b, p + b), gp_Vec(*map(float, c))).Shape())
    return cubos


def _junto_a_la_boca(forma, quedan, ti):
    """B-2303: donde una cara que queda llega a una quitada por una arista saliente y abierta (normales a menos de 90°)
    la franja termina antes que el desfase agudo: el triángulo que la lleva hasta la quitada. En las entrantes Fusion no
    rellena (medido: jabonera_bano)."""
    analisis = _analisis(forma, 1.0)
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    rellenos = []
    for arista in _aristas(forma):
        arista = TopoDS.Edge(arista)
        lados = [TopoDS.Face(c) for c in _padres(mapa, arista)]
        if len(lados) != 2 or BRep_Tool.Degenerated_s(arista) or _contiene(quedan, lados[0]) == _contiene(quedan, lados[1]):
            continue
        if ChFiDS_Convex not in _tipos_arista(analisis, arista):
            continue
        if not _contiene(quedan, lados[0]):
            lados.reverse()
        t = BRepAdaptor_Curve(arista).FirstParameter()
        coseno = float(_normal_en_arista(arista, lados[0], t) @ _normal_en_arista(arista, lados[1], t))
        if 0.05 < coseno < 0.95:
            rellenos.append(_cuna(arista, ti, forma, lados, saliente=True))
    return rellenos


def _cuna(arista, ti, forma, lados=None, saliente=False):
    """El rincón que dos franjas dejan vacío en una arista entrante: un rombo de lado `ti` llevado a lo largo de ella
    (recta: extrusión; círculo: revolución). Otra curva, o caras que giran a lo largo de la arista: error.
    `lados` y `saliente`: el triángulo de `_junto_a_la_boca`, con la cara que queda primero."""
    curva = BRepAdaptor_Curve(arista)
    a, b = curva.FirstParameter(), curva.LastParameter()
    lados = lados or [TopoDS.Face(c) for c in _padres(_ancestros(forma, TopAbs_EDGE, TopAbs_FACE), arista)]
    n1, n2 = (_normal_en_arista(arista, c, a) for c in lados)
    otra1, otra2 = (_normal_en_arista(arista, c, (a + b) / 2) for c in lados)
    coseno = float(n1 @ n2)
    if coseno < -0.8:
        raise geo.ErrorGeometria("Arista demasiado cerrada.")
    inicio = curva.Value(a)
    p = np.array([inicio.X(), inicio.Y(), inicio.Z()])
    if saliente:        # hasta donde la paralela a n1 (la que queda) toca la prolongación de n2 (la quitada)
        seccion = _cuadrilatero(p, p - ti * n1, p - ti * (n1 - coseno * n2) / (1.0 - coseno * coseno))
    else:
        seccion = _cuadrilatero(p, p - ti * n1, p - ti * (n1 + n2) / (1.0 + coseno), p - ti * n2)
    tipo = curva.GetType()
    if tipo == GeomAbs_Line and np.allclose(n1, otra1, atol=1e-6) and np.allclose(n2, otra2, atol=1e-6):
        fin = curva.Value(b)
        return BRepPrimAPI_MakePrism(seccion, gp_Vec(inicio, fin)).Shape()
    if tipo == GeomAbs_Circle:
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
        eje = curva.Circle().Axis()
        giro = gp_Trsf()
        giro.SetRotation(eje, (b - a) / 2)
        for n, m in ((n1, otra1), (n2, otra2)):
            v = gp_Vec(*map(float, n)).Transformed(giro)
            if not np.allclose((v.X(), v.Y(), v.Z()), m, atol=1e-6):
                raise geo.ErrorGeometria("La arista no es de revolución.")
        return BRepPrimAPI_MakeRevol(seccion, eje, b - a).Shape()
    raise geo.ErrorGeometria("Arista sin cuña.")


# ---------------------------------------------------------------- lo que el desfase hacia adentro hace desaparecer
def _radio_saliente(cara, hueco=False):
    """Radio con que una cara curva sobresale (el mayor que tiene); inf si es plana o si en algún punto dobla hacia
    adentro. Manda la curvatura más fuerte: en un empalme, la de su sección. `hueco`: al revés, el radio con que dobla
    hacia adentro (un agujero)."""
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.TopAbs import TopAbs_REVERSED
    superficie = BRepAdaptor_Surface(cara)
    if superficie.GetType() == GeomAbs_Plane:
        return math.inf
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    signo = -1.0 if (cara.Orientation() == TopAbs_REVERSED) != hueco else 1.0
    props = BRepLProp_SLProps(superficie, 2, 1e-7)
    radios = []
    for a in (0.2, 0.5, 0.8):
        for b in (0.2, 0.5, 0.8):
            props.SetParameters(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b)
            if props.IsCurvatureDefined():
                k = max(signo * props.MaxCurvature(), signo * props.MinCurvature(), key=abs)
                radios.append(-1 / k if k < -1e-9 else math.inf)
    return max(radios, default=math.inf)


def _empalmes_finos(forma, analisis, espesor):
    """[(cara, radio)] de los empalmes que sobresalen con un radio que no pasa del espesor: caras curvas de menos de
    media vuelta en su sección, tangentes a dos vecinas o más."""
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    finos = []
    for cara in geo.caras(forma):
        radio = _radio_saliente(cara)
        if radio > espesor + 1e-6:
            continue
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        tipo = BRepAdaptor_Surface(cara).GetType()
        seccion = v1 - v0 if tipo == GeomAbs_Torus else u1 - u0 if tipo in (GeomAbs_Cylinder, GeomAbs_Sphere) else 0.0
        if seccion > math.pi - 1e-3:
            continue
        tangentes = []
        for arista in _unicos(cara, TopAbs_EDGE):
            arista = TopoDS.Edge(arista)
            if not BRep_Tool.Degenerated_s(arista) and ChFiDS_Tangential in _tipos_arista(analisis, arista):
                for otra in _padres(mapa, arista):
                    if not otra.IsSame(cara) and not _contiene(tangentes, otra):
                        tangentes.append(otra)
        if len(tangentes) >= 2:
            finos.append((cara, radio))
    return finos


def _salientes_finos(forma, analisis, espesor):
    """Caras de los salientes (pernos, nervios) que el desfase se come enteros: lo que está parado sobre aristas cóncavas
    (un grupo de caras, o dos planas enfrentadas con su tapa: un nervio a ras de un costado comparte esa cara con el
    cuerpo) y mide dos espesores o menos a lo ancho."""
    caras = geo.caras(forma)
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    indice = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    for cara in caras:
        indice.Add(cara)
    padre = list(range(len(caras)))
    vecinas, concavas = [set() for _ in caras], []       # concavas: (cara, la de al lado, arista)

    def raiz(i):
        while padre[i] != i:
            padre[i] = i = padre[padre[i]]
        return i

    for arista in _aristas(forma):
        lados = _padres(mapa, arista)
        if len(lados) != 2:
            continue
        a, b = (indice.FindIndex(c) - 1 for c in lados)
        vecinas[a].add(b)
        vecinas[b].add(a)
        arista = TopoDS.Edge(arista)
        if ChFiDS_Concave in _tipos_arista(analisis, arista):
            concavas += [(a, b, arista), (b, a, arista)]
        else:
            padre[raiz(a)] = raiz(b)
    grupos = {}
    for i in range(len(caras)):
        grupos.setdefault(raiz(i), set()).add(i)
    candidatos, paradas = list(grupos.values()), {a for a, _b, _e in concavas}
    for a, b in _enfrentadas(caras, espesor):
        if a in paradas or b in paradas:        # a ras, solo se quita la cara parada: la otra es del cuerpo
            tapas = {c for c in vecinas[a] & vecinas[b] - paradas if vecinas[c] <= vecinas[a] | vecinas[b] | {a, b}}
            if tapas:
                candidatos.append(tapas | ({a, b} & paradas))
    sobran = set()
    for grupo in candidatos:
        # Hacia dónde está parado: las normales de lo que lo rodea, a lo largo de las aristas cóncavas. Si se anulan
        # (el fondo de un agujero, una tapa sobre su cuello) no es un saliente.
        bases = []
        for a, b, arista in concavas:
            if a in grupo and b not in grupo:
                curva, al_lado = BRepAdaptor_Curve(arista), TopoDS.Face(caras[b])
                bases += [_normal_en_arista(arista, al_lado, float(u))
                          for u in np.linspace(curva.FirstParameter(), curva.LastParameter(), 8, endpoint=False)]
        if bases and np.linalg.norm(normal := np.mean(bases, axis=0)) > 0.7:
            if _ancho([caras[i] for i in grupo], normal) <= 2 * espesor + 1e-6:
                sobran |= grupo
    return [caras[i] for i in sorted(sobran)]


def _ancho(caras, normal):
    """El menor ancho de la sombra de las caras mirando a lo largo de `normal`."""
    puntos = []
    for arista in _unicos(geo.compuesto(caras), TopAbs_EDGE):
        arista = TopoDS.Edge(arista)
        if not BRep_Tool.Degenerated_s(arista):
            curva = BRepAdaptor_Curve(arista)
            puntos += [_np(curva.Value(float(u))) for u in np.linspace(curva.FirstParameter(), curva.LastParameter(), 65)]
    normal = normal / np.linalg.norm(normal)
    u = np.cross(normal, np.eye(3)[np.argmin(np.abs(normal))])
    u /= np.linalg.norm(u)
    angulos = np.linspace(0.0, math.pi, 181)
    sombra = np.asarray(puntos) @ np.stack([u, np.cross(normal, u)], axis=1) @ np.stack([np.cos(angulos), np.sin(angulos)])
    return float(np.ptp(sombra, axis=0).min())


def _enfrentadas(caras, espesor):
    """Pares (índices) de caras planas opuestas, con material entre ellas, a dos espesores o menos."""
    planas = [i for i, c in enumerate(caras) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Plane]
    if len(planas) < 2:
        return []
    puntos, normales = (np.array(x, float) for x in zip(*(_punto_normal(caras[i]) for i in planas), strict=True))
    hondo = (puntos * normales).sum(1)[:, None] - normales @ puntos.T      # [a, b]: cuánto queda b detrás de a
    posibles = np.triu((normales @ normales.T < -1 + 1e-6) & (hondo > 1e-6) & (hondo <= 2 * espesor + 1e-6), 1)
    return [(planas[a], planas[b]) for a, b in zip(*np.nonzero(posibles), strict=True)
            if _distancia(caras[planas[a]], caras[planas[b]]) <= hondo[a, b] + 1e-6]


def _distancia(a, b):
    medida = BRepExtrema_DistShapeShape(a, b)
    return medida.Value() if medida.IsDone() else 0.0


def _pared_fina(forma, resultado, caras, espesor):
    """¿El hueco de `resultado` queda a menos del espesor de alguna de `caras`?"""
    hueco = geo.booleano(forma, resultado, "cortar")
    return _distancia(hueco, geo.compuesto(caras)) < espesor - 1e-4


def _suprimir(forma, quitar, seguir):
    """`forma` sin las caras de `quitar` (las vecinas cierran) y las caras de `seguir` en la forma nueva; None si no
    cierra o si una de `seguir` desaparece."""
    sacar = BRepAlgoAPI_Defeaturing()
    sacar.SetShape(forma)
    for cara in quitar:
        sacar.AddFaceToRemove(cara)
    sacar.SetRunParallel(False)
    sacar.Build()
    if not sacar.IsDone() or not all(map(sacar.IsDeleted, quitar)) or any(map(sacar.IsDeleted, seguir)):
        return None
    simple = sacar.Shape()
    if not geo.es_valida(simple) or len(geo.solidos(simple)) != len(geo.solidos(forma)):
        return None
    return simple, [TopoDS.Face(n) for c in seguir for n in (list(sacar.Modified(c)) or [c])]


def _derecha(cara, n):
    """¿La pared `cara` sube derecha en la dirección `n`? Plano, cilindro o extrusión."""
    superficie = BRepAdaptor_Surface(cara)
    tipo = superficie.GetType()
    if tipo == GeomAbs_Plane:
        return abs(float(_punto_normal(cara)[1] @ n)) < 1e-6
    if tipo == GeomAbs_Cylinder:
        eje = superficie.Cylinder().Axis().Direction()
    elif tipo == GeomAbs_SurfaceOfExtrusion:
        eje = superficie.Direction()
    else:
        return False
    return abs(float(_np(eje) @ n)) > 1 - 1e-9


def _esquina_viva(forma, quitar, seguir):
    """B-2315: lo de `_suprimir` para el empalme que el núcleo no sabe quitar (el borde de una tapa de contorno spline:
    contesta que terminó y la cara sigue). Solo en una extrusión (un fondo plano, paredes derechas, una tapa de un
    contorno y `quitar` entre ellas): la esquina viva es el fondo extruido hasta la tapa. Si no lo es, None."""
    if len(geo.solidos(forma)) != 1:
        return None
    resto = [c for c in geo.caras(forma) if not _contiene(quitar, c)]
    planas = [(c, *_punto_normal(c)) for c in resto if BRepAdaptor_Surface(c).GetType() == GeomAbs_Plane]
    for tapa, arriba, n in planas:
        fondos = [(c, p) for c, p, m in planas if float(m @ n) < -1 + 1e-9]
        if (len(_unicos(tapa, TopAbs_WIRE)) == 1 and len(fondos) == 1
                and geo.area(fondos[0][0]) > geo.area(tapa)     # la tapa empalmada es la más chica de las dos
                and all(c.IsSame(tapa) or c.IsSame(fondos[0][0]) or _derecha(c, n) for c in resto)):
            break
    else:
        return None
    alto = float((np.asarray(arriba) - np.asarray(fondos[0][1])) @ n)
    viva = BRepPrimAPI_MakePrism(fondos[0][0], gp_Vec(*(n * alto))).Shape()
    if alto <= 0 or not geo.es_valida(viva) or geo._volumen_gk(viva) <= geo._volumen_gk(forma):
        return None
    abiertas = []
    for cara in seguir:     # las de `seguir`, por su plano: la extrusión las rehace
        if BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane:
            return None
        p, m = _punto_normal(cara)
        iguales = [c for c in geo.caras(viva) if BRepAdaptor_Surface(c).GetType() == GeomAbs_Plane
                   and float(_punto_normal(c)[1] @ m) > 1 - 1e-9
                   and abs(float((np.asarray(_punto_normal(c)[0]) - np.asarray(p)) @ m)) < 1e-6]
        if len(iguales) != 1:
            return None
        abiertas.append(iguales[0])
    return viva, abiertas


class _Fino(NamedTuple):
    resultado: object           # None: había algo fino y no salió
    empalme: float | None       # radio del empalme suprimido
    salientes: list             # caras de `forma` de los salientes finos
    avisos: list


def _hay_algo_fino(forma, espesor):
    """Filtro barato: ¿alguna cara curva que sobresale o dos planas enfrentadas así de chicas?"""
    caras = geo.caras(forma)
    return any(_radio_saliente(c) <= espesor + 1e-6 for c in caras) or bool(_enfrentadas(caras, espesor))


def _hay_saliente_fino(forma, espesor):
    try:
        return _hay_algo_fino(forma, espesor) and bool(_salientes_finos(forma, _analisis(forma, 1.0), espesor))
    except Exception:  # noqa: BLE001 — es solo un aviso
        return False


def _lazos(forma):
    """Agujeros, bolsillos y puentes: [(caras, lazos)], con `lazos` = [(cara huésped, sus aristas, las caras del grupo)].
    Un grupo es lo que se alcanza desde un lazo interior de una cara sin volver a ella por fuera ni entrar a otra cara por
    un lazo interior suyo (la que también se alcanza por fuera es del grupo: el escalón de un escariado)."""
    caras = geo.caras(forma)
    interiores = []
    for cara in caras:
        externo = BRepTools.OuterWire_s(cara)
        interiores.append([w for w in _unicos(cara, TopAbs_WIRE) if not w.IsSame(externo)])
    # ponytail: con cientos de agujeros tardaría minutos; ahí rige el camino de siempre y su control
    if not 0 < sum(map(len, interiores)) <= 2 * TOPE_AGUJEROS:
        return []
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    indice = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    for cara in caras:
        indice.Add(cara)
    aristas_interiores = [[a for w in lazos for a in _unicos(w, TopAbs_EDGE)] for lazos in interiores]

    def vecinas(i, arista):
        return [j for j in (indice.FindIndex(c) - 1 for c in _padres(mapa, arista)) if j != i]

    grupos = {}
    for i, lazos in enumerate(interiores):
        for lazo in lazos:
            grupo, huespedes = set(), {i}
            pila = [j for a in _unicos(lazo, TopAbs_EDGE) for j in vecinas(i, a)]
            while pila and i not in grupo:
                j = pila.pop()
                if j in grupo:
                    continue
                grupo.add(j)
                for arista in _unicos(caras[j], TopAbs_EDGE):
                    for k in vecinas(j, arista):
                        if _contiene(aristas_interiores[k], arista):
                            huespedes.add(k)
                        else:
                            pila.append(k)
            if grupo and i not in grupo:
                grupos[frozenset(grupo)] = huespedes - grupo
    salida = []
    for grupo, huespedes in grupos.items():
        bordes = []
        for h in huespedes:
            for lazo in interiores[h]:
                aristas = _unicos(lazo, TopAbs_EDGE)
                if any(j in grupo for a in aristas for j in vecinas(h, a)):
                    bordes.append((caras[h], lazo, aristas))
        salida.append(([caras[j] for j in sorted(grupo)], bordes))
    return salida


def _agujeros_y_puentes(forma, espesor):
    """De `_lazos`: los agujeros y bolsillos (todo el borde es arista viva hacia afuera) y los puentes (una barra entre dos
    caras enfrentadas) de dos espesores o menos, que no llevan hueco."""
    agujeros, puentes = [], []
    if not (lazos := _lazos(forma)):
        return agujeros, puentes
    analisis = _analisis(forma, 1.0)
    for grupo, bordes in lazos:
        tipos = [_tipos_arista(analisis, TopoDS.Edge(a)) for _h, _w, aristas in bordes for a in aristas]
        if not tipos:
            continue
        if all(ChFiDS_Convex in t for t in tipos):
            agujeros.append(grupo)
        elif len(bordes) == 2 and all(ChFiDS_Concave in t for t in tipos) and all(_plano_de_cara(h) for h, _w, _a in bordes):
            normal, otra = (np.asarray(_plano_de_cara(h).normal, float) for h, _w, _a in bordes)
            if float(normal @ otra) < -1 + 1e-6 and _ancho(grupo, normal) <= 2 * espesor + 1e-6:
                puentes.append((grupo, bordes))
    return agujeros, puentes


def _sin_puentes(forma, puentes, seguir):
    """`forma` cortada en la boca de cada puente, sin los puentes, y las caras de `seguir` en la forma nueva; None si no."""
    bocas = [BRepBuilderAPI_MakeFace(TopoDS.Wire(w.Reversed()), True).Face()
             for _grupo, bordes in puentes for _h, w, _a in bordes]
    corte = BRepAlgoAPI_Splitter()
    corte.SetArguments(_lista_occ([forma]))
    corte.SetTools(_lista_occ(bocas))
    corte.SetRunParallel(False)
    corte.Build()
    if not corte.IsDone():
        return None

    def imagenes(cara):
        return list(corte.Modified(cara)) or [cara]

    barras = [n for grupo, _bordes in puentes for c in grupo for n in imagenes(c)]
    piezas = [p for p in geo.solidos(corte.Shape()) if not any(_contiene(barras, c) for c in geo.caras(p))]
    if len(piezas) < len(geo.solidos(forma)) or not all(map(geo.es_valida, piezas)):
        return None
    return geo.compuesto(piezas), [TopoDS.Face(n) for c in seguir for n in imagenes(c)]


def _hueco_de(forma, abiertas, ti, union, tangente, avisos, rapido):
    """El hueco que deja vaciar hacia adentro cada sólido de `forma` (lo que se le saca)."""
    huecos = []
    for solido in geo.solidos(forma):
        propias = [c for c in abiertas if _contiene(geo.caras(solido), c)]
        cascara = _vaciar_segun_cadena(solido, propias, ti, 0.0, union, tangente, avisos, rapido)
        huecos.append(geo.booleano(solido, cascara, "cortar"))
    return huecos[0] if len(huecos) == 1 else geo.compuesto(huecos)


def _bajo_las_islas(caras, abiertas, ti):
    """Una pared de `ti` bajo cada cara de `caras` que está en el mismo plano que una de las `abiertas`."""
    bocas = [_punto_normal(c) for c in abiertas]
    placas = []
    for cara in caras:
        p, n = map(np.asarray, _punto_normal(cara))
        if _plano_de_cara(cara) and any(n @ m > 1 - 1e-6 and abs((p - np.asarray(q)) @ n) < 1e-6 for q, m in bocas):
            placas.append(BRepPrimAPI_MakePrism(cara, gp_Vec(*(-ti * n))).Shape())
    return placas


def _sin_lo_fino(forma, elegidas, ti, te, union, tangente, rapido, comparar=False, agujeros_tambien=True,
                 sin_cadena=False):
    """El hueco hacia adentro por partes, con booleanas, cuando el kernel falla o miente sobre el cuerpo entero:
    B-2163/2164/2165/2174, un empalme de radio que no pasa del espesor, y un saliente o un puente de dos espesores o menos
    desaparecen (como Fusion: esquina interior viva, techo plano); B-2168/2169, los agujeros se tapan, se vacía el cuerpo
    tapado y se le saca cada agujero agrandado en el espesor (esquina viva en su fondo y los dos lados de un hueco
    partido). None si no hay nada de eso o no se puede medir; nunca da error: con `resultado` None rige el camino de
    siempre. `comparar`: el camino de siempre salió bien; solo interesa si hay algo que él puede hacer mal.
    `agujeros_tambien` False: los agujeros ya se sabe que los hizo bien. `sin_cadena`: el de siempre no aplicó la Cadena
    tangente, así que se compara aunque lo suprimido entre en ella (B-2315)."""
    empalme, quitadas, salientes, avisos, puntas, cosida = None, [], [], [], [], False
    try:
        agujeros, puentes = _agujeros_y_puentes(forma, ti) if agujeros_tambien else ([], [])
        # con «redondeado» lo de siempre ya da la distancia justa: a comparar van solo los agujeros y puentes
        afinar = not comparar or union == GeomAbs_Intersection
        if not (agujeros or puentes or (afinar and _hay_algo_fino(forma, ti))):
            return None
        simple, abiertas = forma, list(elegidas)
        if finos := _empalmes_finos(forma, _analisis(forma, 1.0), ti) if afinar else []:
            empalme = max(r for _c, r in finos)
            quitadas = [c for c, _r in finos]
            if any(_contiene(quitadas, c) for c in elegidas):
                return None             # se pide abrir justo un empalme: no es este camino
            hecho = _suprimir(simple, quitadas, abiertas)
            if hecho is None:
                hecho, cosida = _esquina_viva(simple, quitadas, abiertas), True
            if hecho is None:
                return _Fino(None, empalme, salientes, avisos)
            simple, abiertas = hecho
        sobran = _salientes_finos(simple, _analisis(simple, 1.0), ti) if afinar else []
        if sobran:
            salientes = [c for c in geo.caras(forma) if _contiene(sobran, c)]
        if comparar and not (sobran or agujeros or puentes or cosida):
            return None
        if sobran:
            # B-2297: la tapa de un saliente que desaparece no abre nada (como Fusion: el hueco no sube al perno)
            mapa = _ancestros(simple, TopAbs_EDGE, TopAbs_FACE)
            puntas = [c for c in abiertas if _contiene(sobran, c) and all(
                _contiene(sobran, v) for a in _unicos(c, TopAbs_EDGE) for v in _padres(mapa, a))]
            abiertas = [c for c in abiertas if not _contiene(puntas, c)]
            if any(_contiene(sobran, c) for c in abiertas):
                return None
            hecho = _suprimir(simple, sobran, abiertas)
            if hecho is None:
                return _Fino(None, empalme, salientes, avisos)
            simple, abiertas = hecho
        if simple is not forma and agujeros_tambien:     # los agujeros y puentes, en la forma que quedó
            agujeros, puentes = _agujeros_y_puentes(simple, ti)
        cadena = caras_en_cadena(simple, abiertas) if tangente else abiertas
        agujeros = [g for g in agujeros if not any(_contiene(cadena, c) for c in g)]
        puentes = [(g, b) for g, b in puentes if not any(_contiene(cadena, c) for c in g)]
        if puentes and (hecho := _sin_puentes(simple, puentes, abiertas)) is not None:
            simple, abiertas = hecho
            salientes += [c for c in geo.caras(forma) if any(_contiene(g, c) for g, _b in puentes)]
            agujeros, _ = _agujeros_y_puentes(simple, ti)
        llena, abiertas_llena, crecidos = simple, abiertas, []
        if agujeros:
            hecho = _suprimir(simple, [c for g in agujeros for c in g], abiertas)
            if hecho is not None and geo.volumen_exacto(hecho[0]) > geo.volumen_exacto(simple):
                llena, abiertas_llena = hecho
                crecidos = [_desfase_cuerpo(a, ti, union)
                            for a in geo.solidos(geo.booleano(llena, simple, "cortar"))]
                # la tapa de una isla a ras de la boca no se quita: debajo de ella también va pared
                crecidos += _bajo_las_islas([c for g in agujeros for c in g], abiertas, ti)
        if llena is forma:
            return None
        # la cadena tangente del cuerpo original entra en lo suprimido: acá no se la sigue
        cortada = tangente and any(_contiene(quitadas + salientes, c) and not _contiene(puntas, c)
                                   for c in caras_en_cadena(forma, elegidas))
        if cortada and comparar and not sin_cadena:
            return None             # lo de siempre pudo abrir la cadena entera: no hay qué comparar
        try:
            hueco = _hueco_de(llena, abiertas_llena, ti, union, tangente, avisos, rapido)
        except geo.ErrorGeometria:
            return _Fino(None, None, salientes, avisos)        # tampoco sale sin lo fino: el motivo es otro
        if crecidos:
            hueco = geo.booleano(hueco, geo.unir_todos(crecidos), "cortar")
        abiertas = caras_en_cadena(simple, abiertas) if tangente else abiertas
        paredes = [c for c in geo.caras(simple) if not _contiene(abiertas, c)]
        resultado = geo.booleano(forma, hueco, "cortar")
        antes, vacio = geo.volumen_exacto(forma), geo.volumen_exacto(hueco)

        def descuadra(volumen):     # B-2315: la integral por defecto erra hasta 2 mm³ en un empalme sobre spline
            return abs(volumen(forma) - volumen(resultado) - volumen(hueco)) > 1e-6 * antes
        # Control: el hueco está entero dentro de la pieza y ninguna pared quedó más fina que lo pedido.
        if (vacio <= 0 or (descuadra(geo.volumen_exacto) and descuadra(geo._volumen_gk))
                or _distancia(hueco, geo.compuesto(paredes)) < ti - 1e-4
                or len(geo.solidos(resultado)) < len(geo.solidos(forma))
                # el fondo de un agujero abierto por su boca puede quedar suelto del resto, como en Fusion
                or (not (crecidos and elegidas) and len(geo.solidos(resultado)) != len(geo.solidos(forma)))):
            return _Fino(None, empalme, salientes, avisos)
        if te:
            afuera = _vaciar_segun_cadena(forma, elegidas, 0.0, te, union, tangente, avisos, rapido)
            resultado = _unificar(geo.unir_todos([resultado, afuera]))
        resultado = _validar(resultado, "Vaciado")
        _control_final(forma, resultado, ti, te, not elegidas)
        _control_bordes(forma, resultado, True, avisos)
        # B-2355: el hueco del filo vivo sigue derecho hasta la boca: junto a un empalme quitado queda espesor − radio
        if empalme and _NUEVO.get():
            abre = caras_en_cadena(forma, elegidas) if tangente and not cortada else elegidas
            piel = geo.compuesto([c for c in geo.caras(forma) if not _contiene(abre, c)])
            if _distancia(hueco, piel) < 0.99 * ti and _FINA not in avisos:
                avisos.append(_FINA)
        if cortada:
            avisos.append(_SIN_CADENA)
    except Exception:  # noqa: BLE001 — vía aparte: si falla, rige el camino de siempre
        return _Fino(None, empalme, salientes, avisos) if empalme or salientes else None
    return _Fino(resultado, empalme, salientes, avisos)


def _ahuecado(forma, resultado, te, cerrado):
    """¿`resultado` es `forma` vaciada? Sólidos válidos y cerrados con volumen; sin desfase exterior (`te`), menos volumen
    que antes; sin caras quitadas, además una cavidad por sólido y los mismos sólidos que entraron. B-2036: con un
    desfase basura el corte devolvía la pieza maciza y el vaciado contestaba ok. Con el desfase afilado sobre una
    Solevación «Suave» de peso alto, la pieza salía partida en 2 sólidos unidos por una arista."""
    cascaras = _unicos(resultado, TopAbs_SHELL)
    if not geo.solidos(resultado) or not geo.es_valida(resultado) or not all(map(BRep_Tool.IsClosed_s, cascaras)):
        return False
    if cerrado and (len(cascaras) < len(_unicos(forma, TopAbs_SHELL)) + len(geo.solidos(forma))
                    or len(geo.solidos(resultado)) != len(geo.solidos(forma))):
        return False
    volumen = geo.volumen_exacto(resultado)
    return volumen > 0 and (te > 0 or volumen < geo.volumen_exacto(forma) * (1 - 1e-9))


TOPE_SOSPECHOSOS = 40      # veredictos contra el núcleo: donde falta hueco de verdad, los primeros ya lo dicen


def _sospechosos(forma, quitadas, quedan, ti, resultado, concavas):
    """B-2218: puntos repartidos por TODA la superficie que queda, metidos 1,1 y 2 espesores, que están dentro de la
    pieza, lejos de toda cara que queda y siguen siendo material, los más lejanos primero. Todo en bloque (mallas) para
    no pagar el núcleo punto por punto; son candidatos: el veredicto exacto lo da quien llama."""
    from scipy.spatial import cKDTree

    from . import comparar_malla, revision          # local: revision carga medio núcleo
    from . import malla as ml
    piel = _triangulos_caras(quedan)
    if not len(piel):
        return []

    def sobre(tris, muestras=None):
        """Puntos repartidos sobre la malla `tris` (al menos uno por triángulo) y la normal hacia afuera de cada uno."""
        normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        doble = np.linalg.norm(normal, axis=1)
        tris, normal, doble = tris[doble > 1e-12], normal[doble > 1e-12], doble[doble > 1e-12]
        azar = np.random.default_rng(0)     # fijo: la misma pieza da siempre lo mismo
        celda = float(doble.sum()) / 2 / (muestras or min(4000, max(1000, 200 * len(tris) ** 0.5)))
        cuantos = np.ceil(doble / 2 / celda).astype(int)        # al menos uno por triángulo: no queda cara sin mirar
        de = np.repeat(np.arange(len(tris)), cuantos)
        u, v = azar.random((2, len(de)))
        pasados = u + v > 1
        u[pasados], v[pasados] = 1 - u[pasados], 1 - v[pasados]
        solo = cuantos[de] == 1
        u[solo] = v[solo] = 1 / 3
        t = tris[de]
        base = t[:, 0] + u[:, None] * (t[:, 1] - t[:, 0]) + v[:, None] * (t[:, 2] - t[:, 0])
        return base, normal[de] / doble[de, None]

    def medir(tris, p, hasta):
        """Distancia de cada punto a la malla `tris` (de los que están a `hasta` o menos, alcanza con saber eso)."""
        m = ml.Malla(tris.reshape(-1, 3), np.arange(3 * len(tris)).reshape(-1, 3))
        return comparar_malla.Superficie(m, pedazos=max(4 * len(tris), 2000)).mas_cercano(p, hasta)[0]

    def adentro(tris, p):
        """¿Cada punto de `p` está dentro del cuerpo mallado `tris`? El primer triángulo que toca el rayo mira igual."""
        rayo = np.array([0.5377, 0.6188, 0.5721])
        rayo /= np.linalg.norm(rayo)
        _t, choque = revision.primer_choque(p, rayo[None], tris, 1e-7)
        n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        return (choque >= 0) & (n[choque] @ rayo > 0)

    nuevas = _triangulos_caras(geo.caras(resultado))
    # B-2296: la boca que no se abrió. Lo de una cara quitada a más del espesor de toda pared tiene que quedar abierto;
    # si más de la mitad sigue tapado, está casi maciza (una piel suelta en un borde no llega). Si ya sacó más que una
    # capa de `ti` sobre lo quitado no lo está y no se mira: en una caja común es el caso, y ahorra la medición
    sacado = geo.volumen_exacto(forma) - geo.volumen_exacto(resultado)
    if quitadas and sacado < ti * sum(map(geo.area, quitadas)):
        base, hacia = sobre(_triangulos_caras(list(quitadas)), 300)      # para una fracción alcanza
        abrir = base - hacia * 0.01
        lejos = medir(piel, abrir, 1.05 * ti)
        abrir = abrir[np.argsort(-lejos)][:np.count_nonzero(lejos > 1.05 * ti)]
        tapada = abrir[adentro(nuevas, abrir)] if len(abrir) else abrir
        if len(tapada) > 0.5 * len(abrir):
            return tapada[:TOPE_SOSPECHOSOS]
    base, hacia = sobre(piel)
    puntos = np.concatenate([base - hacia * ti * hondo for hondo in (1.1, 2.0)])
    puntos = puntos[adentro(nuevas, puntos)]       # primero el resultado: es el que más descarta
    if len(puntos):
        puntos = puntos[adentro(np.concatenate([piel, _triangulos_caras(list(quitadas))]), puntos)]
    if concavas and len(puntos):    # una esquina viva hacia adentro deja pared hasta √2 espesores de su arista
        orillas = []
        for arista, _m, _n in concavas:
            curva = BRepAdaptor_Curve(arista)
            a, b = curva.FirstParameter(), curva.LastParameter()
            largo = math.dist(_np(curva.Value(a)), _np(curva.Value((a + b) / 2))) * 2
            orillas += [_np(curva.Value(float(x))) for x in np.linspace(a, b, max(9, min(int(largo / ti * 3), 400)))]
        cerca = cKDTree(np.array(orillas)).query(puntos, distance_upper_bound=1.45 * ti)[0]
        puntos = puntos[cerca > 1.45 * ti]
    # junto a una pared apenas gruesa (el núcleo aproxima, en la boca hasta 0,4 de más) está la cavidad: no es un hueco
    if len(puntos):
        puntos = puntos[medir(nuevas, puntos, 0.5 * ti) > 0.5 * ti]
    if not len(puntos):
        return []
    distancia = medir(piel, puntos, 1.05 * ti)
    lejanos = distancia > 1.05 * ti
    return puntos[lejanos][np.argsort(-distancia[lejanos])][:TOPE_SOSPECHOSOS]


def _estado(clasificadores, p):
    """'dentro' | 'borde' | 'fuera' de un punto respecto de los sólidos."""
    punto = gp_Pnt(*(float(x) for x in p))
    peor = "fuera"
    for c in clasificadores:
        c.Perform(punto, 1e-6)
        if c.State() == TopAbs_IN:
            return "dentro"
        if c.State() == TopAbs_ON:
            peor = "borde"
    return peor


def _rincones(forma, quedan):
    """(arista, punto medio, normales de sus dos caras o None si una se quita) de cada arista viva hacia adentro."""
    analisis = _analisis(forma, 1.0)
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    halladas = 0
    for arista in _aristas(forma):
        arista = TopoDS.Edge(arista)
        lados = [TopoDS.Face(c) for c in _padres(mapa, arista)]
        if len(lados) != 2 or ChFiDS_Concave not in _tipos_arista(analisis, arista):
            continue
        curva = BRepAdaptor_Curve(arista)
        t = (curva.FirstParameter() + curva.LastParameter()) / 2
        normales, halladas = None, halladas + 1
        if halladas <= TOPE_AGUJEROS and all(_contiene(quedan, c) for c in lados):
            normales = [_normal_en_arista(arista, c, t) for c in lados]
        yield arista, _np(curva.Value(t)), normales


def _juzgar(forma, quitadas, ti, resultado, afilado):
    """(falta hueco, quedó redondeado): prueba puntos, sin mirar cómo se hizo el vaciado. Falta hueco: un punto a más de
    `ti` de toda cara que queda, con su punto más cercano en el medio de una cara, sigue siendo material. Redondeado: con
    «afilado», el rincón vivo de una arista hacia adentro quedó hueco. Si no se puede medir, no acusa."""
    try:
        quedan = [c for c in geo.caras(forma) if not _contiene(quitadas, c)]
        pared = geo.compuesto(quedan)
        antes = [BRepClass3d_SolidClassifier(x) for x in geo.solidos(forma)]
        despues = [BRepClass3d_SolidClassifier(x) for x in geo.solidos(resultado)]
        concavas = list(_rincones(forma, quedan)) if afilado else []
        rincones = concavas[:TOPE_AGUJEROS]

        def lejos(p):
            v = BRepBuilderAPI_MakeVertex(gp_Pnt(*(float(x) for x in p))).Vertex()
            medida = BRepExtrema_DistShapeShape(v, pared)
            return (medida.IsDone() and medida.Value() >= 1.05 * ti
                    and medida.SupportTypeShape2(1) == BRepExtrema_IsInFace)

        # B-2169: justo sobre un plano el clasificador se equivoca; se confirma corrido un pelo
        falta = any(_estado(despues, p) == "dentro" and _estado(antes, p) == "dentro" and lejos(p)
                    and _estado(despues, p + np.array((.0013, .0017, .0019))) == "dentro"
                    for p in _sospechosos(forma, quitadas, quedan, ti, resultado, concavas))
        redondeado = False
        for _a, m, normales in rincones:
            if normales is None:
                continue
            n1, n2 = normales
            coseno = float(n1 @ n2)
            if coseno > 0.8:        # casi planas: el rincón no se distingue
                continue
            p = m - (n1 + n2) * (0.95 * ti / (1 + coseno))
            v = BRepBuilderAPI_MakeVertex(gp_Pnt(*(float(x) for x in p))).Vertex()
            if _estado(antes, p) == "dentro" and _estado(despues, p) == "fuera" and _distancia(v, pared) > 1.02 * ti:
                redondeado = True
                break
        return falta, redondeado
    except Exception:  # noqa: BLE001 — es un control: si no se puede medir, no inventa una falla
        return False, False


def _control_hueco(forma, quitadas, ti, union, resultado, avisos, juicio=()):
    """B-2168 y B-2169: nunca «ok» con menos hueco sin decirlo. En lo nuevo, un lado macizo es error; en lo ya guardado
    avisa y queda como estaba."""
    falta, redondeado = juicio or _juzgar(forma, quitadas, ti, resultado, union == GeomAbs_Intersection)
    if falta and _NUEVO.get():
        raise geo.ErrorGeometria("Vaciado: queda un lado sin vaciar.")
    if avisos is None:
        return
    if falta:
        avisos.append("Quedó un lado macizo: editá el paso.")
    elif redondeado:
        avisos.append("Adentro quedó redondeado." if _NUEVO.get() else "Adentro redondeado: editá el paso.")


def _ranura(forma, resultado, quitadas):
    """B-2315: ¿la pared quedó en cero en un filo? En el medio de una arista con quiebre entre dos caras curvas que se
    conservan, el resultado no puede tener una cara que no sea ninguna de esas dos. El núcleo deja esa cuña en la punta
    de un contorno de dos splines, con el volumen bien y el sólido «válido»."""
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    filos = []
    for arista in _unicos(forma, TopAbs_EDGE):
        arista = TopoDS.Edge(arista)
        caras = [TopoDS.Face(c) for c in _padres(mapa, arista)]
        if (len(caras) != 2 or BRep_Tool.Degenerated_s(arista)
                or any(_contiene(quitadas, c) or BRepAdaptor_Surface(c).GetType() == GeomAbs_Plane for c in caras)):
            continue
        t = sum(BRep_Tool.Range_s(arista)) / 2
        try:
            a, b = (_normal_en_arista(arista, c, t) for c in caras)
        except Exception:  # noqa: BLE001 — arista sin curva en su cara: un control no inventa una falla
            continue
        if float(a @ b) < 1 - 1e-4:     # quiebre de casi 1° o más
            filos.append((arista, [BRep_Tool.Surface_s(c) for c in caras]))
    if not filos:
        return False
    mapa = _ancestros(resultado, TopAbs_EDGE, TopAbs_FACE)
    aristas = [e for e in map(TopoDS.Edge, _unicos(resultado, TopAbs_EDGE)) if not BRep_Tool.Degenerated_s(e)]
    cajas = np.array([geo.caja_envolvente(e) for e in aristas])     # (n, 2, 3): se descartan todas juntas
    for arista, superficies in filos:
        curva = BRepAdaptor_Curve(arista)
        medio = curva.Value((curva.FirstParameter() + curva.LastParameter()) / 2)
        punto, vertice = _np(medio), BRepBuilderAPI_MakeVertex(medio).Vertex()
        for i in np.flatnonzero(((punto >= cajas[:, 0] - 1e-4) & (punto <= cajas[:, 1] + 1e-4)).all(axis=1)):
            e = aristas[i]
            if not geo.se_tocan(vertice, e, 1e-5):
                continue
            for vecina in _padres(mapa, e):
                q = gp_Pnt(*map(float, _punto_normal(TopoDS.Face(vecina))[0]))
                try:
                    if all(GeomAPI_ProjectPointOnSurf(q, sup).LowerDistance() > 1e-3 for sup in superficies):
                        return True
                except Exception:  # noqa: BLE001 — sin proyección (un polo): un control no inventa una falla
                    continue
    return False


# B-2330: tope de la tolerancia de aristas y vértices de lo vaciado, en paredes pedidas. Pasado, el sólido pasa por
# «válido» pero no se puede cortar ni unir (medido: los sanos llegan a 0,21 de la pared; los rotos, 95 a 101 mm).
TOPE_TOLERANCIA = 1.0


def _tolerancia_maxima(forma):
    medida = ShapeAnalysis_ShapeTolerance()
    return max(medida.Tolerance(forma, 1, tipo) for tipo in (TopAbs_VERTEX, TopAbs_EDGE))


def _tolerancia_rota(forma, resultado, pared):
    return _tolerancia_maxima(resultado) > max(TOPE_TOLERANCIA * pared, _tolerancia_maxima(forma))  # la de la entrada no


def _control_final(forma, resultado, ti, te, cerrado):
    """Por acá pasa todo lo que devuelve `vaciado`, venga del camino que venga: nunca ok con una pieza mala. Un paso
    guardado no rechaza por tolerancia (B-2330): abre como abría y `vaciado` avisa."""
    if (not _ahuecado(forma, resultado, te, cerrado)
            or _NUEVO.get() is not False and _tolerancia_rota(forma, resultado, ti + te)):
        raise geo.ErrorGeometria("⚠ El vaciado salió mal: probá otro espesor")


def _vaciar_elegidas(forma, caras, ti, te, union, avisos, rapido=False):
    """`_vaciar` con las caras definitivas; una forma libre va con su control de radio y su tope de tiempo. Con una pared
    pesada (B-1982) hay otro camino: primero si es `rapido`, si no solo cuando el de siempre falla."""
    if not geo.es_forma_libre(forma):
        return _vaciar(forma, caras, ti, te, union, avisos)
    from . import aislado
    _exigir_radio(forma, caras, ti, te)
    previa = aislado.EN_PREVIA                  # la previa ya tiene su propio corte (PACIENCIA_PREVIA)

    def de_siempre():
        return (_vaciar if previa else _vaciado_acotado)(forma, caras, ti, te, union, avisos)

    def liviano():
        if previa:
            return _vaciar_liviano(forma, caras, ti, te, union, avisos)
        return _vaciado_acotado(forma, caras, ti, te, union, avisos, liviano=True)

    if not _pared_pesada(forma):
        return de_siempre()
    primero, despues = (liviano, de_siempre) if rapido else (de_siempre, liviano)
    try:
        return primero()
    except Exception as e:  # noqa: BLE001 — queda el otro camino
        try:
            return despues()
        except Exception as otro:  # noqa: BLE001 — siempre sale el error del camino de siempre
            raise (otro if rapido else e) from None


def _pared_pesada(forma):
    """B-1982: ¿alguna cara B-spline de grado alto y miles de polos?"""
    for cara in geo.caras(forma):
        superficie = BRepAdaptor_Surface(cara)
        if superficie.GetType() == GeomAbs_BSplineSurface:
            b = superficie.BSpline()
            if max(b.UDegree(), b.VDegree()) > GRADO_PESADO and b.NbUPoles() * b.NbVPoles() > POLOS_PESADOS:
                return True
    return False


def _se_aparta(vieja, nueva):
    """B-1982: ¿algún punto de la cara `vieja` queda a más de `DESVIO_LIVIANO` de la superficie de `nueva`?
    `BSplineRestriction` no garantiza su tolerancia."""
    u0, u1, v0, v1 = BRepTools.UVBounds_s(vieja)
    original, aproximada = BRep_Tool.Surface_s(vieja), BRep_Tool.Surface_s(nueva)
    return any(GeomAPI_ProjectPointOnSurf(original.Value(float(u), float(v)), aproximada).LowerDistance() > DESVIO_LIVIANO
               for u in np.linspace(u0, u1, 22)[1:-1] for v in np.linspace(v0, v1, 6)[1:-1])


def _llega_derecha(forma, cara, normal):
    """¿Las paredes llegan casi derechas a la boca plana `cara`? Medido en la tina: con la condición en el final se
    apartan hasta 5° de su normal; con la condición en el inicio, hasta 54°."""
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    for arista in _unicos(cara, TopAbs_EDGE):
        arista = TopoDS.Edge(arista)
        for vecina in _padres(mapa, arista):
            if vecina.IsSame(cara):
                continue
            vecina = TopoDS.Face(vecina)
            curva = BRepAdaptor_Curve2d(arista, vecina)
            a, b = curva.FirstParameter(), curva.LastParameter()
            if any(abs(float(_normal_en_arista(arista, vecina, a + (b - a) * f) @ normal)) > 0.2
                   for f in (0.1, 0.35, 0.6, 0.85)):
                return False
    return True


def _vaciar_liviano(forma, caras, ti, te, union, avisos):
    """B-1982: el vaciado sobre una copia de `forma` con las superficies bajadas a grado 3. Restar la cavidad del cuerpo original no sirve: esa booleana con la pared de grado 14 pasa de 8 min.
    Hacia adentro con las paredes llegando casi derechas a la boca (condición en el final), la cavidad sale de la copia
    con la abertura alargada el doble del espesor: ahí `_vaciar` falla a los 4 min, porque su prisma roza la pared."""
    copia = ShapeCustom.BSplineRestriction_s(BRepBuilderAPI_Copy(forma).Shape(), 1e-4, 1e-5, GRADO_PESADO, 200,
                                             GeomAbs_C1, GeomAbs_C1, True, False, ShapeCustom_RestrictionParameters())
    arreglo = ShapeFix_Shape(copia)       # la copia sale con tolerancias cortas y BRepCheck la da por inválida
    arreglo.Perform()
    liviana = arreglo.Shape()
    viejas, nuevas = geo.caras(forma), geo.caras(liviana)
    if len(nuevas) != len(viejas) or any(map(_se_aparta, viejas, nuevas)):
        raise geo.ErrorGeometria(_falla_kernel(forma, ti or te))
    elegidas = [nuevas[i] for c in caras for i, v in enumerate(viejas) if v.IsSame(c)]
    planos = [_plano_de_cara(c) for c in elegidas]
    if te or not elegidas or any(p is None or not _llega_derecha(liviana, c, p.normal)
                                 for c, p in zip(elegidas, planos, strict=True)):
        resultado = _vaciar(liviana, elegidas, ti, te, union, avisos)
    else:
        molde = liviana
        for cara, plano in zip(elegidas, planos, strict=True):
            alargue = gp_Vec(*(np.asarray(plano.normal, float) * (2 * ti)))
            molde = geo.booleano(molde, BRepPrimAPI_MakePrism(cara, alargue).Shape(), "unir")
        resultado = _validar(geo.booleano(liviana, _desfase_cuerpo(molde, -ti, union), "cortar"), "Vaciado")
        _exigir_pared_sin_cruces(liviana, resultado, avisos)
    if avisos is not None:
        avisos.append("Vaciado: superficie aproximada.")
    return resultado


def _vaciar(forma, caras, ti, te, union, avisos):
    """`_vaciar_en_si` y, si pidió afilado y afuera quedó redondeado, el aviso."""
    notas = []
    antes = _REDONDEADO.set(notas)
    try:
        resultado = _vaciar_en_si(forma, caras, ti, te, union, avisos)
    finally:
        _REDONDEADO.reset(antes)
    if "otro camino" in notas:
        _avisar_cambio(avisos)
    if avisos is not None:
        if "labio" in notas:
            avisos.append("Labio en punta: editá el paso para cerrarlo.")
        if "fina" in notas:
            avisos.append(_FINA)
        if "hueco" in notas:
            avisos.append("Agujero sin tapar: editá el paso.")
        if True in notas and union == GeomAbs_Intersection:
            avisos.append("Afuera quedó con las esquinas redondeadas." if _VIVA.get()
                          else "Afuera quedó redondeado: editá para avivar.")
    return resultado


def _vaciar_en_si(forma, caras, ti, te, union, avisos):
    """El vaciado, con las caras ya elegidas y los espesores interior (`ti`) y exterior (`te`)."""
    if caras:
        partes = []
        if ti:
            partes.append(_sanear_tolerancia(_cascara(forma, caras, -ti, union), ti))
        if te:
            partes.append(_sanear_tolerancia(_afuera(forma, caras, te, union), te))
        resultado = partes[0] if len(partes) == 1 else _unificar(geo.unir_todos(partes))
    else:
        # Plan B (B-2036): con la unión afilada el kernel puede devolver un desfase basura o un corte que no corta nada.
        for u in dict.fromkeys((union, GeomAbs_Arc)):
            exterior = _afuera(forma, [], te, u) if te else forma
            try:
                interior = _desfase_cuerpo(forma, -ti, u) if ti else forma
            except geo.ErrorRecursos:
                raise
            except geo.ErrorGeometria:
                if u != GeomAbs_Arc:
                    raise
                # B-2171: el cono con punta no deja la redondeada hacia adentro; la afilada da la cavidad
                interior = _desfase_cuerpo(forma, -ti, GeomAbs_Intersection)
            try:
                resultado = geo.booleano(exterior, interior, "cortar")
            except geo.ErrorRecursos:
                raise
            except geo.ErrorGeometria as e:        # B-2590: el mensaje es del Vaciado, no de Cortar
                raise geo.ErrorGeometria(ti and _demasiado_grueso(forma, ti, hueco=True)
                                         or "No sale: vaciá antes de los detalles.") from e
            if _ahuecado(forma, resultado, te, True):
                if u != union:
                    _avisar_cambio(avisos)
                break
        if not te and geo.es_forma_libre(forma) and not _ahuecado(forma, resultado, te, True):
            if (tramos := _hueco_por_tramos(forma, ti)) is not None:
                resultado = tramos
                _avisar_cambio(avisos)
    resultado = _validar(resultado, "Vaciado")
    _exigir_pared_sin_cruces(forma, resultado, avisos)
    return resultado


def _sanear_tolerancia(cascara, espesor):
    """B-2085: con la unión afilada sobre una Solevación «Suave» de peso alto el kernel deja un vértice con más tolerancia
    que la pared (0,51 mm en una de 0,5): se cruza solo, la malla sale mal y hacia ambos lados la pieza se parte en 2. La
    geometría está bien: se acota en una copia; si así queda inválida, sigue como estaba."""
    if all(BRep_Tool.Tolerance_s(TopoDS.Vertex(v)) <= espesor / 2 for v in _unicos(cascara, TopAbs_VERTEX)):
        return cascara
    copia = BRepBuilderAPI_Copy(cascara).Shape()
    ShapeFix_ShapeTolerance().LimitTolerance(copia, 1e-7, 1e-3)
    return copia if geo.es_valida(copia) else cascara


def _triangulos_caras(caras):
    """Triángulos de copias: la revisión no deja teselado en las caras vivas del documento."""
    if not caras:
        return np.empty((0, 3, 3))
    copia = BRepBuilderAPI_Copy(geo.compuesto(caras)).Shape()
    tri = [t for _, t in geo.teselar_por_cara(copia, deflexion=0.05, angular=0.3, rehacer=True) if len(t)]
    return np.concatenate(tri) if tri else np.empty((0, 3, 3))


def _cruces_triangulacion(origen, destino=None):
    """Cruces interiores a las aristas de `origen` contra otra malla (o contra sí misma), con el BVH de rayos.
    Los contactos en extremos no cuentan: son las aristas compartidas por caras vecinas de una pared sana."""
    from . import revision          # local: revision carga medio núcleo
    propia = destino is None
    if propia:
        destino = origen
    if not len(origen) or not len(destino):
        return 0
    o = np.stack([origen[:, 0], origen[:, 1], origen[:, 2]], axis=1).reshape(-1, 3)
    d = np.stack([origen[:, 1] - origen[:, 0], origen[:, 2] - origen[:, 1],
                  origen[:, 0] - origen[:, 2]], axis=1).reshape(-1, 3)
    duenio = np.repeat(np.arange(len(origen)), 3)
    largo = np.linalg.norm(d, axis=1)
    validas = largo > 1e-12
    o, d, duenio, largo = o[validas], d[validas], duenio[validas], largo[validas]
    t, idx = revision.primer_choque(o, d / largo[:, None], destino, 1e-7)
    fraccion = t / largo
    hit = (fraccion > 1e-6) & (fraccion < 1 - 1e-6) & (idx >= 0)
    if propia:
        hit &= idx != duenio
    # B-1121: una arista que termina en un vértice del triángulo tocado sólo lo toca ahí; en triángulos casi coplanares
    # el redondeo corre ese punto hacia adentro de la arista (en Linux, 0,00008 mm) y contaba un cruce que no existe.
    k = np.flatnonzero(hit)
    tocados = destino[idx[k]]
    for punta in (o[k], o[k] + d[k]):
        hit[k[(np.linalg.norm(tocados - punta[:, None], axis=2) <= 1e-6).any(axis=1)]] = False
    return int(np.count_nonzero(hit))


def _cruces_pared_malla(forma, resultado, sin_bvh=False):
    """Cruces de las caras nuevas entre sí y contra las conservadas; los cruces viejos no bloquean el vaciado.
    `sin_bvh`: con NumPy (B-1046: solo para confirmar un positivo del BOP en una forma libre)."""
    from .. import nativo
    if not sin_bvh and not hasattr(nativo.disponible(), "Bvh"):
        raise RuntimeError("BVH nativo no disponible")     # NumPy tarda 27 s en la tina: mejor el BOP seguro anterior
    previas = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(forma, TopAbs_FACE, previas)
    nuevas = [c for c in geo.caras(resultado) if not previas.Contains(c)]
    if not nuevas:
        return 0
    viejas = [c for c in geo.caras(resultado) if previas.Contains(c)]
    tn = _triangulos_caras(nuevas)
    n = _cruces_triangulacion(tn)
    if viejas:
        tv = _triangulos_caras(viejas)
        n += _cruces_triangulacion(tn, tv) + _cruces_triangulacion(tv, tn)
    return n


def _exigir_pared_sin_cruces(forma, resultado, avisos=None):
    """B-376: un espesor que no cabe puede devolver un sólido válido con la pared cruzada: es un error, no un cuerpo roto.
    B-855: la tina lisa tardaba 14–20 s con BOPAlgo sobre todo el sólido. La malla de las caras nuevas y su BVH tardan
    ~1,1 s y detectan cruces reales. Las analíticas limpias también pasan por BOP (cubre solapes coplanares). B-860:
    un positivo de malla en una forma libre es ambiguo (puede ser teselado espurio) y lo decide el BOP; si el análisis
    de respaldo no llega, no se rechaza."""
    from . import revision          # local: revision carga medio núcleo
    try:
        n = _cruces_pared_malla(forma, resultado)
    except Exception:  # noqa: BLE001 — una cara sin malla conserva la revisión exacta anterior
        pass
    else:
        libre = geo.es_forma_libre(resultado)
        if n and not libre:
            raise geo.ErrorGeometria(f"Vaciado: el espesor no cabe ({n} cruces).")
        if libre and not n:
            return
    n, _, completo = revision._autointersecciones_seguras(resultado, 1, 5.0)
    if not completo:
        if avisos is not None:
            avisos.append("Vaciado: no se revisaron los cruces.")
        return
    if n:
        antes, _, completo = revision._autointersecciones_seguras(forma, 1, 5.0)
        if not completo:
            if avisos is not None:
                avisos.append("Vaciado: no se revisaron los cruces.")
            return
        n = max(0, n - (antes or 0))
    if n and geo.es_forma_libre(resultado):
        # B-1046: sin BVH nativo el BOP marca un cruce falso en la solevación ancha; la malla con NumPy lo descarta (~2 s). shortcut: en una tina gruesa tarda ~27 s, solo cuando el BOP ya marcó un cruce.
        try:
            if _cruces_pared_malla(forma, resultado, sin_bvh=True) == 0:
                return
        except Exception:  # noqa: BLE001 — sin malla, queda el veredicto del BOP
            pass
    if n:
        raise geo.ErrorGeometria(f"Vaciado: el espesor no cabe ({n} cruces).")


# ---------------------------------------------------------------- desmoldeo
def _inclinacion(cara, direc):
    """Ángulo (grados) que la cara ya tiene respecto de la dirección de extracción: positivo = el cuerpo se angosta hacia
    ella (el sentido del ángulo del desmoldeo). Solo caras planas o cilíndricas con el eje paralelo a la dirección."""
    tipo = BRepAdaptor_Surface(cara).GetType()
    if tipo == GeomAbs_Cylinder:
        a = BRepAdaptor_Surface(cara).Cylinder().Axis().Direction()
        if abs(abs(np.dot([a.X(), a.Y(), a.Z()], direc)) - 1) > 1e-6:
            raise geo.ErrorGeometria("Cilindro inclinado: usá el modo absoluto.")
        return 0.0
    if tipo != GeomAbs_Plane:
        raise geo.ErrorGeometria("⚠ Modo relativo: solo planas o cilíndricas")
    _, n = _punto_normal(cara)
    return math.degrees(math.asin(max(-1.0, min(1.0, float(np.dot(n, direc))))))


def plano_de_particion(arista, direccion):
    """Plano de una línea de partición dada por una curva (Draft › Parting Line): el plano que contiene una curva plana;
    una recta solo define un plano si es perpendicular a la dirección de extracción (el plano pasa por ella)."""
    c = BRepAdaptor_Curve(arista)
    t0, t1 = c.FirstParameter(), c.LastParameter()
    pts = np.array([[p.X(), p.Y(), p.Z()] for p in (c.Value(t0 + (t1 - t0) * i / 24) for i in range(25))])
    centro = pts.mean(axis=0)
    s, vt = np.linalg.svd(pts - centro)[1:]
    if s[0] < 1e-9:
        raise geo.ErrorGeometria("⚠ La línea de partición no tiene largo")
    if s[2] <= 1e-6 * s[0] and s[1] > 1e-6 * s[0]:
        normal = vt[2]
    elif s[1] <= 1e-6 * s[0]:
        d = np.asarray(direccion, float) / np.linalg.norm(direccion)
        if abs(float(vt[0] @ d)) > 1e-6:
            raise geo.ErrorGeometria("Línea de partición: no es perpendicular.")
        normal = d
    else:
        raise geo.ErrorGeometria("La línea de partición debe ser plana.")
    return geo.Plano.desde_marco(centro, normal, (1.0, 0.0, 0.0))


def desmoldeo(forma, caras, direccion_extraccion, angulo, plano_neutro, *, lados="uno", angulo2=None, modo_angulo="absoluto",
              cadena_tangente=True):
    """Desmoldeo (Draft, tipo Fixed Plane): inclina las caras `angulo` grados alrededor de su
    intersección con `plano_neutro`. Ángulo positivo = el cuerpo se angosta hacia la dirección de
    extracción (se quita material del lado al que apunta). lados: "uno" | "dos" (angulo2 del otro
    lado) | "simetrico". En "dos"/"simetrico" las caras se parten primero por el plano neutro.
    modo_angulo (Angle Mode): "absoluto" = el ángulo se mide desde la dirección de extracción, haya o no desmoldeo en la
    cara; "relativo" = se suma al que la cara ya tiene. `cadena_tangente` (Tangent Chain): OpenCascade inclina también las
    caras tangentes a las elegidas; sin ella inclina solo las elegidas (falla si una tangente no puede quedar como está)."""
    if modo_angulo not in ("absoluto", "relativo"):
        raise geo.ErrorGeometria(f"Modo de ángulo desconocido: {modo_angulo}")
    if lados not in ("uno", "dos", "simetrico"):
        raise geo.ErrorGeometria(f"Opción de lados desconocida: {lados}")
    if not caras:
        raise geo.ErrorGeometria("Elegí las caras a desmoldear.")
    d = np.asarray(direccion_extraccion, float)
    if np.linalg.norm(d) < 1e-12:
        raise geo.ErrorGeometria("La dirección de extracción no puede ser nula.")
    d = d / np.linalg.norm(d)
    a1 = float(angulo)
    a2 = a1 if lados == "simetrico" else (float(angulo2) if angulo2 is not None else None)
    if lados == "dos" and a2 is None:
        raise geo.ErrorGeometria("⚠ Dos lados: falta el segundo ángulo")
    pln = gp_Pln(gp_Pnt(*map(float, plano_neutro.origen)), gp_Dir(*map(float, plano_neutro.normal)))
    if lados == "uno":
        objetivo, trabajo = forma, [(c, d, a1) for c in caras]
    else:
        objetivo = dividir_cara(forma, caras, plano_neutro)
        piezas = []
        for c in caras:
            for f in geo.caras(objetivo):
                if _cara_dentro_de(f, c) and not _contiene(piezas, f):
                    piezas.append(f)
        trabajo = []
        for f in piezas:
            s = float((np.array(geo.centro_masa(f, True)) - plano_neutro.origen) @ d)
            trabajo.append((f, d, a1) if s >= 0 else (f, -d, a2))
    da = BRepOffsetAPI_DraftAngle(objetivo)
    hechas = 0
    for cara, direc, ang in trabajo:
        if modo_angulo == "relativo":
            ang += _inclinacion(cara, direc)
            if abs(ang) >= 90:
                raise geo.ErrorGeometria("⚠ El desmoldeo llega a 90 grados o más")
        if abs(ang) < 1e-12:
            continue
        da.Add(cara, gp_Dir(*direc), math.radians(ang), pln, cadena_tangente)
        hechas += 1
        if not da.AddDone():
            raise geo.ErrorGeometria("⚠ Una cara no admite desmoldeo")
    if not hechas:
        raise geo.ErrorGeometria("⚠ El ángulo de desmoldeo no puede ser cero")
    try:
        da.Build()
    except Exception:  # noqa: BLE001
        pass
    if not da.IsDone():
        raise geo.ErrorGeometria("⚠ El desmoldeo falló: probá menos ángulo")
    return _validar(da.Shape(), "Desmoldeo")


def _cara_dentro_de(pieza, cara):
    """¿La pieza (resultado de partir) proviene de `cara`? Misma superficie y su centro sobre la cara."""
    if pieza.IsSame(cara):
        return True
    p, _ = _punto_normal(pieza)
    return geo.se_tocan(BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex(), cara, 1e-5)


# ---------------------------------------------------------------- escala y transformaciones
def escalar(forma, punto, factor=None, factores=None):
    """Escala (Scale) desde `punto`: uniforme (`factor`) o no uniforme (`factores` = (sx, sy, sz))."""
    if (factor is None) == (factores is None):
        raise geo.ErrorGeometria("⚠ Usá un factor o tres factores, no ambos")
    p = np.asarray(punto, float)
    if factor is not None:
        if factor <= 0:
            raise geo.ErrorGeometria("El factor de escala debe ser positivo.")
        t = gp_Trsf()
        t.SetScale(gp_Pnt(*p), float(factor))
        return BRepBuilderAPI_Transform(forma, t, True).Shape()
    s = np.asarray(factores, float)
    if s.shape != (3,) or np.any(s <= 0):
        raise geo.ErrorGeometria("⚠ Los tres factores de escala: positivos")
    m = np.eye(4)
    m[:3, :3] = np.diag(s)
    m[:3, 3] = p - s * p
    return transformar(forma, m)


def matriz_traslacion(v):
    m = np.eye(4)
    m[:3, 3] = np.asarray(v, float)
    return m


def matriz_rotacion(punto, eje, angulo):
    """Rotación de `angulo` grados alrededor del eje (punto, dirección), regla de la mano derecha."""
    k = np.asarray(eje, float)
    if np.linalg.norm(k) < 1e-12:
        raise geo.ErrorGeometria("El eje de rotación no puede ser nulo.")
    k = k / np.linalg.norm(k)
    a = math.radians(float(angulo))
    kx = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    r = np.eye(3) + math.sin(a) * kx + (1 - math.cos(a)) * kx @ kx
    p = np.asarray(punto, float)
    m = np.eye(4)
    m[:3, :3] = r
    m[:3, 3] = p - r @ p
    return m


def matriz_desde_puntos(p_origen, p_destino):
    """Point to Point de Move/Copy: traslación que lleva p_origen a p_destino."""
    return matriz_traslacion(np.asarray(p_destino, float) - np.asarray(p_origen, float))


def transformar(forma, matriz4x4):
    """Move/Copy con una matriz 4x4 (filas: [R | t]). Rígida o con escala uniforme → gp_Trsf (exacto);
    con escala no uniforme o corte → gp_GTrsf (convierte la geometría a B-spline)."""
    m = np.asarray(matriz4x4, float)
    if m.shape != (4, 4) or not np.allclose(m[3], (0, 0, 0, 1)):
        raise geo.ErrorGeometria("⚠ La matriz debe ser de 4x4 afín")
    r, t = m[:3, :3], m[:3, 3]
    det = float(np.linalg.det(r))
    if abs(det) < 1e-12:
        raise geo.ErrorGeometria("La matriz de transformación es singular.")
    s = math.copysign(abs(det) ** (1 / 3), det)       # escala con signo: un espejo es escala −1 · giro
    rot = r / s
    if np.allclose(rot.T @ rot, np.eye(3), atol=1e-9):
        tr = gp_Trsf()
        tr.SetValues(*rot[0], 0.0, *rot[1], 0.0, *rot[2], 0.0)
        if abs(s - 1) > 1e-12:
            esc = gp_Trsf()
            esc.SetScaleFactor(s)
            tr = esc.Multiplied(tr)
        mov = gp_Trsf()
        mov.SetTranslation(gp_Vec(*t))
        return BRepBuilderAPI_Transform(forma, mov.Multiplied(tr), True).Shape()
    gt = gp_GTrsf()
    gt.SetVectorialPart(gp_Mat(*r[0], *r[1], *r[2]))
    gt.SetTranslationPart(gp_XYZ(*t))
    return BRepBuilderAPI_GTransform(forma, gt, True).Shape()


def _rotacion_entre(a, b):
    """Matriz 3x3 de giro mínimo que lleva el vector unitario a sobre b."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    eje = np.cross(a, b)
    s, c = np.linalg.norm(eje), float(a @ b)
    if s < 1e-12:
        if c > 0:
            return np.eye(3)
        perp = np.cross(a, (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0))
        return matriz_rotacion((0, 0, 0), perp, 180.0)[:3, :3]
    return matriz_rotacion((0, 0, 0), eje, math.degrees(math.atan2(s, c)))[:3, :3]


def _datos_alineacion(ref):
    tipo = ref.get("tipo")
    if tipo == "punto":
        return tipo, np.asarray(ref["punto"], float), None
    if tipo == "plano":
        if "plano" in ref:
            return tipo, np.asarray(ref["plano"].origen, float), np.asarray(ref["plano"].normal, float)
        return tipo, np.asarray(ref["origen"], float), np.asarray(ref["normal"], float)
    if tipo == "eje":
        return tipo, np.asarray(ref["punto"], float), np.asarray(ref["direccion"], float)
    raise geo.ErrorGeometria(f"Referencia de alineación desconocida: {tipo}")


def alinear(forma, origen, destino, *, voltear=False, angulo=0.0, centrar=True):
    """Align: devuelve (forma alineada o None si forma es None, matriz 4x4) que lleva origen sobre destino.

    origen/destino: {"tipo": "punto", "punto"} | {"tipo": "plano", "origen", "normal"} (o "plano": geo.Plano)
    | {"tipo": "eje", "punto", "direccion"}. Plano sobre plano queda ENFRENTADO (normales opuestas, como
    al apoyar una cara contra otra en Fusion); eje sobre eje queda con la misma dirección. Entre plano
    y eje, la normal del plano hace de eje. `voltear` invierte el resultado 180° (Flip).
    `angulo` (grados; Fusion: botón Angle, de a 90°) gira el resultado
    alrededor de la normal o del eje del destino. Un punto puede ir a cualquier destino (se usa su punto/origen).
    Con `centrar=False` y plano sobre plano solo se arrima (P-709): la pieza gira en su lugar y se corre por la normal
    del destino hasta tocarlo, sin centrarse sobre él.
    """
    t_o, p_o, d_o = _datos_alineacion(origen)
    t_d, p_d, d_d = _datos_alineacion(destino)
    r = np.eye(3)
    if t_o != "punto":
        if t_d == "punto":
            raise geo.ErrorGeometria("⚠ Un plano o un eje no se alinea con un punto")
        objetivo = -d_d if t_o == t_d == "plano" else d_d
        r = _rotacion_entre(d_o, -objetivo if voltear else objetivo)
    m = np.eye(4)
    m[:3, :3] = r
    m[:3, 3] = p_d - r @ p_o
    if not centrar and t_o == t_d == "plano":
        m[:3, 3] = p_o - r @ p_o + d_d * float((p_d - p_o) @ d_d)
        p_d = p_o + d_d * float((p_d - p_o) @ d_d)      # el giro extra, en el lugar de la pieza
    if angulo % 360.0:
        if d_d is None:
            raise geo.ErrorGeometria("⚠ El giro necesita un destino plano o eje")
        m = matriz_rotacion(p_d, d_d, angulo) @ m
    return (transformar(forma, m) if forma is not None else None), m


# ---------------------------------------------------------------- desfase y reemplazo de caras
def _cara_dada_vuelta(mo, forma, caras, resultado, dist):
    """True si el kernel desfasó una cara curva más que su radio y la «dio vuelta» por el eje: la cara nueva no queda
    a `dist` de la original (un cilindro de radio 10 achicado 12 mm salía de radio 2; un agujero de radio 5 llenado
    14,9 mm salía MÁS GRANDE, de radio 9,9) o el volumen cambia al revés de lo pedido (positivo agrega material)."""
    from . import referencias as refs
    if geo.solidos(forma):          # en una superficie abierta el «volumen» no dice nada
        antes, despues = geo.volumen_exacto(forma), geo.volumen_exacto(resultado)
        # B-507: una esfera achicada justo su radio queda en un punto (volumen 0) que OCC da por válido
        if despues < 1e-9 or (dist > 0 and despues < antes) or (dist < 0 and despues > antes):
            return True
    for cara in caras:
        for nueva in geo.lista_occ(mo.Generated(cara)):
            # B-356: desde un punto de adentro de la cara nueva hasta la superficie original. La distancia mínima entre
            # las dos caras recortadas daba menos en el borde de una cara en onda (0,38 con 0,5 mm) y la rechazaba.
            # En una cara libre el kernel aproxima el desfase (onda de 2 mm con −0,5: 0,483): 5 %; las analíticas son exactas.
            p, _n = _punto_normal(TopoDS.Face(nueva))
            proy = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), BRep_Tool.Surface_s(cara))
            tolerancia = 5e-2 if refs.cara_libre(cara) else 1e-3
            if proy.NbPoints() and abs(proy.LowerDistance() - abs(dist)) > tolerancia * abs(dist) + 1e-6:
                return True
    return False


def _desfase_kernel(forma, caras, dist):
    """(resultado, dada_vuelta) del offset de OCC sobre `caras`, o (None, False) si el kernel no pudo."""
    try:
        mo = BRepOffset_MakeOffset()
        mo.Initialize(forma, 0.0, TOL, BRepOffset_Skin, False, False, GeomAbs_Intersection, False, False)
        for c in caras:
            mo.SetOffsetOnFace(c, dist)
        mo.MakeOffsetShape()
        if not (mo.IsDone() and not mo.Shape().IsNull() and geo.es_valida(mo.Shape())
                and not geo.esta_vacia(mo.Shape())):
            return None, False
        resultado = mo.Shape()
        if resultado.ShapeType() == TopAbs_SHELL:       # con un agujero ciego el kernel devuelve la cáscara sola
            resultado = BRepBuilderAPI_MakeSolid(TopoDS.Shell(resultado)).Solid()
        # B-334: con hoyuelos en la cara (un patrón de esferas) el kernel la mueve y los deja atrás, sueltos: una cáscara
        # abierta que salía ok. Se descarta y sigue la extrusión de las planas (o el error de las curvas)
        if geo.solidos(forma) and (not geo.solidos(resultado)
                                   or geo._aristas_defectuosas(resultado)[0] > geo._aristas_defectuosas(forma)[0]):
            return None, False
        return resultado, _cara_dada_vuelta(mo, forma, caras, resultado, dist)
    except Exception:  # noqa: BLE001 — quien llama prueba otra alternativa
        return None, False


def _es_filete(cara, n=400, minimo=1.5):
    """True si la cara es de forma libre y da más de `minimo` vueltas netas por su iso más enroscada: el filete de una rosca
    modelada (M8 de 20 mm: 16 vueltas; M28 de 3 mm: 1,8). Una solevación da menos de 1. B-356: el giro va con signo
    (alrededor de la binormal media), así una onda, que dobla para un lado y para el otro, no suma vueltas."""
    from OCP.GeomAbs import GeomAbs_SurfaceOfExtrusion
    from . import referencias as refs
    sup = BRepAdaptor_Surface(cara)
    # B-963/B-973: una extrusión recta (letras, logos) no es una hélice; muestrearla costaba 1,4 s
    if not refs.cara_libre(cara) or sup.GetType() == GeomAbs_SurfaceOfExtrusion:
        return False
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    vueltas = 0.0
    for pts in ([sup.Value((u0 + u1) / 2, t) for t in np.linspace(v0, v1, n)],
                [sup.Value(t, (v0 + v1) / 2) for t in np.linspace(u0, u1, n)]):
        d = np.diff([p.Coord() for p in pts], axis=0)
        d = d[np.linalg.norm(d, axis=1) > 1e-12]
        d /= np.linalg.norm(d, axis=1)[:, None]
        giros = np.cross(d[:-1], d[1:])
        eje = giros.sum(0)
        if np.linalg.norm(eje) < 1e-12:
            continue
        neto = np.arctan2(giros @ (eje / np.linalg.norm(eje)), (d[1:] * d[:-1]).sum(1)).sum()
        vueltas = max(vueltas, abs(neto) / (2 * math.pi))
    return vueltas > minimo


def _consumido(bisel, cara, dist):
    """True si todo el `bisel` queda a no más de |dist| de la superficie de `cara`: el desfase lo traga entero. Un cono
    más ancho (una pieza cónica de verdad, un avellanado grande) no se quita."""
    sup = BRep_Tool.Surface_s(cara)
    for v in geo._explorar(bisel, TopAbs_VERTEX):
        proy = GeomAPI_ProjectPointOnSurf(BRep_Tool.Pnt_s(TopoDS.Vertex(v)), sup)
        if proy.NbPoints() == 0 or proy.LowerDistance() > abs(dist) + TOL:
            return False
    return True


def _sin_biseles_vecinos(forma, caras, dist):
    """B-310: un chaflán pegado a las caras que el desfase consume entero (un cilindro achicado más que el chaflán de su
    borde) deja al kernel sin dónde apoyar la cara movida. Fusion lo resuelve extendiendo las vecinas: acá se quita el
    chaflán (defeaturing) para reintentar. Un empalme tangente no llega acá: va en la cadena tangente y se desfasa con la
    cara. (forma sin biseles, caras a desfasar en ella) o (None, None)."""
    mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    biseles = []
    for c in caras:
        for arista in geo._explorar(c, TopAbs_EDGE):
            for v in _padres(mapa, arista):
                if (not _contiene(caras, v) and not _contiene(biseles, v)
                        and BRepAdaptor_Surface(TopoDS.Face(v)).GetType() == GeomAbs_Cone
                        and _consumido(TopoDS.Face(v), c, dist)):
                    biseles.append(v)
    if not biseles:
        return None, None
    df = BRepAlgoAPI_Defeaturing()
    df.SetShape(forma)
    for b in biseles:
        df.AddFaceToRemove(b)
    df.SetRunParallel(False)
    df.Build()
    if not df.IsDone() or not all(df.IsDeleted(b) for b in biseles) or any(df.IsDeleted(c) for c in caras):
        return None, None
    nuevas = []
    for c in caras:
        nuevas += [TopoDS.Face(x) for x in geo.lista_occ(df.Modified(c))] or [c]
    return df.Shape(), nuevas


def _partir_cerradas(forma, caras):
    """B-985: el offset de OCC no sale con una cara cerrada (un cilindro entero, con su costura) recortada por otra
    forma (la ranura de un perno); partida en dos por la costura, sí (~15 ms). (forma partida, caras a desfasar en
    ella) o (None, None) si ninguna de las `caras` es cerrada."""
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideClosed
    if not any(BRep_Tool.IsClosed_s(TopoDS.Edge(e), c) for c in caras for e in _unicos(c, TopAbs_EDGE)):
        return None, None
    division = ShapeUpgrade_ShapeDivideClosed(forma)
    division.SetNbSplitPoints(1)
    division.Perform()
    contexto = division.GetContext()
    return division.Result(), [x for c in caras for x in geo.caras(contexto.Value(c))]


def _juntar_curvas(forma):
    """Une otra vez las mitades que dejó `_partir_cerradas` (Fusion deja un solo cilindro); entre caras planas no se
    junta nada."""
    u = ShapeUpgrade_UnifySameDomain(forma, True, True, False)
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    for e in _aristas(forma):
        if any(_plano_de_cara(TopoDS.Face(f)) is not None for f in _padres(arista_caras, e)):
            u.KeepShape(e)
    u.Build()
    return u.Shape()


def _empalmes_del_borde(forma, caras):
    """B-434: si todas las `caras` son planas con la misma normal n y sus vecinas tangentes curvas (los empalmes del
    borde) terminan solo en paredes perpendiculares a n, devuelve (n, empalmes); si no, (None, []). Fusion traslada esos
    empalmes con la cara: conservan el radio y la pared se estira (la caja no crece de costado)."""
    planos = [_plano_de_cara(c) for c in caras]
    if any(p is None for p in planos) or any(float(p.normal @ planos[0].normal) < 1 - 1e-9 for p in planos):
        return None, []
    n = planos[0].normal
    analisis = _analisis(forma, 1.0)
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    empalmes, pendientes, hay_pared = [], list(caras), False
    while pendientes:
        f = pendientes.pop()
        curva = _plano_de_cara(f) is None
        for otra in _vecinas_tangentes(analisis, arista_caras, f):
            plano = _plano_de_cara(otra)
            if plano is None:
                if not _contiene(empalmes, otra):
                    empalmes.append(otra)
                    pendientes.append(otra)
            elif curva and not _contiene(caras, otra):
                if abs(float(plano.normal @ n)) > 1e-6:     # p. ej. el otro lado de una ranura: se desfasa todo junto
                    return None, []
                hay_pared = True
    return (n, empalmes) if hay_pared and not any(map(_es_filete, empalmes)) else (None, [])


def _trasladar_caras(forma, caras, n, dist):
    """Mueve `caras` dist·n sumando (o restando) el prisma que barre cada una: las paredes paralelas a n se estiran."""
    prismas = [BRepPrimAPI_MakePrism(c, gp_Vec(*(n * dist))).Shape() for c in caras]
    prismas = [p for p in prismas if abs(geo.volumen(p)) > 1e-9]     # B-450: una pared paralela a n no barre volumen
    resultado = geo.unir_todos([forma] + prismas) if dist > 0 else forma
    for prisma in prismas if dist < 0 else ():
        resultado = geo.booleano(resultado, prisma, "cortar")
    if geo.esta_vacia(resultado) or not geo.solidos(resultado):
        raise geo.ErrorGeometria("⚠ Desfase: la cara atraviesa todo el cuerpo")
    return _validar(_unificar(resultado), "Desfase de caras")


def _booleana_pegada(forma, prisma, operacion, pegar=True):
    """B-503: la banda del desfase toca el cuerpo solo en caras que coinciden (la pared de la letra, la tapa): pegada
    (GlueShift) la unión del texto entero baja de 3,2 a 1,2 s, con la misma verificación de toda booleana. Si no sale
    creíble, la booleana de siempre (sin reintentos pegados: costaban hasta 6 s más). pegar=False: la banda arista por
    arista. B-986: el extremo de una cadena que llega a una pared fija casi a 90° cae a ~5e-7 mm de ella y, sin
    tolerancia difusa (la de `_sin_booleana`), quedaba una aleta de espesor cero."""
    try:
        if geo._tiene_cara_desfasada(forma):     # B-2402: la contraprueba la hace `booleano`
            raise geo.ErrorGeometria("caras desfasadas")
        r, intactas = geo._booleana(forma, prisma, operacion, pegar=pegar, fuzzy=1e-5, con_historial=True)
        if geo._problema_booleana(forma, prisma, operacion, r, geo._volumenes_entrada(forma, prisma), intactas) is None:
            return r
    except Exception:  # noqa: BLE001 — una vía rápida: la booleana de siempre decide
        pass
    return geo.booleano(forma, prisma, operacion)


def _extremos_cadena(alambre):
    """Los dos puntos libres (inicio, fin) de un alambre abierto."""
    from OCP.BRepTools import BRepTools_WireExplorer

    ex = BRepTools_WireExplorer(alambre)
    primera = ultima = ex.Current()
    while ex.More():
        ultima = ex.Current()
        ex.Next()
    return (BRep_Tool.Pnt_s(TopExp.FirstVertex_s(primera, True)),
            BRep_Tool.Pnt_s(TopExp.LastVertex_s(ultima, True)))


def _unir_tramos_del_offset(alambre, offset, d):
    """B-857: `SetApprox` del offset deja cada curva desfasada como CADENA de arcos (el logo de 11 caras B-spline
    sale con 138–175 y el Desfase siguiente no reconoce la cadena y cae al kernel). Une los arcos de cada curva
    original en UNA B-spline: concatenación exacta por tramo (CompCurveToBSplineCurve) y reajuste polinómico a
    1e-7 — la racional integra mal el volumen con el Gauss fijo de `volumen_exacto`. None si algo no cierra:
    el alambre original decide (regla de vía rápida)."""
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.Geom import Geom_TrimmedCurve
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
    from OCP.GeomAbs import GeomAbs_C0
    from OCP.GeomConvert import GeomConvert_ApproxCurve, GeomConvert_CompCurveToBSplineCurve
    from OCP.TopAbs import TopAbs_REVERSED

    def curva_de(arista):
        cur = BRepAdaptor_Curve(arista)
        return BRep_Tool.Curve_s(arista, float(cur.FirstParameter()), float(cur.LastParameter()))

    try:
        aristas = []
        ex = BRepTools_WireExplorer(TopoDS.Wire(offset))
        while ex.More():
            aristas.append(TopoDS.Edge(ex.Current()))
            ex.Next()
        if len(aristas) < 3:
            return None
        # cada arco del offset pertenece a la curva original más cercana: los tramos son sus ráfagas
        curvas = [curva_de(TopoDS.Edge(a)) for a in _unicos(alambre, TopAbs_EDGE)]
        padres = []
        for a in aristas:
            cur = BRepAdaptor_Curve(a)
            p = cur.Value((cur.FirstParameter() + cur.LastParameter()) / 2)
            mejor, distancia = None, 1e9
            for i, curva in enumerate(curvas):
                proy = GeomAPI_ProjectPointOnCurve(p, curva)
                if proy.NbPoints() and proy.LowerDistance() < distancia:
                    mejor, distancia = i, proy.LowerDistance()
            if mejor is None or distancia > abs(d) + 1e-3:
                return None            # no es el offset de estas curvas
            padres.append(mejor)
        tramos, actual = [], [0]
        for k in range(1, len(aristas)):
            if padres[k] == padres[actual[-1]]:
                actual.append(k)
            else:
                tramos.append(actual)
                actual = [k]
        tramos.append(actual)
        if max(map(len, tramos)) < 2:
            return None
        unidas = []
        for t in tramos:
            if len(t) == 1:             # esquina o tapa redonda: queda como está
                unidas.append(aristas[t[0]])
                continue
            cc = GeomConvert_CompCurveToBSplineCurve()
            for k in t:
                cur = BRepAdaptor_Curve(aristas[k])
                u0, u1 = sorted((cur.FirstParameter(), cur.LastParameter()))
                tramo = Geom_TrimmedCurve(curva_de(aristas[k]), u0, u1)
                if aristas[k].Orientation() == TopAbs_REVERSED:
                    tramo = tramo.Reversed()
                if not cc.Add(tramo, 1e-6):
                    return None
            ajuste = GeomConvert_ApproxCurve(cc.BSplineCurve(), 1e-7, GeomAbs_C0, 400, 3)
            if not ajuste.IsDone():
                return None
            unica = ajuste.Curve()
            v0 = TopExp.FirstVertex_s(aristas[t[0]], True)
            v1 = TopExp.LastVertex_s(aristas[t[-1]], True)
            unica.SetPole(1, BRep_Tool.Pnt_s(v0))          # los extremos, clavados al vértice del tramo
            unica.SetPole(unica.NbPoles(), BRep_Tool.Pnt_s(v1))
            if max(unica.Value(unica.FirstParameter()).Distance(BRep_Tool.Pnt_s(v0)),
                   unica.Value(unica.LastParameter()).Distance(BRep_Tool.Pnt_s(v1))) > 1e-6:
                return None
            unidas.append(BRepBuilderAPI_MakeEdge(unica, v0, v1).Edge())
        unido = BRepBuilderAPI_MakeWire()
        unido.Add(_lista_occ(unidas))
        if not unido.IsDone():
            return None
        return unido.Wire()
    except Exception:  # noqa: BLE001 — una vía rápida: el alambre original decide
        return None


def _bandas_de_cadena_abierta(alambre, caras, dist, esquinas, *, aproximar, revisar=True):
    """Caras de la banda entre una cadena plana abierta y su desfase; None si OCC no la calcula."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffset
    from OCP.BRepTools import BRepTools_WireExplorer
    from OCP.GeomAbs import GeomAbs_Arc, GeomAbs_Intersection
    from OCP.TopAbs import TopAbs_REVERSED, TopAbs_WIRE

    extremos = _extremos_cadena
    try:
        ex = BRepTools_WireExplorer(alambre)
        primera = ex.Current()
        cara = next(c for c in caras if _contiene(_unicos(c, TopAbs_EDGE), primera))
        curva = BRepAdaptor_Curve(TopoDS.Edge(primera))
        t = curva.LastParameter() if primera.Orientation() == TopAbs_REVERSED else curva.FirstParameter()
        saliente = _normal_en_arista(TopoDS.Edge(primera), cara, t)
        p0, p1 = extremos(alambre)
        for d in (dist, -dist):
            mk = BRepOffsetAPI_MakeOffset(alambre, GeomAbs_Arc if esquinas == "redondas" else GeomAbs_Intersection,
                                          True)
            if aproximar:
                mk.SetApprox(True)
            mk.Perform(float(d))
            if not mk.IsDone() or mk.Shape().IsNull():
                continue
            nuevas = list(geo._explorar(mk.Shape(), TopAbs_WIRE))
            if not nuevas:
                continue
            q0, q1 = extremos(TopoDS.Wire(nuevas[0]))
            al_reves = np.linalg.norm(_np(q1) - _np(p0)) < np.linalg.norm(_np(q0) - _np(p0))
            if al_reves:                    # al cambiar de lado, OCC también puede invertir el recorrido
                q0, q1 = q1, q0
            if float((_np(q0) - _np(p0)) @ saliente) * dist < -1e-12:
                continue                    # la banda quedó del lado contrario al pedido: probar el otro signo
            bandas = []
            for w in nuevas:
                nuevo = TopoDS.Wire(w)
                if nuevo.Closed():
                    return None
                unido = _unir_tramos_del_offset(alambre, nuevo, d)     # B-857: una cara por curva desfasada
                if unido is not None:
                    nuevo = unido
                q0, q1 = extremos(nuevo)
                if al_reves:
                    q0, q1 = q1, q0
                aristas = list(geo._explorar(alambre, TopAbs_EDGE)) + list(geo._explorar(nuevo, TopAbs_EDGE))
                for a, b in ((p0, q0), (p1, q1)):
                    if np.linalg.norm(_np(a) - _np(b)) > 1e-7:
                        aristas.append(BRepBuilderAPI_MakeEdge(a, b).Edge())
                cerrado = BRepBuilderAPI_MakeWire()
                cerrado.Add(_lista_occ(aristas))
                if not cerrado.IsDone() or not cerrado.Wire().Closed():
                    return None
                banda = BRepBuilderAPI_MakeFace(cerrado.Wire(), True).Face()
                if (revisar and not geo.es_valida(banda)) or geo.area(banda) < 1e-9:
                    return None
                bandas.append(banda)
            return bandas or None
        return None
    except Exception:  # noqa: BLE001 — una vía rápida: el camino de siempre decide
        return None


def _partes_por_arista(alambre, caras, dist, eje):
    """B-503/B-963: la banda de una cadena abierta, arista por arista (sin unir). Cada arista sola se desfasa en 1 ms;
    una recta (OCC no deduce su plano) y una curva más cerrada que |dist| (no tiene desfase) toman su franja del lado
    pedido. En cada esquina convexa, la cuña entre los dos desfases prolongados: esquina viva como Fusion. Unidas, son
    lo que queda a ≤ |dist| de la cadena, de su lado. Devuelve (partes, ¿alguna curva más cerrada que |dist|?): con una
    así, el desfase de la cadena entera de OCC se traba (la «@» de Arial, 5,5 s para fallar). None si algo falla."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCP.BRepTools import BRepTools_WireExplorer
    from . import vectores

    r, signo = abs(dist), (1.0 if dist > 0 else -1.0)

    def lado(arista, pared, t):
        return signo * np.asarray(_normal_en_arista(arista, pared, t), float)

    def poligono(puntos):
        return BRepBuilderAPI_MakeFace(BRepBuilderAPI_MakePolygon(*(gp_Pnt(*map(float, p)) for p in puntos), True).Wire(),
                                       True).Face()

    def franja_de_un_lado(arista, pared):
        """Las celdas de la franja de la arista que quedan de su lado y frente a ella (sin las puntas redondas)."""
        cur = BRepAdaptor_Curve(arista)
        a, b = geo.caja_envolvente(arista)
        largo = float(np.linalg.norm(np.subtract(b, a))) + 2 * r           # la normal cruza toda la franja
        extremos, cortes = [], []
        for t in (cur.FirstParameter(), cur.LastParameter()):
            p, n = cur.Value(t), lado(arista, pared, t)
            extremos.append(p)
            cortes.append(BRepBuilderAPI_MakeEdge(*(gp_Pnt(*map(float, _np(p) + s * largo * n)) for s in (-1, 1))).Edge())
        celdas = []
        for celda in geo.caras(_partir(geo.compuesto(vectores._franjas(plano, r, [arista])), [arista] + cortes)):
            x = vectores._punto_adentro(celda)
            if x is None:
                continue
            d = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(x).Vertex(), arista)
            d.Perform()
            c = d.PointOnShape2(1)
            if d.SupportTypeShape2(1) == BRepExtrema_IsVertex or min(c.Distance(e) for e in extremos) < 1e-6:
                continue                                               # pasado un extremo: la vecina o la cuña
            if d.Value() <= r + 1e-7 and float((_np(x) - _np(c)) @ lado(arista, pared, d.ParOnEdgeS2(1)[0])) > 0:
                celdas.append(celda)
        return celdas

    def hacia(arista, vertice):
        """Dirección con que la arista sale del vértice."""
        t, cur = BRep_Tool.Parameter_s(vertice, arista), BRepAdaptor_Curve(arista)
        return _tangente_en_vertice(arista, vertice) * (1 if t - cur.FirstParameter() < cur.LastParameter() - t else -1)

    from OCP.BRepExtrema import BRepExtrema_IsVertex
    try:
        orden, ex = [], BRepTools_WireExplorer(alambre)
        while ex.More():
            orden.append((TopoDS.Edge(ex.Current()), ex.CurrentVertex()))
            ex.Next()
        de_arista, cual = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher(), []     # arista → su primera cara
        for cara in caras:
            for a in _unicos(cara, TopAbs_EDGE):
                if not de_arista.Contains(a):
                    de_arista.Add(a)
                    cual.append(cara)
        paredes = [cual[de_arista.FindIndex(a) - 1] for a, _v in orden if de_arista.Contains(a)]
        if len(paredes) != len(orden):
            return None
        plano = BRepBuilderAPI_MakeFace(gp_Pln(BRep_Tool.Pnt_s(orden[0][1]), gp_Dir(*map(float, eje)))).Face()
        partes, cerrada, bandas = [], False, []
        for (arista, _v), pared in zip(orden, paredes, strict=True):
            p0, p1 = _extremos_cadena(BRepBuilderAPI_MakeWire(arista).Wire())
            banda = None
            if geo.longitud(arista) - p0.Distance(p1) > 1e-6:     # una recta sola (o una B-spline recta): OCC se cae
                banda = _bandas_de_cadena_abierta(BRepBuilderAPI_MakeWire(arista).Wire(), [pared], dist, "vivas",
                                                  aproximar=True, revisar=False)
                cerrada = cerrada or banda is None
            bandas.append(banda)
        # B-963: un BRepCheck para todas (la «@»: 43 de a una, 40 ms, que además llenaban la caché de válidas); si
        # alguna falla, se busca cuál y esa va como franja, como antes
        juntas = [c for b in bandas if b is not None for c in b]
        if juntas and not geo._brepcheck_estable(geo.compuesto(juntas)):
            for i, banda in enumerate(bandas):
                if banda is not None and not all(map(geo._brepcheck_estable, banda)):
                    bandas[i], cerrada = None, True
        for (arista, _v), pared, banda in zip(orden, paredes, bandas, strict=True):
            partes += banda if banda is not None else franja_de_un_lado(arista, pared)
        for (ai, _vi), (aj, v), pi, pj in zip(orden[:-1], orden[1:], paredes[:-1], paredes[1:], strict=True):
            mi = lado(ai, pi, BRep_Tool.Parameter_s(v, ai))
            mj = lado(aj, pj, BRep_Tool.Parameter_s(v, aj))
            coseno = float(mi @ mj)
            if float(mi @ hacia(aj, v)) < -1e-9 and -1 + 1e-6 < coseno < 1 - 1e-12:       # esquina convexa
                V = _np(BRep_Tool.Pnt_s(v))
                partes.append(poligono((V, V + r * mi, V + r * (mi + mj) / (1 + coseno), V + r * mj)))
        return partes, cerrada
    except Exception:  # noqa: BLE001 — una vía rápida: el desfase de la cadena entera decide
        return None


def _desfase_del_lazo(lazo, d, esquinas):
    """B-844: caras del desfase 2D de `lazo` (d > 0 = encierra más área). OpenCascade suma dos veces la posición de las
    aristas de un cuerpo (el contorno queda a otra altura) y desfasa al revés una cara que mira hacia -eje (un anillo
    extruido hacia abajo daba un cilindro flaco en el centro): se vuelve al plano del lazo y, si el área cambia al
    revés, se repite con el alambre dado vuelta y, si sigue al revés (B-973: un círculo de una sola arista, el agujero
    de un Cortar, no cambia al darlo vuelta), con la distancia opuesta. Sin salida buena, el de la primera vuelta."""
    from OCP.TopAbs import TopAbs_WIRE
    from . import vectores
    pos = BRepAdaptor_Surface(lazo).Plane().Position()
    origen, normal = np.array(pos.Location().Coord()), np.array(pos.Direction().Coord())
    area0 = geo.area(lazo)

    def desfasar(cara, dist=d):
        caras = [c for s in vectores.desfase_caras([cara], dist, esquinas)
                 for c in (geo.caras(s) or [BRepBuilderAPI_MakeFace(TopoDS.Wire(w), True).Face()
                                            for w in _unicos(s, TopAbs_WIRE)])]
        for i, c in enumerate(caras):
            punto = _np(BRep_Tool.Pnt_s(TopoDS.Vertex(_unicos(c, TopAbs_VERTEX)[0])))
            salto = float((origen - punto) @ normal)
            if abs(salto) > 1e-9:
                mov = gp_Trsf()
                mov.SetTranslation(gp_Vec(*map(float, normal * salto)))
                caras[i] = TopoDS.Face(BRepBuilderAPI_Transform(c, mov, True).Shape())
        return caras

    primera = desfasar(lazo)
    area = sum(geo.area(c) for c in primera)
    if (area > area0) == (d > 0):
        return primera
    alambre = TopoDS.Wire(_unicos(lazo, TopAbs_WIRE)[0].Reversed())
    segunda = desfasar(BRepBuilderAPI_MakeFace(alambre, True).Face())
    area = sum(geo.area(c) for c in segunda)
    if (area > area0) == (d > 0):
        return segunda
    tercera = desfasar(lazo, -d)
    area = sum(geo.area(c) for c in tercera)
    return tercera if (area > area0) == (d > 0) else primera


def _cilindro_directo(forma, caras, dist):
    """B-973: un agujero o un perno (una cara cilíndrica entera, con su costura, entre dos tapas planas perpendiculares
    al eje) se desfasa cambiando su radio: la misma topología con otra geometría, como Fusion (~20 ms). En una placa de
    1000 caras la booleana del contorno tardaba 1–2 s y el offset 3D, 14 s sin salir. None si no es eso, si otra forma
    del cuerpo queda en la franja que barre la pared o si algo falla: sigue el camino de siempre (regla de B-453)."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRep import BRep_Builder
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.BRepTools import BRepTools_ReShape
    from OCP.GeomAbs import GeomAbs_Circle
    from OCP.TopLoc import TopLoc_Location
    from OCP.gp import gp_Ax2
    try:
        if len(caras) != 1 or BRepAdaptor_Surface(caras[0]).GetType() != GeomAbs_Cylinder:
            return None
        cara = caras[0]
        aristas = [TopoDS.Edge(e) for e in _unicos(cara, TopAbs_EDGE)]
        costuras = [e for e in aristas if BRep_Tool.IsClosed_s(e, cara)]
        circulos = [e for e in aristas if not BRep_Tool.IsClosed_s(e, cara)]
        if len(costuras) != 1 or len(circulos) != 2 or not cara.Location().IsIdentity():
            return None
        cil = BRepAdaptor_Surface(cara).Cylinder()
        o, z, r = _np(cil.Location()), _np(cil.Axis().Direction()), cil.Radius()

        def radial(q):
            return (q - o) - z * float((q - o) @ z)

        p, n = _punto_normal(cara)
        r2 = r + dist if float(radial(np.asarray(p, float)) @ np.asarray(n, float)) > 0 else r - dist
        if r2 <= 1e-6:               # un agujero que se tapa: el camino de siempre (B-856)
            return None
        mapa = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
        tapas, alturas = [], []
        for e in circulos:
            curva = BRepAdaptor_Curve(e)
            if curva.GetType() != GeomAbs_Circle or not e.Location().IsIdentity():
                return None
            circ = curva.Circle()
            if (abs(circ.Radius() - r) > 1e-7 or np.linalg.norm(np.cross(_np(circ.Axis().Direction()), z)) > 1e-9
                    or np.linalg.norm(radial(_np(circ.Location()))) > 1e-7):
                return None
            otras = [TopoDS.Face(f) for f in _padres(mapa, e) if not f.IsSame(cara)]
            plano = _plano_de_cara(otras[0]) if len(otras) == 1 else None
            if plano is None or np.linalg.norm(np.cross(np.asarray(plano.normal, float), z)) > 1e-9:
                return None
            tapas.append(otras[0])
            alturas.append(float((_np(circ.Location()) - o) @ z))
        # Nada más del cuerpo puede tocar el tubo que barre la pared (cajas primero: casi siempre no queda ninguna)
        h0, h1 = min(alturas), max(alturas)
        tubo = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*map(float, o + z * h0)), gp_Dir(*map(float, z))),
                                        max(r, r2), h1 - h0).Shape()
        caja = Bnd_Box()
        BRepBndLib.Add_s(tubo, caja)
        caja.Enlarge(TOL)
        propias = [cara] + tapas
        cerca = [x for x in geo.caras(forma) if not _contiene(propias, x)]
        cerca += [x for t in tapas for x in _unicos(t, TopAbs_EDGE) if not _contiene(aristas, x)]
        for x in cerca:
            b = Bnd_Box()
            BRepBndLib.Add_s(x, b, True)
            if not caja.IsOut(b) and BRepExtrema_DistShapeShape(tubo, x).Value() <= TOL:
                return None
        # La copia trae geometría propia: cambiarla no toca la forma del paso anterior
        copia = BRepBuilderAPI_Copy(cara, True, False)
        nueva = TopoDS.Face(copia.Shape())
        sup = BRep_Tool.Surface_s(nueva, TopLoc_Location())
        while hasattr(sup, "BasisSurface"):
            sup = sup.BasisSurface()
        sup.SetRadius(r2)
        cambio = BRepTools_ReShape()
        cambio.Replace(cara, nueva)
        for e in aristas:
            en = TopoDS.Edge(copia.ModifiedShape(e))
            curva = BRep_Tool.Curve_s(en, TopLoc_Location(), 0.0, 0.0)
            while hasattr(curva, "BasisCurve"):
                curva = curva.BasisCurve()
            if _contiene(circulos, e):
                curva.SetRadius(r2)
            else:                    # la costura: corrida hacia afuera (o adentro) lo que cambia el radio
                q = _np(curva.Value(curva.FirstParameter()))
                curva.Translate(gp_Vec(*map(float, radial(q) / np.linalg.norm(radial(q)) * (r2 - r))))
            cambio.Replace(e, en.Oriented(e.Orientation()))
        constructor = BRep_Builder()
        for v in _unicos(cara, TopAbs_VERTEX):
            vn = TopoDS.Vertex(copia.ModifiedShape(v))
            q = _np(BRep_Tool.Pnt_s(vn))
            constructor.UpdateVertex(vn, gp_Pnt(*map(float, q + radial(q) / np.linalg.norm(radial(q)) * (r2 - r))),
                                     BRep_Tool.Tolerance_s(vn))
            cambio.Replace(v, vn.Oriented(v.Orientation()))
        resultado = cambio.Apply(forma)
        # Se revisa lo que cambió (la pared y sus tapas); el resto es el cuerpo de entrada (REN-15)
        mapa = _ancestros(resultado, TopAbs_EDGE, TopAbs_FACE)
        tocadas = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
        for e in _unicos(nueva, TopAbs_EDGE):
            for f in _padres(mapa, e):
                tocadas.Add(f)
        if tocadas.Size() != 3 or not all(BRepCheck_Analyzer(tocadas.FindKey(i), True).IsValid() for i in (1, 2, 3)):
            return None
        geo._recordar_valida(resultado, (forma,))
        return resultado
    except Exception:  # noqa: BLE001 — un atajo: el camino de siempre decide
        return None


def _sin_booleana(forma, paredes, region, eje, z0, z1, dist, mapa):
    """B-963: el resultado de la extrusión de `region` (banda en el plano z0, normal `eje`) sumada (dist > 0) o restada
    entre las tapas z0 y z1, armado sin la booleana 3D: la tapa de arriba y la base cambian en 2D, las paredes que
    cambian se rehacen extruyendo las aristas nuevas de la tapa, y todo se cose. En la «@» la booleana 3D tardaba
    0,63 s fija (el prisma contra sus paredes B-spline). None si algo no cierra (aristas libres, más de una cáscara,
    las áreas de arriba y abajo no cambian igual, BRepCheck): decide la booleana (regla de B-453). `mapa`: arista → caras
    del cuerpo."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBndLib import BRepBndLib
    from OCP.TopAbs import TopAbs_REVERSED, TopAbs_WIRE
    try:
        if len(_unicos(forma, TopAbs_SHELL)) != 1:
            return None
        h = z1 - z0

        def a_la_altura(cara, z):      # el sentido de su normal sobre el eje si es plana y perpendicular, a esa altura
            sup = BRepAdaptor_Surface(TopoDS.Face(cara))     # sin centroide (_plano_de_cara): 667 caras en la «@»
            if sup.GetType() != GeomAbs_Plane:
                return 0
            plano = sup.Plane()
            n = _np(plano.Axis().Direction()) * (-1 if cara.Orientation() == TopAbs_REVERSED else 1)
            if np.linalg.norm(np.cross(n, eje)) > 1e-9 or abs(float(_np(plano.Location()) @ eje) - z) > 1e-6:
                return 0
            return 1 if float(n @ eje) > 0 else -1

        def plana(a, b, sentidos, afuera, z):
            # la cara cuya normal mira fuera de la franja (`afuera`) es una tapa del material: crece si se suma
            if len(set(sentidos)) != 1:
                return []
            op = BRepAlgoAPI_Fuse() if (sentidos[0] == afuera) == (dist > 0) else BRepAlgoAPI_Cut()
            op.SetArguments(_lista_occ(a))
            # la banda con la normal de la cara: con la contraria, UnifySameDomain no las junta
            op.SetTools(_lista_occ([c if a_la_altura(c, z) == sentidos[0] else TopoDS.Face(c.Reversed()) for c in b]))
            op.SetFuzzyValue(1e-5)
            op.SetRunParallel(geo.PARALELO)       # la «@»: 0,1 → 0,06 s cada una
            op.Build()
            if not op.IsDone():
                return []
            # sin unir aristas: las que no cambian siguen siendo las del cuerpo, con sus paredes
            unir = ShapeUpgrade_UnifySameDomain(op.Shape(), False, True, False)
            unir.Build()
            return geo.caras(unir.Shape())

        tapas, arriba, vistas = [], [], IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()    # cada vecina, una vez
        for pared in paredes:
            for arista in _unicos(pared, TopAbs_EDGE):
                for vecina in _padres(mapa, arista):
                    if _primera_vez(vistas, vecina) and (sentido := a_la_altura(vecina, z1)):
                        tapas.append(TopoDS.Face(vecina))
                        arriba.append(sentido)
        # la cara de arriba de un prisma: una copia trasladada no se une con la tapa (UnifySameDomain no la ve plana igual)
        arriba_banda = geo.caras(BRepPrimAPI_MakePrism(region, gp_Vec(*map(float, eje * h))).LastShape())
        tapas_n = plana(tapas, arriba_banda, arriba, 1, z1)
        viejas = [a for t in tapas for a in _unicos(t, TopAbs_EDGE)]
        siguen = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()      # la «@»: recorrer las listas tardaba 22 ms
        for arista in viejas:
            siguen.Add(arista)
        nuevas = [a for t in tapas_n for a in _unicos(t, TopAbs_EDGE) if not siguen.Contains(a)]
        siguen.Clear()
        for t in tapas_n:
            for arista in _unicos(t, TopAbs_EDGE):
                siguen.Add(arista)
        # se van las paredes de las aristas de la tapa que cambiaron; abajo cambian las bases donde se apoyaban
        quitar, bases, abajo = list(tapas), [], []
        for arista in viejas:
            if not siguen.Contains(arista):
                quitar += [TopoDS.Face(p) for p in _padres(mapa, arista) if not _contiene(quitar, p)]
        vistas.Clear()
        for pared in quitar[len(tapas):]:
            for arista in _unicos(pared, TopAbs_EDGE):
                for vecina in _padres(mapa, arista):
                    if _primera_vez(vistas, vecina) and (sentido := a_la_altura(vecina, z0)):
                        bases.append(TopoDS.Face(vecina))
                        abajo.append(sentido)
        if not tapas_n or not bases or not all(_contiene(quitar, p) for p in paredes):
            return None
        bajar = gp_Vec(*map(float, -eje * h))

        def caja(lazo):         # las dos esquinas: en la «@» el borde y sus agujeros tienen casi el mismo centro
            c = Bnd_Box()
            BRepBndLib.Add_s(lazo, c)
            return np.array(c.CornerMin().Coord() + c.CornerMax().Coord())

        def cara_en(base, lazos):      # la superficie de la base: los lazos que quedan traen sus curvas sobre ella
            hacer = BRepBuilderAPI_MakeFace(BRep_Tool.Surface_s(base), TopoDS.Wire(lazos[0]), True)
            for lazo in lazos[1:]:
                hacer.Add(TopoDS.Wire(lazo))
            arreglo = ShapeFix_Face(hacer.Face())      # el sentido de cada lazo, según sea borde o agujero
            arreglo.Perform()
            return TopoDS.Face(arreglo.Face().Oriented(base.Orientation()))

        def bases_nuevas():
            """La base sin la booleana 2D (la «@»: 75–100 ms): cada lazo que tocaba una pared quitada se cambia por el
            lazo de la tapa nueva con aristas nuevas más parecido, bajado a z0. Uno nuevo entero que sobra es, si borde
            de su tapa, un agujero más de la base (la «@» achicada se parte en 5) y, si agujero, una isla (la «@»
            engordada toca la cola: dos caras más abajo). Un par mal elegido lo frena la comparación de áreas de abajo,
            y [] deja decidir a la booleana."""
            if len(set(abajo)) != 1:
                return []
            de_ahora = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
            for arista in nuevas:
                de_ahora.Add(arista)
            libres = []          # (lazo bajado, su caja, nuevo entero, borde de su tapa)
            for t in tapas_n:
                borde = BRepTools.OuterWire_s(t)
                for lazo in _unicos(t, TopAbs_WIRE):
                    son = [de_ahora.Contains(a) for a in _unicos(lazo, TopAbs_EDGE)]
                    if any(son):
                        bajado = BRepPrimAPI_MakePrism(lazo, bajar).LastShape().Reversed()
                        libres.append((bajado, caja(bajado), all(son), lazo.IsSame(borde)))
            idas = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
            for pared in quitar[len(tapas):]:
                for arista in _unicos(pared, TopAbs_EDGE):
                    idas.Add(arista)
            todos = []
            for base in bases:
                exterior, lazos = BRepTools.OuterWire_s(base), []
                for lazo in _unicos(base, TopAbs_WIRE):
                    if any(idas.Contains(a) for a in _unicos(lazo, TopAbs_EDGE)):
                        if not libres:
                            return []
                        c = caja(lazo)
                        lazo_n = libres.pop(min(range(len(libres)), key=lambda i: float(np.linalg.norm(libres[i][1] - c))))[0]
                    else:
                        lazo_n = lazo
                    lazos.insert(0, lazo_n) if lazo.IsSame(exterior) else lazos.append(lazo_n)
                todos.append(lazos)
            if not all(entero for _l, _c, entero, _b in libres) or (len(bases) > 1 and any(b for *_x, b in libres)):
                return []
            todos[0] += [lazo for lazo, _c, _e, borde in libres if borde]
            # sin BRepCheck por cara (35 ms): los lazos que se cruzan (la banda pisa otra letra) los ve el del sólido
            return ([cara_en(base, lazos) for base, lazos in zip(bases, todos, strict=True)]
                    + [cara_en(bases[0], [lazo]) for lazo, _c, _e, borde in libres if not borde])

        bases_n = bases_nuevas()
        nuevas_paredes = [c for a in nuevas for c in geo.caras(BRepPrimAPI_MakePrism(a, bajar).Shape())]
        # arriba y abajo cambia la misma área (la banda menos lo que pisa el cuerpo), o algo quedó en el medio (una letra
        # vecina que la banda toca: las paredes nuevas la cruzarían sin que el cosido ni BRepCheck lo vean); la «@», ≤ 1,4e-4
        cambio_t = abs(sum(map(geo.area, tapas_n)) - sum(map(geo.area, tapas)))
        cambio_b = abs(sum(map(geo.area, bases_n)) - sum(map(geo.area, bases)))
        if not bases_n or cambio_t < TOL or abs(cambio_t - cambio_b) > 1e-3 * cambio_t:
            return None
        coser = BRepBuilderAPI_Sewing(TOL)
        vistas.Clear()
        for cara in quitar + bases:
            vistas.Add(cara)
        quedan = [c for c in geo.caras(forma) if not vistas.Contains(c)]
        for cara in quedan:
            coser.Add(cara)
        for cara in tapas_n + bases_n + nuevas_paredes:
            coser.Add(cara)
        coser.Perform()
        cascaras = _unicos(coser.SewedShape(), TopAbs_SHELL)
        if coser.NbFreeEdges() or coser.NbMultipleEdges() or len(cascaras) != 1:
            return None
        solido = BRepBuilderAPI_MakeSolid(TopoDS.Shell(cascaras[0])).Solid()
        # una cara que ya era del cuerpo conserva su sentido: el sólido mira afuera sin OrientClosedSolid (20 ms)
        cosida = coser.Modified(quedan[0])
        if next(c for c in geo.caras(solido) if c.IsSame(cosida)).Orientation() != quedan[0].Orientation():
            BRepLib.OrientClosedSolid_s(solido)
        resultado = _unificar(solido)
        return resultado if geo.es_valida(resultado) else None
    except Exception:  # noqa: BLE001 — un atajo: la booleana decide
        return None


def _desfase_por_contorno(forma, caras, dist):
    """B-503: caras laterales de una extrusión entre dos planos (letras o un logo en relieve, un bolsillo): el contorno
    de cada lazo se desfasa en 2D, y la banda que cambia se extruye entre las mismas tapas y se suma o se resta. Como
    Fusion, une las paredes que se tocan y se come las que se cruzan. El offset 3D del kernel procesa todo el cuerpo:
    con letras B-spline fallaba a los 4–16 s aunque no se eligieran. None si las caras no son eso o si algo falla:
    sigue el camino de siempre (regla de B-453)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire, BRepBuilderAPI_NurbsConvert
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.GeomAbs import GeomAbs_BSplineSurface
    from OCP.TopAbs import TopAbs_IN
    from . import vectores
    try:
        mapa = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()
        TopExp.MapShapesAndAncestors_s(forma, TopAbs_EDGE, TopAbs_FACE, mapa)
        elegidas, cual = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher(), []   # B-963: sin IsSame en listas (la «@»: 40 ms)
        for i, cara in enumerate(caras):
            if not elegidas.Contains(cara):
                elegidas.Add(cara)
                cual.append(i)

        def indice(cara):               # el de la cara entre las elegidas, -1 si no es
            k = elegidas.FindIndex(cara)
            return cual[k - 1] if k else -1
        toca = [{indice(v) for a in _unicos(c, TopAbs_EDGE) for v in geo.lista_occ(mapa.FindFromKey(a))} for c in caras]
        grupos = []                        # lazos: índices de caras elegidas unidas por aristas
        for i in range(len(caras)):
            juntos = [g for g in grupos if any(j in toca[i] for j in g)]
            grupos = [g for g in grupos if not any(g is j for j in juntos)] + [[i] + [k for g in juntos for k in g]]
        de_grupo = [set(g) for g in grupos]
        grupos = [[caras[i] for i in g] for g in grupos]
        eje, bandas, de_aristas = None, {}, False
        # B-857: en una cadena abierta ya NURBS, reconvertir el prisma y probar la unión pegada agrega ~4 s y OCC la invalida.
        tipos = [BRepAdaptor_Surface(c).GetType() for c in geo.caras(forma)]
        abierta_ya_nurbs = (GeomAbs_BSplineSurface in tipos
                            and all(t in (GeomAbs_Plane, GeomAbs_BSplineSurface) for t in tipos))
        planos = []         # (cara, plano): la tapa y la base son vecinas de cada pared (la «@»: 153 → 5 planos)
        for grupo, propias in zip(grupos, de_grupo, strict=True):
            vecinas, normales = [], []
            for cara in grupo:
                # B-963: la normal en el centro de sus parámetros (sin centroide: 0,02 s en la «@»); solo se compara la dirección
                u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
                n = _normal_en(cara, (u0 + u1) / 2, (v0 + v1) / 2)[1]
                normales.append(np.asarray(n if n.any() else _punto_normal(cara)[1], float))
                for arista in _unicos(cara, TopAbs_EDGE):
                    for vecina in geo.lista_occ(mapa.FindFromKey(arista)):
                        if indice(vecina) not in propias:
                            plano = next((p for c, p in planos if c.IsSame(vecina)), False)
                            if plano is False:
                                plano = _plano_de_cara(TopoDS.Face(vecina))
                                planos.append((vecina, plano))
                            if plano is not None:
                                vecinas.append((plano, arista))
            # Las tapas son perpendiculares a TODAS las paredes elegidas; una pared fija en la punta de una
            # cadena abierta no lo es y, por lo tanto, ya no impide reconocer las dos tapas de la extrusión.
            candidatas = [(p, a) for p, a in vecinas
                          if all(abs(float(np.asarray(p.normal, float) @ n)) < 1e-6 for n in normales)]
            paralelas = []
            for plano, arista in candidatas:
                n = np.asarray(plano.normal, float)
                for normal, ejemplares in paralelas:
                    if np.linalg.norm(np.cross(n, normal)) < 1e-9:
                        ejemplares.append((plano, arista))
                        break
                else:
                    paralelas.append((n, [(plano, arista)]))
            if not paralelas:
                return None
            normal, ejemplares = max(paralelas, key=lambda par: len(par[1]))
            eje = normal if eje is None else eje
            if np.linalg.norm(np.cross(normal, eje)) > 1e-9:
                return None
            borde = [(round(float(np.asarray(p.origen, float) @ eje), 6), a) for p, a in ejemplares]
            alturas = sorted({h for h, _a in borde})
            if len(alturas) != 2:
                return None
            alambre = BRepBuilderAPI_MakeWire()
            alambre.Add(_lista_occ([a for h, a in borde if h == alturas[0]]))
            abierto = not alambre.Wire().Closed()
            varias_curvas = (abierto or dist < 0) and vectores._curvas_libres(alambre.Wire()) > 1
            orden_esquinas = ("redondas", "vivas") if dist < 0 and varias_curvas else ("vivas", "redondas")
            if abierto:     # cadena abierta (B-842): banda propia; una cara suelta, el camino de siempre
                if len(grupo) < 2:
                    return None
                por_arista, banda = _partes_por_arista(alambre.Wire(), grupo, dist, eje), None
                if por_arista is None or not por_arista[1]:
                    # la cadena entera primero: sus caras dejan reconocer la cadena al desfasar de nuevo (B-857)
                    intentos = [(esquinas, varias_curvas) for esquinas in orden_esquinas]
                    if dist < 0 and varias_curvas:
                        # B-842: al entrar, SetApprox puede recortar la cadena de splines casi tangentes.
                        intentos.append(("vivas", False))
                    for esquinas, aproximar in intentos:
                        banda = _bandas_de_cadena_abierta(alambre.Wire(), grupo, dist, esquinas, aproximar=aproximar)
                        if banda is not None:
                            break
                if banda is None and por_arista is not None:
                    banda = geo.caras(vectores.booleana_caras(por_arista[0], [], "union"))
                    de_aristas = True
                if not banda or not all(map(geo.es_valida, banda)):
                    return None
                bandas.setdefault(tuple(alturas), []).extend(banda)
                continue
            abierta_ya_nurbs = False       # la conversión de los lazos cerrados sigue siendo necesaria
            lazo = BRepBuilderAPI_MakeFace(alambre.Wire(), True).Face()
            # el material, ¿queda adentro del lazo (letra) o afuera (agujero, bolsillo)?
            p, n = _punto_normal(grupo[0])
            q = np.asarray(p) - 1e-3 * np.asarray(n)
            q -= (float(q @ eje) - alturas[0]) * eje
            adentro = BRepClass_FaceClassifier(lazo, gp_Pnt(*map(float, q)), 1e-7).State() == TopAbs_IN
            d = dist if adentro else -dist           # d > 0: el lazo encierra más área
            nuevas = None
            for esquinas in orden_esquinas:          # vivas como Fusion; una letra B-spline a veces solo sale redondeada
                try:
                    nuevas = _desfase_del_lazo(lazo, d, esquinas)     # caras: ya limpio (B-528)
                    break
                except geo.ErrorGeometria:
                    pass
            if nuevas is None:
                # se va todo lo que encierra solo si la distancia llega a su radio inscrito (≤ 2·área/perímetro, o el
                # palo de la «i» que las franjas de sus aristas cubren); si no, el desfase 2D falló sin desaparecer
                if d > 0 or (abs(d) < 2 * geo.area(lazo) / geo.longitud(alambre.Wire()) - 1e-6
                             and not vectores.se_borra_al_achicar(lazo, -d)):
                    return None
                nuevas = []
            banda = (vectores.booleana_caras(nuevas, [lazo], "resta") if d > 0
                     else vectores.booleana_caras([lazo], nuevas, "resta") if nuevas else lazo)
            bandas.setdefault(tuple(alturas), []).extend(geo.caras(banda))
        # B-963: la banda hecha arista por arista, pegada, sale inválida o no corta (la «@»: 0,3–3,6 s perdidos); sin
        # pegar, el prisma tampoco se convierte a NURBS (0,2 s y la booleana 0,3 s más lenta)
        pegar = not abierta_ya_nurbs and not de_aristas
        prismas = []
        for (z0, z1), caras_banda in bandas.items():
            # sin unir la banda antes: la tapa y la base se suman o restan con sus partes (la «@»: 0,06–0,11 s menos).
            # Solo con la banda arista por arista: las paredes de la cadena entera o de un lazo salen de la booleana
            # pegada como NURBS, y el desfase siguiente las reconoce así (B-857; extruidas, la caja perdía su esquina viva)
            if len(bandas) == 1 and de_aristas and (rapido := _sin_booleana(forma, caras, geo.compuesto(caras_banda),
                                                                            eje, z0, z1, dist, mapa)) is not None:
                return _validar(rapido, "Desfase de caras")
            region = vectores.booleana_caras(caras_banda, [], "union")
            # las caras de la región no se pisan: un solo prisma (geo.extruir las une y su control de volumen
            # rechazaba la letra por 0,02 mm³)
            prisma = BRepPrimAPI_MakePrism(geo.compuesto(geo.caras(region)), gp_Vec(*map(float, eje * (z1 - z0)))).Shape()
            if pegar and vectores._curvas_libres(region):
                prisma = BRepBuilderAPI_NurbsConvert(prisma, True).Shape()  # letras: sin esto la unión daba inválida
            if not geo.es_valida(prisma):    # el desfase 2D dejó un contorno que se cruza (la «@», el hueco de la «e»)
                return None
            prismas.append(prisma)
        v0, cambio = geo.volumen_exacto(forma), 1e-3 * sum(geo.volumen_exacto(p) for p in prismas)
        intentos = ((_booleana_pegada, geo.booleano) if pegar
                    else (lambda f, p, op: _booleana_pegada(f, p, op, pegar=False),))
        for booleana in intentos:
            resultado = forma
            for prisma in prismas:
                resultado = booleana(resultado, prisma, "unir" if dist > 0 else "cortar")
            unido = _unificar(resultado)
            # Con letras la pegada pasa sin volúmenes que la revisen (B-107): la «@» +0,5 salía inválida y −0,5 no
            # cortaba nada. Entonces decide la de siempre; si tampoco cambia nada, el camino de siempre.
            if abs(geo.volumen_exacto(unido) - v0) > cambio and (geo.es_valida(unido) or booleana is intentos[-1]):
                return _validar(unido, "Desfase de caras")
        return None
    except Exception:  # noqa: BLE001 — un atajo: el camino de siempre decide
        return None


def _radio_tras_desfase(cara, distancia):
    """Radio de una cara cilíndrica convexa tras desfasarla; inf en las cóncavas y no cilíndricas."""
    sup = BRepAdaptor_Surface(cara)
    if sup.GetType() != GeomAbs_Cylinder:
        return float("inf")
    cil = sup.Cylinder()
    eje = cil.Axis()
    d = np.array([eje.Direction().X(), eje.Direction().Y(), eje.Direction().Z()])
    o = np.array([eje.Location().X(), eje.Location().Y(), eje.Location().Z()])
    p, n = _punto_normal(cara)
    radial = (np.asarray(p, float) - o) - d * float((np.asarray(p, float) - o) @ d)
    convexa = float(radial @ np.asarray(n, float)) > 0
    return cil.Radius() + distancia if convexa else float("inf")


def exigir_distancia_desfase(forma, caras, distancia):
    """Offset Face / Press Pull: una cara plana no puede atravesar todo su sólido al entrar."""
    if abs(distancia) < 1e-9:
        raise geo.ErrorGeometria("⚠ Distancia: no puede ser cero")
    for cara in caras:      # un cilindro exterior se da vuelta; un agujero se tapa como Fusion (B-856)
        if _radio_tras_desfase(cara, distancia) <= 1e-6:
            raise geo.ErrorGeometria(f"Distancia {distancia:g} mm: pasa su eje.")
    if distancia >= 0 or not geo.solidos(forma):
        return
    # Una selección parcial puede atravesar su franja y dejar material en la vecina: lo decide el resultado.
    if _vecina_coplanar_suelta(forma, caras):
        return
    caja = None
    for cara in caras:
        plano = _plano_de_cara(cara)
        if plano is not None:
            caja = geo.caja_envolvente(forma) if caja is None else caja     # B-973: solo con planas (0,13 s en 1000 caras)
            # La caja da un límite conservador: una cara oblicua puede agotarse antes, nunca después.
            fondo = np.where(plano.normal >= 0, caja[0], caja[1])
            limite = float((plano.origen - fondo) @ plano.normal)
            if -distancia >= limite:
                raise geo.ErrorGeometria(f"Distancia {distancia:g} mm: atraviesa el cuerpo.")


def _borra_rosca(forma, resultado):
    """True si el desfase se llevó un filete. B-2456: una rosca de 1,3 vueltas no llega a las 1,5 de `_es_filete`, el kernel
    la borraba entera y acortaba la pieza, «ok». Con el largo mínimo (un paso) un filete da 1,3; una solevación, menos de 1."""
    from . import referencias as refs

    def libres(f):
        return [c for c in geo.caras(f) if refs.cara_libre(c)]
    antes, despues = libres(forma), libres(resultado)
    if len(despues) >= len(antes):          # sin caras libres de menos no se muestrea nada
        return False
    filetes = sum(_es_filete(c, minimo=1.2) for c in antes)
    return bool(filetes) and sum(_es_filete(c, minimo=1.2) for c in despues) < filetes


def _cambia_de_mas(forma, resultado, caras, dist):
    """True si un desfase chico (hasta un cuarto del ancho de la cara) cambió el volumen más de 3 veces área × distancia
    (B-2456). El área suma la cadena tangente y lo que creció la pieza (una barra fina que engorda)."""
    if not geo.solidos(forma):
        return False
    cambio = abs(geo.volumen_exacto(resultado) - geo.volumen_exacto(forma))
    if cambio <= 3 * abs(dist) * sum(map(geo.area, caras)):
        return False
    if any(abs(dist) * geo.longitud(c) > 0.5 * geo.area(c) for c in caras):
        return False
    area = sum(map(geo.area, caras_en_cadena(forma, caras, coplanares=False)))
    cambio = abs(geo.volumen(resultado) - geo.volumen(forma))     # el exacto erra 5 % en una solevación: se confirma
    return cambio > 3 * abs(dist) * (area + max(0.0, geo.area(resultado) - geo.area(forma)))


@geo.sin_perder_validez
def desfasar_caras(forma, caras, distancia, *, tangente=True, avisos=None, estricto=True):
    """Offset Face / Press Pull (`_desfasar`) con el control del resultado (B-2456). `estricto=False` (un paso guardado
    antes): lo que hoy se rechaza abre igual, con aviso. B-2461: con rosca modelada, las caras curvas salen rehaciendo
    la rosca (`_desfase_roscado`); en un paso guardado antes, solo si el camino de siempre falla."""
    def roscado():
        return _desfase_roscado(forma, caras, float(distancia), tangente=tangente, avisos=avisos, estricto=estricto)
    if estricto:
        if (resultado := roscado()) is not None:
            return resultado
        resultado = _desfasar(forma, caras, distancia, tangente=tangente, avisos=avisos, estricto=estricto)
    else:
        try:
            resultado = _desfasar(forma, caras, distancia, tangente=tangente, avisos=avisos, estricto=estricto)
        except geo.ErrorGeometria:
            if (resultado := roscado()) is None:
                raise
            return resultado
    if _borra_rosca(forma, resultado):
        error, aviso = "Una rosca no se desfasa: editala › Holgura.", "⚠ El desfase borra la rosca: revisala"
    elif _cambia_de_mas(forma, resultado, caras, float(distancia)):
        error, aviso = "⚠ El desfase rompe la pieza: probá menos", "⚠ El desfase cambió mucho la pieza: revisá"
    else:
        return resultado
    if estricto:
        raise geo.ErrorGeometria(error)
    if avisos is not None:
        avisos.append(aviso)
    return resultado


def se_desfasa_toda_la_rosca(forma, caras):
    """True si desfasar `caras` mueve una rosca modelada entera habiendo elegido solo parte (renglón de la tarjeta)."""
    if all(_plano_de_cara(c) is not None for c in caras):
        return False
    return any(holgura_rosca.parte_de_rosca(s, caras) for s in geo.solidos(forma)
               if all(_contiene(geo.caras(s), c) for c in caras))


def _desfase_roscado(forma, caras, dist, *, tangente, avisos, estricto):
    """B-2461: el desfase de caras de un sólido con rosca modelada (`holgura_rosca.desfasar_roscado`). None si no aplica
    (sin rosca, o solo tapas planas: eso sale como siempre)."""
    if not caras or abs(dist) < 1e-9 or all(_plano_de_cara(c) is not None for c in caras):
        return None
    solidos = geo.solidos(forma)
    elegido = [s for s in solidos if all(_contiene(geo.caras(s), c) for c in caras)]
    if not elegido:
        return None

    def liso(cuerpo, otras):
        return desfasar_caras(cuerpo, otras, dist, tangente=tangente, avisos=avisos, estricto=estricto)
    try:
        resultado = holgura_rosca.desfasar_roscado(elegido[0], caras, dist, _punto_normal, liso)
    except holgura_rosca.SinVia as e:
        if not e.es_rosca:
            return None
        raise geo.ErrorGeometria(e.mensaje) from e
    if resultado is None:
        return None
    resto = [s for s in solidos if not s.IsSame(elegido[0])]
    return geo.compuesto([resultado, *resto]) if resto else resultado


def _desfasar(forma, caras, distancia, *, tangente, avisos, estricto):
    """Offset Face / Press Pull sobre caras: mueve las caras a lo largo de su normal (positivo = hacia
    afuera, agrega material) y extiende las vecinas. tangente: arrastra las caras tangentes; una cara plana
    con empalmes en el borde se traslada con ellos, como Fusion (B-434)."""
    if not caras:
        raise geo.ErrorGeometria("Elegí las caras a desfasar.")
    dist = float(distancia)
    exigir_distancia_desfase(forma, caras, dist)
    n, empalmes = _empalmes_del_borde(forma, caras) if tangente else (None, [])
    if empalmes:
        return _trasladar_caras(forma, list(caras) + empalmes, n, dist)
    todas = (caras_en_cadena(forma, caras, coplanares=False) if tangente
             else [c for i, c in enumerate(caras) if not _contiene(caras[:i], c)])
    # B-842: un solo pase de _es_filete por las caras del cuerpo (la cadena está adentro): antes se barría dos veces
    # (0,04–0,08 s por desfase con caras B-spline, 800 muestras por cara).
    filetes = [c for c in geo.caras(forma) if _es_filete(c)]     # B-306: el kernel tardaba minutos (M8: 89 s) y fallaba
    if any(_contiene(filetes, c) for c in todas):
        raise geo.ErrorGeometria("Una rosca no se desfasa: editala › Holgura.")
    # B-306: con un filete en el cuerpo, el kernel tarda lo mismo con cualquier cara (cilindro vecino: 95 s y falla;
    # cara plana: 93 s y después sale por la extrusión): las planas van directo a la extrusión, las curvas fallan ya
    con_filete = bool(filetes)
    if con_filete and any(_plano_de_cara(c) is None for c in todas):
        raise geo.ErrorGeometria("Una rosca no se desfasa: editala › Holgura.")
    # B-1009: con Cadena tangente, la pared curva de un perno arrastra su empalme y, por él, la tapa de la placa; como
    # Fusion («las caras curvas tangentes»), la placa queda y el empalme se rehace como sin la cadena (B-997)
    if tangente and len(todas) > len(caras) and any(_plano_de_cara(c) is None for c in caras):
        paredes = _paredes(todas, caras)
        if len(paredes) < len(todas) and (rehecho := _desfase_con_empalmes_de_base(forma, paredes, caras, dist,
                                                                                    avisos, estricto)) is not None:
            return rehecho
    if not con_filete and (rapido := _cilindro_directo(forma, todas, dist)) is not None:
        return rapido
    if not con_filete and (rapido := _desfase_por_contorno(forma, todas, dist)) is not None:
        return rapido
    # B-990, como Fusion: «las caras curvas tangentes de al lado se desfasan cuando es posible». Sin Cadena tangente,
    # una cara curva va con sus vecinas curvas tangentes (las planas, como la placa bajo un empalme, quedan): el kernel
    # tardaba 4 s en fallar con la sola
    if not tangente and any(_plano_de_cara(c) is None for c in todas):
        cadena = caras_en_cadena(forma, todas, coplanares=False)
        curvas = [c for c in cadena if _contiene(todas, c) or _plano_de_cara(c) is None]
        if len(curvas) > len(todas):
            rehecho = _desfase_con_empalmes_de_base(forma, _paredes(cadena, todas), todas, dist, avisos, estricto)
            return rehecho if rehecho is not None else desfasar_caras(forma, curvas, dist, tangente=False, avisos=avisos,
                                                                      estricto=estricto)
    resultado, dada_vuelta = None, False
    # B-280: con la otra mitad de una cara partida al lado, el kernel corre las dos; la extrusión deja el escalón
    if not con_filete and not _vecina_coplanar_suelta(forma, todas):
        resultado, dada_vuelta = _desfase_kernel(forma, todas, dist)
        if resultado is None and any(_plano_de_cara(c) is None for c in todas):     # las planas tienen su alternativa
            sin_biseles, nuevas = _sin_biseles_vecinos(forma, todas, dist)
            if sin_biseles is not None:
                resultado, dada_vuelta = _desfase_kernel(sin_biseles, nuevas, dist)
        if resultado is None and (partida := _partir_cerradas(forma, todas))[0] is not None:
            resultado, dada_vuelta = _desfase_kernel(*partida, dist)
            if resultado is not None:
                resultado = _juntar_curvas(resultado)
    # B-2456: con la cara partida por una ranura, el kernel la rellenaba y subía la tapa entera, «ok»; la extrusión, no
    if estricto and resultado is not None and all(_plano_de_cara(c) is not None for c in todas) \
            and _cambia_de_mas(forma, resultado, caras, dist):
        resultado, dada_vuelta = None, False
    if dada_vuelta:
        raise geo.ErrorGeometria(f"Desfase de {abs(dist):g} mm: da vuelta la cara.")
    if resultado is None:
        planos = [_plano_de_cara(c) for c in todas]
        if any(p is None for p in planos):      # B-503: la rosca ya salió arriba; acá, letras o curvas sin rosca (regla 14)
            raise geo.ErrorGeometria(f"⚠ No se pudo desfasar estas caras {abs(dist):g} mm")
        resultado = _reemplazar(forma, [(c, p.desplazado(dist)) for c, p in zip(todas, planos, strict=True)],
                                operacion="Desfase de caras")
    resultado = _validar(resultado, "Desfase de caras")
    if _cruza_mas_que(forma, resultado, avisos):    # B-525: el kernel daba «ok» con caras aplastadas que se cruzan
        raise geo.ErrorGeometria("⚠ Las caras se chocan: probá menos distancia")
    return resultado


def _paredes(cadena, elegidas):
    """B-1010: las caras de la `cadena` que se desfasan con las `elegidas`, sin las planas que la cierran por un empalme
    (la tapa de la placa bajo un perno). Con una pared cilíndrica elegida, solo quedan quietas las planas perpendiculares
    a su eje: las caras planas de una ranura redondeada se mueven con sus medias cañas."""
    ejes = [_np(BRepAdaptor_Surface(c).Cylinder().Axis().Direction()) for c in elegidas
            if BRepAdaptor_Surface(c).GetType() == GeomAbs_Cylinder]

    def quieta(c):
        p = _plano_de_cara(c)
        return p is not None and (not ejes or any(abs(float(p.normal @ e)) > 1 - 1e-9 for e in ejes))
    return [c for c in cadena if _contiene(elegidas, c) or not quieta(c)]


def _desfase_con_empalmes_de_base(forma, curvas, elegidas, dist, avisos, estricto):
    """B-997: el kernel iguala el desfase de las caras tangentes, así que con la pared de un perno y el empalme de su base
    bajaba también la tapa de la placa. Como el traslado de B-434, el empalme conserva su radio y la placa queda: se quita
    el empalme, se desfasan las demás `curvas` y se vuelve a empalmar el borde nuevo. None si ninguna vecina agregada a las
    `elegidas` es un empalme de radio fijo (tórico o cilíndrico) entre las `curvas` y una cara plana que queda (la otra
    media caña de una ranura redondeada, tangente solo a planas, no es un empalme)."""
    agregadas = [c for c in curvas if not _contiene(elegidas, c)]
    if not any(BRepAdaptor_Surface(c).GetType() in (GeomAbs_Torus, GeomAbs_Cylinder) for c in agregadas):
        return None                                 # B-503: la cadena de una letra, sin el análisis de su entorno
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    entorno = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()     # B-973: sin analizar el cuerpo entero
    for c in agregadas:
        entorno.Add(c)
        for arista in _unicos(c, TopAbs_EDGE):
            for vecina in _padres(arista_caras, arista):
                entorno.Add(vecina)
    analisis = _analisis(geo.compuesto([entorno.FindKey(i) for i in range(1, entorno.Size() + 1)]), 1.0)
    empalmes = []                                   # (cara, radio, planos de apoyo)
    for c in agregadas:
        tangentes = list(_vecinas_tangentes(analisis, arista_caras, c))
        apoyos = [p for o in tangentes if not _contiene(curvas, o) and (p := _plano_de_cara(o)) is not None]
        if not apoyos or not any(_contiene(curvas, o) and not o.IsSame(c) for o in tangentes):
            continue
        sup = BRepAdaptor_Surface(c)
        tipo = sup.GetType()
        if tipo not in (GeomAbs_Torus, GeomAbs_Cylinder):
            return None
        empalmes.append((c, sup.Torus().MinorRadius() if tipo == GeomAbs_Torus else sup.Cylinder().Radius(), apoyos))
    if not empalmes:
        return None
    df = BRepAlgoAPI_Defeaturing()
    df.SetShape(forma)
    for c, _r, _p in empalmes:
        df.AddFaceToRemove(c)
    df.SetRunParallel(False)
    df.Build()
    if not df.IsDone() or not all(df.IsDeleted(c) for c, _r, _p in empalmes):
        raise geo.ErrorGeometria("⚠ El empalme de la base no se rehace")
    quedan = [c for c in curvas if not any(c.IsSame(e) for e, _r, _p in empalmes)]
    nuevas = [TopoDS.Face(x) for c in quedan for x in (geo.lista_occ(df.Modified(c)) or [c])]
    movido = desfasar_caras(df.Shape(), nuevas, dist, tangente=False, avisos=avisos, estricto=estricto)
    superficies = [BRep_Tool.Surface_s(c) for c in nuevas]

    def borde_nuevo(arista, planos):
        """La arista sobre un plano de apoyo y a |dist| de las caras movidas (antes de moverlas): el borde a empalmar."""
        curva = BRepAdaptor_Curve(arista)
        for t in np.linspace(curva.FirstParameter(), curva.LastParameter(), 3):
            p = curva.Value(t)
            if not any(abs(float((_np(p) - pl.origen) @ pl.normal)) < 1e-6 for pl in planos):
                return False
            lejos = [GeomAPI_ProjectPointOnSurf(p, s) for s in superficies]
            if abs(min((x.LowerDistance() for x in lejos if x.NbPoints()), default=math.inf) - abs(dist)) > 1e-5:
                return False
        return True
    grupos = {}
    for _c, radio, planos in empalmes:
        aristas = [e for e in _aristas(movido) if borde_nuevo(e, planos)]
        if not aristas:
            raise geo.ErrorGeometria("⚠ El empalme de la base no se rehace")
        grupo = grupos.setdefault(round(radio, 9), [])
        grupo += [e for e in aristas if not _contiene(grupo, e)]
    return empalme(movido, [{"aristas": a, "tipo": "constante", "radio": r} for r, a in grupos.items()], avisos=avisos)


def _largo_extension(cara, destino, d, diag):
    if isinstance(destino, geo.Plano):
        dn = float(d @ destino.normal)
        if abs(dn) < 1e-9:
            raise geo.ErrorGeometria("⚠ El destino es perpendicular a la cara")
        ts = [abs(float((destino.origen - _np(BRep_Tool.Pnt_s(TopoDS.Vertex(v)))) @ destino.normal) / dn)
              for v in _unicos(cara, TopAbs_VERTEX)]
        return max(ts + [0.0]) + diag
    return 2 * (diag + _diagonal(destino))


def _cruce_rayo(punto, direccion, cara):
    """Parámetro (con signo) del cruce más cercano de la recta punto + t·dirección con la cara."""
    inter = BRepIntCurveSurface_Inter()
    inter.Init(cara, gp_Lin(gp_Pnt(*map(float, punto)), gp_Dir(*map(float, direccion))), 1e-7)
    ts = []
    while inter.More():
        ts.append(inter.W())
        inter.Next()
    ts = [t for t in ts if abs(t) > 1e-9]
    return min(ts, key=abs) if ts else None


def _reemplazar(forma, pares, operacion="Reemplazar cara"):
    """Replace Face por extrusión: cada cara origen se extruye a lo largo de su normal hacia afuera
    (lo que queda entre la cara y el destino se SUMA) y hacia adentro (se RESTA). `operacion` nombra el comando en
    los mensajes de error (también lo usa el desfase de caras)."""
    diag = _diagonal(forma)
    sumar, restar = [], []
    coincide = True        # todas las caras ya están sobre su plano destino
    for cara, destino in pares:
        c, d = _punto_normal(cara)
        coincide &= (isinstance(destino, geo.Plano) and abs(float((destino.origen - c) @ destino.normal)) < 1e-7
                     and abs(abs(float(d @ destino.normal)) - 1.0) < 1e-9)
        largo = _largo_extension(cara, destino, d, diag)
        lados = ((1.0, sumar), (-1.0, restar))
        if isinstance(destino, geo.Plano):
            herr = _cara_plana(destino, c, largo + 2 * diag)
        else:
            # un destino curvo puede cortar la normal de los dos lados (p. ej. un tubo que envuelve
            # al cuerpo): manda el cruce más cercano al centro de la cara → extender O recortar.
            herr = destino
            t = _cruce_rayo(c, d, destino)
            if t is None:
                raise geo.ErrorGeometria("⚠ El destino no corta la normal de la cara")
            lados = lados[:1] if t > 0 else lados[1:]
        for signo, lista in lados:
            prisma = BRepPrimAPI_MakePrism(cara, gp_Vec(*(d * signo * largo)))
            tapa = prisma.LastShape()
            piezas = geo.solidos(_partir(prisma.Shape(), [herr]))
            if len(piezas) > 1:
                lista.extend(p for p in piezas if not geo.se_tocan(p, tapa, 1e-7))
    if not sumar and not restar:
        if coincide:
            raise geo.ErrorGeometria(f"⚠ {operacion}: la cara ya está en el destino")
        raise geo.ErrorGeometria("⚠ El destino no corta la extensión entera")
    resultado = geo.unir_todos([forma] + sumar)
    for pieza in restar:
        resultado = geo.booleano(resultado, pieza, "cortar")
    if restar and (geo.esta_vacia(resultado) or not geo.solidos(resultado)):
        raise geo.ErrorGeometria(f"⚠ {operacion}: la cara atraviesa todo el cuerpo")
    return _validar(_unificar(resultado), operacion)


def reemplazar_cara(forma, caras_origen, destino):
    """Replace Face: quita las caras origen y lleva el cuerpo (extiende o recorta) hasta `destino`
    (geo.Plano o una cara plana o curva). Límite: la extensión es un prisma según la normal de cada
    cara origen; coincide con Fusion cuando las caras vecinas son perpendiculares a la cara origen
    (cuerpos prismáticos). Con vecinas inclinadas Fusion las prolonga y acá quedan "a plomo".
    Con destino curvo cada cara se extiende O se recorta entera (según el cruce más cercano de la
    normal en su centro); con destino plano puede extenderse de un lado y recortarse del otro."""
    if not caras_origen:
        raise geo.ErrorGeometria("Elegí las caras a reemplazar.")
    if isinstance(destino, TopoDS_Shape) and destino.ShapeType() == TopAbs_FACE:
        destino = TopoDS.Face(destino)
        plano = _plano_de_cara(destino)
        if plano is not None:
            destino = plano
        else:
            destino = _cara_extendida(destino, _diagonal(forma))
    elif not isinstance(destino, geo.Plano):
        raise geo.ErrorGeometria("El destino debe ser un plano o una cara.")
    return _reemplazar(forma, [(c, destino) for c in caras_origen])


def mover_caras(forma, caras, matriz):
    """Move/Copy de caras (modelado directo): cada cara PLANA se reemplaza por su plano transformado
    (las vecinas se extienden o recortan). Al trasladar según su normal, los empalmes del borde viajan con ella
    conservando el radio, como Fusion. Límite: solo caras planas; mover cilindros/curvas no está."""
    m = np.asarray(matriz, float)
    pares = []
    for c in caras:
        plano = _plano_de_cara(c)
        if plano is None:
            raise geo.ErrorGeometria("Mover caras solo admite caras planas.")
        o = m[:3, :3] @ plano.origen + m[:3, 3]
        n = np.linalg.inv(m[:3, :3]).T @ plano.normal
        pares.append((c, geo.Plano.desde_marco(o, n, m[:3, :3] @ plano.u)))
    if caras and np.allclose(m[:3, :3], np.eye(3), atol=1e-12, rtol=0):
        n, empalmes = _empalmes_del_borde(forma, caras)
        if empalmes:
            dist = float(m[:3, 3] @ n)
            if abs(dist) > 1e-9 and np.linalg.norm(m[:3, 3] - n * dist) < 1e-9:
                try:
                    return _trasladar_caras(forma, list(caras) + empalmes, n, dist)
                except geo.ErrorGeometria:
                    pass        # vía especial: si falla, sigue el camino de siempre (sin mostrar su error)
    try:
        return _reemplazar(forma, pares)
    except geo.ErrorGeometria as e:
        if "no corta" in str(e):
            return forma            # el movimiento deja las caras en su mismo plano
        raise


# ---------------------------------------------------------------- división
def _cortes_proyectados(herramienta, caras, tipo, direccion):
    """Aristas que parten las `caras` cuando la herramienta (aristas o una cara) se PROYECTA sobre ellas:
    "vector" a lo largo de `direccion` (cortes en los dos sentidos, uno por cada vez que cruza una cara) o
    "cercano" llevando cada punto de la herramienta al punto más cercano de la cara."""
    from . import curvas3d
    if isinstance(herramienta, TopoDS_Edge):
        origen = [herramienta]
    elif isinstance(herramienta, (list, tuple)):
        origen = [h for h in herramienta if isinstance(h, TopoDS_Edge)]
    elif isinstance(herramienta, TopoDS_Shape) and herramienta.ShapeType() != TopAbs_EDGE:
        origen = _aristas(herramienta)
    else:
        origen = []
    if not origen:
        raise geo.ErrorGeometria("Esa división pide curvas, aristas o una cara.")
    if tipo == "vector" and (direccion is None or np.linalg.norm(np.asarray(direccion, float)) < 1e-12):
        raise geo.ErrorGeometria("⚠ Elegí la dirección de proyección")
    cortes = []
    for cara in caras:
        for arista in origen:
            if tipo == "vector":
                cortes.extend(curvas3d.proyectar_vector(arista, cara, direccion, ambos=True))
                continue
            pts = curvas3d.proyectar_cercano(arista, cara)
            for a, b in zip(pts[:-1], pts[1:], strict=True):
                if np.linalg.norm(b - a) > 1e-7:
                    cortes.append(BRepBuilderAPI_MakeEdge(gp_Pnt(*a), gp_Pnt(*b)).Edge())
    return cortes


def dividir_cara(forma, caras, herramienta, *, extender=True, tipo="superficie", direccion=None):
    """Split Face: parte solo las `caras` elegidas con un plano, una cara o aristas.

    `tipo` (Split Type de Fusion): "superficie" (Split with Surface: la sección de la herramienta con cada cara),
    "vector" (Along Vector: la herramienta se proyecta sobre las caras a lo largo de `direccion`) o "cercano"
    (Closest Point: se proyecta al punto más cercano de cada cara).

    Se calcula la sección de la herramienta con cada cara y esas aristas parten la cara
    (BRepAlgoAPI_Splitter con aristas como herramienta: las vecinas no se tocan). Sin `extender`,
    la herramienta tiene que atravesar la cara por completo."""
    if not caras:
        raise geo.ErrorGeometria("Elegí las caras a dividir.")
    if tipo not in ("superficie", "vector", "cercano"):
        raise geo.ErrorGeometria(f"Tipo de división desconocido: {tipo}")
    if tipo == "cercano" and any(_plano_de_cara(c) is None for c in caras):
        raise geo.ErrorGeometria("«Punto más cercano» solo en caras planas.")
    if tipo != "superficie":
        cortes = _cortes_proyectados(herramienta, caras, tipo, direccion)
    elif isinstance(herramienta, TopoDS_Edge) or (isinstance(herramienta, (list, tuple)) and herramienta
                                                  and all(isinstance(h, TopoDS_Edge) for h in herramienta)):
        cortes = [herramienta] if isinstance(herramienta, TopoDS_Edge) else list(herramienta)
    else:
        herr = _herramienta_corte(herramienta, forma, extender)
        cortes = []
        for c in caras:
            sec = BRepAlgoAPI_Section(c, herr, True)
            if sec.IsDone():
                cortes.extend(_aristas(sec.Shape()))
    if not cortes:
        raise geo.ErrorGeometria("La herramienta no corta las caras elegidas.")
    antes = len(geo.caras(forma))
    resultado = _fusionar_costuras(_partir(forma, cortes))
    if len(geo.caras(resultado)) <= antes:
        raise geo.ErrorGeometria("La herramienta no atraviesa las caras elegidas"
                                 + ("." if extender else " (probá extenderla)."))
    return _validar(resultado, "Dividir cara")


def revisar_curvas(forma, reparar=True, limite=1.0):
    """(forma, dañada) antes de una booleana. B-2586: una arista cuya curva sobre una cara (pcurve) cae lejos de la
    arista 3D queda con una tolerancia de milímetros; el kernel toma como un solo punto todo lo que entra en ella y
    cortar, unir o intersecar pierden material sin avisar. Con `reparar` rehace esa curva sobre una copia; si no
    queda sana, devuelve la forma original y dañada=True. Sano = tolerancia de aristas hasta `limite` mm."""
    peor = ShapeAnalysis_ShapeTolerance()
    if not isinstance(forma, TopoDS_Shape) or peor.Tolerance(forma, 1, TopAbs_EDGE) <= limite:     # una malla no tiene curvas
        return forma, False
    if not reparar:
        return forma, True
    from OCP.ShapeFix import ShapeFix_Edge
    try:
        copia = BRepBuilderAPI_Copy(forma).Shape()
        for cara in geo.caras(copia):
            for e in _unicos(cara, TopAbs_EDGE):
                e = TopoDS.Edge(e)
                if BRep_Tool.Degenerated_s(e) or BRep_Tool.IsClosed_s(e, cara) or _desvio_pcurva(e, cara) <= limite:
                    continue
                BRep_Builder().UpdateEdge(e, None, cara, 1e-7)
                ShapeFix_ShapeTolerance().SetTolerance(e, 1e-7)
                ShapeFix_Edge().FixAddPCurve(e, cara, False, 1e-4)
                _afinar_pcurva(e, cara)
        if not geo.es_valida(copia):
            arreglo = ShapeFix_Shape(copia)
            arreglo.Perform()
            copia = arreglo.Shape()
        if peor.Tolerance(copia, 1, TopAbs_EDGE) <= limite and geo.es_valida(copia):
            return copia, False
    except Exception:  # noqa: BLE001 - OpenCascade lanza Standard_Failure: se sigue con la forma original
        pass
    return forma, True


def _afinar_pcurva(e, cara):
    """La curva sobre la cara que rehace ShapeFix queda a centésimas de milésima de mm: la cambia por la proyección exacta, si cae
    en el mismo lugar, y deja la tolerancia que de verdad hace falta (con 1e-7 a secas la forma podía dar inválida)."""
    hecha, desvio = BRep_Tool.CurveOnSurface_s(e, cara, 0.0, 1.0), _desvio_pcurva(e, cara, 200)
    rango = BRepAdaptor_Curve(e)
    f, u = rango.FirstParameter(), rango.LastParameter()
    try:
        exacta = GeomProjLib.Curve2d_s(BRep_Tool.Curve_s(e, 0.0, 1.0), f, u, BRep_Tool.Surface_s(cara), 1e-7)
        if exacta is not None and exacta.Value((f + u) / 2).Distance(hecha.Value((f + u) / 2)) < 1e-3:
            BRep_Builder().UpdateEdge(e, exacta, cara, 1e-7)
            if (nuevo := _desvio_pcurva(e, cara, 200)) < desvio:
                desvio = nuevo
            else:
                BRep_Builder().UpdateEdge(e, hecha, cara, 1e-7)
    except Exception:  # noqa: BLE001 - sin proyección exacta queda la de ShapeFix
        BRep_Builder().UpdateEdge(e, hecha, cara, 1e-7)
    ShapeFix_ShapeTolerance().SetTolerance(e, max(1e-7, 1.5 * desvio))


def _desvio_pcurva(arista, cara, puntos=5):
    """Distancia máxima (mm) entre la arista 3D y su curva sobre la cara."""
    c3, c2, sup = BRepAdaptor_Curve(arista), BRepAdaptor_Curve2d(arista, cara), BRepAdaptor_Surface(cara)
    peor = 0.0
    for t in np.linspace(c3.FirstParameter(), c3.LastParameter(), puntos):
        uv = c2.Value(float(t))
        peor = max(peor, sup.Value(uv.X(), uv.Y()).Distance(c3.Value(float(t))))
    return peor


def cortina_de_curvas(aristas, normal, forma, *, extender=True):
    """Curvas de un boceto como herramienta de Split Body (H-128): cada una se barre en la `normal` del boceto de lado
    a lado del cuerpo; con `extender`, además las puntas sueltas siguen derecho. Devuelve una herramienta por tramo."""
    n = np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    centro, diag = _centro(forma), _diagonal(forma)
    tramos, puntas = list(aristas), []
    for a in aristas:
        curva = BRepAdaptor_Curve(a)
        for t, sentido in ((curva.FirstParameter(), -1.0), (curva.LastParameter(), 1.0)):
            p, v = gp_Pnt(), gp_Vec()
            curva.D1(t, p, v)
            puntas.append((_np(p), sentido * _np(v)))
    if extender:
        for i, (p, v) in enumerate(puntas):
            largo = np.linalg.norm(v)
            if largo > 1e-12 and not any(np.linalg.norm(p - q) < 1e-6 for j, (q, _) in enumerate(puntas) if j != i):
                fin = p + v / largo * 2 * diag
                tramos.append(BRepBuilderAPI_MakeEdge(gp_Pnt(*map(float, p)), gp_Pnt(*map(float, fin))).Edge())
    alto = 2 * diag + max(abs(float((centro - p) @ n)) for p, _v in puntas)
    caras = []
    for a in tramos:
        abajo = geo.transformar(a, np.block([[np.identity(3), (-alto * n)[:, None]], [np.zeros((1, 3)), np.ones((1, 1))]]))
        # en un compuesto: `_herramienta_corte` la usa tal cual (un tramo recto no se agranda a un plano entero)
        caras.append(geo.compuesto([BRepPrimAPI_MakePrism(abajo, gp_Vec(*map(float, 2 * alto * n))).Shape()]))
    return caras


def dividir_cuerpo(forma, herramienta, *, extender=True):
    """Split Body: parte el cuerpo con un plano, una cara (extendida si se pide) o un cuerpo.
    Devuelve los sólidos —o, si el cuerpo es de superficie, sus caras o cascarones (SUP-2)— ordenados por centro."""
    return dividir_con_varias(forma, [herramienta], extender=extender)


def dividir_con_varias(forma, herramientas, *, extender=True):
    """`dividir_cuerpo` con varias herramientas en un mismo corte (H-127)."""
    herrs = [_herramienta_corte(h, forma, extender) for h in herramientas]
    herr = herrs[0]
    resultado = _partir(forma, herrs)
    piezas = geo.solidos(resultado)
    if not piezas:                                    # cuerpo de superficie
        piezas = [TopoDS.Shell(s) for s in _unicos(resultado, TopAbs_SHELL)]
        if len(piezas) < 2:
            piezas = geo.caras(resultado)
    if len(piezas) < 2:
        raise geo.ErrorGeometria("La herramienta no divide el cuerpo" + ("." if extender else " (probá extenderla)."))
    if geo.solidos(resultado):
        # B-184: una mitad de un cuerpo importado de STEP salía al revés (volumen negativo) y el paso daba ok
        piezas = [TopoDS.Solid(s.Reversed()) if geo.volumen(s) < 0 else s for s in piezas]
        total, partes = abs(geo.volumen(forma)), sum(geo.volumen(s) for s in piezas)
        if abs(partes - total) > 1e-2 * max(total, 1.0):        # la integración por defecto erra poco, el signo no
            raise geo.ErrorGeometria("Dividir: el cuerpo tiene la cáscara abierta.")

    def clave(s):
        superficie = not geo.solidos(s)
        c = geo.centro_masa(s, True) if superficie else geo.centro_directo(s)
        medida = geo.area(s) if superficie else geo.volumen(s)
        return (round(c[0], 6), round(c[1], 6), round(c[2], 6), round(medida, 6))
    try:
        return [_validar(s, "Dividir cuerpo") for s in sorted(piezas, key=clave)]
    except geo.ErrorGeometria:
        # B-2592: en paredes desfasadas (engranaje vaciado) el divisor deja caras inválidas y la booleana común no
        herramienta = herramientas[0]
        if len(herrs) > 1 or not (isinstance(herramienta, geo.Plano) and geo.solidos(forma)):
            raise
        piezas = _mitades_por_comun(forma, herr, herramienta.normal)
        if piezas is None:
            raise
        return [_validar(s, "Dividir cuerpo") for s in sorted(piezas, key=clave)]


def _mitades_por_comun(forma, cara, normal):
    """Los sólidos de cada lado de `cara` (plana, más grande que el cuerpo) como lo común con un bloque; None si no
    suman el volumen del cuerpo."""
    largo = 2 * _diagonal(forma)
    piezas = []
    for sentido in (1, -1):
        bloque = BRepPrimAPI_MakePrism(cara, gp_Vec(*(float(x) * sentido * largo for x in normal))).Shape()
        piezas += geo.solidos(geo.booleano(forma, bloque, "intersecar"))
    total = abs(geo.volumen(forma))
    if len(piezas) < 2 or abs(sum(geo.volumen(p) for p in piezas) - total) > 1e-3 * total:
        return None
    return piezas


def _herramientas_silueta(cara, d, diag):
    """Herramientas analíticas cuyo corte con la cara es su silueta (n·d = 0)."""
    sup = BRepAdaptor_Surface(cara)
    tipo = sup.GetType()
    if tipo == GeomAbs_Cylinder:
        ax = sup.Cylinder().Axis()
        a, p = _np(ax.Direction()), _np(ax.Location())
        dp = d - a * float(d @ a)
        if np.linalg.norm(dp) < 1e-9:
            return []
        return [_cara_plana(geo.Plano.desde_marco(p, dp, a), p, 2 * diag)]
    if tipo == GeomAbs_Sphere:
        c = _np(sup.Sphere().Location())
        return [_cara_plana(geo.Plano.desde_marco(c, d, (1, 0, 0)), c, 2 * diag)]
    if tipo == GeomAbs_Cone:
        cono = sup.Cone()
        pos = cono.Position()
        x, y, z = _np(pos.XDirection()), _np(pos.YDirection()), _np(pos.Direction())
        alfa, apice = cono.SemiAngle(), _np(cono.Apex())
        dx, dy, dz = float(d @ x), float(d @ y), float(d @ z)
        rho = math.hypot(dx, dy)
        if rho < 1e-12 or abs(math.tan(alfa) * dz / rho) >= 1:
            return []
        phi0, delta = math.atan2(dy, dx), math.acos(math.tan(alfa) * dz / rho)
        g = [math.sin(alfa) * (math.cos(u) * x + math.sin(u) * y) + math.cos(alfa) * z
             for u in (phi0 + delta, phi0 - delta)]
        n = np.cross(g[0], g[1])
        if np.linalg.norm(n) < 1e-12:
            return []
        return [_cara_plana(geo.Plano.desde_marco(apice, n, g[0]), apice, 2 * diag)]
    if tipo == GeomAbs_Torus:
        tor = sup.Torus()
        ax = tor.Position()
        a, c = _np(ax.Direction()), _np(ax.Location())
        dp = d - a * float(d @ a)
        if np.linalg.norm(dp) < 1e-9:
            return [_cara_plana(geo.Plano.desde_marco(c, a, (1, 0, 0)), c, 2 * diag)]
        if abs(float(d @ a)) < 1e-9:
            cil = gp_Cylinder(gp_Ax3(gp_Pnt(*c), gp_Dir(*a)), tor.MajorRadius())
            h = 2 * diag
            return [_cara_plana(geo.Plano.desde_marco(c, d, a), c, 2 * diag),
                    BRepBuilderAPI_MakeFace(cil, 0.0, 2 * math.pi, -h, h).Face()]
    return None


def _silueta_numerica(cara, d, n=40):
    """Silueta n·d = 0 por marching squares en el espacio (u, v) de la cara: aristas B-spline
    sobre la superficie (para toroides oblicuos y superficies libres)."""
    u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
    us, vs = np.linspace(u0, u1, n + 1), np.linspace(v0, v1, n + 1)

    def g(u, v):
        return float(_normal_en(cara, u, v)[1] @ d)

    G = np.array([[g(u, v) for v in vs] for u in us])

    def cruce(i, j, i2, j2):
        a, b = G[i, j], G[i2, j2]
        pa, pb = np.array([us[i], vs[j]]), np.array([us[i2], vs[j2]])
        for _ in range(3):               # secante sobre el lado de la grilla
            t = a / (a - b) if a != b else 0.5
            pm = pa + (pb - pa) * t
            gm = g(*pm)
            if abs(gm) < 1e-10:
                break
            if (gm > 0) == (a > 0):
                pa, a = pm, gm
            else:
                pb, b = pm, gm
        return pm

    puntos, vecinos = {}, {}
    for i in range(n):
        for j in range(n):
            lados = {("h", i, j): (i, j, i + 1, j), ("h", i, j + 1): (i, j + 1, i + 1, j + 1),
                     ("v", i, j): (i, j, i, j + 1), ("v", i + 1, j): (i + 1, j, i + 1, j + 1)}
            cortados = []
            for k, (a, b, c, e) in lados.items():
                if (G[a, b] > 0) != (G[c, e] > 0):
                    if k not in puntos:
                        puntos[k] = cruce(a, b, c, e)
                    cortados.append(k)
            for k1, k2 in zip(cortados[0::2], cortados[1::2], strict=False):
                vecinos.setdefault(k1, []).append(k2)
                vecinos.setdefault(k2, []).append(k1)
    superficie = BRep_Tool.Surface_s(cara)
    aristas, usados = [], set()
    for inicio in sorted(vecinos, key=lambda k: len(vecinos[k])):
        if inicio in usados:
            continue
        camino, actual = [inicio], inicio
        usados.add(inicio)
        while True:
            sig = [k for k in vecinos[actual] if k not in usados]
            if not sig:
                break
            actual = sig[0]
            usados.add(actual)
            camino.append(actual)
        if len(camino) < 2:
            continue
        arr = Array1_gp_Pnt2d(1, len(camino))
        for i, k in enumerate(camino, 1):
            arr.SetValue(i, gp_Pnt2d(*map(float, puntos[k])))
        curva = Geom2dAPI_PointsToBSpline(arr, 1, 3, GeomAbs_C2, 1e-7).Curve()
        arista = BRepBuilderAPI_MakeEdge(curva, superficie).Edge()
        BRepLib.BuildCurves3d_s(arista)
        aristas.append(arista)
    return aristas


def division_silueta(forma, direccion):
    """Silhouette Split (operación "Split Faces Only"): parte cada cara curva por su silueta vista
    desde `direccion` (lugar donde normal·dirección = 0). Cilindros, conos, esferas y toroides con
    vista axial o perpendicular: exacto (cortes con planos/cilindros). Toroides oblicuos y superficies
    libres: aproximado por marching squares (grilla 40x40 en u, v). Las caras planas no se parten."""
    d = np.asarray(direccion, float)
    if np.linalg.norm(d) < 1e-12:
        raise geo.ErrorGeometria("La dirección de vista no puede ser nula.")
    d = d / np.linalg.norm(d)
    diag = _diagonal(forma)
    resultado, partida = forma, False
    cortes = []
    for cara in geo.caras(forma):                       # 1) superficies analíticas: corte exacto
        if BRepAdaptor_Surface(cara).GetType() == GeomAbs_Plane:
            continue
        for h in _herramientas_silueta(cara, d, diag) or []:
            sec = BRepAlgoAPI_Section(cara, h, True)
            if sec.IsDone():
                cortes.extend(_aristas(sec.Shape()))
    if cortes:
        resultado, partida = _partir(forma, cortes), True
    divisor = BRepFeat_SplitShape(resultado)            # 2) resto: curvas numéricas sobre cada cara
    numericas = False
    for cara in geo.caras(resultado):
        if BRepAdaptor_Surface(cara).GetType() == GeomAbs_Plane or \
                _herramientas_silueta(cara, d, diag) is not None:
            continue
        for e in _silueta_numerica(cara, d):
            divisor.Add(e, cara)
            numericas = True
    if numericas:
        try:
            divisor.Build()
        except Exception:  # noqa: BLE001
            pass
        if not divisor.IsDone():
            raise geo.ErrorGeometria("⚠ No se pudo partir la cara por su silueta")
        resultado, partida = divisor.Shape(), True
    if not partida:
        raise geo.ErrorGeometria("El cuerpo no tiene silueta en esa dirección.")
    return _validar(_fusionar_costuras(resultado), "División por silueta")


def _es_hueco(forma):
    """¿El cuerpo está vaciado? (tiene una cavidad cerrada, o es de pared fina: espesor medio 2V/A bajo la cuarta
    parte de su lado menor). shortcut: heurística, no mide el espesor real; mejorar si hace falta."""
    if len(_unicos(forma, TopAbs_SHELL)) > 1:
        return True
    (x0, y0, z0), (x1, y1, z1) = geo.caja_envolvente(forma)
    return 2 * geo.volumen(forma) / geo.area(forma) < 0.25 * min(x1 - x0, y1 - y0, z1 - z0)


def division_silueta_cuerpo(forma, direccion, *, modo="solido"):
    """Silhouette Split con «Split Shelled Body» (modo "vaciado": el cuerpo tiene que estar vaciado) o «Split Solid
    Body» (modo "solido"): parte las caras por la silueta y, si esa línea de partición es plana, corta el cuerpo
    por su plano en dos. Devuelve los sólidos ordenados como `dividir_cuerpo`."""
    from . import curvas3d
    if modo not in ("vaciado", "solido"):
        raise geo.ErrorGeometria(f"Operación de silueta desconocida: {modo}")
    if modo == "vaciado" and not _es_hueco(forma):
        raise geo.ErrorGeometria("⚠ «Cuerpo vaciado» pide un cuerpo vaciado")
    d = np.asarray(direccion, float)
    d = d / np.linalg.norm(d)
    partida = division_silueta(forma, d)
    originales = geo.compuesto(_aristas(forma))
    pts = []
    for e in _aristas(partida):
        medio = curvas3d.muestrear(e, 2).astype(float)[1]
        v = BRepBuilderAPI_MakeVertex(gp_Pnt(*medio)).Vertex()
        if BRepExtrema_DistShapeShape(v, originales).Value() > 1e-5:       # arista nueva, no un trozo de una vieja
            pts.extend(curvas3d.muestrear(e, 8).astype(float))
    if not pts:
        raise geo.ErrorGeometria("El cuerpo no tiene silueta en esa dirección.")
    pts = np.array(pts)
    centro = pts.mean(axis=0)
    _, valores, vt = np.linalg.svd(pts - centro)
    if valores[-1] > 1e-6 * max(1.0, valores[0]):
        raise geo.ErrorGeometria("⚠ La línea de partición debe ser plana")
    normal = vt[-1]
    u = np.cross(normal, (0.0, 0.0, 1.0) if abs(normal[2]) < 0.9 else (1.0, 0.0, 0.0))
    return dividir_cuerpo(partida, geo.Plano.desde_marco(centro, normal, u / np.linalg.norm(u)))


# ---------------------------------------------------------------- supresión de caras
def quitar_caras(forma, caras):
    """Delete de caras en modelado directo (defeaturing): quita las caras y cierra el hueco
    prolongando las vecinas (agujeros, salientes, empalmes, chaflanes)."""
    if not caras:
        raise geo.ErrorGeometria("Elegí las caras a quitar.")
    df = BRepAlgoAPI_Defeaturing()
    df.SetShape(forma)
    for c in caras:
        df.AddFaceToRemove(c)
    df.SetRunParallel(False)
    df.Build()
    if not df.IsDone():
        raise geo.ErrorGeometria("⚠ Las vecinas no cierran el hueco")
    # Como Suprimir caras de Fusion: cura el hueco o falla (en Fusion, dejarlo abierto es otro comando, de superficies).
    # Con la tapa de una caja, el defeaturing da IsDone y devuelve el cuerpo tal cual sin borrar nada.
    if not all(df.IsDeleted(c) for c in caras):
        raise geo.ErrorGeometria("Esas caras no se pueden borrar: no cierran.")
    return _validar(df.Shape(), "Quitar caras")


# ---------------------------------------------------------------- PL6: quitar empalmes (defeaturing)
def _aristas_de_cara(cara):
    """Aristas de una cara en el orden en que las recorre el cuerpo (iterator de TopExp a lista)."""
    salida, it = [], TopExp_Explorer(cara, TopAbs_EDGE)
    while it.More():
        salida.append(TopoDS.Edge(it.Current()))
        it.Next()
    return salida


def caras_de_empalme(forma, radio_max):
    """«Remove Fillets» de Plasticity: qué caras del cuerpo son un empalme/redondeo, como las
    marcaría el comando. Criterio: cara CILÍNDRICA de radio <= radio_max que comparte al menos una
    arista RECTA con una cara plana — así entra el redondeo de una arista y queda afuera el agujero
    taladrado (toca al resto por aristas circulares). Devuelve [(cara, radio)], en el orden del cuerpo."""
    from . import referencias as refs
    caras = [TopoDS.Face(f) for f in _unicos(forma, TopAbs_FACE)]
    arista_caras = _ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    encontradas = []
    for cara in caras:
        f = refs.firma_cara(cara)
        if f.get("geom") != "cilindro" or f.get("radio", float("inf")) > radio_max:
            continue
        for e in _aristas_de_cara(cara):
            if refs.firma_arista(e).get("geom") != "linea":
                continue
            if any(not vecina.IsSame(cara) and refs.firma_cara(TopoDS.Face(vecina)).get("geom") == "plano"
                   for vecina in _padres(arista_caras, e)):
                encontradas.append((cara, f["radio"]))
                break
    return encontradas


def quitar_empalmes(forma, radio_max):
    """«Remove Fillets from Shell» de Plasticity: quita TODOS los empalmes (radio <= radio_max) de
    una vez con defeaturing y une lo que queda (la topología redundante de esquinas: UnifySameDomain).
    Devuelve (forma nueva, [(radio, cuántas caras)]) con los radios que sacó. Falla si no hay
    ninguno con ese filtro."""
    caras = caras_de_empalme(forma, radio_max)
    if not caras:
        raise geo.ErrorGeometria(f"⚠ No hay empalmes con radio <= {radio_max:g} mm")
    radios = {}
    for _cara, radio in caras:
        radios[radio] = radios.get(radio, 0) + 1
    nueva = quitar_caras(forma, [cara for cara, _r in caras])
    return geo.unificar_caras(nueva), sorted(radios.items())
