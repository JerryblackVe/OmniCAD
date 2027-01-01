# -*- coding: utf-8 -*-
"""
Núcleo geométrico: envoltorio fino sobre OpenCascade (paquete `cadquery-ocp`).

Por qué B-rep y OpenCascade: Fusion 360 trabaja sobre un kernel B-rep (Autodesk ShapeManager,
37 DLL ASM*232 y cuerpos `.smb` dentro del .f3d — informe_analisis.md §1 y §4). Un kernel
B-rep permite booleanos exactos y exportar STEP. OpenCascade es el kernel B-rep open source.

Unidades: milímetros y grados (los grados se pasan a radianes solo acá).
El resto de la aplicación no importa OCP directamente: todo pasa por este módulo y
por `perfiles.py`, así la capa de kernel queda aislada.
"""
import contextlib
import hashlib
import io
import itertools
import math
import os
import random
import struct
import time
import weakref
from collections import ChainMap
from contextvars import ContextVar
from functools import lru_cache, wraps

import numpy as np

# B-48: el paralelismo de OpenCascade se apaga con OMNICAD_SIN_PARALELO=1 para medir/aislar caídas nativas
# (reusa formas entre hilos). La ventana lo apaga al arrancar (`OmniCAD._booleanas_en_serie`); los procesos aparte
# leen solo esta variable y siguen en paralelo.
PARALELO = os.environ.get("OMNICAD_SIN_PARALELO", "").strip().lower() not in ("1", "si", "sí", "true", "on")
# Con varias corridas a la vez (scripts/turno.py en el servidor) cada una usaba un hilo por núcleo y se pisaban.
if os.environ.get("OMNICAD_HILOS", "").isdigit():
    from OCP.OSD import OSD_ThreadPool
    OSD_ThreadPool.DefaultPool_s().Init(int(os.environ["OMNICAD_HILOS"]))
# REN-15: «completa» revisa siempre el cuerpo entero; «comparar» revisa por partes Y entero, devuelve lo del entero y
# anota en DISCREPANCIAS cada «válido» por partes que el entero desmiente (la suite de la noche lo exige vacío).
VALIDACION = os.environ.get("OMNICAD_VALIDACION", "").strip().lower()
DISCREPANCIAS = []


@contextlib.contextmanager
def en_serie():
    """Booleanas sin el paralelismo de OpenCascade mientras dura el bloque (B-293: dentro de la ventana, la previa de
    Extruir con muchos perfiles cerraba la app con la booleana en paralelo; en serie tarda lo mismo)."""
    global PARALELO
    anterior, PARALELO = PARALELO, False
    try:
        yield
    finally:
        PARALELO = anterior


def lista_occ(lista):
    """Los elementos de una lista de OCP (TopTools_ListOfShape…) como lista de Python. Recorrerla con `for` cuesta
    ~0,5 ms fijos por recorrido (su iterador); con `islice` y el tamaño, ~5 µs (`bench_rendimiento.py frontera`)."""
    return list(itertools.islice(lista, lista.Size()))


def _iniciar_opencascade():
    global BRepAdaptor_Curve, BRepAdaptor_Surface, BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    global ShapeFix_Shape
    global BRepBndLib, BRepBuilderAPI_Copy, BRepBuilderAPI_GTransform, BRepBuilderAPI_NurbsConvert
    global BRepBuilderAPI_Transform, BRepCheck_Analyzer, BinTools, BinTools_FormatVersion
    global BRepClass3d_SolidClassifier, BRepExtrema_DistShapeShape, BRepGProp, BRepMesh_IncrementalMesh
    global BRepGProp_Domain, BRepGProp_Face, BRepGProp_Vinert, BRepGProp_VinertGK
    global BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
    global BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus, BRepTools, BRepTools_WireExplorer, BRep_Builder, BRep_Tool, Bnd_Box
    global GCPnts_TangentialDeflection, GProp_GProps, GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane
    global GeomAbs_Shape, GeomAbs_Sphere, GeomAbs_SurfaceOfExtrusion, GeomAbs_SurfaceOfRevolution, GeomAbs_Torus
    global Poly_Triangle, Poly_Triangulation, ShapeAnalysis_Surface
    global IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher
    global IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, ShapeUpgrade_ShapeDivideContinuity, ShapeUpgrade_UnifySameDomain, TopAbs_COMPOUND, TopAbs_COMPSOLID
    global TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_IN, TopAbs_ON, TopAbs_REVERSED, TopAbs_SHELL, TopAbs_SOLID
    global TopAbs_VERTEX, TopAbs_WIRE, TopExp, TopExp_Explorer, TopLoc_Location, TopoDS, TopoDS_Compound
    global TopoDS_Face, TopoDS_Iterator, TopoDS_Shell, TopoDS_Solid, _ANALITICAS, gp_Ax1, gp_Ax2, gp_Dir
    global gp_GTrsf, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec, gp_XYZ
    from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BinTools import BinTools, BinTools_FormatVersion
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_Copy, BRepBuilderAPI_GTransform, BRepBuilderAPI_NurbsConvert,
                                    BRepBuilderAPI_Transform)
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepGProp import (BRepGProp, BRepGProp_Domain, BRepGProp_Face, BRepGProp_Vinert,
                               BRepGProp_VinertGK)
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism,
                                 BRepPrimAPI_MakeRevol, BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeTorus)
    from OCP.Bnd import Bnd_Box
    from OCP.GCPnts import GCPnts_TangentialDeflection
    from OCP.GeomAbs import (GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Shape, GeomAbs_Sphere,
                             GeomAbs_SurfaceOfExtrusion, GeomAbs_SurfaceOfRevolution, GeomAbs_Torus)
    from OCP.GProp import GProp_GProps
    from OCP.Poly import Poly_Triangle, Poly_Triangulation
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    from OCP.ShapeFix import ShapeFix_Shape
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideContinuity, ShapeUpgrade_UnifySameDomain
    from OCP.TopAbs import (TopAbs_COMPOUND, TopAbs_COMPSOLID, TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_IN, TopAbs_ON,
                            TopAbs_REVERSED, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX, TopAbs_WIRE)
    from OCP.OCP.collections import (IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher,
                                     IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher)
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Face, TopoDS_Iterator, TopoDS_Shell, TopoDS_Solid
    from OCP.BRep import BRep_Builder
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_GTrsf, gp_Pnt, gp_Pnt2d, gp_Trsf, gp_Vec, gp_XYZ
    _ANALITICAS = (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus, GeomAbs_SurfaceOfExtrusion,
                   GeomAbs_SurfaceOfRevolution)


_iniciar_opencascade()


class ErrorGeometria(RuntimeError):
    pass


class ErrorRecursos(ErrorGeometria):
    """Se cortó por tiempo o faltó memoria: no es que el valor no se pueda (B-2056). Ningún plan B se lo traga."""


def sin_memoria(e):
    """¿La excepción `e` (de Python o de OpenCascade) es por falta de memoria?"""
    return isinstance(e, MemoryError) or any(t in f"{type(e).__name__} {e}" for t in ("OutOfMemory", "bad_alloc"))


# ---------------------------------------------------------------- planos de boceto
class Plano:
    """Plano de boceto: origen + ejes u, v y normal (como los planos de construcción de Fusion)."""
    DEFINICIONES = {
        # nombre: (normal, eje u)  →  eje v = normal × u
        "XY": ((0, 0, 1), (1, 0, 0)),
        "XZ": ((0, -1, 0), (1, 0, 0)),
        "YZ": ((1, 0, 0), (0, 1, 0)),
    }

    def __init__(self, nombre="XY", desplazamiento=0.0):
        if nombre not in self.DEFINICIONES:
            raise ErrorGeometria(f"Plano desconocido: {nombre}")
        n, u = self.DEFINICIONES[nombre]
        self.nombre = nombre
        self.normal = np.array(n, float)
        self.u = np.array(u, float)
        self.v = np.cross(self.normal, self.u)
        self.origen = self.normal * float(desplazamiento)

    def a_3d(self, u, v):
        return self.origen + self.u * u + self.v * v

    def pnt(self, u, v):
        return gp_Pnt(*map(float, self.a_3d(u, v)))

    def ax2(self, cu=0.0, cv=0.0):
        return gp_Ax2(self.pnt(cu, cv), gp_Dir(*self.normal), gp_Dir(*self.u))

    def dir_3d(self, du, dv):
        d = self.u * du + self.v * dv
        return d / (np.linalg.norm(d) or 1.0)

    @classmethod
    def desde_marco(cls, origen, normal, u, nombre="Cara"):
        """Plano libre (cara plana o plano de construcción): origen, normal y eje u (se ortonormaliza)."""
        n = np.asarray(normal, float)
        n = n / (np.linalg.norm(n) or 1.0)
        u = np.asarray(u, float)
        u = u - n * float(u @ n)
        if np.linalg.norm(u) < 1e-9:
            u = np.cross(n, (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0))
        p = cls.__new__(cls)
        p.nombre, p.normal, p.u = nombre, n, u / np.linalg.norm(u)
        p.v = np.cross(p.normal, p.u)
        p.origen = np.asarray(origen, float)
        return p

    def desplazado(self, distancia, nombre=None):
        return Plano.desde_marco(self.origen + self.normal * float(distancia), self.normal, self.u,
                                 nombre or self.nombre)

    def girado(self, grados, nombre=None):
        """El plano girado `grados` (regla de la mano derecha) alrededor de su eje u, que pasa por su origen."""
        t = math.radians(float(grados))
        normal = self.normal * math.cos(t) + np.cross(self.u, self.normal) * math.sin(t)
        return Plano.desde_marco(self.origen, normal, self.u, nombre or self.nombre)

    def a_uv(self, punto):
        d = np.asarray(punto, float) - self.origen
        return float(d @ self.u), float(d @ self.v)

    def marco(self):
        return {"origen": [float(c) for c in self.origen], "normal": [float(c) for c in self.normal],
                "u": [float(c) for c in self.u]}


def plano_de_cara(cara):
    """Plano de boceto sobre una cara plana (None si la cara no es plana).

    Ejes como al bocetar sobre una cara en Fusion: en caras verticales, v apunta hacia +Z (el boceto
    queda "derecho" al mirarlo); en caras horizontales, u sigue a +X. El origen es la proyección
    del origen del mundo sobre el plano (no depende del tamaño de la cara).
    """
    sup = BRepAdaptor_Surface(cara)
    if sup.GetType() != GeomAbs_Plane:
        return None
    pln = sup.Plane()
    d, loc = pln.Axis().Direction(), pln.Location()
    n = np.array([d.X(), d.Y(), d.Z()])
    if not pln.Position().Direct():         # ejes indirectos (tapas de una revolución): la normal es −eje
        n = -n
    if cara.Orientation() == TopAbs_REVERSED:
        n = -n
    return plano_desde_normal(n, (loc.X(), loc.Y(), loc.Z()))


def plano_desde_normal(n, punto):
    """Plano de boceto con normal saliente `n` que pasa por `punto`, con los ejes de `plano_de_cara`."""
    n = np.asarray(n, float)
    origen = n * float(n @ np.asarray(punto, float))
    if abs(n[2]) > 0.9:
        u = np.array([1.0, 0.0, 0.0])
    else:
        v = np.array([0.0, 0.0, 1.0]) - n * n[2]
        u = np.cross(v / np.linalg.norm(v), n)
    return Plano.desde_marco(origen, n, u)


def _dir(v):
    return gp_Dir(*map(float, v))


# ---------------------------------------------------------------- primitivas
def _primitiva(constructor, que):
    """La forma del constructor de OCC, comprobada: con medidas extremas (radio de 5e8 mm o de 1e-7 mm) el kernel
    devuelve una forma inválida sin avisar, o lanza Standard_DomainError (caja de 1e-8 mm)."""
    try:
        forma = constructor().Shape()
    except Exception:  # noqa: BLE001 — Standard_DomainError / Standard_ConstructionError de OCC
        forma = None
    if forma is None or not es_valida(forma):
        raise ErrorGeometria(f"{que}: medidas demasiado grandes o chicas.")
    return forma


def caja(ancho, largo, alto, origen=(0, 0, 0)):
    if min(ancho, largo, alto) <= 0:
        raise ErrorGeometria("Las medidas de la caja deben ser positivas.")
    return _primitiva(lambda: BRepPrimAPI_MakeBox(gp_Pnt(*map(float, origen)), float(ancho), float(largo),
                                                  float(alto)), "la caja")


def cilindro(radio, alto, base=(0, 0, 0), eje=(0, 0, 1)):
    if radio <= 0 or alto <= 0:
        raise ErrorGeometria("Radio y alto del cilindro deben ser > 0.")
    exigir_longitud(alto, "El alto del cilindro")      # B-1397: con 1e-9 el kernel lo daba por válido, de volumen 0
    return _primitiva(lambda: BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*map(float, base)), _dir(eje)), float(radio),
                                                       float(alto)), "el cilindro")


def esfera(radio, centro=(0, 0, 0)):
    if radio <= 0:
        raise ErrorGeometria("El radio de la esfera debe ser positivo.")
    return _primitiva(lambda: BRepPrimAPI_MakeSphere(gp_Pnt(*map(float, centro)), float(radio)), "la esfera")


def toroide(radio_mayor, radio_menor, centro=(0, 0, 0), eje=(0, 0, 1)):
    if radio_menor <= 0 or radio_mayor <= radio_menor:
        raise ErrorGeometria("Toroide: radio mayor > radio menor > 0.")
    return _primitiva(lambda: BRepPrimAPI_MakeTorus(gp_Ax2(gp_Pnt(*map(float, centro)), _dir(eje)),
                                                    float(radio_mayor), float(radio_menor)), "el toroide")


# ---------------------------------------------------------------- operaciones
def trasladar(forma, vector):
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(*map(float, vector)))
    return BRepBuilderAPI_Transform(forma, t, True).Shape()


def rotar(forma, punto, eje, angulo_grados):
    if not np.linalg.norm(np.asarray(eje, float)) > 0:
        raise ErrorGeometria("El eje de giro no puede ser (0, 0, 0).")
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(*map(float, punto)), _dir(eje)), math.radians(angulo_grados))
    return BRepBuilderAPI_Transform(forma, t, True).Shape()


def transformar(forma, matriz):
    """Aplica una matriz 4x4 rígida (rotación + traslación; también escala uniforme)."""
    m = np.asarray(matriz, float)
    if m.shape not in ((3, 4), (4, 4)):
        raise ErrorGeometria("La matriz debe ser de 4×4 (o 3×4).")
    g = m[:3, :3].T @ m[:3, :3]                          # rígida o con escala uniforme: columnas ortogonales y del mismo largo
    if not g[0, 0] > 1e-18 or not np.allclose(g, g[0, 0] * np.eye(3), rtol=1e-6, atol=1e-12):
        raise ErrorGeometria("Gira, mueve o escala parejo, sin deformar.")
    t = gp_Trsf()
    t.SetValues(*m[0, :4], *m[1, :4], *m[2, :4])
    return BRepBuilderAPI_Transform(forma, t, True).Shape()


def cara_de_plano(plano, tam=1e4):
    """Cara cuadrada grande sobre un plano (para usar un plano de construcción como límite o herramienta)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.gp import gp_Pln
    return BRepBuilderAPI_MakeFace(gp_Pln(plano.ax2().Location(), gp_Dir(*map(float, plano.normal))),
                                   -tam, tam, -tam, tam).Face()


LONGITUD_MINIMA = 1e-6   # mm: OCC no construye un prisma de 1e-7 mm (su Precision::Confusion); desde 2e-7 sí


def rechazar_radio_de_arco(arista, radio):
    """B-290: empalmar un arco ABIERTO con su mismo radio hace caer el proceso (access violation en
    `BRepFilletAPI_MakeFillet.Build`); un círculo cerrado (la tapa de un cilindro) sí anda y deja una cúpula."""
    from OCP.GeomAbs import GeomAbs_Circle
    c = BRepAdaptor_Curve(arista)
    if c.GetType() == GeomAbs_Circle and not c.IsClosed() and abs(c.Circle().Radius() - radio) <= 1e-6 * radio:
        raise ErrorGeometria(f"Empalme de {radio:g} mm: es igual al del arco.")


def _arista_analitica(arista, tol=1e-6):
    """La misma arista con curva recta, circular o elíptica si su curva lo es dentro de `tol` mm (None si no):
    `GeomConvert_CurveToAnaCurve`, con los vértices originales."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Ellipse, GeomAbs_Line
    from OCP.GeomConvert import GeomConvert_ConvType, GeomConvert_CurveToAnaCurve
    curva = BRep_Tool.Curve_s(arista, 0.0, 0.0)
    if curva is None:
        return None
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
    f, l = curva.FirstParameter(), curva.LastParameter()
    v1, v2 = TopExp.FirstVertex_s(arista), TopExp.LastVertex_s(arista)
    inicio, tangente = curva.Value(f), curva.DN(f, 1)
    for tipo in (GeomAbs_Line, GeomAbs_Circle, GeomAbs_Ellipse):
        nueva = GeomConvert_CurveToAnaCurve.ComputeCurve_s(curva, tol, f, l, 0.0, 0.0, 0.0,
                                                            GeomConvert_ConvType.GeomConvert_Target, tipo)
        if nueva is None:
            continue
        u = GeomAPI_ProjectPointOnCurve(inicio, nueva).LowerDistanceParameter()
        if nueva.DN(u, 1).Dot(tangente) < 0:                # la curva nueva puede venir con el sentido dado vuelta
            nueva = nueva.Reversed()
        # cerrada (círculo o elipse entera): la curva completa; abierta: entre los mismos vértices
        hecha = BRepBuilderAPI_MakeEdge(nueva) if v1.IsSame(v2) else BRepBuilderAPI_MakeEdge(nueva, v1, v2)
        if hecha.IsDone():
            e = hecha.Edge()
            e.Orientation(arista.Orientation())
            return e
    return None


def proyectar_sobre_plano(forma, direccion, plano):
    """Proyección oblicua de una forma (cara, alambre o compuesto) sobre un plano a lo largo de una dirección.
    Es el «Inicio › Objeto» de Fusion (Start = Object): la base de la extrusión queda sobre la cara o el plano
    elegido, no sobre el plano del perfil. `plano`: `geo.Plano`; `direccion`: la normal de extrusión."""
    n = np.asarray(direccion, float)
    n = n / np.linalg.norm(n)
    m = np.asarray(plano.normal, float)
    m = m / np.linalg.norm(m)
    den = float(n @ m)
    if abs(den) < 1e-9:
        raise ErrorGeometria("El plano inicial es paralelo a la extrusión.")
    a = np.eye(3) - np.outer(n, m) / den                     # p → p + n·((o − p)·m)/(n·m)
    b = n * (float(np.asarray(plano.origen, float) @ m) / den)
    g = gp_GTrsf()
    for i in range(3):
        for j in range(3):
            g.SetValue(i + 1, j + 1, float(a[i, j]))
    g.SetTranslationPart(gp_XYZ(*map(float, b)))
    proyectada = BRepBuilderAPI_GTransform(forma, g, True).Shape()
    if forma.ShapeType() == TopAbs_FACE:
        # La superficie queda B-spline; el resto del programa reconoce las caras planas por su superficie
        # (conicidad, «Al objeto», el desfase), así que la cara se rehace sobre el plano objetivo. Antes de cambiar
        # las aristas: `OuterWire_s` elige el lazo exterior por sus curvas 2D, que las aristas nuevas no traen.
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCP.gp import gp_Pln
        exterior = BRepTools.OuterWire_s(TopoDS.Face(proyectada))
        mf = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*map(float, plano.origen)), gp_Dir(*map(float, m))), exterior,
                                     True)
        for w in _explorar(proyectada, TopAbs_WIRE):
            if not TopoDS.Wire(w).IsSame(exterior):
                mf.Add(TopoDS.Wire(w))
        proyectada = mf.Face()
    # La transformación afín deja aristas B-spline aproximadas (el círculo r5 a 30° daba 0,4 % más de área): la
    # imagen afín de recta, círculo y elipse es otra igual, así que se vuelven analíticas, con los mismos vértices
    # para que los alambres sigan cerrados.
    from OCP.BRepTools import BRepTools_ReShape
    cambios = BRepTools_ReShape()
    for e in _explorar(proyectada, TopAbs_EDGE):
        nueva = _arista_analitica(TopoDS.Edge(e))
        if nueva is not None:
            cambios.Replace(e, nueva)
    return cambios.Apply(proyectada)


def exigir_longitud(valor, que, minimo=LONGITUD_MINIMA):
    """Error claro si una distancia de extrusión (en valor absoluto) es menor que `minimo`: el kernel
    fallaría con «BRepSweep_Prism::Constructor». `que`: «La distancia de extrusión», «La profundidad…»."""
    if abs(valor) < minimo:
        raise ErrorGeometria(f"{que}: mínimo {minimo:.6f} mm, recibió {valor:g} mm.")


def exigir_distancias_extrusion(direccion, distancia1, distancia2=None, medida="mitad"):
    """Revisa las distancias de una extrusión por distancia con el nombre de su campo y el valor que se escribió, no
    el largo de cada prisma (la simétrica «mitad» arma uno del doble). En la simétrica con medida total cada lado mide
    la mitad: ahí el mínimo se duplica."""
    exigir_longitud(distancia1, "La distancia de extrusión")
    if direccion == "dos_lados":
        exigir_longitud(distancia2, "La distancia del lado 2")
    elif direccion == "simetrica" and medida == "total":
        exigir_longitud(distancia1, "La distancia total de la extrusión simétrica", 2 * LONGITUD_MINIMA)


def desfasar_cara(cara, distancia, esquinas="redondas"):
    """Offset de una cara plana (> 0 la agranda, < 0 la achica; ver `desfase_aristas.desfasar_cara`)."""
    from .desfase_aristas import desfasar_cara as hecho     # desfase_aristas importa este módulo: se pide al usarla
    return hecho(cara, distancia, esquinas)


def solevar(secciones, reglada=False, cerrada=False):
    """Sólido por solevación entre secciones (caras, alambres o aristas, en orden; un punto puede ir al inicio o al
    final). Equivale a Loft de Fusion: `reglada` une con rectas, `cerrada` vuelve de la última a la primera. Sin
    carriles, línea central ni condiciones de extremo: para eso, la operación Solevar. Ver `solevar` del módulo
    `solidos_crear_solevacion`."""
    from .solidos_crear_solevacion import solevar as hecho  # ese módulo importa este: se pide al usarla
    return hecho(secciones, reglada=reglada, cerrada=cerrada)


def texto_a_caras(texto, fuente="Arial", altura=5.0, negrita=False, cursiva=False):
    """Caras de las letras de `texto` sobre el plano XY (z = 0), con el origen en la esquina izquierda de la línea
    base, listas para `extruir`. `altura` es el tamaño de la fuente en mm; los huecos de letras como «O» o «8»
    quedan como agujeros de su cara. Equivale a Texto de boceto + Extruir de Fusion. Levanta ErrorGeometria si la
    fuente no existe o el texto no dibuja ninguna letra (vacío o solo espacios)."""
    from . import perfiles as pf                    # perfiles importa este módulo: se pide al usarla
    prims = pf.contornos_texto(texto, fuente, altura, negrita, cursiva)
    letras = pf.letras_de_texto(pf.detectar([(p[0], 1) + tuple(p[2:]) for p in prims], Plano("XY")), {1})
    if not letras:
        raise ErrorGeometria(f"El texto «{texto}» no dibuja ninguna letra.")
    return [c.cara for c in letras]


def extruir(caras, normal, distancia, simetrica=False):
    """Extrusión de una o más caras planas (equivalente a ExtrudeFeature con DistanceExtentDefinition
    o SymmetricExtentDefinition). Distancia negativa = sentido contrario a la normal."""
    exigir_longitud(distancia, "La distancia de extrusión")
    n = np.asarray(normal, float) / np.linalg.norm(normal)
    unidas = _unir_caras_coplanares(caras)
    caras = unidas or caras
    solidos = []
    for cara in caras:
        base = cara
        if simetrica:
            base = trasladar(cara, -n * abs(distancia) / 2)
            vec = n * abs(distancia)
        else:
            vec = n * distancia
        solidos.append(BRepPrimAPI_MakePrism(base, gp_Vec(*map(float, vec))).Shape())
    if unidas is not None and len(solidos) > 1:
        cajas = [_caja_occ(c, 1e-6, holgada=True) for c in unidas]
        if all(a is not None and b is not None and a.IsOut(b) for i, a in enumerate(cajas) for b in cajas[i + 1:]):
            return compuesto(solidos)       # regiones que ni se tocan: sus prismas no necesitan la booleana
    return unir_todos(solidos)


def _unir_caras_coplanares(lista):
    """Une en su plano varias caras coplanares (las regiones vecinas de un boceto). Extruir la región unida da el mismo
    sólido que unir los prismas, sin la booleana 3D: 17 letras de un SVG con splines, 2,1 s → 0,13 s (P-120).
    None si no son coplanares o la unión plana no sale creíble: entonces se unen los prismas como siempre."""
    if len(lista) < 2 or any(c.ShapeType() != TopAbs_FACE for c in lista):
        return None
    lista = [TopoDS.Face(c) for c in lista]      # hay quien pasa la cara como TopoDS_Shape (las letras de calibración)
    planos = [plano_de_cara(c) for c in lista]
    if any(p is None for p in planos):
        return None
    n0, o0 = np.asarray(planos[0].normal, float), np.asarray(planos[0].origen, float)
    if any(abs(abs(float(np.dot(p.normal, n0))) - 1.0) > 1e-9 or abs(float(np.dot(np.asarray(p.origen) - o0, n0))) > 1e-7
           for p in planos):
        return None
    from OCP.collections import List_TopoDS_Shape
    try:
        args, herr = List_TopoDS_Shape(), List_TopoDS_Shape()
        args.Append(lista[0])
        for c in lista[1:]:
            herr.Append(c)
        op = BRepAlgoAPI_Fuse()
        op.SetArguments(args)
        op.SetTools(herr)
        op.Build()
        if not op.IsDone() or op.Shape().IsNull():
            return None
        unidas = caras(unificar_caras(op.Shape()))
        areas = [area(c) for c in lista]
        total = sum(area(c) for c in unidas)
    except Exception:  # noqa: BLE001 — si la unión plana no puede, quedan los prismas de siempre
        return None
    tol = 1e-6 * sum(areas)
    if not unidas or any(plano_de_cara(c) is None for c in unidas) or not max(areas) - tol <= total <= sum(areas) + tol:
        return None
    return unidas


def exigir_angulo_revolucion(angulo_grados):
    """Rechaza un ángulo nulo de Revolución de Fusion, antes de construir geometría."""
    if abs(angulo_grados) < 1e-9:
        raise ErrorGeometria("El ángulo de revolución no puede ser cero.")
    if abs(angulo_grados) > 360 + 1e-9:         # B-468: como Fusion, una vuelta completa es el tope
        raise ErrorGeometria("El ángulo de revolución no puede ser > 360°.")


def revolver(caras, punto_eje, dir_eje, angulo_grados):
    """Revolución de caras alrededor de un eje (equivalente a RevolveFeature con AngleExtentDefinition)."""
    exigir_angulo_revolucion(angulo_grados)
    if abs(angulo_grados) > 360.0 + 1e-6:
        raise ErrorGeometria("Revolución: más de 360° y la vuelta se pisa.")
    ang = math.radians(max(-360.0, min(360.0, angulo_grados)))
    eje = gp_Ax1(gp_Pnt(*map(float, punto_eje)), _dir(dir_eje))
    solidos = []
    # Sin el atajo del compuesto de `extruir`: dos regiones separadas pueden barrer el mismo espacio al girar.
    for c in _unir_caras_coplanares(caras) or caras:
        rev = BRepPrimAPI_MakeRevol(c, eje, ang)
        if not rev.IsDone():        # OCC lo marca así cuando el sólido se cortaría a sí mismo
            raise ErrorGeometria("El perfil cruza el eje: que quede de un lado.")
        forma = rev.Shape()
        if sin_volumen(forma):
            raise ErrorGeometria("No genera un sólido: el eje es perpendicular.")
        solidos.append(forma)
    return unir_todos(solidos)


def _segmentar_tubo_cerrado(forma):
    """Divide longitudinalmente el lateral B-spline de un tubo antes de clasificarlo en una booleana.

    B-52: un lateral cerrado que recorre varias vueltas confunde al BOP al cruzar un toroide;
    dividir su dominio conserva la superficie y permite clasificar cada tramo por separado.
    shortcut: solo tubos de tres caras; ampliar a otros barridos cuando haya un reproductor.
    """
    from OCP.GeomAbs import GeomAbs_BSplineSurface
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideArea

    cs = caras(forma)
    if len(cs) != 3:
        return forma
    for cara in cs:
        sup = BRepAdaptor_Surface(cara)
        if (sup.GetType() != GeomAbs_BSplineSurface or not sup.IsUClosed() or sup.IsVClosed()
                or sup.BSpline().NbVPoles() <= 4 * sup.BSpline().NbUPoles()):
            continue
        # Dos tramos por intervalo de nudos del barrido, sin aproximar ni mover sus caras.
        cantidad = 2 * (sup.BSpline().NbVKnots() - 1)
        division = ShapeUpgrade_ShapeDivideArea(forma)
        division.SetSplittingByNumber(True)
        division.NbParts = cantidad
        division.SetNumbersUVSplits(1, cantidad)
        division.Perform()
        resultado = division.Result()
        if (resultado.IsNull() or not es_valida(resultado)
                or abs(volumen_exacto(resultado) - volumen_exacto(forma)) > 1e-6 * abs(volumen_exacto(forma))):
            return forma                  # no se pudo dividir sin alterar nada: la booleana sigue como antes
        return resultado
    return forma


def _sin_desfasadas(forma):
    """`forma` con sus caras desfasadas (la pared de un Vaciado, Desfasar cara o Engrosar de una spline) pasadas a
    B-spline, o la misma forma si no tiene (B-2402, ver `_booleana_verificada`)."""
    if not _tiene_cara_desfasada(forma):
        return forma
    from OCP.ShapeCustom import ShapeCustom
    convertida = ShapeCustom.ConvertToBSpline_s(forma, False, False, True, False)    # solo las desfasadas
    # A veces queda una arista de rango infinito (lo que cose un MakerVolume) y el núcleo revienta con ella. BRepCheck no
    # sirve de filtro: marca inválidas conversiones que las booleanas intersecan bien.
    rota = any(max(map(abs, BRep_Tool.Range_s(TopoDS.Edge(a)))) > 1e50 for a in _aristas_unicas(convertida))
    if rota:
        return forma
    from OCP.GeomAbs import GeomAbs_OffsetSurface
    for antes, despues in zip(caras(forma), caras(convertida), strict=True):
        if BRepAdaptor_Surface(antes).GetType() == GeomAbs_OffsetSurface:
            BRep_Builder().UpdateFace(despues, _MARCA_PARED)
    return convertida


# Tolerancia de cara que marca la pared ya convertida: la heredan los trozos de las booleanas y la guarda el BREP, así la
# booleana siguiente se sabe sobre una pared de esas y no sobre cualquier B-spline (en una rosca los rayos erran).
# shortcut: Escalar cambia la tolerancia y borra la marca; si molesta, marcar también el resultado de Escalar.
_MARCA_PARED = 1.0007193e-7


def _tiene_pared_convertida(*formas):
    return any(abs(BRep_Tool.Tolerance_s(c) - _MARCA_PARED) < 1e-13 for f in formas for c in caras(f))


# B-2425: la pared que crea un Vaciado de un cuerpo con caras no analíticas lleva otra marca: contra ella el kernel dejó
# media pared sin cortar y callado aun sin desfasadas (padel: el interior son cilindros y planos). Aparte de
# `_MARCA_PARED`, que además cambia cómo se mide el volumen.
_MARCA_VACIADO = 1.0007291e-7


def marcar_vaciado(forma, resultado):
    """Marca las caras nuevas de `resultado`, el Vaciado de `forma`, para que las booleanas las contraprueben."""
    analiticas = (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus)
    if all(BRepAdaptor_Surface(c).GetType() in analiticas for c in caras(forma)):
        return resultado
    viejas = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(forma, TopAbs_FACE, viejas)
    for cara in caras(resultado):       # las que comparte con la entrada no se tocan (B-39)
        if BRep_Tool.Tolerance_s(cara) <= _MARCA_VACIADO and not viejas.Contains(cara):
            BRep_Builder().UpdateFace(cara, _MARCA_VACIADO)
    return resultado


def _hay_que_contraprobar(*formas):
    """¿Alguna trae una pared convertida a B-spline o la de un Vaciado marcado?"""
    return any(min(abs(t - _MARCA_PARED), abs(t - _MARCA_VACIADO)) < 1e-13
               for f in formas for c in caras(f) for t in (BRep_Tool.Tolerance_s(c),))


def _girar_costura(herramienta, grados):
    """`herramienta` con cada sólido de cilindros y conos coaxiales (un agujero) girado sobre su eje: el mismo sólido
    con la costura en otro lado, o None si ninguno es así. B-2425: con la costura hacia un lado el kernel dejaba media
    pared sin cortar."""
    piezas, giradas = solidos(herramienta), 0
    for i, solido in enumerate(piezas):
        eje, planos = None, []
        for cara in caras(solido):
            sup = BRepAdaptor_Surface(cara)
            tipo = sup.GetType()
            if tipo == GeomAbs_Plane:
                planos.append(sup.Plane().Axis())
                continue
            if tipo == GeomAbs_Cylinder:
                propio = sup.Cylinder().Axis()
            elif tipo == GeomAbs_Cone:
                propio = sup.Cone().Axis()
            else:
                break
            if eje is None:
                eje = propio
            elif not eje.IsCoaxial(propio, 1e-7, 1e-6) and not eje.IsCoaxial(propio.Reversed(), 1e-7, 1e-6):
                break
        else:
            if eje is not None and all(eje.IsParallel(n, 1e-7) for n in planos):
                giro = gp_Trsf()
                giro.SetRotation(eje, math.radians(grados))
                piezas[i] = BRepBuilderAPI_Transform(solido, giro, True).Shape()
                giradas += 1
    if not giradas:
        return None
    return piezas[0] if len(piezas) == 1 else compuesto(piezas)


_HOLGURA_LAZO = 0.05    # mm


def _holgar_lazos(resultado):
    """B-2402: la pared desfasada de un Vaciado puede cruzarse consigo misma en un lazo de centésimas (engranaje, junto
    a la raíz del diente; BRepCheck no lo ve en la entrada). Al cortar ahí, el contorno queda con un salto en el plano de
    la cara y un sólido bueno sale «inválido». Holga los vértices de esas caras; si con eso no queda válido del todo,
    devuelve `resultado` tal cual."""
    if resultado.IsNull() or BRepCheck_Analyzer(resultado).IsValid():
        return resultado
    copia = BRepBuilderAPI_Copy(resultado).Shape()      # los vértices pueden ser los de las entradas (B-39)
    revision = BRepCheck_Analyzer(copia)
    for cara in caras(copia):
        if not revision.IsValid(cara):
            for vertice in _subformas_unicas(cara, TopAbs_VERTEX):
                BRep_Builder().UpdateVertex(TopoDS.Vertex(vertice), _HOLGURA_LAZO)      # solo agranda
    return copia if BRepCheck_Analyzer(copia).IsValid() else resultado


def _booleana(objetivo, herramienta, operacion, *, paralelo=True, fuzzy=0.0, invertir=False, nurbs=False, sanar=False,
              pegar=False, obb=False, con_historial=False, varias=False, unificar=True, revision_aristas=None,
              holgar=False):
    """Una pasada del kernel (BOP). `invertir` cambia objetivo y herramienta (solo 'unir' e 'intersecar', que son
    simétricas); `fuzzy` es la tolerancia difusa en mm; `paralelo=False` corre en un solo hilo; `nurbs` pasa la
    herramienta a B-spline (misma forma, otro algoritmo de intersección: el de toro contra cilindro falla); `sanar`
    repara el resultado con ShapeFix (sólidos inválidos que el kernel devuelve sin quejarse); `pegar` activa el modo
    pegado (GlueShift: las caras que solo se tocan no se recomputan); `obb` usa la caja envolvente orientada para
    descartar intersecciones.
    `holgar`: ver `_holgar_lazos`.
    `con_historial`: devuelve también las copias de caras de las entradas que no cambiaron, para su revisión.
    `varias`: cada sólido de `herramienta` entra como herramienta propia (un compuesto de sólidos que se tocan no
    sirve de argumento). `unificar=False` deja las caras partidas como las da el kernel (B-537: juntarlas invalidaba
    una unión que el kernel había hecho bien)."""
    entradas = (objetivo, herramienta)
    clases = {"unir": BRepAlgoAPI_Fuse, "cortar": BRepAlgoAPI_Cut, "intersecar": BRepAlgoAPI_Common}
    from OCP.collections import List_TopoDS_Shape
    if nurbs:
        herramienta = BRepBuilderAPI_NurbsConvert(herramienta, True).Shape()
    if invertir:
        objetivo, herramienta = herramienta, objetivo
    args, herr = List_TopoDS_Shape(), List_TopoDS_Shape()
    args.Append(_segmentar_tubo_cerrado(objetivo))
    for h in solidos(herramienta) if varias else [herramienta]:
        herr.Append(_segmentar_tubo_cerrado(h))
    op = clases[operacion]()
    op.SetArguments(args)
    op.SetTools(herr)
    op.SetRunParallel(paralelo and PARALELO)   # OpenCascade reparte el trabajo en varios núcleos (1,9–2× medido)
    op.SetNonDestructive(True)   # B-48: si no, el kernel escribe en las entradas (formas del documento), en paralelo
    if fuzzy:
        op.SetFuzzyValue(fuzzy)
    if pegar:
        from OCP.BOPAlgo import BOPAlgo_GlueShift
        op.SetGlue(BOPAlgo_GlueShift)
        op.SetCheckInverted(False)   # B-972b: 0,1 s de 1,7 en «paleta lucia»; el pegado siempre se revisa por volumen
    if obb:
        op.SetUseOBB(True)
    op.Build()
    if not op.IsDone():
        raise ErrorGeometria(f"La operación '{operacion}' falló en el kernel.")
    resultado = op.Shape()
    if sanar:
        # Copia ANTES de ShapeFix: el resultado comparte topología con las entradas y ShapeFix repara «in place»,
        # dejando inválida la forma viva que llamó (B-39: después el guard de entradas tapaba el problema).
        resultado = sanar_forma(resultado)
    intactas = ()
    if unificar and con_historial:
        resultado, intactas = _unificar_caras(resultado, entradas)
    elif unificar:
        resultado = unificar_caras(resultado)
    resultado = _quitar_cables_colgados(resultado, revision_aristas)
    if holgar:
        resultado = _holgar_lazos(resultado)
    return (resultado, intactas) if con_historial else resultado


# Reintentos de una booleana cuyo resultado no es creíble (B-39). Orden: lo que no cambia la geometría primero y, entre
# eso, lo que más rescata (B-567, en los tests: sin paralelo 164 de 209, sin unificar 17, sanar 3).
_REINTENTOS_BOOLEANA = (
    {"paralelo": False},                 # el modo paralelo del kernel a veces da un resultado distinto (1 de 15)
    {"unificar": False},                 # B-537: juntar las caras coplanares invalidaba una unión bien hecha
    {"sanar": True},                     # el kernel devolvía un sólido inválido sin avisar: ShapeFix lo deja válido
    {"invertir": True},                  # objetivo y herramienta intercambiados: otro camino de clasificación
    {"fuzzy": 1e-6},                     # tolerancia difusa: un contacto tangente casi exacto
    {"nurbs": True},                     # herramienta en B-spline: un toro cruzando un cilindro devolvía «sin contacto»
    {"fuzzy": 1e-5}, {"fuzzy": 1e-4},
    {"nurbs": True, "invertir": True},
    {"fuzzy": 1e-6, "sanar": True}, {"nurbs": True, "sanar": True},     # lo que salvó el volumen pero salió inválido
    {"pegar": True}, {"obb": True},                  # GlueShift y caja orientada: dos caminos de intersección distintos
)
# B-567: tope de los reintentos, en segundos, o el doble de la primera pasada si es más. En los tests ningún rescate pasó
# de 1,9 s (con la máquina quieta: el tope deja el triple para la carga); con caras libres que el kernel no logra unir,
# los 13 reintentos tardaban 34 s antes del error.
_TOPE_REINTENTOS_S = 6.0
# B-594: con una primera pasada así de lenta y como único problema aristas compartidas por más de dos caras, no se
# reintenta (roscas que se tocan: el reintento sin paralelo tardaba 7 s y todos daban las mismas aristas).
_PASADA_LENTA_S = 1.0
_TOPE_VOLUMEN_BOOLEANA = 1e-3     # parte del volumen de la pieza más chica que se tolera de más o de menos (más 1e-6 del total)
_RESOLUCION_BOOLEANA = 1e-5       # mm: debajo de esto una herramienta deja autointersecciones o partes sueltas (B-128)
_MUESTRAS_AFUERA = 16
_MUESTRAS_COMUN = (500, 4000)    # B-144: muestreo del común intermedio; la 2.ª etapa solo si la diferencia es ambigua
_MAX_PIEZAS_REVISADAS = 16


def _aristas_defectuosas(forma):
    """(aristas libres, aristas no manifold) de una forma: libre = una sola cara (que no es costura); no manifold =
    más de dos caras."""
    libres, no_manifold = _aristas_libres_y_no_manifold(forma)
    return len(libres), no_manifold


def _aristas_libres_y_no_manifold(forma):
    """Un solo mapa de incidencias para la limpieza y la validación."""
    try:
        vecinas = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()
        TopExp.MapShapesAndUniqueAncestors_s(forma, TopAbs_EDGE, TopAbs_FACE, vecinas)
        libres, no_manifold = [], 0
        for i in range(1, vecinas.Size() + 1):
            caras_vecinas = vecinas.FindFromIndex(i)
            cantidad = caras_vecinas.Size()
            if cantidad in (0, 2):
                continue               # caso habitual: no necesita pasar la arista de C++ a Python
            arista = TopoDS.Edge(vecinas.FindKey(i))
            if BRep_Tool.Degenerated_s(arista):
                continue
            if cantidad == 1:
                if not BRep_Tool.IsClosed_s(arista, TopoDS.Face(caras_vecinas.First())):
                    libres.append(arista)
            else:
                no_manifold += 1
        return libres, no_manifold
    except Exception:  # noqa: BLE001 — si falla el mapa nativo, contar las caras como antes
        return _aristas_libres_y_no_manifold_por_recorrido(forma)


def _aristas_libres_y_no_manifold_por_recorrido(forma):
    vecinas = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapesAndAncestors_s(forma, TopAbs_EDGE, TopAbs_FACE, vecinas)
    libres, no_manifold = [], 0
    for i in range(1, vecinas.Size() + 1):
        arista = TopoDS.Edge(vecinas.FindKey(i))
        if BRep_Tool.Degenerated_s(arista):
            continue
        unicas = []
        for f in lista_occ(vecinas.FindFromIndex(i)):
            if not any(f.IsSame(u) for u in unicas):
                unicas.append(f)
        if len(unicas) == 1 and not BRep_Tool.IsClosed_s(arista, TopoDS.Face(unicas[0])):
            libres.append(arista)
        elif len(unicas) > 2:
            no_manifold += 1
    return libres, no_manifold


def _volumenes_entrada(objetivo, herramienta):
    """(volumen del objetivo, de la herramienta) por integración exacta, medidos ANTES de la booleana: el kernel
    puede invertir la orientación de una entrada al correr (el volumen de la herramienta pasa a negativo). None si
    alguna tiene superficies libres, donde la integración exacta puede errar mucho."""
    if any(es_forma_libre(f) or not solidos(f) for f in (objetivo, herramienta)):
        return None
    vols = tuple(abs(_integral(f, BRepGProp.VolumeProperties_s)) for f in (objetivo, herramienta))
    return vols if min(vols) > 1e-9 else None


_MAX_CONTORNOS_REVISADOS = 200   # BRepCheck clasifica los contornos de una cara de a pares: 3000 agujeros cuestan 11 s
_MAX_CARAS_REVISADAS = 200       # revisar también cáscaras y sólidos, sin penalizar los cuerpos grandes


def _caja_adentro(interior, exterior):
    """True si la caja `interior` entra en la caja `exterior`."""
    a0, a1, c0, c1 = exterior.CornerMin(), exterior.CornerMax(), interior.CornerMin(), interior.CornerMax()
    return (c0.X() >= a0.X() and c0.Y() >= a0.Y() and c0.Z() >= a0.Z()
            and c1.X() <= a1.X() and c1.Y() <= a1.Y() and c1.Z() <= a1.Z())


def _clasificador(solido):
    """Clasificador de puntos de `solido`. Una booleana puede dejar invertida la orientación de una entrada, y entonces
    adentro y afuera se cambian: el punto del infinito lo delata."""
    c = BRepClass3d_SolidClassifier(solido)
    c.PerformInfinitePoint(1e-7)
    return BRepClass3d_SolidClassifier(solido.Reversed()) if c.State() == TopAbs_IN else c


def _adentro_de(clasificadores, p):
    """True si el punto `p` cae adentro de (o sobre) alguno de los sólidos de `clasificadores` (ver `_clasificador`)."""
    for c in clasificadores:
        c.Perform(p, 1e-7)
        if c.State() in (TopAbs_IN, TopAbs_ON):
            return True
    return False


class _ClasificadorRayo:
    """B-972: «¿adentro o sobre?» de `_adentro_de` con un rayo y la paridad de sus cruces. `IntCurvesFace_ShapeIntersector`
    ordena las caras en un árbol de cajas: 0,6 ms por punto contra 7 ms del clasificador exacto en la Placa de 971 caras
    de «paleta lucia» (420 vértices de la herramienta enterrada costaban 3,6 s). Si el rayo pasa por un borde o roza
    una cara, decide el clasificador exacto."""

    def __init__(self, solido):
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        from OCP.gp import gp_Lin
        self.solido, self.exacto, self.linea = solido, None, gp_Lin
        self.direccion = gp_Dir(0.5773, 0.5774, 0.5775)     # sin alinear con los ejes, como `_adentro_por_malla`
        self.rayo = IntCurvesFace_ShapeIntersector()
        self.rayo.Load(solido, 1e-7)

    def Perform(self, p, tolerancia):
        from OCP.IntCurveSurface import IntCurveSurface_Tangent
        from OCP.TopAbs import TopAbs_OUT
        self.estado = None
        try:
            self.rayo.Perform(self.linea(p, self.direccion), -tolerancia, 1e9)
            cruces = 0
            for i in range(1, self.rayo.NbPnt() + 1):
                if abs(self.rayo.WParameter(i)) <= tolerancia:
                    self.estado = TopAbs_ON                     # el punto está sobre una cara
                    return
                if self.rayo.State(i) != TopAbs_IN or self.rayo.Transition(i) == IntCurveSurface_Tangent:
                    break                                       # borde o roce: la paridad no es confiable
                cruces += 1
            else:
                self.estado = TopAbs_IN if cruces % 2 else TopAbs_OUT
                return
        except Exception:  # noqa: BLE001 — vía rápida (B-453): si el rayo falla, decide el exacto
            pass
        if self.exacto is None:
            self.exacto = _clasificador(self.solido)
        self.exacto.Perform(p, tolerancia)
        self.estado = self.exacto.State()

    def State(self):
        return self.estado


def clasificadores(forma):
    """P-99: los clasificadores de punto de cada sólido de `forma`, para preguntar muchas veces sin rearmarlos."""
    return [_clasificador(s) for s in solidos(forma)]


VERTICES_TOCA = 64      # B-972: cuántos vértices clasifica `vertice_toca` como mucho (~1 ms cada uno)
ARISTAS_SOLAPA = 64     # B-972: cuántas aristas mira `solapa` como mucho
VERTICES_CONTENIDOS = 8  # B-972: cuántos vértices de cada cuerpo revisa `contiene_vertices` (~2 ms cada uno)


def clasificadores_rayo(forma):
    """B-972: como `clasificadores`, pero por rayo (`_ClasificadorRayo`): ~1 ms por punto contra 45 ms del exacto en una
    herramienta de 618 caras. Responde «adentro o sobre» (para `_adentro_de` y `vertice_toca`), no «estrictamente adentro»."""
    return [_ClasificadorRayo(s) for s in solidos(forma)]


def vertice_toca(forma, clasificadores, caja):
    """B-972: True si algún vértice de `forma` cae adentro de, o sobre, los sólidos de `clasificadores`
    (`clasificadores_rayo(otra)`, armados una vez); `caja`, la de `caja_envolvente(otra)`, salta los vértices lejanos. Solo
    afirma el contacto: con False, el llamador mide `se_tocan`. Los diseños apoyados en la Placa de «paleta lucia»
    tardaban hasta 7 s cada uno en `se_tocan` contra la tapa de 616 aristas de la herramienta; un vértice, ~1 ms."""
    if caja is None:
        return False
    (x0, y0, z0), (x1, y1, z1) = caja
    t = 1e-6
    puntos = (BRep_Tool.Pnt_s(TopoDS.Vertex(v)) for v in _explorar(forma, TopAbs_VERTEX))
    cerca = (p for p in puntos if x0 - t <= p.X() <= x1 + t and y0 - t <= p.Y() <= y1 + t and z0 - t <= p.Z() <= z1 + t)
    # shortcut: sin vértice adentro o sobre (una cara apoyada sin vértice común) decide `se_tocan`, como siempre
    return any(_adentro_de(clasificadores, p) for p in itertools.islice(cerca, VERTICES_TOCA))


def solapa(forma, clasificadores, cuantas=ARISTAS_SOLAPA):
    """B-972: True si el punto medio de alguna arista de `forma` cae estrictamente adentro de un sólido de `clasificadores`:
    entonces las formas comparten volumen, no solo una cara (un punto del borde de `forma` con un entorno adentro de la
    otra). Solo afirma: con False, quien llama decide de otro modo."""
    for e in itertools.islice(_explorar(forma, TopAbs_EDGE), cuantas):
        c = BRepAdaptor_Curve(TopoDS.Edge(e))
        if punto_adentro(clasificadores, c.Value((c.FirstParameter() + c.LastParameter()) / 2).Coord()):
            return True
    return False


def contiene_vertices(forma, clasificadores, cuantos=VERTICES_CONTENIDOS):
    """B-972: True si los primeros `cuantos` vértices de `forma` caen adentro de, o sobre, los sólidos de `clasificadores`
    (los de una unión que la incluye): una unión que perdió un cuerpo entero (B-52, B-125) deja sus vértices afuera."""
    puntos = (BRep_Tool.Pnt_s(TopoDS.Vertex(v)) for v in itertools.islice(_explorar(forma, TopAbs_VERTEX), cuantos))
    return all(_adentro_de(clasificadores, p) for p in puntos)


def punto_adentro(clasificadores, punto):
    """P-99: True si `punto` cae estrictamente adentro (no sobre la superficie) de alguno de los sólidos."""
    p = gp_Pnt(*map(float, punto))
    for c in clasificadores:
        c.Perform(p, 1e-7)
        if c.State() == TopAbs_IN:
            return True
    return False


def sobre_cara_plana(forma, punto, normal, tolerancia=1e-7):
    """P-99: True si `punto` cae dentro de una cara plana de `forma` que está en el plano de normal `normal` (o su
    opuesta) que pasa por el punto: un perfil con ese punto interior comparte área con la cara."""
    n, punto = np.asarray(normal, float), np.asarray(punto, float)
    for cara in caras(forma):
        sup = BRepAdaptor_Surface(cara)
        if sup.GetType() != GeomAbs_Plane:
            continue
        ax = sup.Plane().Position()
        d, o = ax.Direction(), ax.Location()
        m = np.array([d.X(), d.Y(), d.Z()])
        if (abs(abs(float(m @ n)) - 1) <= 1e-9 and abs(float((punto - (o.X(), o.Y(), o.Z())) @ m)) <= tolerancia
                and _dentro_de_cara(cara, punto, tolerancia)):
            return True
    return False


def _muestras_adentro(forma, cuantas, intentos):
    """Hasta `cuantas` puntos al azar del interior de `forma`. Semilla fija: el veredicto no cambia de corrida a corrida."""
    caja = _caja_occ(forma, 1e-5, holgada=True)
    if caja is None:
        return
    c0, c1 = caja.CornerMin(), caja.CornerMax()
    clasificadores = [_ClasificadorRayo(s) for s in solidos(forma)]      # B-972: el exacto solo si el rayo roza
    rng = random.Random("b39-enterrada")
    malla = _malla_si_conviene(forma, caja, clasificadores)
    dados = hechos = 0
    while hechos < intentos:
        tanda = [(rng.uniform(c0.X(), c1.X()), rng.uniform(c0.Y(), c1.Y()), rng.uniform(c0.Z(), c1.Z()))
                 for _ in range(min(intentos - hechos, 2 * cuantas))]
        hechos += len(tanda)
        por_malla = _adentro_por_malla(malla, np.array(tanda)) if malla else [None] * len(tanda)
        for xyz, veredicto in zip(tanda, por_malla, strict=True):
            p = gp_Pnt(*xyz)
            if veredicto is None:
                veredicto = False
                for c in clasificadores:
                    c.Perform(p, 1e-7)
                    if c.State() == TopAbs_IN:
                        veredicto = True
                        break
            if veredicto:
                yield p
                dados += 1
                if dados == cuantas:
                    return


_CELDAS_MUESTREO = 128          # celdas por lado de la grilla que marca la banda cercana a la superficie
_MS_PUNTO_MALLA = 0.1           # B-914: ms por punto del clasificador exacto desde los que conviene armar la malla


def _malla_si_conviene(forma, caja, clasificadores):
    """`_malla_para_muestrear` solo si el clasificador exacto es caro en `forma`: 8 puntos de la caja pasan de
    _MS_PUNTO_MALLA ms cada uno (0,004 en una caja, 1,3 en una pieza de 7 caras del Brazo Robótico; la malla cuesta
    4-9 ms de una vez). Las dos vías dan las mismas muestras: el tiempo solo elige la más rápida."""
    c0, c1 = caja.CornerMin(), caja.CornerMax()
    rng = random.Random("b914")
    inicio = time.perf_counter()
    for _ in range(8):
        _adentro_de(clasificadores, gp_Pnt(rng.uniform(c0.X(), c1.X()), rng.uniform(c0.Y(), c1.Y()),
                                           rng.uniform(c0.Z(), c1.Z())))
    lento = (time.perf_counter() - inicio) * 1000 / 8 > _MS_PUNTO_MALLA
    return _malla_para_muestrear(forma, caja) if lento else None


def _malla_para_muestrear(forma, caja):
    """RS-X4: malla de `forma` para clasificar al vuelo los puntos lejos de la superficie (el clasificador exacto
    cuesta 0,4–1 ms por punto en piezas de 100 caras y era el 50 % de combinar en motor_impreso; B-914: también en
    piezas de pocas caras, 1,3 ms por punto en una de 7 caras del Brazo Robótico). Devuelve
    (triángulos, normales, origen, celda, marca de celdas cerca de la superficie) o None si la malla no es fiel: su
    volumen tiene que dar el exacto (una cara sin mallar o invertida cambiaría el veredicto lejos de la superficie)."""
    c0, c1 = np.array(caja.CornerMin().Coord()), np.array(caja.CornerMax().Coord())
    deflexion = float(np.linalg.norm(c1 - c0)) * 5e-4
    try:
        vertices, _ = teselar_aparte(forma, deflexion, 0.2)
    except Exception:  # noqa: BLE001 — sin malla rige el clasificador exacto
        return None
    T = vertices.reshape(-1, 3, 3).astype(float)
    normales = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    if not len(T):
        return None
    v_malla = float(np.einsum("ij,ij->", T[:, 0], normales)) / 6
    v_exacto = abs(_integral(forma, BRepGProp.VolumeProperties_s))
    area_malla = float(np.linalg.norm(normales, axis=1).sum()) / 2
    if abs(v_malla - v_exacto) > 2 * deflexion * area_malla + 1e-6 * v_exacto:
        return None
    # La malla queda a menos de `deflexion` de la superficie: un punto a más de `banda` de todo triángulo está del
    # mismo lado de las dos. Las celdas que tocan la caja agrandada de algún triángulo van al clasificador exacto.
    banda = 4 * deflexion + 1e-3
    celda = np.maximum((c1 - c0) / _CELDAS_MUESTREO, 1e-9)
    tope = _CELDAS_MUESTREO - 1
    desde = np.floor((T.min(axis=1) - banda - c0) / celda).astype(int).clip(0, tope)
    hasta = np.floor((T.max(axis=1) + banda - c0) / celda).astype(int).clip(0, tope)
    marca = np.zeros((_CELDAS_MUESTREO,) * 3, bool)
    for a, b in zip(desde, hasta, strict=True):
        marca[a[0]:b[0] + 1, a[1]:b[1] + 1, a[2]:b[2] + 1] = True
    return T, normales, c0, celda, marca


def _adentro_por_malla(malla, puntos):
    """Por punto: True/False si la malla lo decide (lejos de la superficie, rayo que no roza), None si va al exacto."""
    from . import revision as rv
    T, normales, c0, celda, marca = malla
    i = np.floor((puntos - c0) / celda).astype(int).clip(0, marca.shape[0] - 1)
    lejos = np.flatnonzero(~marca[i[:, 0], i[:, 1], i[:, 2]])
    veredictos = [None] * len(puntos)
    if not len(lejos):
        return veredictos
    d = np.array([0.5773, 0.5774, 0.5775]) / np.linalg.norm([0.5773, 0.5774, 0.5775])  # sin alinear con los ejes
    _, tri = rv.primer_choque(puntos[lejos], d, T, 0.0)
    for k, t in zip(lejos, tri, strict=True):
        if t < 0:
            veredictos[k] = False                       # ningún choque: afuera
            continue
        n = normales[t]
        coseno = float(n @ d) / (float(np.linalg.norm(n)) or 1.0)
        if abs(coseno) > 1e-3:                          # rozar el borde de una silueta queda para el exacto
            veredictos[k] = coseno > 0                  # la primera cara que cruza mira hacia afuera: estaba adentro
    return veredictos


def _parte_afuera(chica, grande, cuantas=_MUESTRAS_AFUERA, al_menos=1):
    """Qué parte de `chica` queda afuera de `grande` (0 a 1), contando puntos: el kernel no sirve para decidirlo (con un
    contacto casi tangente el común de dos toros devolvía un toro entero). None si no se puede saber. `cuantas` sube
    la precisión (y el costo: ~0,03 s con 500, ~0,25 s con 4000 en piezas chicas). `al_menos`: si se juntan menos
    muestras que las pedidas, None: con menos puntos el margen de error sale mal (una herramienta rala, como un anillo,
    deja la caja casi vacía) y el margen desmentiría un corte bueno.
    shortcut: si la caja de `chica` entra en la de un `grande` de más de _MAX_CARAS_REVISADAS caras da None sin muestrear
    (7 ms por punto en una placa de 3000 agujeros), subir si aparece una pieza perdida en un hueco de un cuerpo grande."""
    if len(caras(grande)) > _MAX_CARAS_REVISADAS:
        cg, cc = _caja_occ(grande, 1e-5, holgada=True), _caja_occ(chica, 1e-5, holgada=True)
        if cg is None or cc is None or _caja_adentro(cc, cg):
            return None
    clasificadores = [_clasificador(s) for s in solidos(grande)]
    muestras = list(_muestras_adentro(chica, cuantas, 20 * cuantas))
    if len(muestras) < al_menos:
        return None
    caja = _caja_occ(grande, 1e-5, holgada=True)
    malla = None if caja is None else _malla_si_conviene(grande, caja, clasificadores)
    por_malla = _adentro_por_malla(malla, np.array([p.Coord() for p in muestras])) if malla else [None] * len(muestras)
    # B-2440: con rayos (el exacto decide si el rayo roza): 4000 puntos contra una botella eran 15 s y así 0,07 s
    rayos = clasificadores_rayo(grande)
    return sum(not (_adentro_de(rayos, p) if v is None else v)
               for p, v in zip(muestras, por_malla, strict=True)) / len(muestras)


def _union_libre_perdida(objetivo, herramienta, resultado):
    """B-558: con caras B-spline no hay control de volumen (`_volumenes_entrada` da None) y una unión de dos sólidos que
    solo se tocaban por una cara perdía uno según el estado de memoria del kernel (cavidad 3250,8 + prisma 70,6 = 3250,8).
    La integración por defecto erra en B-spline (B-249) pero es coherente entre las entradas y el resultado: si la unión
    casi no sumó y la chica no estaba adentro (el común es poco), se perdió una pieza. El común (caro) se pide solo en
    ese caso sospechoso, después de comprobar puntos de la pieza chica en el resultado (B-832: el común también
    puede mentir). Devuelve el problema o None."""
    try:
        va, vb, vr = (abs(_integral(f, BRepGProp.VolumeProperties_s)) for f in (objetivo, herramienta, resultado))
        chica, sumado = min(va, vb), vr - max(va, vb)
        if chica <= 0 or sumado >= chica / 4:
            return None
        forma_chica = objetivo if va <= vb else herramienta
        try:
            afuera = _parte_afuera(forma_chica, resultado, al_menos=_MUESTRAS_AFUERA)
        except Exception:  # noqa: BLE001 — si falla el muestreo, rige el control anterior
            afuera = None
        if afuera is not None and afuera > 0.25:
            perdido = chica * afuera
            return 2, f"la unión perdió una pieza ({perdido:.6g} mm³ aprox.)", perdido, va + vb
        comun = abs(_integral(_booleana(objetivo, herramienta, "intersecar", paralelo=False),
                              BRepGProp.VolumeProperties_s))
    except Exception:  # noqa: BLE001 — sin medir no se puede afirmar nada: camino de siempre
        return None
    if sumado < (chica - comun) / 4:
        return 2, f"la unión perdió una pieza ({chica - comun:.6g} mm³ que no sumó)", chica - comun, va + vb
    return None


def _comun_desmentido(objetivo, herramienta, operacion, vr, volumenes):
    """Cada booleana afirma cuánto comparten las piezas: unir va + vb − vr, cortar va − vr, intersecar vr. Si afirma un
    extremo (la chica entera adentro, o nada en común) cae justo en el borde del rango de volumen, donde un resultado
    malo pasa: dos toros casi tangentes perdían uno al unir y una esfera apoyada en una pared no cortaba nada (B-125).
    Ahí lo comprueban los puntos con un margen de 1/4 de la chica (un falso positivo rechaza un resultado bueno). El
    kernel también pierde material EN EL MEDIO del rango (B-144: una esfera casi tangente a una pared quitaba 104 de
    los 122,5 mm³ compartidos y el margen de 1/4 no lo ve): ahí se prueba la proporción reclamada contra un muestreo
    más fino, con margen de 4,5 desvíos de esa proporción; solo si la diferencia queda ambigua se afina el muestreo.
    Unir sin nada en común no se mira: es lo normal y no pierde material. El muestreo fino se salta cuando la pieza es
    compleja o la herramienta es rala (un anillo no llena las muestras): mejor sin chequeo que lento o falso.
    Devuelve el problema o None."""
    vb, vh = volumenes
    v = min(vb, vh)
    tol = 1e-6 * (vb + vh) + _TOPE_VOLUMEN_BOOLEANA * v
    comun = {"unir": vb + vh - vr, "cortar": vb - vr, "intersecar": vr}[operacion]
    chica, grande = (objetivo, herramienta) if vb <= vh else (herramienta, objetivo)
    if operacion != "unir" and tol < comun < v - tol:
        if len(caras(chica)) > _MAX_CARAS_REVISADAS or len(caras(grande)) > _MAX_CARAS_REVISADAS:
            return None       # el muestreo fino sería lento sobre una pieza compleja: mejor sin chequeo que lento
        for cuantas in _MUESTRAS_COMUN:
            afuera = _parte_afuera(chica, grande, cuantas, al_menos=cuantas)
            if afuera is None:
                return None
            dif = abs(comun - (1 - afuera) * v)
            # desvío de la proporción muestreada si el común reclamado fuera el verdadero, en mm³
            ruido = 4.5 * math.sqrt(comun * (v - comun) / cuantas)
            if dif >= ruido:
                break                # desmentida con confianza: cae al aviso de abajo
            if dif < ruido * (2 / 4.5):
                return None          # consistente con el muestreo
            # ambigua: se afina con más muestras; si sigue ambigua, no se desmiente
        else:
            return None
    else:
        if operacion == "unir" and comun < v - tol:
            return None
        afuera = _parte_afuera(chica, grande)
        if afuera is None or abs(comun - (1 - afuera) * v) < v / 4:
            return None
    return 2, (f"el resultado dice que las piezas comparten {comun:.6g} mm³ y los puntos dan cerca de "
               f"{(1 - afuera) * v:.6g} mm³"), abs(comun - (1 - afuera) * v), vb + vh


def _es_valida_tras_booleana(resultado, entradas, caras_intactas=()):
    """Como `es_valida`, pero solo de las caras que la booleana creó o cambió: el resto son las de las entradas (la
    booleana comparte su topología) y ya las revisó quien las hizo; revisar todo cuesta lo de la cara con más contornos
    al cuadrado (B-39 pagaba 12 de 15 s en una placa de 3000 agujeros). Si el resultado es un sólido chico (hasta
    _MAX_CARAS_REVISADAS caras) se revisa ENTERO: los defectos de cáscara/sólido no los ve ninguna revisión por cara.
    El cierre del sólido lo cubren `_aristas_defectuosas` y el volumen de `_problema_booleana`. Las caras de las
    entradas siguen siendo válidas porque `unificar_caras` y `sanar` copian antes de tocar topología compartida (B-39).
    REN-15: una cara cambiada con más de _MAX_CONTORNOS_REVISADOS contornos se revisa reducida (`_cara_reducida`).
    Los resultados chicos se revisan en serie, manteniendo los controles geométricos completos.
    `caras_intactas` identifica las copias que el historial de unificación conserva sin cambios."""
    if VALIDACION == "completa":
        return _brepcheck_estable(resultado)
    if solidos(resultado) and len(caras(resultado)) <= _MAX_CARAS_REVISADAS:
        return BRepCheck_Analyzer(resultado, GeomControls=True, theIsParallel=False).IsValid()
    conocidas, viejas = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher(), []
    for e in entradas:                  # B-885: las aristas viejas, por entrada
        for c in caras(e):
            conocidas.Add(c)
        viejas.append(IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher())
        for a in _explorar(e, TopAbs_EDGE):
            viejas[-1].Add(a)
    for c in caras_intactas:            # caras y aristas `(k, arista)` que la unificación copió sin cambiarlas
        if isinstance(c, tuple):
            viejas[c[0]].Add(c[1])
        else:
            conocidas.Add(c)
    builder, nuevas = BRep_Builder(), TopoDS_Compound()
    builder.MakeCompound(nuevas)
    for c in caras(resultado):
        if not conocidas.Contains(c):
            reducida = _cara_reducida(c, viejas) if _contar(c, TopAbs_WIRE) > _MAX_CONTORNOS_REVISADOS else None
            builder.Add(nuevas, c if reducida is None else reducida)
    if len(caras(nuevas)) <= _MAX_CARAS_REVISADAS:
        valida = BRepCheck_Analyzer(nuevas, GeomControls=True, theIsParallel=False).IsValid()
    else:
        valida = _brepcheck_estable(nuevas)
    valida = valida and _cascaras_orientables(resultado, nuevas, viejas)
    if VALIDACION == "comparar" and valida and not _brepcheck_estable(resultado) and all(map(es_valida, entradas)):
        DISCREPANCIAS.append(f"{len(caras(resultado))} caras: por partes «válido», entero «inválido»")
        return False
    return valida


def _cascaras_orientables(resultado, nuevas, viejas):
    """B-962: lo que ninguna revisión por cara ve, una cáscara que no se puede orientar (la «@» +0,5 de B-503, unida
    pegada: 253 caras válidas). Cada arista de una cara nueva, o compartida por dos entradas, la recorren sus caras
    tantas veces en un sentido como en el otro. Las demás unen dos caras viejas de la misma entrada, ya orientadas.
    `BRepCheck_Shell.Orientation` lo ve igual, pero recorre la cara de 3000 contornos por cada vecina (+0,25 s)."""
    revisar = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    for a in _explorar(nuevas, TopAbs_EDGE):
        revisar.Add(a)
    grande = max(viejas, key=lambda m: m.Size(), default=None)
    for m in viejas:                        # la banda del desfase sale de caras del cuerpo: comparten aristas
        if m is not grande:
            for a in (m.FindKey(i) for i in range(1, m.Size() + 1)):
                if any(o.Contains(a) for o in viejas if o is not m):
                    revisar.Add(a)
    vecinas, tocadas = IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher(), \
        IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapesAndAncestors_s(resultado, TopAbs_EDGE, TopAbs_FACE, vecinas)
    for i in range(1, revisar.Size() + 1):
        if vecinas.Contains(revisar.FindKey(i)):
            for c in lista_occ(vecinas.FindFromKey(revisar.FindKey(i))):
                tocadas.Add(c)
    sentidos = {}
    for c in (tocadas.FindKey(i) for i in range(1, tocadas.Size() + 1)):
        for a in _explorar(c, TopAbs_EDGE):         # con la orientación de la cara ya aplicada
            if (k := revisar.FindIndex(a)) and a.Orientation() in (TopAbs_FORWARD, TopAbs_REVERSED):
                sentidos.setdefault(k, [0, 0])[a.Orientation() == TopAbs_REVERSED] += 1
    return all(ida == vuelta or ida + vuelta < 2 for ida, vuelta in sentidos.values())


def _contar(forma, tipo):
    return sum(1 for _ in _explorar(forma, tipo))


def _cara_reducida(cara, aristas_viejas):
    """REN-15: lo de una cara plana de muchos contornos que una booleana pudo romper: el contorno exterior, los
    contornos con alguna arista nueva y los viejos cuya caja toca la de uno de esos. Dos contornos que se cruzan, o uno
    dentro de otro, tienen cajas que se tocan; los viejos lejos de lo nuevo ya los revisó quien hizo la entrada.
    `aristas_viejas`: un mapa por entrada. B-885: un contorno es viejo solo si sus aristas vienen todas de una entrada
    del contorno exterior; uno de otra entrada nadie lo revisó junto a los de esta cara y cuenta como nuevo.
    BRepCheck clasifica los contornos de a pares: 3000 agujeros costaban 8–17 s. None: revisar la cara entera.
    shortcut: solo caras planas (en una curva, un contorno puede quedar adentro de otro sin que sus cajas se toquen);
    si el contorno exterior es nuevo, entran casi todos los viejos y cuesta lo mismo que entera."""
    if BRepAdaptor_Surface(cara, False).GetType() != GeomAbs_Plane:
        return None
    exterior, nuevos, viejos = BRepTools.OuterWire_s(TopoDS.Face(cara)), [], []
    aristas_ext = list(_explorar(exterior, TopAbs_EDGE))
    # una sola entrada dueña del exterior: si el borde mezcla las dos, los contornos de la otra se revisan como nuevos
    propias = [m for m in aristas_viejas if any(m.Contains(a) for a in aristas_ext)][:1]
    holgura = 2 * max(BRep_Tool.MaxTolerance_s(cara, TopAbs_EDGE), BRep_Tool.MaxTolerance_s(cara, TopAbs_VERTEX))
    it = TopoDS_Iterator(cara)          # conserva la orientación de cada contorno en la cara
    while it.More():
        w = it.Value()
        caja = Bnd_Box()
        BRepBndLib.Add_s(w, caja, False)
        caja.Enlarge(holgura)
        aristas = list(_explorar(w, TopAbs_EDGE))
        nuevo = not any(all(m.Contains(a) for a in aristas) for m in propias)
        (nuevos if nuevo else viejos).append((w, caja))
        it.Next()
    reducida = cara.EmptyCopied()
    builder = BRep_Builder()
    for w, caja in nuevos:
        builder.Add(reducida, w)
    for w, caja in viejos:      # el exterior viejo entra siempre: sin él la cara no tiene borde
        if w.IsSame(exterior) or any(not caja.IsOut(otra) for _, otra in nuevos):
            builder.Add(reducida, w)
    return reducida


def _volumen_gk(forma):
    """Volumen por Gauss-Kronrod: el que vale cuando la integral por defecto está en duda (B-2305). Es la cuenta de
    `VolumePropertiesGK` cara por cara (mismo punto de referencia: el promedio de los vértices), porque a ella una cara
    plana que pasa por ese punto la deja sin terminar: aporta cero y le pide error relativo a ese cero (B-2318: 5 min, o
    más, hasta en una escalera de dos peldaños). La cara que no aporta queda con la integral de siempre. OpenCascade no
    deja fijar el tope de subdivisiones (trae 1000 por tramo): si se agota sin llegar, lanza y rige la primera medida."""
    def medir():
        vertices = [BRep_Tool.Pnt_s(TopoDS.Vertex(v)).XYZ() for v in _explorar(forma, TopAbs_VERTEX)]
        suma = gp_XYZ()
        for v in vertices:
            suma.Add(v)
        referencia = gp_Pnt(suma / max(len(vertices), 1))

        def integrar(cara, integral, *tolerancia):
            integral.SetLocation(referencia)
            dominio = (BRepGProp_Domain(cara),) if cara.NbChildren() else ()     # sin contornos: la superficie entera
            return integral.Perform(BRepGProp_Face(cara), *dominio, *tolerancia)

        aportes = []
        for cara in caras(forma):
            # las que saltea `VolumePropertiesGK`: internas, externas y sin superficie
            if cara.Orientation() not in (TopAbs_FORWARD, TopAbs_REVERSED) or BRep_Tool.Surface_s(cara) is None:
                continue
            gauss = BRepGProp_Vinert()
            integrar(cara, gauss)
            aportes.append((cara, gauss.Mass()))
        nada = 1e-9 * sum(abs(v) for _, v in aportes)       # solo el ruido de redondeo de un cero
        volumen = duda = 0.0
        for cara, aporte in aportes:
            if abs(aporte) > nada:
                gk = BRepGProp_VinertGK()
                error = integrar(cara, gk, 1e-6)        # el error absoluto estimado; negativo si falló
                aporte = gk.Mass()
                duda += error if error >= 0 else math.inf
            volumen += aporte
        # medido en los 2.634 juicios de B-2305: un sólido válido llega a 7e-6 y uno roto a 2e-4; agotado ronda el 100 %
        if not duda <= _TOPE_VOLUMEN_BOOLEANA * abs(volumen):
            raise ValueError("Gauss-Kronrod no llegó a la precisión pedida")
        return volumen
    return _recordada((forma, "gk", None), medir)


def _problema_booleana(objetivo, herramienta, operacion, resultado, volumenes, caras_intactas=(), revision_aristas=(),
                       medir=None, remedir=False):
    """None si el resultado de la booleana es creíble; si no, (gravedad, texto, exceso, escala). Gravedad 2: volumen
    imposible (el kernel perdió material o inventó; `exceso` es cuánto se pasa del rango, `escala` el volumen total de
    las entradas); 1: sólido inválido o aristas libres / no manifold que las entradas no tenían (`exceso` pesa cuántos).
    `volumenes`: lo que devolvió `_volumenes_entrada` (o None). Solo se verifica entre sólidos: una cara o una
    superficie como herramienta (extrusión «hasta objeto», recortes) da resultados sin volumen y con bordes libres.
    `remedir`: antes de dar un volumen por imposible, medir de nuevo con Gauss-Kronrod (B-2305: en un cuerpo de
    94.000 mm³ la integral por defecto daba 23 de más y desmentía un corte bueno)."""
    if remedir:
        medida = objetivo, herramienta, operacion, resultado
        problema = _problema_booleana(*medida, volumenes, caras_intactas, revision_aristas)
        if problema is None or problema[0] < 2 or volumenes is None:
            return problema
        fallos = []

        def medir_gk(f):
            try:
                return _volumen_gk(f)
            except Exception:
                fallos.append(f)        # adentro se toma como «no se pudo medir» y aceptaría sin haber medido
                raise

        try:
            exactos = tuple(abs(medir_gk(f)) for f in (objetivo, herramienta))
            segundo = _problema_booleana(*medida, exactos, caras_intactas, revision_aristas, medir=medir_gk)
        except Exception:  # noqa: BLE001 — sin la segunda medida vale la primera
            return problema
        return problema if fallos else segundo
    if not (solidos(objetivo) and solidos(herramienta)):
        return None
    if resultado is None or resultado.IsNull() or esta_vacia(resultado):
        # Intersecar sin nada en común es legítimo; cortar solo si la herramienta cubre todo el objetivo. Unir nunca
        # da vacío (una herramienta con 1e-6 mm de solape contra una placa hacía desaparecer ambas).
        if operacion == "unir":
            return 2, "el resultado quedó vacío", float("inf"), 0.0
        if operacion == "cortar" and volumenes is not None and volumenes[0] > volumenes[1] * (1 + 1e-6) + 1e-6:
            return 2, "el resultado quedó vacío aunque la herramienta no cubre el objetivo", float("inf"), 0.0
        if operacion == "cortar":
            # B-165: un agujero tangente a dos paredes borraba la caja y le quedaba el 8 % en las esquinas; el margen de
            # 1/4 de `_comun_desmentido` no lo ve. Si no queda nada, el objetivo fuera de la herramienta lo desmiente.
            afuera = _parte_afuera(objetivo, herramienta, _MUESTRAS_COMUN[0])
            if afuera is not None and afuera > 0.01:
                return 2, (f"el resultado quedó vacío aunque el {afuera:.0%} del objetivo está fuera de la "
                           "herramienta"), float("inf"), 0.0
        return None if volumenes is None else _comun_desmentido(objetivo, herramienta, operacion, 0.0, volumenes)
    try:
        if volumenes is not None:
            vb, vh = volumenes
            medir = medir or (lambda f: _integral(f, BRepGProp.VolumeProperties_s))
            vr = abs(medir(resultado))
            chica, grande = (objetivo, herramienta) if vb <= vh else (herramienta, objetivo)
            # Misma tolerancia que el oráculo del fuzz: una integración B-spline que se pasa no es «casi correcta»
            tol = 1e-6 * (vb + vh) + _TOPE_VOLUMEN_BOOLEANA * min(vb, vh)
            limites = {"unir": (max(vb, vh), vb + vh), "cortar": (vb - vh, vb), "intersecar": (0.0, min(vb, vh))}
            minimo, maximo = limites[operacion]
            if vr < minimo - tol or vr > maximo + tol:
                exceso = max(minimo - vr, vr - maximo)
                return 2, f"volumen {vr:.6g} mm³ fuera de lo posible ({minimo:.6g} a {maximo:.6g})", exceso, vb + vh
            desmentido = _comun_desmentido(objetivo, herramienta, operacion, vr, volumenes)
            if desmentido:
                return desmentido
            # B-107: un corte que no quita nada cuando la herramienta sí atraviesa el material (el reintento GlueShift
            # devolvía el objetivo intacto con una cara tangente). B-537: una unión que deja los sólidos sin fundir
            # (suma exacta). El rango no ve ninguno de los dos: el común los desmiente.
            if vr > maximo - tol and (operacion == "cortar" or operacion == "unir" and len(solidos(resultado)) > 1):
                try:
                    comun = abs(medir(_booleana(objetivo, herramienta, "intersecar", paralelo=False)))
                except Exception:  # noqa: BLE001 — sin medir el común no se puede afirmar nada
                    comun = 0.0
                # El común puede devolver la chica entera aunque casi ni se toquen (B-125): las muestras lo desmienten
                if tol < comun <= (1 - (_parte_afuera(chica, grande) or 0.0) / 2) * min(vb, vh) * (1 + 1e-6):
                    que = "el corte no quitó material aunque la herramienta lo atraviesa" if operacion == "cortar" \
                        else "la unión no fundió el solape"
                    return 2, f"{que} ({comun:.6g} mm³)", comun, vb + vh
    except Exception:  # noqa: BLE001 — una integración que falla no es motivo para rechazar el resultado
        pass
    if volumenes is None and operacion == "cortar" and (entera := _corte_sin_cortar(objetivo, herramienta, resultado)):
        return entera
    if volumenes is None and operacion == "unir" and (perdida := _union_libre_perdida(objetivo, herramienta, resultado)):
        return perdida
    problemas, peso = [], 0.0
    libres, no_manifold = revision_aristas[0] if revision_aristas else _aristas_defectuosas(resultado)
    if libres or no_manifold:
        (l1, n1), (l2, n2) = _aristas_defectuosas(objetivo), _aristas_defectuosas(herramienta)
        if libres > l1 + l2 or no_manifold > n1 + n2:
            problemas.append(f"{libres} aristas libres y {no_manifold} no manifold")
            peso += libres + no_manifold
    if not _es_valida_tras_booleana(resultado, (objetivo, herramienta), caras_intactas):
        if es_valida(objetivo) and es_valida(herramienta):
            problemas.append("sólido inválido")
            peso += 10.0                    # un sólido inválido rompe las operaciones que siguen: peor que un par de aristas
    elif not problemas:
        _recordar_valida(resultado, (objetivo, herramienta))     # REN-15: válido si las entradas lo son
    return (1, " y ".join(problemas), peso, 0.0) if problemas else None


def _corte_sin_cortar(objetivo, herramienta, resultado):
    """B-2513: con caras libres no hay control de volumen, y según el procesador un corte entre formas tangentes volvía
    sin cortar (el común también vacío). Sospechoso solo si salen las mismas caras y el mismo volumen; ahí, si la mitad o
    más de la herramienta está adentro, es imposible. Devuelve el problema o None.
    shortcut: un objetivo de más de _MAX_CARAS_REVISADAS caras con la herramienta metida en su caja no se muestrea."""
    if len(caras(resultado)) != len(caras(objetivo)):
        return None
    try:
        va, vr = (abs(_integral(f, BRepGProp.VolumeProperties_s)) for f in (objetivo, resultado))
        if abs(va - vr) > 1e-9 * va:
            return None
        afuera = _parte_afuera(herramienta, objetivo)
    except Exception:  # noqa: BLE001 — sin medir no se puede afirmar nada
        return None
    if afuera is None or afuera > 0.5:
        return None
    return 2, "el corte no quitó material aunque la herramienta lo atraviesa", 1 - afuera, va


def _cambia_el_volumen(a, b, volumenes):
    """True si dos resultados de la misma booleana difieren en más de 5 % de la pieza más chica de las entradas."""
    try:
        va, vb = (abs(_integral(f, BRepGProp.VolumeProperties_s)) for f in (a, b))
    except Exception:  # noqa: BLE001
        return False
    return abs(va - vb) > 0.05 * min(volumenes)


def _cara_cruza(base, forma, holgura=1e-3):
    """True si alguna cara de `base` pasa por el interior de `forma` (más de `holgura` adentro): entonces `forma` no
    puede quedar entera dentro de `base`. FL-3d: el llavero tenía un agujero de la herramienta adentro del cuerpo (un
    0,3 % del volumen) que las muestras no veían, y la resta de confirmación costaba 1,6 s para decir que no. Un punto
    por cara (el centro de su rango UV, si cae en la cara): solo descarta, nunca confirma."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    clasificadores = [_clasificador(s) for s in solidos(forma)]
    caja = _caja_occ(forma, 1e-5, holgada=True)     # B-972: un centro fuera de la caja no está adentro (0,24 s en 971 caras)
    for f in _explorar(base, TopAbs_FACE):
        cara = TopoDS.Face(f)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(cara)
        u, v = (u0 + u1) / 2, (v0 + v1) / 2
        p = BRepAdaptor_Surface(cara).Value(u, v)
        if (caja is not None and caja.IsOut(p)) or BRepClass_FaceClassifier(cara, gp_Pnt2d(u, v), 1e-7).State() != TopAbs_IN:
            continue
        for c in clasificadores:
            c.Perform(p, holgura)          # con holgura: un contacto casi tangente (B-39) cuenta como borde, no adentro
            if c.State() == TopAbs_IN:
                return True
    return False


def _queda_enterrada(forma, base):
    """True si TODO el material de `forma` queda dentro de `base` (B-39: «herramienta enterrada»). Unir no cambiaría
    nada y lo correcto es devolver `base` tal cual, sin pasar por la fusión del kernel, cuyo contacto casi tangente
    era el que dejaba aristas libres. Filtros del más barato al más caro: superficies libres (ahí no se acorta),
    caja envolvente de `forma` contenida en la de `base` (baratas, Add_s), todos los vértices adentro de (o sobre)
    un sólido, ninguna cara de `base` por adentro de `forma`, muestras al azar de `forma` adentro de `base` (el kernel no es confiable acá: el común de un toro
    cruzando la pared devolvía el toro entero) y la resta `forma - base` vacía. Un resto con caras impide el atajo,
    aunque su volumen sea una fracción diminuta de la herramienta: puede ser un saliente real."""
    if not (solidos(forma) and solidos(base)):
        return False
    if es_forma_libre(forma) or es_forma_libre(base):
        return False       # con superficies libres la integración exacta puede errar: no se acorta, camino normal
    # Cajas BARATAS (Add_s) con 1e-5 de margen: la exacta (AddOptimal) sobre una pieza de cientos de caras B-spline
    # cuesta ~0,4 s (BINCHA); la caja solo descarta. Las muestras descartan y la resta exterior confirma.
    ba, bb = _caja_occ(base, 1e-5, holgada=True), _caja_occ(forma, 1e-5, holgada=True)
    if ba is None or bb is None or not _caja_adentro(bb, ba):
        return False
    # B-972: Aceptar repite la consulta de la previa (0,9 s en «paleta lucia») sobre el mismo cuerpo con la misma
    # herramienta, armada de otra manera (otro BREP: la previa lleva ubicaciones). Clave: el cuerpo (como `_CAJAS`, con
    # sus hijos) y la geometría de la herramienta.
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(forma, g)
    c, m = g.CentreOfMass(), g.MatrixOfInertia()     # vértices e inercia: una herramienta y su espejo comparten centro y caja
    vertices = sorted(tuple(float(f"{x:.9g}") for x in BRep_Tool.Pnt_s(TopoDS.Vertex(v)).Coord())
                      for v in _subformas_unicas(forma, TopAbs_VERTEX))
    clave = (base, len(caras(forma)), *vertices,
             *(float(f"{x:.9g}") for x in (g.Mass(), c.X(), c.Y(), c.Z(),
                                           *(m.Value(i, j) for i, j in ((1, 1), (2, 2), (3, 3), (1, 2), (1, 3), (2, 3))))))
    guardado = _ENTERRADAS.get(clave)
    if guardado is not None and guardado[0] == base.NbChildren():
        return guardado[1]
    enterrada = _confirmar_enterrada(forma, base)
    if len(_ENTERRADAS) >= _TOPE_ENTERRADAS:
        _ENTERRADAS.clear()
    _ENTERRADAS[clave] = (base.NbChildren(), enterrada)
    return enterrada


_ENTERRADAS, _TOPE_ENTERRADAS = {}, 8      # chico: cada entrada retiene un cuerpo entero


def _confirmar_enterrada(forma, base):
    """Lo caro de `_queda_enterrada`, ya pasadas las cajas: vértices, caras, muestras y la resta."""
    # FL-3d: uno por sólido; armarlo por punto costaba 14-33 ms. B-972: por rayo, el exacto solo si el rayo roza
    clasificadores = [_ClasificadorRayo(s) for s in solidos(base)]

    for v in _subformas_unicas(forma, TopAbs_VERTEX):      # B-972: cada vértice una vez (se repetía ~6 veces)
        if not _adentro_de(clasificadores, BRep_Tool.Pnt_s(TopoDS.Vertex(v))):
            return False
    if _cara_cruza(base, forma):
        return False
    dentro = 0
    for p in _muestras_adentro(forma, 200, 2000):
        dentro += 1
        if not _adentro_de(clasificadores, p):
            return False                           # una muestra adentro de la forma y afuera del material
    if dentro < 50:
        return False
    try:
        resto = _booleana(forma, base, "cortar")
    except ErrorGeometria:
        return False                           # el kernel no pudo confirmar: que decida la fusión normal
    return esta_vacia(resto)


def _es_diminuta(forma):
    """True si `forma` es un sólido que entra en un cubo de _RESOLUCION_BOOLEANA de lado."""
    caja = _caja_occ(forma, 0.0, holgada=True) if solidos(forma) else None    # la exacta: ~0,4 s en cientos de B-spline
    if caja is None:
        return False
    c0, c1 = caja.CornerMin(), caja.CornerMax()
    return max(c1.X() - c0.X(), c1.Y() - c0.Y(), c1.Z() - c0.Z()) < _RESOLUCION_BOOLEANA


def _sin_cambios(forma, avisos):
    """B-128: una herramienta diminuta no cambia nada; pasarla por el kernel deja autointersecciones o partes sueltas."""
    if avisos is not None:
        avisos.append("una pieza mide menos de 0,00001 mm, por debajo de la precisión del modelado: no cambió nada.")
    return forma


# B-308: «mové la pieza una milésima» no servía (Gerardo la subió 0,1 mm y la unión quedó peor). Lo que sí ayuda
# es un solape franco en vez de caras o aristas que coinciden justo.
CONSEJO_CONTACTO = ("Suele pasar cuando las piezas se tocan justo en una cara, una arista o un cilindro del mismo "
                    "radio: hacé que una se meta en la otra al menos 0,1 mm (alargá la extrusión o agrandá el "
                    "cuerpo) en vez de separarlas, y volvé a probar.")
REVISAR = "revisalo con Inspeccionar › Revisar geometría (check_geometry)."


def booleano(objetivo, herramienta, operacion, avisos=None):
    """'unir' | 'cortar' | 'intersecar' (FeatureOperations Join/Cut/Intersect de Fusion).

    `avisos` (lista, opcional): recibe el texto de lo que sale igual pero el usuario tiene que saber.

    B-39: si una forma queda entera dentro de la otra, unir devuelve la que la contiene sin tocar el kernel (el
    contacto casi tangente de una herramienta enterrada era el que dejaba aristas libres). El kernel a veces devuelve
    además un resultado imposible con un contacto casi tangente (una esfera centrada a 1e-6 mm de la cara de una
    pared devolvía SOLO la esfera, 806 mm³ en vez de 75 722) o distinto de una corrida a otra: se verifica el
    resultado (volumen dentro de lo posible, sin aristas libres ni no manifold nuevas, sólido válido) y, si no es
    creíble, se reintenta (un hilo, roles invertidos, tolerancia difusa, GlueShift, caja orientada). Si ninguno
    lo arregla, NUNCA se devuelve geometría sospechosa: es un error claro."""
    if operacion not in ("unir", "cortar", "intersecar"):
        raise ErrorGeometria(f"Operación booleana desconocida: {operacion}")
    # B-1240: el kernel no corta ni une un sólido con algo sin volumen (recortar una cara con un sólido sí puede)
    hay = bool(solidos(objetivo)), bool(solidos(herramienta))
    if ((operacion == "cortar" and hay == (True, False) and not esta_vacia(herramienta))
            or (operacion == "unir" and hay[0] != hay[1]
                and not esta_vacia(herramienta if hay[0] else objetivo))):
        raise ErrorGeometria("Sin volumen: usá Dividir cuerpo.")
    volumenes = _volumenes_entrada(objetivo, herramienta)
    if volumenes is None:           # un cuerpo diminuto no llega al mínimo de volumen de `_volumenes_entrada`
        diminuta_h, diminuta_o = _es_diminuta(herramienta), _es_diminuta(objetivo)
        if operacion == "intersecar" and (diminuta_h or diminuta_o):
            return compuesto([])    # lo común tampoco llega a la precisión del modelado
        if operacion != "intersecar" and diminuta_h:
            return _sin_cambios(objetivo, avisos)
        if operacion == "unir" and diminuta_o:
            return _sin_cambios(herramienta, avisos)
    if operacion == "unir":
        if _queda_enterrada(herramienta, objetivo):
            return objetivo
        if _queda_enterrada(objetivo, herramienta):
            return herramienta
        if _separadas_por_plano(objetivo, herramienta):
            # B-972: solo se tocan en un plano (una extrusión apoyada en la cara): sin cruces reales, el modo pegado del
            # kernel no recalcula cada contacto (contorno de «paleta lucia» sobre la Placa, 2 mm: 7,3 → 2,6 s en paralelo)
            revision = []
            try:
                resultado, intactas = _booleana(objetivo, herramienta, operacion, pegar=True, con_historial=True,
                                                revision_aristas=revision)
                if _problema_booleana(objetivo, herramienta, operacion, resultado, volumenes, intactas,
                                      revision_aristas=revision) is None:
                    return resultado
            except ErrorGeometria:
                pass                        # vía rápida (B-453): decide el camino normal
    return _booleana_verificada(objetivo, herramienta, operacion, volumenes, avisos)


_ULTIMA_HOLGADA = {}   # B-972b: la de la herramienta, que Unir compara con cada cuerpo (0,13 s en «paleta lucia»)


def _caja_holgada(forma):
    """`_caja_occ(forma, 0, holgada=True)` recordando la última forma pedida."""
    hijos = forma.NbChildren()
    guardada = _ULTIMA_HOLGADA.get(forma)
    if guardada is not None and guardada[0] == hijos:
        return guardada[1]
    caja = _caja_occ(forma, 0, holgada=True)
    _ULTIMA_HOLGADA.clear()
    _ULTIMA_HOLGADA[forma] = (hijos, caja)
    return caja


def _separadas_por_plano(a, b, holgura=1e-4):
    """B-972: True si un plano de los ejes deja `a` de un lado y `b` del otro (sus cajas a lo sumo se tocan): las dos
    formas solo pueden tocarse en ese plano. Cajas baratas: son más grandes que las exactas, nunca dan un falso True."""
    ca, cb = _caja_occ(a, 0, holgada=True), _caja_holgada(b)
    if ca is None or cb is None:
        return False
    a0, a1, b0, b1 = ca.CornerMin().Coord(), ca.CornerMax().Coord(), cb.CornerMin().Coord(), cb.CornerMax().Coord()
    return any(a1[i] <= b0[i] + holgura or b1[i] <= a0[i] + holgura for i in range(3))


def cajas_holgadas_tocan(a, b):
    """B-972b: False solo si las cajas holgadas no se tocan; son más grandes que las exactas, nunca descartan de más
    (la exacta de los 39 cuerpos de «paleta lucia» cuesta 0,3 s)."""
    ca, cb = _caja_occ(a, 0, holgada=True), _caja_holgada(b)
    return ca is None or cb is None or not ca.IsOut(cb)


def cortar_varias(objetivo, formas, avisos=None):
    """Combine › Cut de Fusion con varias Tool Bodies, en UNA pasada del kernel: de a una, cada pasada revisa un resultado
    cada vez más grande y el tiempo crecía con el cuadrado de las herramientas (T-20). Una pasada sola puede saltear
    una herramienta sin salirse del rango de volumen (1433 mm³ en 300 casos al azar), así que solo vale con herramientas
    separadas y si quita justo lo que cada una le quita sola al objetivo. P-530: «separadas» se decide con la geometría
    real (las cajas holgadas de dos piezas curvas se cruzan sin que se toquen), y cuando la pasada conjunta no vale
    (herramientas que se tocan, superficies libres o volumen que no cierra) corta de a una acá mismo, verificando cada
    una; si una falla, el error dice cuál y qué hacer."""
    if not all(solidos(f) for f in formas):
        raise ErrorGeometria("Cada herramienta a cortar debe ser un sólido.")
    pesan = [f for f in formas if not _es_diminuta(f)]
    if len(pesan) < len(formas):
        _sin_cambios(objetivo, avisos)
    if not pesan:
        return objetivo
    cajas = [_caja_occ(f, 1e-5, holgada=True) for f in pesan]
    if any(not cajas[i].IsOut(cajas[j]) and se_tocan(pesan[i], pesan[j])
           for i, j in itertools.combinations(range(len(pesan)), 2)):
        return _cortar_de_a_una(objetivo, pesan, avisos)
    herramienta = compuesto(pesan)
    volumenes = _volumenes_entrada(objetivo, herramienta)
    if volumenes is None:           # superficies libres: la integral exacta no sirve para comprobar la pasada conjunta
        return _cortar_de_a_una(objetivo, pesan, avisos)

    def medir(forma):
        return 0.0 if esta_vacia(forma) else abs(_integral(forma, BRepGProp.VolumeProperties_s))
    try:
        # El corte verificado de cada una, no el común: en un caso el común daba de menos igual que la pasada conjunta
        quita = sum(volumenes[0] - medir(booleano(objetivo, f, "cortar")) for f in pesan)
        resultado = _booleana_verificada(objetivo, herramienta, "cortar", volumenes, avisos, varias=True)
    except ErrorGeometria:
        return _cortar_de_a_una(objetivo, pesan, avisos)       # el kernel no pudo junto: de a una dice cuál falla
    if abs(volumenes[0] - quita - medir(resultado)) > 1e-6 * (volumenes[0] + quita):
        return _cortar_de_a_una(objetivo, pesan, avisos)       # la pasada conjunta salteó una herramienta
    return resultado


def _cortar_de_a_una(objetivo, herramientas, avisos=None):
    """Corta con cada herramienta por separado (cada `booleano` se verifica y reintenta solo). Si una falla, el error
    nombra cuál es (el mensaje va en 1 renglón, P-158)."""
    for n, herramienta in enumerate(herramientas, 1):
        if esta_vacia(objetivo):
            break
        try:
            objetivo = booleano(objetivo, herramienta, "cortar", avisos)
        except ErrorGeometria as e:
            raise ErrorGeometria(f"La herramienta {n} de {len(herramientas)} falló: {e}") from e
    return objetivo


def _reloj():
    return time.monotonic(), time.process_time()


def _gastado(desde):
    """Segundos desde `desde` (`_reloj`), sin contar la espera por CPU: el menor entre el reloj y lo que el proceso
    trabajó. B-2056: con la PC cargada un presupuesto de reloj cortaba los reintentos antes y el resultado cambiaba."""
    return min(time.monotonic() - desde[0], time.process_time() - desde[1])


_SIN_TOPE = ContextVar("booleanas_sin_tope", default=False)


@contextlib.contextmanager
def sin_tope_de_reintentos(si=True):
    """B-2393: adentro, las booleanas prueban TODOS sus reintentos, en su orden, tarden lo que tarden: lo que sale no
    depende de lo rápida que esté la PC. `si` falso: queda el tope. Solo para lo que corre aparte con su propio tope (el
    Vaciado de un cuerpo libre, TOPE_VACIADO): en el proceso de la ventana congelaría."""
    antes = _SIN_TOPE.set(si)
    try:
        yield
    finally:
        _SIN_TOPE.reset(antes)


_SIN_CONTRAPRUEBA = ContextVar("booleanas_sin_contraprueba", default=False)


@contextlib.contextmanager
def sin_contraprueba():
    """B-2402: adentro, las booleanas no contraprueban las caras desfasadas. Para el Vaciado, que mide su propia pared:
    con la contraprueba cambiaba lo que sale (y lo guardado) y pagaba dos pasadas."""
    antes = _SIN_CONTRAPRUEBA.set(True)
    try:
        yield
    finally:
        _SIN_CONTRAPRUEBA.reset(antes)


def _mismo_resultado(antes, buena, entradas):
    """True si dos resultados de la misma booleana, uno con caras desfasadas y otro ya con B-spline, son el mismo:
    igual cantidad de caras, aristas y vértices, e igual volumen. Los dos se miden como B-spline: la integral por
    defecto erra distinto sobre una cara desfasada, y la de Gauss-Kronrod tarda ahí de 3 a 11 s. `entradas` (ya
    convertidas) dan la escala; con una superficie entre ellas no hay volumen que comparar: False."""
    if not all(solidos(f) for f in entradas):
        return False
    antes = _sin_desfasadas(antes)
    if any(sum(1 for _ in _subformas_unicas(antes, t)) != sum(1 for _ in _subformas_unicas(buena, t))
           for t in (TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX)):
        return False
    va, vb, *vols = (0.0 if esta_vacia(f) else abs(_integral(f, BRepGProp.VolumeProperties_s))
                     for f in (antes, buena, *entradas))
    return abs(va - vb) <= _TOPE_VOLUMEN_BOOLEANA * min(vols) + 1e-6 * sum(vols)


_RAYOS_LADO = 24         # rayos por lado sobre la herramienta (la mitad, sobre toda la pieza)
_RAYOS_MINIMO = 5        # por lado y por sólido cuando la herramienta trae varios: un cilindro recibe ~20
_HOLGURA_RAYO = 0.05     # mm de material por rayo: la de los vértices que holga `_holgar_lazos`


def _rayos_desmienten(objetivo, herramienta, operacion, resultado):
    """True si sobre una grilla de rayos el material de `resultado` no es el que dan `objetivo` y `herramienta`. B-2402: el
    volumen no alcanza (la B-spline y la de siempre daban la misma MITAD de un común, sin aviso). Las tres formas se miden
    sobre las mismas líneas, así que no hay ruido de muestreo ni de malla: difiere solo lo que difiere la geometría. Los
    rayos van a lo largo de la herramienta, una grilla fina donde ella está y otra rala sobre toda la pieza (otra más si la
    herramienta sobresale de costado). Con varios sólidos (un boceto de varios círculos) cada uno lleva su grilla fina, a su
    largo y con su cuenta: en una sola para todos, un agujero entero de menos caía dentro del margen.
    Margen: `_HOLGURA_RAYO` por rayo; de los que cruzan el común pueden fallar 2 de cada 100 (rozan un borde), y del
    resto, 2 por cuenta: ahí no tiene que haber cambiado nada. Si no se puede medir, no se da por bueno."""
    from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCP.gp import gp_Lin

    if not (solidos(objetivo) and solidos(herramienta)):
        return False

    try:
        def lector(forma):
            if esta_vacia(forma):
                return lambda linea: []
            rayo = IntCurvesFace_ShapeIntersector()
            rayo.Load(forma, 1e-7)

            def tramos(linea):
                rayo.Perform(linea, -1e9, 1e9)
                w = sorted(rayo.WParameter(i) for i in range(1, rayo.NbPnt() + 1))
                return None if len(w) % 2 else list(zip(w[::2], w[1::2], strict=True))    # impar: rozó un borde, no se sabe
            return tramos

        def unidos(lectores):
            """Varios sólidos se leen de a uno y se juntan: pisados, la paridad del conjunto miente."""
            def tramos(linea):
                partidos = [en(linea) for en in lectores]
                if any(x is None for x in partidos):
                    return None
                juntos = []
                for p, q in sorted(tramo for x in partidos for tramo in x):
                    if juntos and p <= juntos[-1][1]:
                        juntos[-1] = (juntos[-1][0], max(q, juntos[-1][1]))
                    else:
                        juntos.append((p, q))
                return juntos
            return tramos

        def extremos(forma):
            caja = _caja_occ(forma, 0.0, holgada=True)
            return caja.CornerMin().Coord(), caja.CornerMax().Coord()

        def grilla(lado, largo, caja):
            """`lado`×`lado` rayos que recorren `caja` a lo largo del lado más largo de la caja `largo`."""
            eje = max(range(3), key=lambda k: largo[1][k] - largo[0][k])
            u, v = (k for k in range(3) if k != eje)
            return lado, eje, u, v, (caja[0][u], caja[1][u]), (caja[0][v], caja[1][v])

        def cruce(c, d):
            return tuple(map(max, c[0], d[0])), tuple(map(min, c[1], d[1]))

        # shortcut: el costo crece con los sólidos (50 agujeros en un vaciado de spline suman 20 s); si molesta, _RAYOS_MINIMO
        partes = solidos(herramienta)
        b = lector(herramienta) if len(partes) == 1 else unidos([lector(p) for p in partes])
        # B-2425: el resultado, con la misma clase de cara que las entradas convertidas: sobre la desfasada el lector pierde
        # cruces (también sobre la pieza sin tocar) y un corte bueno salía desmentido.
        a, r = lector(objetivo), lector(_sin_desfasadas(resultado))
        o, h = extremos(objetivo), extremos(herramienta)
        # La rala de la pieza y, si la herramienta sobresale de costado, otra sobre las dos juntas (en Unir, lo que saca hacia
        # ahí). Aparte y no en lugar de la primera: una herramienta enorme la dejaría sin rayos sobre la pieza.
        rala = grilla(_RAYOS_LADO // 2, h, o)
        ambas = grilla(_RAYOS_LADO // 2, h, (tuple(map(min, o[0], h[0])), tuple(map(max, o[1], h[1]))))
        ralas = [rala] if ambas == rala else [rala, ambas]
        if len(partes) == 1:
            grupos = [[grilla(_RAYOS_LADO, h, cruce(h, o)), *ralas]]                 # cada grupo, su cuenta
        else:
            lado = max(_RAYOS_MINIMO, int(_RAYOS_LADO / len(partes) ** 0.5))
            grupos = [ralas, *([grilla(lado, c, cruce(c, o))] for c in map(extremos, partes))]

        def comparar(punto, eje):
            """(largo del común, ¿difiere el resultado?) sobre el rayo por `punto`; None si no se puede saber."""
            linea = gp_Lin(gp_Pnt(*punto), gp_Dir(*(1.0 if k == eje else 0.0 for k in range(3))))
            en_a, en_b, en_r = a(linea), b(linea), r(linea)
            if en_a is None or en_b is None:
                return None
            comun = sum(max(0.0, min(q, t) - max(p, s)) for p, q in en_a for s, t in en_b)
            if en_r is None:     # B-2425: las entradas se leen y el resultado no: puede estar roto, no solo rozado
                return comun, True
            largo_a, largo_b, largo_r = (sum(q - p for p, q in tramos) for tramos in (en_a, en_b, en_r))
            esperado = {"unir": largo_a + largo_b - comun, "cortar": largo_a - comun, "intersecar": comun}[operacion]
            return comun, abs(largo_r - esperado) > _HOLGURA_RAYO

        def en_el_borde(punto, eje):
            """Corrido `_HOLGURA_RAYO` a un lado ya coincide: rozó un borde (los recortes yerran micras)."""
            for k in (i for i in range(3) if i != eje):
                for paso in (-_HOLGURA_RAYO, _HOLGURA_RAYO):
                    medida = comparar([x + paso if i == k else x for i, x in enumerate(punto)], eje)
                    if medida is not None and not medida[1]:
                        return True
            return False

        def desmiente(grupo):
            total = medidos = tocan = malos = fuera = 0
            perdidos = max(2, 0.02 * sum(g[0] ** 2 for g in grupo))      # con más malos que esto ya no puede pasar
            for lado, eje, u, v, (u0, u1), (v0, v1) in grupo:
                if u1 <= u0 or v1 <= v0:
                    continue
                total += lado * lado
                for i in range(lado):
                    for j in range(lado):
                        punto = [o[0][eje]] * 3
                        punto[u] = u0 + (u1 - u0) * (i + 0.37) / lado      # corrido: sin caer justo en caras ni aristas
                        punto[v] = v0 + (v1 - v0) * (j + 0.61) / lado
                        medida = comparar(punto, eje)
                        if medida is None:
                            continue
                        comun, difiere = medida
                        medidos += 1
                        tocan += comun > _HOLGURA_RAYO
                        if difiere and not en_el_borde(punto, eje):
                            malos += comun > _HOLGURA_RAYO
                            fuera += comun <= _HOLGURA_RAYO
                            if fuera > 2 or malos > perdidos:
                                return True
            return medidos < total / 2 or fuera > 2 or malos > max(2, 0.02 * tocan)

        return any(desmiente(g) for g in grupos)
    except Exception:  # noqa: BLE001 — errores crudos del núcleo sobre un resultado roto
        return True


def _booleana_verificada(objetivo, herramienta, operacion, volumenes, avisos, **modo):
    """`_reintentar_booleana`, y con caras desfasadas (o ya convertidas) además su contraprueba. B-2402:
    contra la pared desfasada de una
    spline el kernel cortaba material de más, o media pared, sin avisar, y los controles no lo veían; pasada a B-spline
    la interseca bien, pero no siempre (engranaje vaciado: ahí la buena era la de siempre). Ninguna se acepta sin los
    rayos (`_rayos_desmienten`). Primero la B-spline; si coincide con la de siempre vale esta (geometría intacta: un
    empalme que hoy entra sigue entrando; sobre la B-spline, no). Después, pasadas sueltas (la de siempre, la
    herramienta en NURBS, la tolerancia difusa) y recién al final los reintentos; si nada da, el error.
    Sobre una pared ya pasada a B-spline por una booleana anterior (marcada, `_MARCA_PARED`) la segunda salía mal y
    callada, y lo mismo contra la de un Vaciado de contorno libre (`_MARCA_VACIADO`, B-2425): ahí vale la de siempre
    solo si los rayos no la desmienten; si no, se gira la costura de la herramienta (`_girar_costura`)."""
    convertidas = objetivo, herramienta        # con `volumenes` son analíticas: ni se miran las caras
    if volumenes is None and not _SIN_CONTRAPRUEBA.get():
        convertidas = _sin_desfasadas(objetivo), _sin_desfasadas(herramienta)
    de_siempre, hecha = [], []
    if convertidas[0] is objetivo and convertidas[1] is herramienta:
        resultado = _reintentar_booleana(objetivo, herramienta, operacion, volumenes, de_siempre, **modo)
        if not (not _SIN_CONTRAPRUEBA.get() and _hay_que_contraprobar(objetivo, herramienta)
                and _rayos_desmienten(objetivo, herramienta, operacion, resultado)):
            if avisos is not None:
                avisos.extend(de_siempre)
            return resultado
        hecha.append(None)          # desmentida: los otros caminos
    modo["holgar"] = True

    def siempre():
        if not hecha:
            try:
                hecha.append(_reintentar_booleana(objetivo, herramienta, operacion, volumenes, de_siempre, **modo))
            except ErrorGeometria:
                hecha.append(None)
        return hecha[0]

    pellizcadas = []

    def pasada(entradas, **extra):
        r = _booleana(*entradas, operacion, **modo, **extra)
        problema = _problema_booleana(objetivo, herramienta, operacion, r, None)
        if problema and problema[0] == 1 and problema[1].startswith("0 aristas libres") and "inválido" not in problema[1]:
            pellizcadas.append(r)
        return r if problema is None else None

    def girada(entradas, grados):
        otra = _girar_costura(entradas[1], grados)
        return None if otra is None else pasada((entradas[0], otra))

    def mal(r):
        return r is None or _rayos_desmienten(*convertidas, operacion, r)

    caminos = (
        lambda: pasada(convertidas),
        lambda: pasada((objetivo, herramienta)),
        lambda: girada((objetivo, herramienta), 100),     # B-2425: la misma herramienta con la costura en otro lado
        lambda: girada(convertidas, 100),
        lambda: girada((objetivo, herramienta), 200),
        lambda: pasada((objetivo, herramienta), nurbs=True),
        lambda: pasada(convertidas, nurbs=True),
        lambda: pasada(convertidas, fuzzy=1e-4),     # la única que se malla entera en un agujero del engranaje
        siempre,
    )
    if hecha:       # no había nada que convertir y los rayos ya desmintieron la de siempre: no se repite esa pasada
        caminos = (
            lambda: girada(convertidas, 100),
            lambda: girada(convertidas, 200),
            lambda: pasada(convertidas, nurbs=True),
            lambda: pasada(convertidas, fuzzy=1e-4),
        )
    buena = None
    for i, camino in enumerate(caminos):
        try:
            candidata = camino()
        except ErrorGeometria:
            continue
        if mal(candidata):
            continue
        buena = candidata
        if i == 0 and siempre() is not None and _mismo_resultado(siempre(), candidata, convertidas) and not mal(siempre()):
            buena = siempre()                      # dos maneras distintas dan lo mismo
        if not (operacion == "intersecar" and esta_vacia(buena)):
            break                   # un común vacío solo vale si ningún otro camino encuentra algo
    if buena is None:
        # Estanco, solo con aristas compartidas: sale como siempre, con su aviso (B-126). Antes un reintento que no sacaba
        # nada tapaba este y el corte terminaba en error.
        buena = next((r for r in pellizcadas if not mal(r)), None)
        if buena is None:
            raise ErrorGeometria(f"{operacion} no da un resultado creíble. {CONSEJO_CONTACTO}")
        if avisos is not None:
            avisos.append(f"quedaron {_aristas_defectuosas(buena)[1]} aristas compartidas por más de dos caras (posible "
                          f"contacto tangente o en cuña); {REVISAR}")
    elif avisos is not None and hecha and buena is hecha[0]:
        avisos.extend(de_siempre)
    return buena


def _reintentar_booleana(objetivo, herramienta, operacion, volumenes, avisos, **modo):
    """Corre el kernel y verifica el resultado; si no es creíble, reintenta (ver `booleano`) hasta `_TOPE_REINTENTOS_S`
    o el doble de la primera pasada. `modo`: va a cada pasada."""
    inicio = _reloj()
    revision = []
    try:
        resultado, intactas = _booleana(objetivo, herramienta, operacion, con_historial=True, revision_aristas=revision,
                                        **modo)
    except ErrorGeometria:
        # B-2056: la pasada en paralelo a veces falla en el kernel con lo mismo que en serie sale (b341, en Windows)
        resultado, intactas = _booleana(objetivo, herramienta, operacion, con_historial=True, revision_aristas=revision,
                                        **{**modo, "paralelo": False})
    # B-2305: se vuelve a medir solo la primera pasada; los reintentos quedan como estaban (B-144: con la segunda
    # medida aceptarían uno que después la integral por defecto mide mal)
    problema = _problema_booleana(objetivo, herramienta, operacion, resultado, volumenes, intactas,
                                 revision_aristas=revision, remedir=True)
    if problema is None:
        return resultado
    mejor, peor_problema = resultado, problema
    duracion = _gastado(inicio)
    solo_compartidas = problema[0] == 1 and problema[1].startswith("0 aristas libres") and "inválido" not in problema[1]
    tope = 0 if solo_compartidas and duracion > _PASADA_LENTA_S else duracion + max(_TOPE_REINTENTOS_S, 2 * duracion)
    if _SIN_TOPE.get():
        tope = math.inf
    for intento in _REINTENTOS_BOOLEANA:
        if _gastado(inicio) > tope:
            break                   # B-567: el kernel insiste en fallar; el error llega en segundos, no en 30-45
        if intento.get("invertir") and operacion == "cortar":
            continue
        if intento.get("nurbs") and (problema[0] < 2 and volumenes is None):
            continue                # sin volúmenes de referencia no hay cómo saber si el B-spline cambió el resultado
        try:
            candidato, intactas = _booleana(objetivo, herramienta, operacion, con_historial=True, **modo, **intento)
        except ErrorGeometria:
            continue
        p = _problema_booleana(objetivo, herramienta, operacion, candidato, volumenes, intactas)
        if p is None and intento.get("nurbs") and problema[0] < 2:
            # El B-spline mueve el volumen unas milésimas (285: +0,8 % de la herramienta, un contacto tangente que ya era
            # correcto). Vale solo si el cambio es grande: el resultado anterior decía «sin contacto» con aristas rotas.
            if not _cambia_el_volumen(resultado, candidato, volumenes):
                continue
        if p is None:
            return candidato
        if (p[0], p[2]) < (peor_problema[0], peor_problema[2]):
            mejor, peor_problema = candidato, p
    if peor_problema[0] >= 2:
        raise ErrorGeometria(f"{operacion} da un imposible ({peor_problema[1]}). {CONSEJO_CONTACTO}")
    libres, no_manifold = _aristas_defectuosas(mejor)
    (la, _), (lb, _) = _aristas_defectuosas(objetivo), _aristas_defectuosas(herramienta)
    if libres > la + lb or "sólido inválido" in peor_problema[1]:
        # No estanco o inválido: nunca sale en silencio (B-39). Solo-no-manifold SÍ se devuelve: el cuerpo sigue
        # estanco y puede ser la geometría real (un agujero tangente a una pared pellizca el material, B-126).
        raise ErrorGeometria(f"{operacion} sin resultado estanco ({peor_problema[1]}). {CONSEJO_CONTACTO}")
    if avisos is not None:
        avisos.append(f"quedaron {no_manifold} aristas compartidas por más de dos caras (posible contacto tangente "
                      f"o en cuña); {REVISAR}")
    return mejor


def unificar_caras(forma):
    """Fusiona las caras coplanares (o sobre la misma superficie) que deja una booleana, como el resultado limpio
    de Fusion. Sin esto, unir dos prismas en L deja la cara de atrás partida en dos y un empalme más grande que
    el tramo partido falla. Si no se puede simplificar, devuelve la forma tal cual."""
    return _unificar_caras(forma)[0]


def _caras_esfericas(forma):
    """Cantidad de caras esféricas de `forma`."""
    return sum(BRepAdaptor_Surface(c, False).GetType() == GeomAbs_Sphere for c in caras(forma))


def _unificar_caras(forma, entradas=()):
    """Forma unificada y copias de caras y aristas de las entradas que el historial conserva intactas."""
    try:
        # Aislar la topología protege las entradas; conservar su malla evita volver a teselar todo el cuerpo.
        copia = BRepBuilderAPI_Copy(forma, copyGeom=False, copyMesh=True)
        u = ShapeUpgrade_UnifySameDomain(copia.Shape(), True, True, False)
        u.Build()
        resultado = u.Shape()
        if resultado.IsNull():
            return forma, ()
        if _caras_esfericas(resultado) < _caras_esfericas(forma) and not _brepcheck_estable(resultado):
            # B-575: juntar a la vez las caras de una esfera y las aristas de su borde dejaba inválido el común de dos
            # esferas (daba la esfera entera); sin juntar aristas queda válido.
            u = ShapeUpgrade_UnifySameDomain(copia.Shape(), False, True, False)
            u.Build()
            resultado = u.Shape()
            if resultado.IsNull():
                return forma, ()
        if not entradas or len(caras(resultado)) <= _MAX_CARAS_REVISADAS:
            return resultado, ()  # los sólidos chicos se revisan enteros, sin el filtro por caras conocidas
        historial = u.History()
        hay_cambios = historial.HasModified() or historial.HasRemoved()
        conocidas = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
        for entrada in entradas:
            for cara in caras(entrada):
                conocidas.Add(cara)
        intactas = []
        for cara in caras(forma):
            if not conocidas.Contains(cara):
                continue
            duplicada = copia.ModifiedShape(cara)
            subformas = (s for tipo in (TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX) for s in _explorar(duplicada, tipo))
            if not hay_cambios or not any(historial.IsRemoved(s) or historial.Modified(s).Size() for s in subformas):
                intactas.append(duplicada)
        # REN-15: también las aristas de las entradas que la copia conserva; sin esto toda arista de una cara cambiada
        # parece nueva y `_cara_reducida` revisa los 3000 contornos de la placa.
        # B-885: cada arista va con el índice de su entrada, `(k, arista)`.
        de_forma = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
        for a in _explorar(forma, TopAbs_EDGE):
            de_forma.Add(a)
        for k, entrada in enumerate(entradas):
            for a in _explorar(entrada, TopAbs_EDGE):
                if de_forma.Contains(a):
                    duplicada = copia.ModifiedShape(a)
                    if not hay_cambios or not (historial.IsRemoved(duplicada) or historial.Modified(duplicada).Size()):
                        intactas.append((k, duplicada))
        return resultado, intactas
    except Exception:  # noqa: BLE001
        return forma, ()


def _quitar_cables_colgados(forma, revision_aristas=None):
    """Saca de las caras los cables internos ABIERTOS cuyas aristas tocan una sola cara.

    El kernel deja esos cables cuando una booleana tiene contacto TANGENCIAL: unir un cuerpo cuyo
    disco de apoyo queda justo tangente a una cara curva del objetivo (B-28: el puerto de
    oxidante del motor cohete contra la pared interior r=45 de la camisa) cuelga de esa cara los
    tramos de la línea de tangencia que no unen nada. Son restos topológicos sin volumen ni área:
    «Revisar geometría» los cuenta como aristas libres y el cuerpo sale «no estanco» con todo su
    material. Si no hay nada que sacar (lo normal), o la forma reconstruida no queda tan bien como
    la original, se devuelve tal cual: peor caso, el defecto queda como estaba."""
    if forma is None or forma.IsNull() or forma.ShapeType() not in (TopAbs_SOLID, TopAbs_COMPOUND):
        return forma
    colgantes, no_manifold = _aristas_libres_y_no_manifold(forma)
    if not colgantes:
        if revision_aristas is not None:
            revision_aristas.append((0, no_manifold))  # si reconstruye, la validación debe contar de nuevo
        return forma

    def es_colgante(a):
        return any(a.IsSame(c) for c in colgantes)

    builder = BRep_Builder()

    def reconstruir(cara_cruda):
        """Cara nueva sin los cables colgados (con las orientaciones ALMACENADAS, sin componer), o None."""
        vista = TopoDS.Face(cara_cruda)
        vista.Orientation(TopAbs_FORWARD)      # explorar los cables con su orientación guardada
        exterior = BRepTools.OuterWire_s(vista)
        quedan, saco = [], False
        exw = TopExp_Explorer(vista, TopAbs_WIRE)
        while exw.More():
            w = TopoDS.Wire(exw.Current())
            if (exterior is not None and w.IsSame(exterior)) or w.Closed():
                quedan.append(w)                # el borde de la cara y los agujeros reales se quedan
            else:
                exa = TopExp_Explorer(w, TopAbs_EDGE)
                while exa.More():
                    if not es_colgante(TopoDS.Edge(exa.Current())):
                        quedan.append(w)        # el cable une esta cara con otra: no es un resto
                        break
                    exa.Next()
                else:
                    saco = True
            exw.Next()
        if not saco:
            return None
        loc = TopLoc_Location()
        superficie = BRep_Tool.Surface_s(vista, loc)
        nueva = TopoDS_Face()
        builder.MakeFace(nueva, superficie, loc, BRep_Tool.Tolerance_s(vista))
        for w in quedan:
            builder.Add(nueva, w)
        nueva.Orientation(cara_cruda.Orientation())
        nueva.Location(cara_cruda.Location())
        return nueva

    def hijos(shape):
        """Subformas directas con su orientación y ubicación ALMACENADAS (sin componer)."""
        it = TopoDS_Iterator(shape, False, False)
        while it.More():
            yield it.Value()
            it.Next()

    solidos_crudos = [forma] if forma.ShapeType() == TopAbs_SOLID else list(hijos(forma))
    if not solidos_crudos or any(s.ShapeType() != TopAbs_SOLID for s in solidos_crudos):
        return forma
    caras_antes = len(caras(forma))
    nuevos = []
    for solido in solidos_crudos:
        nuevo_solido = TopoDS_Solid()
        builder.MakeSolid(nuevo_solido)
        for cascara in hijos(solido):
            if cascara.ShapeType() != TopAbs_SHELL:
                return forma
            nueva_cascara = TopoDS_Shell()
            builder.MakeShell(nueva_cascara)
            for cara in hijos(cascara):
                nueva = reconstruir(cara)
                builder.Add(nueva_cascara, cara if nueva is None else nueva)
            nueva_cascara.Orientation(cascara.Orientation())
            nueva_cascara.Location(cascara.Location())
            builder.Add(nuevo_solido, nueva_cascara)
        nuevo_solido.Orientation(solido.Orientation())
        nuevo_solido.Location(solido.Location())
        nuevos.append(nuevo_solido)
    limpia = nuevos[0] if len(nuevos) == 1 else None
    if limpia is None:
        compuesto = TopoDS_Compound()
        builder.MakeCompound(compuesto)
        for s in nuevos:
            builder.Add(compuesto, s)
        limpia = compuesto
    volumen_original = volumen(forma)
    mejora = (es_valida(limpia) and len(caras(limpia)) == caras_antes
              and len(solidos(limpia)) == len(solidos_crudos)
              and abs(volumen(limpia) - volumen_original) <= 1e-4 * max(volumen_original, 1e-9))
    return limpia if mejora else forma


def _union_general_creible(formas, unida):
    """False si la unión de varias formas no está vacía y su volumen cae fuera de [la mayor, la suma] (B-39: el
    kernel perdía material sin avisar) o le falta una pieza entera (B-125); entonces `unir_todos` une de a pares, que sí
    reintenta. Solo entre sólidos.
    shortcut: con más de _MAX_PIEZAS_REVISADAS piezas que se solapan no se buscan piezas perdidas (retícula: miles de
    barras), subir si aparece un caso."""
    try:
        if esta_vacia(unida):
            return False
        if any(es_forma_libre(f) or not solidos(f) for f in (*formas, unida)):
            return True
        vols = [abs(_integral(f, BRepGProp.VolumeProperties_s)) for f in formas]
        tol = 1e-6 * sum(vols) + _TOPE_VOLUMEN_BOOLEANA * min(vols)
        v = abs(_integral(unida, BRepGProp.VolumeProperties_s))
        if not max(vols) - tol <= v <= sum(vols) + tol:
            return False
        return (v >= sum(vols) - tol or len(formas) > _MAX_PIEZAS_REVISADAS
                or not any((_parte_afuera(f, unida) or 0.0) >= 0.25 for f in formas))
    except Exception:  # noqa: BLE001 — una integración que falla no rechaza la unión
        return True


def unir_de_una_pasada(formas):
    """La unión de todas las `formas` en una operación general del kernel, o None si su resultado no es creíble
    (`_union_general_creible`): quien llama une de a pares, que sí reintenta."""
    from OCP.collections import List_TopoDS_Shape
    args, herr = List_TopoDS_Shape(), List_TopoDS_Shape()
    args.Append(formas[0])
    for f in formas[1:]:
        herr.Append(f)
    op = BRepAlgoAPI_Fuse()
    op.SetArguments(args)
    op.SetTools(herr)
    op.SetRunParallel(PARALELO)
    op.SetNonDestructive(True)   # B-48: no escribir en las entradas
    op.SetCheckInverted(False)   # B-972b: 0,15 s de 1,4 en «paleta lucia»; el resultado lo revisa `_union_general_creible`
    op.Build()
    if not op.IsDone() or op.Shape().IsNull():
        return None
    unida = _quitar_cables_colgados(unificar_caras(op.Shape()))
    return unida if _union_general_creible(formas, unida) else None


def unir_todos(formas):
    """Une todas las formas. Con más de dos, una sola operación general (una pasada del kernel en vez de una unión
    por pieza contra un resultado cada vez más grande: con el texto de un repujado era lo que más tardaba)."""
    formas = [f for f in formas if f is not None]
    if not formas:
        raise ErrorGeometria("No hay geometría para unir.")
    if len(formas) > 2:
        try:
            unida = unir_de_una_pasada(formas)
            if unida is not None:
                return unida
        except Exception:  # noqa: BLE001 — si la operación general no puede, queda la unión de a pares
            pass
    resultado = formas[0]
    for f in formas[1:]:
        resultado = booleano(resultado, f, "unir")
    return resultado


def compuesto(formas):
    """Reúne formas en un solo compuesto, sin fusionarlas (SDK 1.88, `sdk.geo.compuesto`): como herramienta de `booleano` hace UNA
    sola operación con todas (una por cada una es mucho más lento y cada paso recalcula el cuerpo)."""
    c = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(c)
    for f in formas:
        b.Add(c, f)
    return c


# ---------------------------------------------------------------- consultas
# Caras que la integración de OpenCascade resuelve bien (las barridas por una curva también: es una sola dirección).
_CONTROL_RELATIVO = 1e-3          # malla de control: desvío relativo al tamaño de cada cara (rápida, ~0,3 s)
_DEFLEXION_FINA = 6e-5            # malla fina: de la diagonal de la caja (~0,02 mm en una pieza de 300 mm; B-914: con
                                  # 3e-5 daba 2-6e-5 menos de volumen en 2,5 veces el tiempo, 2-5 s en el Brazo Robótico)
_DEFLEXION_MINIMA = 0.01          # mm: menos hace fallar el mallado de algunas B-spline (queda una cara sin malla)
_ERROR_GROSERO = 0.05             # diferencia relativa a partir de la cual la integración exacta se descarta
_ERROR_SIN_PARTIR = 0.005         # lo mismo si una cara pasa el tope de partir en nudos: ahí erra de 1 a 3 % (B-1204)
_ERROR_DE_CONTROL = 0.01          # lo que la malla de media deflexión puede apartarse de la de control sin estar rota
_EPS_VOLUMEN = 1e-8               # error relativo de la integración adaptativa del volumen de una forma libre (B-129)
_CARAS_FINAS = 300                # caras de la forma hasta las que se integra fino (cada una cuesta de 0,4 a unos 10 ms)
# Polos de una cara B-spline hasta los que la integración adaptativa es rápida y confiable. Medido en las piezas de
# EXTRUSOR XOX.f3z: con ≤ 170 polos coincide con Eps 1e-12; con 244 o más tarda de 0,2 a 2 s y puede errar 1 % a 10 %
# (más que la de siempre), y el cuerpo de la cartera del .f3d subió 0,4 % y tardó 3 veces más.
_POLOS_FINOS = 170
_POLOS_REGLADOS = 1700            # B-386: rosca completa (1160) y surco de 40 vueltas (hasta 1688)


def es_forma_libre(forma):
    """True si alguna cara es B-spline, Bézier, desfasada u otra superficie libre."""
    return any(BRepAdaptor_Surface(c).GetType() not in _ANALITICAS for c in caras(forma))


def _apta_para_integral_fina(forma, polos_reglados=0):
    """True si la forma tiene hasta `_CARAS_FINAS` caras y sus caras libres son todas B-spline de hasta `_POLOS_FINOS`
    polos (B-129: lentes de esferas, agujeros roscados chicos). `polos_reglados` admite además superficies con solo dos
    polos en una dirección, para integrar hélices con una tolerancia intermedia (B-386)."""
    from OCP.GeomAbs import GeomAbs_BSplineSurface
    lista = caras(forma)
    if len(lista) > _CARAS_FINAS:
        return False
    for c in lista:
        sup = BRepAdaptor_Surface(c)
        if sup.GetType() in _ANALITICAS:
            continue
        if sup.GetType() != GeomAbs_BSplineSurface:
            return False
        bs = sup.BSpline()
        polos = bs.NbUPoles() * bs.NbVPoles()
        if polos > _POLOS_FINOS and (min(bs.NbUPoles(), bs.NbVPoles()) != 2 or polos > polos_reglados):
            return False
    return True


def _contorno_extruido(forma):
    """True si la forma sale de extruir una curva libre (le queda esa cara, o su desfasada): su Vaciado, con o sin empalme."""
    from OCP.GeomAbs import GeomAbs_OffsetSurface
    for c in caras(forma):
        sup = BRepAdaptor_Surface(c)
        if sup.GetType() == GeomAbs_OffsetSurface:
            sup = sup.BasisSurface()
        if sup.GetType() == GeomAbs_SurfaceOfExtrusion:
            return True
    return False


def _por_malla(forma, funcion, deflexion, relativa, angulo=0.2):
    """GProp de volumen o área sobre la malla de una COPIA (la malla de la vista no se toca). None si una cara no se malló o
    su malla quedó vacía (B-172: integrar una malla vacía o rota en GProp puede violar el acceso en TKernel y cerrar la
    app; quien llama sigue con la integración exacta)."""
    division = _dividir_para_malla(forma)
    if division is not None:
        valor = _integrar_malla(division[0], funcion, deflexion, relativa, angulo, exigir_completa=True)
        if valor is not None:
            return valor
    return _integrar_malla(BRepBuilderAPI_Copy(forma).Shape(), funcion, deflexion, relativa, angulo)


def _integrar_malla(copia, funcion, deflexion, relativa, angulo=0.2, exigir_completa=False):
    BRepMesh_IncrementalMesh(copia, deflexion, relativa, angulo, True)
    for c in caras(copia):
        malla = BRep_Tool.Triangulation_s(c, TopLoc_Location())
        if (malla is None or malla.NbTriangles() == 0 or malla.NbNodes() == 0
                or (exigir_completa and _cara_incompleta(malla))):
            return None
    p = GProp_GProps()
    funcion(copia, p, False, False, True) if funcion is BRepGProp.VolumeProperties_s else funcion(copia, p, False, True)
    return p


_INTEGRALES = {}         # B-578: (forma, función, eps) → (hijos, valor), como `_CAJAS`


def _integral(forma, funcion, eps=None):
    return _gprop_integral(forma, funcion, eps).Mass()


def _gprop_integral(forma, funcion, eps=None):
    """Volumen o área por la integración exacta de OpenCascade, sin el control por malla de `_propiedades`. Con `eps`
    (solo volumen) la integración es adaptativa hasta ese error relativo estimado; si el kernel falla en una forma
    rota, vale la integración por defecto (sin esa precisión, pero con un número). B-578: recuerda las últimas; una
    booleana verificaba con 8 integrales de las mismas formas (20 ms cada una con una rosca modelada)."""
    return _recordada((forma, funcion, eps), lambda: _integrar(forma, funcion, eps))


def _recordada(clave, calcular):
    """`calcular()` recordado en `_INTEGRALES`; se rehace si a la forma (`clave[0]`) se le agregaron hijos."""
    hijos = clave[0].NbChildren()
    guardada = _INTEGRALES.get(clave)
    if guardada is not None and guardada[0] == hijos:
        return guardada[1]
    valor = calcular()
    if len(_INTEGRALES) >= _TOPE_CAJAS:
        try:
            _INTEGRALES.pop(next(iter(_INTEGRALES)), None)
        except (RuntimeError, StopIteration):       # otro hilo (MCP en vivo) la cambió a la vez: se empieza de nuevo
            _INTEGRALES.clear()
    _INTEGRALES[clave] = (hijos, valor)
    return valor


_TRAMOS_TRAZADO = 150      # tramos de una sola spline; los Vaciados de contornos dibujados a mano traen de 20 a 80


def _por_tramos(forma, funcion):
    """B-2622: la medida integrada tramo por tramo si `forma` trae splines que OpenCascade integra mal; si no, None."""
    def calcular():
        from . import medida_tramos
        # Los Vaciados tienen su propia medida afinada con malla (B-2413): las paredes convertidas siguen ahí y las
        # desfasadas también, salvo con las splines de un trazado, donde esa malla erraba 0,36 %
        minimo = _TRAMOS_TRAZADO if _tiene_cara_desfasada(forma) else None
        if _tiene_pared_convertida(forma) or not medida_tramos.hace_falta(
                forma, minimo, _TOPE_TRAMOS_CARA, _TOPE_TRAMOS):
            return None, None
        return medida_tramos.medir(forma)
    return _recordada((forma, None, "tramos"), calcular)[funcion is not BRepGProp.VolumeProperties_s]


def _integrar(forma, funcion, eps):
    if (tramos := _por_tramos(forma, funcion)) is not None:
        return tramos
    if eps is not None:
        try:
            p = GProp_GProps()
            funcion(forma, p, eps)
            return p
        except Exception:  # noqa: BLE001 — Standard_Failure de OCP en formas degeneradas
            pass
    p = GProp_GProps()
    funcion(forma, p)
    return p


_PARTIDAS = {}           # forma → (hijos, copia partida), como `_CAJAS`
# shortcut: con más tramos (nU × nV) en una cara curva, o más en toda la forma, no se parte. Una solevación con carril
# trae 800 a 58 000 en una cara: partirla tarda 4 a 7 s o no termina. Arriba del tope queda la integración de siempre
# con su control por malla. El brazo de B-1245 tiene 249 por cara y 498 en total (sin partir, centro a 0,01 mm). P-549.
_TOPE_TRAMOS_CARA, _TOPE_TRAMOS = 500, 2000


def _tramos_borde_spline(cara):
    """Tramos (nudos) de los bordes spline de una cara PLANA; 0 si no es plana o sus bordes son rectas y arcos."""
    from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line
    if BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane:
        return 0
    cn = GeomAbs_Shape.GeomAbs_CN
    total = 0
    for e in _explorar(cara, TopAbs_EDGE):
        arista = TopoDS.Edge(e)
        if BRep_Tool.IsGeometric_s(arista):
            c = BRepAdaptor_Curve(arista)
            if c.GetType() not in (GeomAbs_Line, GeomAbs_Circle):
                total += c.NbIntervals(cn)
    return total if total > 1 else 0


def _tramos_curvos(forma):
    """Tramos (nU × nV) de cada cara con nudos (las analíticas redondas no tienen)."""
    sin_nudos = (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus)
    cn = GeomAbs_Shape.GeomAbs_CN
    return [a.NbUIntervals(cn) * a.NbVIntervals(cn) for a in map(BRepAdaptor_Surface, caras(forma)) if a.GetType() not in sin_nudos]


def _partida_en_nudos(forma):
    """`forma` lista para integrar: una copia con las caras curvas partidas en los nudos de sus splines. OpenCascade
    integra con pocos puntos por cara y, con un spline de varios tramos, erraba aunque la forma estuviera bien (B-1245:
    un prisma de spline de 8 puntos daba el centro de masa 2,7 mm corrido y una solevación vaciada, 115 mm). Sin nada
    que partir, pasado el tope de tramos o si el kernel falla, la misma forma."""
    hijos = forma.NbChildren()
    guardada = _PARTIDAS.get(forma)
    if guardada is not None and guardada[0] == hijos:
        return guardada[1]
    partida = forma
    try:
        cn = GeomAbs_Shape.GeomAbs_CN
        tramos = _tramos_curvos(forma)
        # B-1261: una cara plana con borde spline de varios tramos da el área y el centro mal; ahí también se parten
        # las pcurvas de los bordes en sus nudos (con el criterio C0 no se parten). Solo si no hay caras curvas: con ellas
        # el criterio CN movía el centro de una solevación vaciada (B-1245) y sus caras ya parten las pcurvas.
        bordes = [tramo for tramo in map(_tramos_borde_spline, caras(forma)) if tramo]
        if (tramos or bordes) and max(tramos + bordes) <= _TOPE_TRAMOS_CARA and sum(tramos + bordes) <= _TOPE_TRAMOS:
            # shortcut: parte todas las caras curvas (2,5 s en una solevación vaciada de 502 caras, una vez); P-549.
            paso = ShapeUpgrade_ShapeDivideContinuity(BRepBuilderAPI_Copy(forma).Shape())
            paso.SetBoundaryCriterion(GeomAbs_Shape.GeomAbs_C0)
            paso.SetPCurveCriterion(cn if bordes and not tramos else GeomAbs_Shape.GeomAbs_C0)
            paso.SetSurfaceCriterion(cn)
            paso.SetTolerance(1e-7)
            if paso.Perform() and not paso.Result().IsNull():
                partida = paso.Result()
    except Exception:  # noqa: BLE001 — Standard_Failure de OCP: se integra la forma como está
        pass
    if len(_PARTIDAS) >= _TOPE_CAJAS:
        _PARTIDAS.clear()
    _PARTIDAS[forma] = (hijos, partida)
    return partida


def _propiedades(forma, funcion):
    return _gprop_propiedades(forma, funcion).Mass()


def _gprop_propiedades(forma, funcion):
    """`_medir` recordada: la malla fina cuesta segundos y el informe de `shell` medía dos veces el mismo vaciado."""
    return _recordada((forma, funcion, "medir"), lambda: _medir(forma, funcion))


def _volumen_creible(forma, exacta, volumen):
    """¿Sirve la integración fina? B-2413: en la pared reglada recortada de un vaciado daba -176 por 4668, y en otra
    -6,15e14 por 29 (la común también). Vale si coincide con la común y entra en la caja; si no, decide la malla."""
    basto = _gprop_integral(exacta, BRepGProp.VolumeProperties_s).Mass()
    caja = _caja_occ(forma, 0, holgada=True)        # la barata: es cota superior y la exacta cuesta 4 ms por cara
    if (caja and abs(volumen) <= math.prod(b - a for a, b in zip(caja.CornerMin().Coord(), caja.CornerMax().Coord(), strict=True))
            and abs(volumen - basto) <= _ERROR_GROSERO * abs(basto)):
        return True
    control = _por_malla(forma, BRepGProp.VolumeProperties_s, _CONTROL_RELATIVO, True, 0.2)
    return control is None or abs(volumen - control.Mass()) <= _ERROR_GROSERO * abs(control.Mass())


def _solo_helices(forma):
    """True si toda cara curva que no es analítica es el filete reglado de una rosca modelada."""
    from OCP.GeomAbs import GeomAbs_BSplineSurface
    from .solidos_modificar import _es_filete     # local: solidos_modificar carga medio núcleo
    try:
        curvas = [(c, s) for c in caras(forma) if (s := BRepAdaptor_Surface(c)).GetType() not in _ANALITICAS]
        return bool(curvas) and all(s.GetType() == GeomAbs_BSplineSurface
                                    and min(s.BSpline().NbUPoles(), s.BSpline().NbVPoles()) == 2
                                    and _es_filete(c, minimo=1.2) for c, s in curvas)
    except Exception:  # noqa: BLE001 — en la duda, se parte como siempre
        return False


def _medir(forma, funcion):
    """Volumen o área. La integración de OpenCascade es exacta y rápida con caras analíticas y con la mayoría de las
    libres (barridos, recubrimientos, bobinas), pero en superficies libres muy recortadas puede errar mucho: el fuelle
    de un .f3d de Fusion daba 180 791 mm³ contra 124 672 de Fusion (con tolerancia, 125 050 en 27 s). Con caras libres
    se controla contra una malla rápida; si difieren más de 5 % (un error grosero: la malla se equivoca menos de 1,5 %
    incluso en un alambre de 1 mm), vale una malla fina: 124 718 mm³ en ~1 s. La integración exacta va sobre
    `_partida_en_nudos`, salvo el volumen de una rosca (B-2441): la integral fina da lo mismo sin partir y partir los
    filetes de una rosca parcial costaba 2 s. Con splines de nudos escondidos (`_por_tramos`) no hace falta nada de eso."""
    if (tramos := _por_tramos(forma, funcion)) is not None:
        return tramos
    rosca = (funcion is BRepGProp.VolumeProperties_s and _apta_para_integral_fina(forma, _POLOS_REGLADOS)
             and _solo_helices(forma))
    exacta = forma if rosca else _partida_en_nudos(forma)
    if not es_forma_libre(forma):
        return _gprop_integral(exacta, funcion)
    volumetrico = funcion is BRepGProp.VolumeProperties_s
    # B-2413: en la pared que una booleana pasó a B-spline erran la integral fina (−4 a +4 %) y la común: vale la malla.
    convertida = volumetrico and _tiene_pared_convertida(forma)
    if volumetrico and not convertida:
        # B-129: la lente de dos esferas erraba hasta 0,5 mm³. Sin malla de control: los errores groseros que ella
        # atrapa son de caras libres grandes. shortcut: regladas, solo hasta 1700 polos y 300 caras; medir antes de
        # ampliar a superficies más complejas (B-386: 1e-6 corrige el 2 % de la rosca; la solevación libre grande
        # conserva su control).
        eps = (_EPS_VOLUMEN if _apta_para_integral_fina(forma)
               else 1e-6 if _apta_para_integral_fina(forma, _POLOS_REGLADOS) else None)
        if eps is not None:
            fino = _gprop_integral(exacta, funcion, eps)
            if _volumen_creible(forma, exacta, fino.Mass()):
                return fino
    exacto = _gprop_integral(exacta, funcion)
    if medida_lenta(forma):
        # Ni la malla de control (relativa) malla entera esa cara (vaciado de 60 mm de alto: 38 787 por 17 250 mm³) ni
        # la fina termina: vale una sola malla en mm, y solo si salió completa.
        malla = _integrar_malla(BRepBuilderAPI_Copy(forma).Shape(), funcion, _DEFLEXION_PESADA, False, exigir_completa=True)
        if malla is not None:
            return malla
    # B-1550: con más tramos que el tope de partir, la malla de control de 1e-3 y 0,2 rad tarda de 1,4 a 47 s (una
    # solevación con pliegue: 799×21 polos); con 1e-2 y 0,5 rad tarda 0,4 s y sigue dentro de 0,5 % de la exacta.
    tramos = _tramos_curvos(forma)
    muchos = sum(tramos) > _TOPE_TRAMOS
    # shortcut: con `muchos` sigue el 5 %: ahí la malla fina puede tardar minutos.
    tope = _ERROR_SIN_PARTIR if not muchos and max(tramos, default=0) > _TOPE_TRAMOS_CARA else _ERROR_GROSERO
    control = _por_malla(forma, funcion, _CONTROL_RELATIVO * 10 if muchos else _CONTROL_RELATIVO, True, 0.5 if muchos else 0.2)
    # R3-B03: el desfase de una cara libre (vaciado hacia afuera de una solevación) la integra mal sin avisar (0,4 % del
    # volumen y 0,7 mm de centro, bajo el 5 % de abajo) y partirla en nudos no la toca (tiene 1 tramo): vale la malla fina.
    desfasada = convertida or _tiene_cara_desfasada(forma)
    if control is None or (not desfasada and abs(exacto.Mass() - control.Mass()) <= tope * abs(control.Mass())):
        return exacto
    caja = caja_envolvente(forma)
    deflexion = max(_DEFLEXION_MINIMA, math.dist(*caja) * _DEFLEXION_FINA if caja else 0)
    chica = deflexion <= _DEFLEXION_MINIMA      # hasta ~170 mm de diagonal
    if desfasada and volumetrico and chica and _contorno_extruido(forma) and not medida_lenta(forma):
        # B-2413: en el vaciado de un contorno extruido, la cara desfasada se malla mal (hasta 0,33 % de volumen a
        # 0,01 mm) y una B-spline converge: pasada a B-spline y mallada a la mitad queda a 0,1 % o menos. Si no sale (cara
        # sin malla), vale la de siempre. shortcut: solo contornos extruidos en piezas chicas; en una solevación ya erraba
        # menos de 0,05 % y afinarla costaba de 3 a 9 veces más, y en una pared de 400 mm costaba 16 s más sin cambiar nada.
        try:
            lisa = _sin_desfasadas(forma)
        except Exception:  # noqa: BLE001 — Standard_Failure de OCP: se malla la forma como está
            lisa = forma
        medio = _por_malla(lisa, funcion, deflexion / 2, False)
        if medio is not None and abs(medio.Mass() - control.Mass()) <= _ERROR_DE_CONTROL * abs(control.Mass()):
            return medio
    fino = _por_malla(forma, funcion, deflexion, False)
    return fino if fino is not None else control


def _tiene_cara_desfasada(forma):
    from OCP.GeomAbs import GeomAbs_OffsetSurface
    return any(BRepAdaptor_Surface(c).GetType() == GeomAbs_OffsetSurface for c in caras(forma))


# Polos de la B-spline base de una cara desfasada desde los que la malla fina no tiene tope. Medido (vaciado de 1 mm de
# solevaciones de splines onduladas): con 1825 polos tarda de 5 a 16 s; con 3625, de 20 s a más de 750 s, y a veces ni
# malla la cara. Ahí vale `_DEFLEXION_PESADA` (8 a 10 s), a 0,3 % de la malla más fina probada.
_POLOS_DESFASADA = 2000
_DEFLEXION_PESADA = 0.05


def medida_lenta(forma):
    """True si medir el volumen o el área de `forma` tarda varios segundos: una cara desfasada de una B-spline de más de
    `_POLOS_DESFASADA` polos (vaciado de una solevación de splines onduladas). La barra de estado no la mide."""
    from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_OffsetSurface
    for c in caras(forma):
        sup = BRepAdaptor_Surface(c)
        if sup.GetType() == GeomAbs_OffsetSurface:
            base = sup.BasisSurface()
            if base.GetType() == GeomAbs_BSplineSurface and base.NbUPoles() * base.NbVPoles() > _POLOS_DESFASADA:
                return True
    return False


def misma_pieza(a, b):
    """¿`a` y `b` son la misma pieza? Para avisar si lo recalculado no es lo guardado (B-2470): caras, vértices y área.
    shortcut: el área es la de OpenCascade sin partir (`volumen` sobre los 328 cuerpos del Brazo tardaba 28 s; esto, 2 s);
    no ve un cambio que conserve las tres cosas."""
    def huella(forma):
        p = GProp_GProps()
        BRepGProp.SurfaceProperties_s(forma, p)
        puntos = sorted(tuple(round(x, 6) for x in BRep_Tool.Pnt_s(TopoDS.Vertex(v)).Coord())
                        for v in _explorar(forma, TopAbs_VERTEX))
        return len(caras(forma)), puntos, p.Mass()

    (na, va, sa), (nb, vb, sb) = huella(a), huella(b)
    return na == nb and va == vb and abs(sa - sb) <= 1e-6 * max(1.0, abs(sb))


def volumen(forma):
    return _propiedades(forma, BRepGProp.VolumeProperties_s)


def propiedades_volumen(forma):
    """GProp de volumen (masa, centro e inercia) de la misma integración que informa `volumen`. No modificarlo: queda
    recordado."""
    return _gprop_propiedades(forma, BRepGProp.VolumeProperties_s)


def volumen_exacto(forma, eps=None):
    """Volumen por integración exacta, sin malla (barato aun con B-spline): para comparar dos formas o descartar las
    degeneradas. Para informar un volumen, `volumen`: en paredes de spline sin `eps` esta erra hasta 12 % (B-1204). `eps`: integración adaptativa hasta ese error relativo (la de
    por defecto erra un 15 % en un barrido helicoidal de 40 vueltas: B-249)."""
    return _integral(forma, BRepGProp.VolumeProperties_s, eps)


TAMANO_MINIMO = 1e-3    # mm: un sólido más chico no sirve (la tolerancia del kernel es 1e-7 mm)
_CHATO = 1e-6           # |V| / (área · diagonal): degenerados ≤ 3,5e-8; una lámina de 0,01 × 100 × 100, 3,5e-5


def sin_volumen(forma):
    """True si un sólido no encierra volumen: vacío, más chico que TAMANO_MINIMO o chato (solevación entre perfiles
    coplanares, perfil paralelo a la ruta, escala casi nula). Una lámina de t × L × L da |V| / (A · d) ≈ t / (2,8 L):
    se acepta desde t ≈ 3e-6 · L. Es para sólidos (formas cerradas): una superficie no tiene volumen."""
    bb = caja_envolvente(forma)
    if bb is None:
        return True
    d = math.dist(*bb)
    if d < TAMANO_MINIMO:
        return True
    return abs(volumen_exacto(forma)) <= _CHATO * _integral(forma, BRepGProp.SurfaceProperties_s) * d


def area(forma):
    return _propiedades(forma, BRepGProp.SurfaceProperties_s)


def propiedades_superficie(forma):
    """GProp del área (masa y centro de superficie) por la integración exacta sobre `_partida_en_nudos`. No modificarlo:
    queda recordado. Para informar el área o el centro de una cara, no `BRepGProp.SurfaceProperties_s` directo (B-1261)."""
    if (tramos := _por_tramos(forma, BRepGProp.SurfaceProperties_s)) is not None:
        return tramos
    return _gprop_integral(_partida_en_nudos(forma), BRepGProp.SurfaceProperties_s)


def longitud(forma):
    """Largo de las aristas de `forma` (las compartidas cuentan una vez por cara, como GProp), integrado a 1e-9 mm.
    GProp integra con puntos fijos y se queda corto en elipses: 30 × 10 medía 134,244 en vez de 133,649 (B-494)."""
    from OCP.GCPnts import GCPnts_AbscissaPoint
    aristas = (TopoDS.Edge(e) for e in _explorar(forma, TopAbs_EDGE))
    return math.fsum(GCPnts_AbscissaPoint.Length_s(BRepAdaptor_Curve(e), 1e-9) for e in aristas
                     if BRep_Tool.IsGeometric_s(e))


def centro_masa(forma, superficie=False):
    """Centro de masa del volumen (o de la superficie)."""
    if superficie:
        p = propiedades_superficie(forma)
    else:
        p = propiedades_volumen(forma)
    c = p.CentreOfMass()
    return (c.X(), c.Y(), c.Z())


def centro_directo(forma):
    """Centro del volumen según OpenCascade sin partir ni controlar: barato y estable. Para ordenar o comparar formas
    (de él dependen los ids de las partes y las celdas guardadas), no para informarlo."""
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(forma, p)
    c = p.CentreOfMass()
    return (c.X(), c.Y(), c.Z())


def centro_quieto(forma, trsfs):
    """Por cada gp_Trsf, si deja el centro de `forma` en su lugar (la copia puede quedar encimada)."""
    c = gp_Pnt(*centro_directo(forma))
    return [c.Distance(c.Transformed(t)) < 1e-6 for t in trsfs]


# forma → (hijos, caja). La caja exacta de un cuerpo de 400 caras cuesta ~50 ms y la ventana la pedía 10 a 16 veces
# al aceptar un comando (P-121). La clave incluye la ubicación; `hijos` detecta un compuesto al que se le agregó algo.
_CAJAS, _TOPE_CAJAS = {}, 16      # chico: cada entrada retiene una forma vieja con su malla (memoria de la PC)


def caja_envolvente(forma):
    """Caja envolvente exacta. Add_s usaría la malla de visualización (si ya se teseló) y la agranda
    con la tolerancia: una placa de 80 mm medía 80,085. AddOptimal sin triangulación mide el sólido."""
    hijos = forma.NbChildren()
    guardada = _CAJAS.get(forma)
    if guardada is not None and guardada[0] == hijos:
        return guardada[1]
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(forma, b, False, False)
    if b.IsVoid():
        caja = None
    else:
        p0, p1 = b.CornerMin(), b.CornerMax()   # OCP 8: Bnd_Box.Get() ya no es convertible a Python
        caja = (p0.X(), p0.Y(), p0.Z()), (p1.X(), p1.Y(), p1.Z())
    if len(_CAJAS) >= _TOPE_CAJAS:
        try:
            _CAJAS.pop(next(iter(_CAJAS)), None)    # la más vieja: el tope evita retener formas que ya no se usan
        except (RuntimeError, StopIteration):       # otro hilo (MCP en vivo) la cambió a la vez: se empieza de nuevo
            _CAJAS.clear()
    _CAJAS[forma] = (hijos, caja)
    return caja


def caja_aproximada(forma):
    """Caja barata, algo más grande que `caja_envolvente` (polos de las curvas o la malla ya hecha, más la
    tolerancia): sirve para medir el tamaño de una pieza, no sus bordes. B-335: la exacta tardaba 90 ms por cuerpo de
    un STEP pesado (33 s con 379 cuerpos) solo para elegir el detalle de la malla."""
    b = _caja_occ(forma, 0.0, holgada=True)
    if b is None:
        return None
    p0, p1 = b.CornerMin(), b.CornerMax()
    return (p0.X(), p0.Y(), p0.Z()), (p1.X(), p1.Y(), p1.Z())


def punto_toca(forma, punto, tolerancia=1e-6):
    """¿El punto está sobre la forma (o dentro de ella si es un sólido), con esa tolerancia?"""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    return se_tocan(BRepBuilderAPI_MakeVertex(gp_Pnt(*[float(c) for c in punto])).Vertex(), forma, tolerancia)


def _dentro_de_cara(cara, punto, tolerancia=1e-7):
    """Pertenencia en UV de una cara plana: evita la costosa proyección general del clasificador 3D."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.ElSLib import ElSLib
    superficie = BRepAdaptor_Surface(cara)
    if superficie.GetType() != GeomAbs_Plane:
        return False
    uv = ElSLib.Parameters_s(superficie.Plane(), gp_Pnt(*map(float, punto)))
    return BRepClass_FaceClassifier(cara, gp_Pnt2d(*uv), tolerancia).State() == TopAbs_IN


def apoyos_tocan(forma, puntos, tolerancia):
    """Contacto de los perfiles de Extruir/Revolución con su base: prueba primero el interior recortado de caras planas."""
    if not puntos:
        return False
    try:
        vertices = [gp_Pnt(*map(float, p)) for p in puntos]
        for cara in caras(forma):
            superficie = BRepAdaptor_Surface(cara)
            if superficie.GetType() != GeomAbs_Plane:
                continue
            plano = superficie.Plane()
            cercanos = [(p, v) for p, v in zip(puntos, vertices, strict=True) if plano.Distance(v) <= tolerancia]
            if cercanos:
                caja = _caja_occ(cara, tolerancia, holgada=True)
                if any((caja is None or not caja.IsOut(v)) and _dentro_de_cara(cara, p) for p, v in cercanos):
                    return True
    except Exception:  # noqa: BLE001 — si falla OCC en la vía rápida, se mide como siempre
        pass
    # Un punto fuera de las caras planas puede tocar una curva, un borde o estar dentro del sólido.
    return any(punto_toca(forma, p, tolerancia) for p in puntos)


def punto_dentro(cara):
    """Punto interior de una cara plana, para clasificar perfiles de boceto como `Sketch.profiles` de Fusion.

    Verifica el centro del mayor triángulo útil. Sin malla o si el redondeo desplaza ese punto fuera de la cara,
    busca sobre el B-rep exacto. No modifica los contornos ni rellena los agujeros.
    """
    from OCP.BRepClass3d import BRepClass3d_SolidExplorer
    if cara is None or cara.IsNull() or cara.ShapeType() != TopAbs_FACE:
        raise ErrorGeometria("El perfil no tiene una cara válida.")
    try:
        tris = np.asarray(teselar(cara)[0], float).reshape(-1, 3, 3)
        if len(tris):
            areas = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)
            utiles = np.isfinite(areas) & (areas > 0)
            if utiles.any():
                punto = tris[int(np.argmax(np.where(utiles, areas, -1)))].mean(axis=0)
                if _dentro_de_cara(cara, punto):
                    return punto
    except Exception:  # noqa: BLE001 — OCC puede fallar al mallar una cara válida; se consulta su B-rep
        pass
    try:
        if not es_valida(cara) or _integral(cara, BRepGProp.SurfaceProperties_s) <= 0:
            raise ErrorGeometria("El perfil tiene una cara inválida o sin área.")
        if BRepAdaptor_Surface(cara).GetType() != GeomAbs_Plane:
            raise ErrorGeometria("El punto interior necesita una cara plana.")
        caja = caja_envolvente(cara)
        escala = math.dist(*caja)
        trabajo, cambio = cara, None
        if 0 < escala < 1e-3:
            # El clasificador falla por debajo de su precisión absoluta; una copia a escala evita esa ambigüedad.
            cambio = gp_Trsf()
            cambio.SetScale(gp_Pnt(*caja[0]), 1 / escala)
            trabajo = TopoDS.Face(BRepBuilderAPI_Transform(cara, cambio, True).Shape())
        punto = gp_Pnt()
        if BRepClass3d_SolidExplorer.FindAPointInTheFace_s(trabajo, punto) and _dentro_de_cara(
                trabajo, (punto.X(), punto.Y(), punto.Z())):
            if cambio is not None:
                punto.Transform(cambio.Inverted())
            return np.array([punto.X(), punto.Y(), punto.Z()])
    except ErrorGeometria:
        raise
    except Exception as e:  # noqa: BLE001 — las excepciones nativas de OCC no comparten una clase base
        raise ErrorGeometria("No se clasificó el interior del perfil.") from e
    raise ErrorGeometria("La cara es válida, pero sin punto interior.")


def _brepcheck_estable(forma):
    """Confirma en serie los fallos del análisis paralelo, sin desactivar los controles geométricos."""
    try:
        if BRepCheck_Analyzer(forma, GeomControls=True, theIsParallel=PARALELO).IsValid():
            return True
    except Exception:  # noqa: BLE001 — B-323: el análisis paralelo junta las fallas de sus hilos en un Standard_ProgramError
        pass
    return BRepCheck_Analyzer(forma, GeomControls=True, theIsParallel=False).IsValid()


_VALIDAS, _TOPE_VALIDAS = {}, 32     # REN-15: forma → (huella, hojas); válida si cada hoja lo es (sin hojas: probada)


def es_valida(forma):
    """BRepCheck completo, salvo que la forma ya haya dado válida o salga de una booleana revisada en lo que cambió
    (`_recordar_valida`): entonces basta con que lo sean sus entradas, que se revisan una sola vez. REN-15: la extrusión
    revisaba entera la placa de 3000 agujeros en cada edición (8–17 s)."""
    if VALIDACION != "completa" and _valida_conocida(forma):
        return True
    valida = _brepcheck_estable(forma)
    if valida:
        _guardar_valida(forma, ())
    return valida


def _valida_conocida(forma):
    guardada = _VALIDAS.get(forma)
    if not _sin_tocar(forma, guardada):
        return False
    if guardada[1] and not all(es_valida(h) for h in guardada[1]):
        return False
    _guardar_valida(forma, (), guardada[0])
    return True


def _recordar_valida(resultado, entradas):
    """Anota que `resultado` es válido si lo son sus entradas (su revisión por partes dio bien). Las hojas son las
    entradas grandes que nadie revisó entero todavía; las chicas se revisan ya (cuesta poco) y una rota no anota nada."""
    hojas = set()
    for e in entradas:
        guardada = _VALIDAS.get(e)
        if _sin_tocar(e, guardada):
            hojas.update(guardada[1])
        elif len(caras(e)) > _MAX_CARAS_REVISADAS:
            hojas.add(e)
        elif not es_valida(e):
            return
    _guardar_valida(resultado, tuple(hojas))


def _guardar_valida(forma, hojas, huella=None):
    _VALIDAS.pop(forma, None)               # al final: la más usada (la base de cada edición) no sale primero
    if len(_VALIDAS) >= _TOPE_VALIDAS:
        try:
            _VALIDAS.pop(next(iter(_VALIDAS)), None)
        except (RuntimeError, StopIteration):       # otro hilo la cambió a la vez, como `_integral`
            _VALIDAS.clear()
    _VALIDAS[forma] = (huella or _huella(forma, marcar=True), hojas)


def _huella(forma, marcar=False):
    """Hijos y todas las tolerancias (B-886: la máxima de cada tipo no veía una cambiada debajo de ella); None si a
    alguna subforma se le apagó la bandera Checked. `marcar`: la prende en todas. Las tolerancias van en pasos de 1e-12:
    las booleanas 2D y el cosido mueven ~1e-14 las que comparten con la entrada (B-989)."""
    try:
        # Un hijo duplicado no cambia el mapa: vigilar también los contenedores de la topología.
        contenedores = (TopAbs_COMPOUND, TopAbs_COMPSOLID, TopAbs_SOLID)
        return _huella_topologia(forma, marcar, _subformas_unicas, contenedores)
    except RuntimeError:  # si OCC no puede armar el mapa, recorrer la topología como antes
        return _huella_topologia(forma, marcar, _explorar)


def _subformas_unicas(forma, tipo):
    # B-840: las ocurrencias de la misma subforma comparten sus tolerancias y su bandera Checked.
    mapa = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(forma, tipo, mapa)
    return (mapa.FindKey(i) for i in range(1, mapa.Size() + 1))


def _huella_topologia(forma, marcar, recorrer, contenedores=()):
    datos = []
    tipos = ((TopAbs_SHELL, None), (TopAbs_FACE, TopoDS.Face), (TopAbs_WIRE, None),
             (TopAbs_EDGE, TopoDS.Edge), (TopAbs_VERTEX, TopoDS.Vertex))
    for tipo, como in tuple((tipo, None) for tipo in contenedores) + tipos:
        for s in recorrer(forma, tipo):
            if marcar:
                s.Checked(True)
            elif not s.Checked():
                return None
            if contenedores and tipo != TopAbs_VERTEX:
                datos.append(s.NbChildren())
            if como is not None:
                datos.append(round(BRep_Tool.Tolerance_s(como(s)) * 1e12))
    return forma.NbChildren(), hash(tuple(datos))


def _sin_tocar(forma, guardada):
    """Que nadie la cambió en sitio desde que se anotó: `BRep_Builder.Update*` apaga la bandera Checked de lo que toca
    (B-39 corre la pcurva de una caja ya revisada) y `ShapeFix_ShapeTolerance` cambia las tolerancias sin apagarla."""
    return guardada is not None and guardada[0] == _huella(forma)


def sin_perder_validez(funcion):
    """Para una función que solo lee el cuerpo `forma`, su primer argumento (B-989). El análisis de tangencias, el desfase
    2D y el cosido le agregan pcurvas a sus aristas y OCC les apaga la marca de revisada: la caché de válidas (REN-15) lo
    revisaba entero de nuevo. Si estaba anotado como válido se vuelve a marcar; una tolerancia o un hijo cambiados siguen
    invalidando la anotación."""
    @wraps(funcion)
    def envuelta(forma, *args, **kwargs):
        intacta = _sin_tocar(forma, _VALIDAS.get(forma))
        try:
            return funcion(forma, *args, **kwargs)
        finally:
            if intacta:
                _huella(forma, marcar=True)
    return envuelta


def sanar_forma(forma):
    """ShapeFix sobre una COPIA (repara «in place»: la forma viva quedaría inválida, B-39). Equivale a «Reparar» de Fusion."""
    reparador = ShapeFix_Shape(BRepBuilderAPI_Copy(forma).Shape())
    reparador.Perform()
    return reparador.Shape()


def _explorar(forma, tipo):
    ex = TopExp_Explorer(forma, tipo)
    while ex.More():
        yield ex.Current()
        ex.Next()


def solidos(forma):
    return [TopoDS.Solid(s) for s in _explorar(forma, TopAbs_SOLID)]


def caras(forma):
    return [TopoDS.Face(f) for f in _explorar(forma, TopAbs_FACE)]


def esta_vacia(forma):
    return forma is None or not any(True for _ in _explorar(forma, TopAbs_FACE))


def cajas_solapan(a, b):
    """¿Dos cajas envolventes (mínimo, máximo) comparten volumen? Apoyarse en una cara no cuenta."""
    return all(min(a[1][i], b[1][i]) - max(a[0][i], b[0][i]) > 1e-6 for i in range(3))


def cajas_se_tocan(a, b, tolerancia=1e-6):
    """¿Dos cajas envolventes (mínimo, máximo) se tocan o se superponen? A diferencia de `cajas_solapan`, apoyarse en
    una cara cuenta. Si es False, las formas no se tocan: descarta cuerpos lejanos sin llamar a `se_tocan` (~30 ms)."""
    return a is None or b is None or all(min(a[1][i], b[1][i]) - max(a[0][i], b[0][i]) >= -tolerancia for i in range(3))


def solapan(a, b):
    """¿Dos sólidos comparten volumen? Apoyarse en una cara no cuenta. La caja envolvente descarta casi todo sin booleana."""
    if not cajas_solapan(caja_envolvente(a), caja_envolvente(b)):
        return False
    comun = booleano(a, b, "intersecar")
    return not esta_vacia(comun) and abs(volumen_exacto(comun)) > 1e-6


_CARAS_GRANDES: list = []        # B-972: [cara de muchas aristas, primera consulta, (copia mallada, datos) o None]
ARISTAS_CARA_GRANDE_TOPE = 1_000  # más aristas (la placa de 3000 agujeros de B-889): mallarla cuesta más que el exacto


def _copia_mallada(cara):
    """Copia de `cara` con la malla gruesa de `se_tocan` (no deja triangulación en la forma viva)."""
    copia = BRepBuilderAPI_Copy(cara).Shape()
    BRepMesh_IncrementalMesh(copia, _DEFLEXION_MALLA_SE_TOCAN, False, 0.5, True)
    return TopoDS.Face(copia)


def _lejos_de_cara_grande(fa, fb, margen, cache):
    """B-972: como `_mallas_lejanas`, para los pares con una cara de más de ARISTAS_CARA_MALLA_SE_TOCAN aristas, que
    `_caras_cercanas_malla` no malla (tapa de 616 aristas de «paleta lucia»: 75 ms por distancia exacta contra cada
    diseño). Solo esa cara se malla, una vez, y recién cuando la pide una segunda consulta (`cache` distingue la llamada):
    una consulta suelta sigue por el exacto. True solo si están a más de `margen`."""
    try:
        for grande, otra in ((fa, fb), (fb, fa)):
            clave = ("grande", id(grande))
            if clave not in cache:
                n = sum(1 for _ in _explorar(grande, TopAbs_EDGE))
                cache[clave] = (grande, ARISTAS_CARA_MALLA_SE_TOCAN < n <= ARISTAS_CARA_GRANDE_TOPE)
            if cache[clave][1]:
                break
        else:
            return False
        # por IsSame: cada `caras()` devuelve otro objeto de Python para la misma cara
        guardada = next((g for g in _CARAS_GRANDES if g[0].IsSame(grande)), None)
        if guardada is None:
            del _CARAS_GRANDES[:-3]               # las tapas de la última herramienta; nada crece
            _CARAS_GRANDES.append([grande, cache.setdefault("llamada", object()), None])
            return False
        if guardada[1] is cache.get("llamada"):
            return False
        if guardada[2] is None:
            datos, copia = {}, _copia_mallada(grande)
            _datos_malla(copia, datos)
            guardada[2] = (copia, datos)
        copia, datos = guardada[2]
        clave = ("copia", id(otra))
        if clave not in cache:
            cache[clave] = (otra, _copia_mallada(otra))
        lejos = _mallas_lejanas(copia, cache[clave][1], margen, ChainMap(cache, datos))
        # un ChainMap escribe en `cache`, que muere con la llamada: las muestras de la tapa y sus árboles se rearmaban
        # para cada cuerpo (VEL-10: 130 → 95 ms por consulta)
        if (muestras := cache.pop(("muestras", id(copia)), None)) is not None:
            datos["muestras", id(copia)] = muestras
        return lejos
    except Exception:  # noqa: BLE001 — vía rápida (B-453): si falla, decide la distancia exacta
        return False


def se_tocan(a, b, tolerancia=1e-6):
    """True si las formas se tocan o se superponen, también cuando una queda entera dentro de un sólido de la otra.
    BRepExtrema_DistShapeShape solo mira «adentro» cuando la forma es un SOLID: con un COMPOUND (lo que devuelve toda
    booleana) mide entre los bordes, y una cavidad interna daba «no se tocan» (el corte automático la salteaba).
    La distancia exacta entre formas enteras cuesta 2–7 s por par en piezas de 20–230 caras, así que se mide cara con
    cara, solo entre las que se solapan por caja envolvente, y se corta al primer contacto."""
    caras_a, caras_b = caras(a), caras(b)
    if len(caras_a) < len(caras_b):
        a, b, caras_a, caras_b = b, a, caras_b, caras_a      # `b` es la de menos caras: su caja exacta cuesta poco
    ba, bb = _caja_occ(a, tolerancia, holgada=bool(caras_a)), _caja_occ(b, tolerancia)
    if ba is not None and bb is not None and ba.IsOut(bb):
        return False
    if _adentro(a, b, tolerancia) or _adentro(b, a, tolerancia):     # ~4 ms; resuelve superposición y contención
        return True
    if ba is None or bb is None or not caras_a or not caras_b:       # un vértice o aristas sueltas: forma entera
        d = BRepExtrema_DistShapeShape(a, b)
        return d.IsDone() and d.Value() <= tolerancia
    con_malla, cajas_tri, pares = False, {}, None
    if len(caras_a) * len(caras_b) > PARES_MALLA_SE_TOCAN and (cand := _caras_cercanas_malla(a, b, tolerancia)):
        con_malla = True
        caras_a, caras_b, pares = cand         # 20 caras × 497 de texto: 1039 distancias exactas (98 s) → 2 (0,2 s)
        if not pares:
            return False
    cercanas_b = [(j, f, x) for j, f in enumerate(caras_b)
                  if (g := _caja_occ(f, tolerancia, holgada=True)) is not None and not g.IsOut(ba)
                  and (x := _caja_occ(f, tolerancia)) is not None and not x.IsOut(ba)]
    pendientes = []
    for i, fa in enumerate(caras_a):
        grosera = _caja_occ(fa, tolerancia, holgada=True)
        if grosera is None or grosera.IsOut(bb):
            continue
        for j, fb, xb in cercanas_b:
            if not grosera.IsOut(xb) and (not con_malla or (i, j) in pares):
                pendientes.append((_distancia_rala(fa, fb, cajas_tri) if con_malla else 0.0, len(pendientes), i, fa, fb, xb))
    # VEL-28: la caja exacta de una cara B-spline cuesta ~7 ms; se pide recién al llegar a su par (300 caras eran 2 s)
    exacta = lru_cache(maxsize=None)(lambda i: _caja_occ(caras_a[i], tolerancia))
    for _, _, i, fa, fb, xb in sorted(pendientes, key=lambda p: p[:2]):     # primero las más cercanas: la que toca suele ser la primera
        if con_malla and _mallas_lejanas(fa, fb, tolerancia + 4 * _DEFLEXION_MALLA_SE_TOCAN, cajas_tri):
            continue     # la malla gruesa ya las separa: dos tapas planas de un logo a 10 mm costaban 0,3 s exactas
        if not con_malla and _lejos_de_cara_grande(fa, fb, tolerancia + 4 * _DEFLEXION_MALLA_SE_TOCAN, cajas_tri):
            continue
        xa = exacta(i)
        if xa is None or xa.IsOut(bb) or xa.IsOut(xb):
            continue
        d = BRepExtrema_DistShapeShape(fa, fb)
        if d.IsDone() and d.Value() <= tolerancia:
            return True
    return False


PARES_MALLA_SE_TOCAN = 64        # pares de caras desde los que `se_tocan` descarta primero por malla (~15 ms; un par exacto con
                                 # curvas cuesta 60-380 ms: 20 caras × 14 de un logo, 2,9 s → 0,2 s)
_DEFLEXION_MALLA_SE_TOCAN = 0.05
ARISTAS_CARA_MALLA_SE_TOCAN = 300   # B-889: mallar una cara crece ~cuadrado con sus aristas (300: 0,28 s; 1000: 1,9 s;
                                    # 3004: 11 s y más de 1,5 GB, access violation al quedarse sin memoria)


def _datos_malla(cara, cache):
    """(mínimos Kx3, máximos Kx3, triángulos Kx3x3, normales Kx3, desfases K, válidos K) de la malla de `cara` en el mundo;
    None si no tiene malla. Válido: el triángulo tiene área (su plano sirve para separar)."""
    if id(cara) not in cache:
        tri = BRep_Tool.Triangulation_s(cara, loc := TopLoc_Location())
        datos = None
        if tri is not None and not _cara_incompleta(tri) and len(t := _triangulos_cara(cara, tri, loc)):
            n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            largo = np.linalg.norm(n, axis=1)
            validos = largo > 1e-12
            n = n / np.where(validos, largo, 1.0)[:, None]
            datos = (t.min(axis=1), t.max(axis=1), t, n, (n * t[:, 0]).sum(axis=1), validos)
        cache[id(cara)] = (cara, datos)       # `cara` queda viva: su id no se reutiliza
    return cache[id(cara)][1]


def _mallas_lejanas(fa, fb, margen, cache):
    """True solo si las mallas de `fa` y `fb` están a más de `margen` (con deflexión ≤ margen/4, las caras también): no hace
    falta su distancia exacta (0,2-0,4 s entre dos tapas planas). Par de triángulos lejano: sus cajas se separan, o el plano
    de uno deja los tres vértices del otro del mismo lado a más de `margen`. En la duda (sin malla, demasiados pares) False."""
    try:
        da, db = _datos_malla(fa, cache), _datos_malla(fb, cache)
        if da is None or db is None:
            return False
        # B-972: un triángulo fuera de la caja de la otra cara ya está lejos de toda ella; solo se cruzan los demás (la tapa
        # con 25 huecos contra cada diseño: 40 ms por par, 3,8 s de un Aceptar de 5,6 s)
        na, nb = (((x[0] <= y[1].max(axis=0) + margen) & (x[1] >= y[0].min(axis=0) - margen)).all(axis=1)
                  for x, y in ((da, db), (db, da)))
        if not na.any() or not nb.any():
            return True
        ra, rb = tuple(v[na] for v in da), tuple(v[nb] for v in db)
        if len(ra[0]) * len(rb[0]) > 1_000_000:
            return False
        lejos = (np.maximum(ra[0][:, None, :] - rb[1][None, :, :], rb[0][None, :, :] - ra[1][:, None, :]).max(axis=2)
                 > margen)
        for (_, _, _, n, d, ok), (_, _, t, _, _, _) in ((ra, rb), (rb, ra)):
            dist = np.einsum("kj,mvj->kmv", n, t) - d[:, None, None]       # vértices de t contra el plano de cada triángulo
            sep = ((dist > margen).all(axis=2) | (dist < -margen).all(axis=2)) & ok[:, None]
            lejos |= sep if n is ra[3] else sep.T
        return bool(lejos.all()) or _puntos_lejanos(fa, fb, margen, da[2], db[2], cache)
    except Exception:  # noqa: BLE001 — vía rápida: si falla, sigue la distancia exacta sin mostrar el error
        return False


PUNTOS_MALLA_SE_TOCAN = 200_000    # tope de puntos de muestra por cara en `_puntos_lejanos`
_PASO_MUESTRA_SE_TOCAN = 0.1
_MUESTRAS_RALAS_SE_TOCAN = 4000   # B-914: puntos por cara de la submuestra que busca primero un par cercano


def _muestras_cara(cara, tri, cache):
    """(cara, puntos Nx3, h, [árbol, árbol ralo]): cada triángulo de `cara` subdividido en n×n según su lado más largo, y la cota `h` de
    cuánto se aleja cualquier punto de la malla del punto de muestra más cercano (el lado más largo de un subtriángulo).
    El paso arranca en _PASO_MUESTRA_SE_TOCAN y se duplica hasta entrar en PUNTOS_MALLA_SE_TOCAN puntos."""
    clave = ("muestras", id(cara))
    if clave not in cache:
        largos = np.max([np.linalg.norm(tri[:, i] - tri[:, (i + 1) % 3], axis=1) for i in range(3)], axis=0)
        paso = _PASO_MUESTRA_SE_TOCAN
        while True:
            n = np.maximum(1, np.ceil(largos / paso)).astype(int)
            if ((n + 1) * (n + 2) // 2).sum() <= PUNTOS_MALLA_SE_TOCAN:
                break
            paso *= 2
        pts = []
        for m in np.unique(n):                      # un triángulo grande no obliga a subdividir los chicos
            u, v = np.meshgrid(np.arange(m + 1), np.arange(m + 1))
            sel = u + v <= m
            w1, w2 = (u[sel] / m)[:, None], (v[sel] / m)[:, None]
            t = tri[n == m]
            pts.append((t[:, 0, None, :] * (1 - w1 - w2) + t[:, 1, None, :] * w1 + t[:, 2, None, :] * w2).reshape(-1, 3))
        cache[clave] = (cara, np.concatenate(pts), float((largos / n).max()), [None, None])   # los árboles (todas, ralas)
    return cache[clave]


def _puntos_lejanos(fa, fb, margen, tri_a, tri_b, cache):
    """True solo si las mallas de `fa` y `fb` están a más de `margen`, medido entre puntos de muestra: la distancia entre
    muestras menos la cota `h` de cada lado es una cota inferior de la distancia entre mallas. Cubre lo que la caja y
    el plano de `_mallas_lejanas` no separan (caras curvas a 0,5-9 mm: un par exacto costaba 0,1-0,8 s)."""
    from scipy.spatial import cKDTree
    if 3 * max(len(tri_a), len(tri_b)) > PUNTOS_MALLA_SE_TOCAN:     # B-884: ni a 1 punto por vértice entra; va el exacto
        return False
    _, pa, ha, _ = _muestras_cara(fa, tri_a, cache)
    _, pb, hb, arbol = _muestras_cara(fb, tri_b, cache)
    tope = margen + ha + hb
    if _distancia_rala(fa, fb, cache) <= tope:      # B-914: lo común (367 de 367 pares del Brazo Robótico): no hace
        return False                                 # falta el árbol de todas las muestras (0,03-0,4 s por par)
    pa = pa[((pa >= pb.min(axis=0) - tope) & (pa <= pb.max(axis=0) + tope)).all(axis=1)]   # lo lejano sale sin consultar el árbol
    if arbol[0] is None:
        arbol[0] = cKDTree(pb)
    cerca = arbol[0].query(pa, k=1, distance_upper_bound=tope)[0].min() if len(pa) else np.inf
    return bool(np.isinf(cerca))


def _distancia_rala(fa, fb, cache):
    """B-914: distancia entre submuestras (_MUESTRAS_RALAS_SE_TOCAN puntos por cara) de las muestras de `_muestras_cara`:
    cota por arriba de la de todas. Ordena los pares de `se_tocan`, que paga `_mallas_lejanas` solo hasta el primero que
    toca, y le ahorra a `_puntos_lejanos` el árbol de todas si ya entra en su tope. inf si no se puede medir."""
    clave = ("rala", id(fa), id(fb))
    if clave not in cache:
        cache[clave] = np.inf
        try:
            from scipy.spatial import cKDTree
            da, db = _datos_malla(fa, cache), _datos_malla(fb, cache)
            if da is not None and db is not None and 3 * max(len(da[2]), len(db[2])) <= PUNTOS_MALLA_SE_TOCAN:
                pa = _muestras_cara(fa, da[2], cache)[1]
                _, pb, _, arbol = _muestras_cara(fb, db[2], cache)
                if arbol[1] is None:
                    arbol[1] = cKDTree(pb[::max(1, len(pb) // _MUESTRAS_RALAS_SE_TOCAN)])
                cache[clave] = float(arbol[1].query(pa[::max(1, len(pa) // _MUESTRAS_RALAS_SE_TOCAN)], k=1)[0].min())
        except Exception:  # noqa: BLE001 — vía rápida: sin ella se ordena por el índice y sigue el árbol de todas
            pass
    return cache[clave]


def _caras_cercanas_malla(a, b, tolerancia):
    """([caras de a], [caras de b], {(i, j)}) con las caras que pueden tocarse y qué pares (índices en esas listas) vale la
    pena medir exacto, o None si no se pudo decidir (el llamador sigue por el camino exacto, sin avisar). Malla gruesa de
    COPIAS (no deja triangulación en las formas vivas) y BRepExtrema_ShapeProximity con margen de 4 deflexiones: dos
    caras a distancia ≤ tolerancia tienen mallas a ≤ tolerancia + 2·deflexión, así que solo se descartan las que de
    verdad están lejos. Se pregunta cara por cara de `a` contra todo `b`: con solo las caras sueltas de cada lado, un
    texto de 451 caras daba 43 pares exactos de 100 ms (4,2 s) y con los pares, 1-3. Una cara sin malla anula el descarte."""
    try:
        from OCP.BRepExtrema import BRepExtrema_ShapeProximity
        copias = []
        for forma in (a, b):
            if any(sum(1 for _ in _explorar(f, TopAbs_EDGE)) > ARISTAS_CARA_MALLA_SE_TOCAN for f in caras(forma)):
                return None          # B-889: la placa de 3000 agujeros; el exacto, filtrado por cajas, tarda 0,3 s
            copia = BRepBuilderAPI_Copy(forma).Shape()
            # B-914: en paralelo; en un hilo, la pieza grande del Brazo Robótico (100 mil triángulos) tardaba 1,5 s
            BRepMesh_IncrementalMesh(copia, _DEFLEXION_MALLA_SE_TOCAN, False, 0.5, True)
            if any(BRep_Tool.Triangulation_s(f, TopLoc_Location()) is None for f in caras(copia)):
                return None
            copias.append(copia)
        margen = tolerancia + 4 * _DEFLEXION_MALLA_SE_TOCAN
        prox = BRepExtrema_ShapeProximity(copias[0], copias[1], margen)
        prox.Perform()           # IsDone() es False cuando ninguna malla se acerca: sin candidatas, no es un fallo
        cerca1, cerca2 = prox.OverlapSubShapes1(), prox.OverlapSubShapes2()
        idx_a = [i for i in range(len(caras(copias[0]))) if cerca1.IsBound(i)]
        idx_b = [j for j in range(len(caras(copias[1]))) if cerca2.IsBound(j)]
        pos_b = {j: n for n, j in enumerate(idx_b)}
        faces_a = [TopoDS.Face(prox.GetSubShape1(i)) for i in idx_a]
        pares = set()
        for n, fa in enumerate(faces_a):
            p = BRepExtrema_ShapeProximity(fa, copias[1], margen)
            p.Perform()
            hit = p.OverlapSubShapes2()
            pares.update((n, pos_b[j]) for j in idx_b if hit.IsBound(j))
        return faces_a, [TopoDS.Face(prox.GetSubShape2(j)) for j in idx_b], pares
    except Exception:  # noqa: BLE001 — vía rápida: si falla, se calcula por el camino exacto sin mostrar el error
        return None


def _caja_occ(forma, holgura, holgada=False):
    """Bnd_Box de OCC de `forma` agrandada en `holgura` (con la tolerancia de la forma), o None si no tiene geometría.
    `holgada`: la caja barata (Add_s, 0,006 ms por cara en vez de 4 ms) es más grande que la exacta: sirve para descartar
    caras, no para decidir que dos formas están lejos (una pieza B-spline a 60 mm no se descartaba)."""
    b = Bnd_Box()
    if holgada:
        BRepBndLib.Add_s(forma, b, False)
    else:
        BRepBndLib.AddOptimal_s(forma, b, False, True)
    if b.IsVoid():
        return None
    b.Enlarge(holgura)
    return b


def _adentro(a, b, tolerancia):
    """True si alguna pieza de `b` (cada sólido, o `b` entera si no tiene) queda dentro de un sólido de `a`. Se usa
    con los bordes separados: entonces cada pieza está entera adentro o entera afuera y basta un vértice."""
    sols = solidos(a)
    if not sols:
        return False
    # B-578: el clasificador de una rosca modelada tarda 44 ms. VEL-28: caja barata (más grande: solo descarta); la
    # exacta de una tapa de 873 caras B-spline costaba 2 s
    cajas = [_caja_occ(s, tolerancia, holgada=True) for s in sols]
    for pieza in solidos(b) or [b]:
        v = next(_explorar(pieza, TopAbs_VERTEX), None)
        if v is None:
            continue
        p = BRep_Tool.Pnt_s(TopoDS.Vertex(v))
        if any((c is None or not c.IsOut(p)) and BRepClass3d_SolidClassifier(s, p, tolerancia).State() == TopAbs_IN
               for s, c in zip(sols, cajas, strict=True)):
            return True
    return False


# ---------------------------------------------------------------- teselado para el visor y exportación
RAZON_TUBO, RAZON_TUBO_LISO = 128, 16     # largo ÷ ancho de un tubo largo (B-516) y de una bobina para el dibujo (B-1610)


def _tubo_largo(forma, razon=RAZON_TUBO):
    """B-516: (caras, lateral) de un tubo B-spline largo y angosto (un lateral cerrado en U, la sección, y abierto en
    V, el recorrido, con o sin las dos tapas), de largo ≥ `razon` veces su ancho; None si no lo es."""
    from OCP.GeomAbs import GeomAbs_BSplineSurface

    originales = [TopoDS.Face(c) for c in itertools.islice(_explorar(forma, TopAbs_FACE), 4)]
    if not 1 <= len(originales) <= 3:       # un lateral circular, con o sin las dos tapas
        return None
    for cara in originales:
        sup = BRepAdaptor_Surface(cara)
        if sup.GetType() != GeomAbs_BSplineSurface or not sup.IsUClosed() or sup.IsVClosed():
            continue
        bs = sup.BSpline()
        if bs.NbVPoles() <= 4 * bs.NbUPoles():
            continue
        u0, u1, v0, v1 = sup.FirstUParameter(), sup.LastUParameter(), sup.FirstVParameter(), sup.LastVParameter()
        du, dv = gp_Vec(), gp_Vec()
        sup.D1((u0 + u1) / 2, (v0 + v1) / 2, gp_Pnt(), du, dv)
        # Longitud aproximada en el centro del dominio: no partir bobinas cortas que ya se mallan rápido.
        if dv.Magnitude() * (v1 - v0) > razon * du.Magnitude() * (u1 - u0):
            return originales, cara
    return None


def _dividir_para_malla(forma):
    """B-516: divide solo la copia de un tubo B-spline largo y angosto. Devuelve la copia y los tramos por cara real."""
    try:
        tubo = _tubo_largo(forma)
        if tubo is None:
            return None
        originales, lateral = tubo
        nudos = BRepAdaptor_Surface(lateral).BSpline().NbVKnots()
        # B-337: partir cuesta más que lineal (990 tramos de la bobina de un STEP: 5,9 s; 100: 0,3 s) y más
        # tramos no ahorran malla: los mismos ~1,3 M triángulos
        return _partir_caras_malla(forma, originales, min(max(50, 2 * (nudos - 1)), 100))
    except Exception:  # noqa: BLE001 — OCP expone sus excepciones por separado; vuelve al mallado normal
        return None


def _estaciones(lineas, params, deflexion, angular, minimo):
    """Parámetros donde cortar una dirección de la superficie para que cada tramo gire hasta `angular` y se aparte hasta
    `deflexion` de su cuerda (flecha ≈ largo² · curvatura / 8), como pide BRepMesh. `lineas` (L, M, 3): isolíneas
    muestreadas densas en `params` (M); vale la más exigente de ellas en cada tramo."""
    d = np.diff(lineas, axis=1)
    largo = np.linalg.norm(d, axis=2)
    t = d / np.maximum(largo, 1e-300)[..., None]
    giro = np.arccos(np.clip((t[:, 1:] * t[:, :-1]).sum(axis=2), -1.0, 1.0))
    giro = np.pad(giro, ((0, 0), (1, 0))) / 2 + np.pad(giro, ((0, 0), (0, 1))) / 2   # de cada muestra a sus tramos
    curvatura = giro / np.maximum(largo, 1e-300)
    necesarios = np.maximum(giro / angular, largo * np.sqrt(curvatura / (8 * deflexion))).max(axis=0) + 1e-9
    acumulado = np.concatenate([[0.0], np.cumsum(necesarios)])
    n = max(math.ceil(acumulado[-1]), minimo)
    return np.interp(np.linspace(0.0, acumulado[-1], n + 1), acumulado, params)


def _cara_copiada(copia, cara):
    """La cara de `copia` (BRepBuilderAPI_Copy) que corresponde a `cara`, con su orientación: ModifiedShape la devuelve
    siempre FORWARD, y sin ella una cara invertida se dibujaba al revés (B-978)."""
    return TopoDS.Face(copia.ModifiedShape(cara).Oriented(cara.Orientation()))


def _mallar_tubo(forma, deflexion, angular, razon=RAZON_TUBO):
    """B-1610: con `razon` menor (una bobina, no un alambre de metros) la grilla corta con un tercio del ángulo: medido
    contra una malla de referencia, 38 mil triángulos y 0,15 s dan brillos más lisos que los 93 mil de BRepMesh (1,4 s).
    P-226: malla propia del lateral de un tubo largo (`_tubo_largo`): una grilla en (u, v) con los cortes justos para
    la deflexión y el ángulo pedidos. BRepMesh ponía 1,29 M triángulos en la bobina `CuCoil` de un STEP (12,7 s al
    abrir); la grilla, 99 mil (1,54 m de alambre: los cortes que pide la deflexión de 0,01 mm). Se malla una copia
    (como `_dividir_para_malla`); las tapas, con BRepMesh. Devuelve [(cara real, cara de la copia, triangulación,
    ubicación)] en el orden de `caras(forma)`, o None (camino normal)."""
    try:
        tubo = _tubo_largo(forma, razon)
        if tubo is None:
            return None
        if razon != RAZON_TUBO:
            angular /= 3
        originales, lateral = tubo
        copia = BRepBuilderAPI_Copy(forma, False, False)
        local = TopoDS.Face(copia.ModifiedShape(lateral).Located(TopLoc_Location()))
        sup = BRepAdaptor_Surface(local)
        u0, u1, v0, v1 = sup.FirstUParameter(), sup.LastUParameter(), sup.FirstVParameter(), sup.LastVParameter()
        bs = sup.BSpline()
        a0, a1, b0, b1 = bs.Bounds()
        if max(abs(u0 - a0), abs(u1 - a1), abs(v0 - b0), abs(v1 - b1)) > 1e-7 * (abs(u1 - u0) + abs(v1 - v0)):
            return None                     # lateral recortado: la grilla no seguiría su borde
        valor = sup.Value
        densas_u = np.linspace(u0, u1, max(64, 8 * (bs.NbUKnots() - 1)) + 1)
        densas_v = np.linspace(v0, v1, min(max(64, 8 * (bs.NbVKnots() - 1)), 20000) + 1)
        secciones = [[valor(u, v).Coord() for u in densas_u] for v in np.linspace(v0, v1, 5)]
        recorridos = [[valor(u, v).Coord() for v in densas_v] for u in np.linspace(u0, u1, 5)[:4]]
        us = _estaciones(np.array(secciones, float), densas_u, deflexion, angular, 8)
        vs = _estaciones(np.array(recorridos, float), densas_v, deflexion, angular, 1)
        nu, nv = len(us), len(vs)
        tri = Poly_Triangulation(nu * nv, 2 * (nu - 1) * (nv - 1), True)
        for j, v in enumerate(vs):
            for i, u in enumerate(us):
                k = j * nu + i + 1
                tri.SetNode(k, valor(u, v))
                tri.SetUVNode(k, gp_Pnt2d(float(u), float(v)))
        k = 1
        for j in range(nv - 1):
            for i in range(nu - 1):
                a = j * nu + i + 1          # antihorario en (u, v), como malla OCC una cara directa
                tri.SetTriangle(k, Poly_Triangle(a, a + 1, a + nu + 1))
                tri.SetTriangle(k + 1, Poly_Triangle(a, a + nu + 1, a + nu))
                k += 2
        tri.Deflection(deflexion)
        cara_lateral = TopoDS.Face(copia.ModifiedShape(lateral))
        BRep_Builder().UpdateFace(cara_lateral, tri)
        salida = []
        for original in originales:
            cara = _cara_copiada(copia, original)
            if not original.IsSame(lateral):
                BRepMesh_IncrementalMesh(cara, deflexion, False, angular, False)
            loc = TopLoc_Location()
            t = BRep_Tool.Triangulation_s(cara, loc)
            if t is None or not t.NbTriangles() or _cara_incompleta(t):
                return None
            salida.append((original, cara, t, loc))
        return salida
    except Exception:  # noqa: BLE001 — una vía rápida: si no puede, el tubo se malla como antes
        return None


POLOS_CINTA = 2000          # P-246: la hélice de la varilla de la impresora tiene 72 mil; BRepMesh tardaba 9 a 15 s por cara


def _aristas_largas(forma):
    """P-246: True si `forma` tiene una arista B-spline de miles de polos (las hélices de una rosca modelada de un STEP):
    con ellas BRepMesh tarda segundos por cara aunque la malla salga chica."""
    from OCP.GeomAbs import GeomAbs_BSplineCurve
    for e in _explorar(forma, TopAbs_EDGE):
        curva = BRepAdaptor_Curve(TopoDS.Edge(e))
        if curva.GetType() == GeomAbs_BSplineCurve and curva.NbPoles() >= POLOS_CINTA:
            return True
    return False


def _coser(s, c1, c2):
    """Triángulos entre dos cadenas abiertas que corren juntas: avanza por la que tiene el punto siguiente más atrás en
    `s`, la posición a lo largo de la cinta (la diagonal más corta en 3D se desfasaba una vuelta entre hélices
    vecinas). Salen en el sentido del contorno que recorre c1 y después c2 al revés."""
    tris, i, j = [], 0, 0
    while i < len(c1) - 1 or j < len(c2) - 1:
        if j == len(c2) - 1 or (i < len(c1) - 1 and s[c1[i + 1]] <= s[c2[j + 1]]):
            tris.append((c1[i], c1[i + 1], c2[j]))
            i += 1
        else:
            tris.append((c1[i], c2[j + 1], c2[j]))
            j += 1
    return tris


def _orejas(p, uv, poligono, signo):
    """Triangula un polígono chico (índices en el sentido `signo` en (u, v)) cortando cada vez la oreja de diagonal 3D
    más corta: en la punta de una cinta une los dos bordes que corren casi juntos. None si se traba."""
    v, tris = list(poligono), []
    while len(v) > 3:
        mejor = None
        for k in range(len(v)):
            a, b, c = v[k - 1], v[k], v[(k + 1) % len(v)]
            if _cruz2(uv[b] - uv[a], uv[c] - uv[a]) * signo <= 0:
                continue
            q = uv[[x for x in v if x not in (a, b, c)]]
            if ((_cruz2(uv[b] - uv[a], q - uv[a]) * signo >= 0) & (_cruz2(uv[c] - uv[b], q - uv[b]) * signo >= 0)
                    & (_cruz2(uv[a] - uv[c], q - uv[c]) * signo >= 0)).any():
                continue                # otro punto del contorno adentro o sobre la diagonal
            largo = np.dot(p[a] - p[c], p[a] - p[c])
            if mejor is None or largo < mejor[0]:
                mejor = largo, k
        if mejor is None:
            return None
        k = mejor[1]
        tris.append((v[k - 1], v[k], v[(k + 1) % len(v)]))
        del v[k]
    return tris + [tuple(v)]


def _triangular_cinta(cara, deflexion, angular, parametros):
    """P-246: Poly_Triangulation de una cara «cinta» (un solo contorno: dos aristas largas y, en las puntas, aristas
    que suman menos del 5 %): el flanco o el fondo de una rosca. Discretiza el contorno como BRepMesh (deflexión y
    ángulo) y cose los dos lados; `parametros` comparte la discretización de cada arista entre sus dos caras. None si
    la cara no es una cinta, si un triángulo queda dado vuelta en (u, v) o si se aparta de la superficie más que 1,5
    veces la deflexión. `cara` sin ubicación: los nodos quedan en su sistema propio."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve2d
    if sum(1 for _ in _explorar(cara, TopAbs_WIRE)) != 1:
        return None
    tramos = []
    recorrido = BRepTools_WireExplorer(BRepTools.OuterWire_s(cara), cara)
    while recorrido.More():
        arista = recorrido.Current()
        curva, clave = BRepAdaptor_Curve(arista), hash(arista.Oriented(TopAbs_FORWARD))   # `==` de OCP es identidad
        if clave not in parametros or not parametros[clave][0].IsSame(arista):
            d = GCPnts_TangentialDeflection(curva, angular, deflexion)
            parametros[clave] = arista, [d.Parameter(i) for i in range(1, d.NbPoints() + 1)]
        ts = parametros[clave][1][::-1] if arista.Orientation() == TopAbs_REVERSED else parametros[clave][1]
        plano = BRepAdaptor_Curve2d(arista, cara)
        tramos.append((np.array([curva.Value(t).Coord() for t in ts[:-1]]),
                       np.array([plano.Value(t).Coord() for t in ts[:-1]])))
        recorrido.Next()
    largos = [np.linalg.norm(np.diff(np.vstack([xyz, siguiente[0][:1]]), axis=0), axis=1).sum()
              for (xyz, _), siguiente in zip(tramos, tramos[1:] + tramos[:1], strict=True)]
    a, b = sorted(np.argsort(largos)[-2:])
    if len(tramos) < 4 or b - a in (1, len(tramos) - 1) or largos[a] + largos[b] < 0.95 * sum(largos):
        return None
    p, uv = np.vstack([x for x, _ in tramos]), np.vstack([u for _, u in tramos])
    inicios = np.cumsum([0] + [len(x) for x, _ in tramos])
    sa, sb, n = inicios[a], inicios[b], len(p)
    ea, eb = inicios[a + 1] - 1, inicios[b + 1] - 1          # el último punto de cada arista larga
    # La posición a lo largo de la cinta: constante en la dirección que en 3D cruza la arista A en su medio (en un
    # flanco de rosca, la recta u de la superficie va sesgada y emparejaba puntos a un tercio de vuelta).
    sup, medio = BRepAdaptor_Surface(cara), (sa + ea) // 2
    du, dv = gp_Vec(), gp_Vec()
    sup.D1(*uv[medio], gp_Pnt(), du, dv)
    jac = np.array([du.Coord(), dv.Coord()]).T
    tangente = jac @ (uv[medio + 1] - uv[medio - 1])
    cruce = np.linalg.lstsq(jac, np.cross(np.cross(jac[:, 0], jac[:, 1]), tangente), rcond=None)[0]
    s = _cruz2(cruce, uv)
    if s[ea] < s[sa]:
        s = -s
    rieles = np.arange(sa, ea + 1), np.arange(eb, sb - 1, -1)  # A y B al revés van en el mismo sentido
    if any((np.diff(s[r]) <= 0).any() for r in rieles):
        return None
    bajo, alto = max(s[sa], s[eb]), min(s[ea], s[sb])
    c1, c2 = (r[(s[r] >= bajo) & (s[r] <= alto)] for r in rieles)
    if min(len(c1), len(c2)) < 2:
        return None
    area = _cruz2(uv, np.roll(uv, -1, axis=0)).sum()
    tris = _coser(s, c1, c2)
    # Las puntas, donde una arista larga sigue sola: de B a A por E2, y de A a B por E1.
    for desde, hasta in ((c2[0], c1[0]), (c1[-1], c2[-1])):
        tapa = np.arange(desde, desde + (hasta - desde) % n + 1) % n
        orejas = _orejas(p, uv, tapa, np.sign(area)) if len(tapa) >= 3 else []
        if orejas is None:
            return None
        tris += orejas
    tris = np.array(tris, int)
    lado = _cruz2(uv[tris[:, 1]] - uv[tris[:, 0]], uv[tris[:, 2]] - uv[tris[:, 0]])
    if len(tris) != n - 2 or not (np.sign(lado) == np.sign(area)).all() or area == 0:
        return None                     # una punta rara se dobló: BRepMesh
    if area < 0:
        tris = tris[:, [0, 2, 1]]       # antihorario en (u, v), como malla OCC una cara directa
    centro, centro_uv = p[tris].mean(axis=1), uv[tris].mean(axis=1)
    # 1,5 veces: las cuerdas del borde ya se apartan hasta la deflexión y el medio de un triángulo suma la curvatura
    # de través (anillo de una bobina: 1,04 veces); una cinta mal cosida se aparta una vuelta entera.
    if max(np.linalg.norm(centro[k] - sup.Value(*centro_uv[k]).Coord()) for k in range(len(tris))) > 1.5 * deflexion:
        return None
    tri = Poly_Triangulation(n, len(tris), True)
    for k in range(n):
        tri.SetNode(k + 1, gp_Pnt(*p[k]))
        tri.SetUVNode(k + 1, gp_Pnt2d(*uv[k]))
    for k, (i, j, m) in enumerate(tris.tolist(), 1):
        tri.SetTriangle(k, Poly_Triangle(i + 1, j + 1, m + 1))
    tri.Deflection(deflexion)
    return tri


def _mallar_cinta(forma, deflexion, angular):
    """P-246: malla propia de un cuerpo con aristas de miles de polos (`_aristas_largas`): la varilla roscada de un STEP
    (9 caras, 55 MB) tardaba 14,6 s en BRepMesh. Las caras con esas aristas se cosen como cintas
    (`_triangular_cinta`); las demás, con BRepMesh. Se malla una copia, como `_mallar_tubo`, y devuelve lo mismo que
    él, o None (camino normal) si una cara no se puede."""
    try:
        if not _aristas_largas(forma):
            return None
        copia, parametros, salida = BRepBuilderAPI_Copy(forma, False, False), {}, []
        pares = [(o, _cara_copiada(copia, o)) for o in caras(forma)]
        cintas = [_aristas_largas(cara) for _, cara in pares]
        # Primero BRepMesh en las demás caras; las cintas toman su misma división de las aristas que comparten (sin
        # ella quedaban grietas con los conos de las puntas de la varilla: 185 lados abiertos).
        for (_, cara), cinta in zip(pares, cintas, strict=True):
            if cinta:
                continue
            BRepMesh_IncrementalMesh(cara, deflexion, False, angular, False)
            local, loc = TopoDS.Face(cara.Located(TopLoc_Location())), TopLoc_Location()
            tri = BRep_Tool.Triangulation_s(local, loc)
            for arista in _explorar(local, TopAbs_EDGE) if tri is not None else ():
                pol = BRep_Tool.PolygonOnTriangulation_s(TopoDS.Edge(arista), tri, loc)
                if pol is not None and pol.HasParameters():
                    ts = pol.Parameters()
                    parametros[hash(arista.Oriented(TopAbs_FORWARD))] = arista, sorted(
                        ts.Value(k) for k in range(ts.Lower(), ts.Upper() + 1))
        for (original, cara), cinta in zip(pares, cintas, strict=True):
            if cinta:
                tri = _triangular_cinta(TopoDS.Face(cara.Located(TopLoc_Location())), deflexion, angular, parametros)
                if tri is None:
                    return None
                BRep_Builder().UpdateFace(cara, tri)
            loc = TopLoc_Location()
            t = BRep_Tool.Triangulation_s(cara, loc)
            if t is None or not t.NbTriangles() or _cara_incompleta(t):
                return None
            salida.append((original, cara, t, loc))
        return salida
    except Exception:  # noqa: BLE001 — una vía rápida: si no puede, el cuerpo se malla como antes
        return None


def _partir_caras_malla(forma, originales, tramos):
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideArea

    copia = BRepBuilderAPI_Copy(forma)
    division = ShapeUpgrade_ShapeDivideArea(copia.Shape())
    division.SetSplittingByNumber(True)
    division.NbParts = tramos
    division.SetNumbersUVSplits(1, tramos)
    if not division.Perform():
        return None
    resultado, contexto = division.Result(), division.GetContext()
    if resultado.IsNull() or not es_valida(resultado):
        return None
    grupos = [(c, caras(contexto.Apply(_cara_copiada(copia, c)))) for c in originales]
    if all(parches for _, parches in grupos) and sum(len(p) for _, p in grupos) == len(caras(resultado)):
        return resultado, grupos
    return None


_division_vista = lru_cache(maxsize=4)(_dividir_para_malla)
_tubo_vista = lru_cache(maxsize=8)(_mallar_tubo)
_cinta_vista = lru_cache(maxsize=8)(_mallar_cinta)
_mallas_vista = weakref.WeakKeyDictionary()


def _triangulaciones_vigentes(forma, calidad):
    """Reusa la malla nativa solo si el cuerpo, sus caras, su triangulación y la calidad siguen vigentes.

    Se guarda la marca del mallador, no la triangulación: si otro consumidor reemplaza la malla de una cara
    compartida, no queremos retener la malla anterior ni usar el atajo con la nueva."""
    guardada = _mallas_vista.get(forma)
    if guardada is None or guardada[0] != calidad:
        return None
    actuales, anteriores = caras(forma), guardada[1]
    if len(actuales) != len(anteriores):
        return None
    salida = []
    for cara, (anterior, marca) in zip(actuales, anteriores, strict=True):
        if marca is None or not cara.IsEqual(anterior):
            return None
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(cara, loc)
        if tri is None or tri.Parameters() is not marca or not tri.NbTriangles() or _cara_incompleta(tri):
            return None
        salida.append((cara, tri, loc))
    return salida


def _triangulaciones_vista(forma, deflexion, angular, rehacer=False, liso=False):
    """(cara real, tramo mallado, triangulación, ubicación): el dibujo y la selección comparten la copia. `liso`: solo
    para dibujar (la grilla de una bobina deja grietas entre su lateral y las tapas: no sirve para soldar una malla)."""
    mallar = _mallar_tubo if rehacer else _tubo_vista
    tubo = mallar(forma, deflexion, angular)
    if tubo is None and liso:
        tubo = mallar(forma, deflexion, angular, RAZON_TUBO_LISO)
    if tubo is None:
        tubo = (_mallar_cinta if rehacer else _cinta_vista)(forma, deflexion, angular)
    if tubo is not None:
        yield from tubo
        return
    division = _division_vista(forma)
    if division is not None:
        copia, grupos = division
        if rehacer:
            BRepTools.Clean_s(copia)
        BRepMesh_IncrementalMesh(copia, deflexion, False, angular, True)
        salida = []
        for original, parches in grupos:
            for parche in parches:
                loc = TopLoc_Location()
                salida.append((original, parche, BRep_Tool.Triangulation_s(parche, loc), loc))
        if all(t is not None and t.NbTriangles() and not _cara_incompleta(t) for _, _, t, _ in salida):
            yield from salida
            return
    calidad = deflexion, angular
    salida = None
    if not rehacer:
        try:
            salida = _triangulaciones_vigentes(forma, calidad)
        except Exception:  # noqa: BLE001 — la caché no impide mallar por el camino normal
            pass
    if salida is None:
        salida = list(_triangulaciones(forma, deflexion, angular, rehacer))
        with contextlib.suppress(Exception):
            _mallas_vista[forma] = calidad, [(c, t.Parameters()) for c, t, _ in salida]
    for cara, tri, loc in salida:
        yield cara, cara, tri, loc


CARAS_HUELLA = 16


def huella_forma(forma):
    """B-1610: huella del contenido (sin su malla) de una forma de pocas caras, para reconocer un recálculo idéntico. None
    si tiene más de `CARAS_HUELLA` caras o no se pudo escribir: se malla como siempre."""
    try:
        caras_vistas, explorador = 0, TopExp_Explorer(forma, TopAbs_FACE)
        while explorador.More():
            caras_vistas += 1
            if caras_vistas > CARAS_HUELLA:
                return None
            explorador.Next()
        datos = io.BytesIO()
        BinTools.Write_s(forma, datos, False, False, BinTools_FormatVersion.BinTools_FormatVersion_CURRENT)
        return hashlib.sha1(datos.getvalue()).digest()
    except Exception:  # noqa: BLE001 — vía rápida: sin huella se malla como siempre
        return None


def teselar_por_cara(forma, deflexion=0.05, angular=0.3, rehacer=False, liso=False):
    """[(cara, triángulos Kx3x3)]: sirve para elegir caras con el ratón (picking). OpenCascade guarda la malla en la
    forma y, si ya tiene una MÁS FINA, la reusa aunque se pida una más gruesa (cilindro: 88 triángulos pedidos, 396
    devueltos); `rehacer=True` la borra antes para que el detalle pedido se respete."""
    grupos = {}
    vistas = list(_triangulaciones_vista(forma, deflexion, angular, rehacer, liso))
    # B-2645: todas juntas (de a un nodo, 1600 caras tardaban 0,9 s); None si el formato sorprende: se lee de a uno
    leidas = _leer_en_bloque([v[2] for v in vistas]) or [None] * len(vistas)
    for (cara, parche, tri, loc), leida in zip(vistas, leidas, strict=True):
        grupos.setdefault(cara, []).append(_malla_cara(parche, tri, loc, leida)[0])
    return [(cara, partes[0] if len(partes) == 1 else np.concatenate(partes)) for cara, partes in grupos.items()]


def teselar_por_cara_con_indices(forma, deflexion=0.05, angular=0.3, rehacer=False):
    """[(cara, triángulos Kx3x3, índices Kx3, triangulación, ubicación)] como `teselar_por_cara`, con lo que el muestreo de
    `analisis` necesita de cada cara sin volver a calcularlo (REN-06)."""
    return [(cara, *_malla_cara(cara, tri, loc), tri, loc)
            for cara, tri, loc in _triangulaciones(forma, deflexion, angular, rehacer)]


def _triangulaciones(forma, deflexion, angular, rehacer=False):
    """Caras y triangulaciones OCC antes de convertirlas: permite reusar los arrays de las caras intactas.
    B-153: las caras que OCC abandonó a medio mallar se reparan acá, así ningún consumidor (`teselar`, el visor, el
    análisis) recibe una malla con agujeros."""
    if rehacer:
        BRepTools.Clean_s(forma)
    mallar_tapas(forma, deflexion, angular)
    BRepMesh_IncrementalMesh(forma, deflexion, False, angular, True)
    for cara in caras(forma):
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(cara, loc)
        if tri is None:
            continue
        if _cara_incompleta(tri):
            tri, loc = _reparar_cara(cara, tri, loc, deflexion, angular)
        yield cara, tri, loc


CONTORNOS_TAPA = 32     # una cara plana con más contornos que estos se malla aparte, con Delabella


def mallar_tapas(forma, deflexion, angular):
    """VEL-21 (B-1045): el mallador de siempre (Watson) tarda al cuadrado de los agujeros de una cara plana: 2,7 s una
    tapa de 484, contra 0,26 s con Delabella (mismos triángulos, sin grietas). La malla queda en la cara y el mallado del
    cuerpo que viene después la conserva. Si falla no deja nada y esa cara se malla como siempre (B-453)."""
    from OCP.IMeshTools import IMeshTools_MeshAlgoType, IMeshTools_Parameters
    for cara in caras(forma):
        if _contar(cara, TopAbs_WIRE) <= CONTORNOS_TAPA or plano_de_cara(cara) is None:
            continue
        try:
            p = IMeshTools_Parameters()
            p.Deflection, p.Angle, p.InParallel = deflexion, angular, True
            p.MeshAlgo = IMeshTools_MeshAlgoType.IMeshTools_MeshAlgoType_Delabella
            BRepMesh_IncrementalMesh(cara, p)
            tri = BRep_Tool.Triangulation_s(cara, TopLoc_Location())
            if tri is not None and _cara_incompleta(tri):
                BRep_Builder().UpdateFace(cara, None)
        except Exception:  # noqa: BLE001 — vía rápida: el mallado de siempre se ocupa de la cara
            BRep_Builder().UpdateFace(cara, None)


def _cara_incompleta(tri):
    """B-153: True si OCC abandonó la cara a medio mallar. Una triangulación sana de un contorno con V nodos tiene al
    menos V − 2 triángulos (Euler: T = 2·V − 2 − B con nodos interiores, o T = V − 2 sin ellos); menos, es que faltan
    (Rugged Box `obj_3`: 67 nodos y 2 triángulos)."""
    return tri.NbTriangles() < tri.NbNodes() - 2


def _reparar_cara(cara, tri, loc, deflexion, angular):
    """(a) Reintenta mallar SOLO la cara, a un solo hilo (el abandono suele venir del mallado en paralelo del cuerpo
    entero) y con la triangulación parcial borrada, que si no OCC la cree buena y no la toque. Si la cara sigue
    incompleta, (b) la rellena con su contorno (`_rellenar_cara`). Si nada alcanza, se restaura la parcial de antes
    (B-151 ya aparta sus nodos sin llenar): la cara no puede quedarse sin triangulación."""
    BRep_Builder().UpdateFace(cara, None)      # borra solo la triangulación de esta cara, sin tocar las aristas
    BRepMesh_IncrementalMesh(cara, deflexion, False, angular, False)
    nuevo = BRep_Tool.Triangulation_s(cara, loc)
    if nuevo is not None and not _cara_incompleta(nuevo):
        return nuevo, loc
    rellena = _rellenar_cara(cara, tri, loc)
    if rellena is not None:
        BRep_Builder().UpdateFace(cara, rellena)
        return rellena, loc
    BRep_Builder().UpdateFace(cara, tri)
    return tri, loc


def _cruz2(a, b):
    """Producto cruz de vectores 2D (los de numpy 2 ya no aceptan pares 2D en `np.cross`)."""
    return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]


def _rellenar_cara(cara, tri, loc):
    """B-153 (camino b): rellena una cara abandonada triangulando su contorno (los nodos de los polígonos de sus
    aristas sobre la triangulación parcial, que son los mismos puntos que usan las caras vecinas: la malla queda
    cerrada). Devuelve la `Poly_Triangulation` nueva, o None si no puede: contorno abierto o con nodos repetidos
    (costura de un cilindro), más de un contorno (cara con agujeros) o UV no calculable."""
    contornos = []
    for alambre in _explorar(cara, TopAbs_WIRE):
        contorno = []
        ex = BRepTools_WireExplorer(TopoDS.Wire(alambre), cara)
        while ex.More():
            arista = ex.Current()
            pol = BRep_Tool.PolygonOnTriangulation_s(arista, tri, loc)
            if pol is None:
                return None
            ns = [pol.Nodes().Value(i) for i in range(pol.Nodes().Lower(), pol.Nodes().Upper() + 1)]
            if arista.Orientation() == TopAbs_REVERSED:
                ns.reverse()
            if contorno and ns and ns[0] == contorno[-1]:
                ns = ns[1:]
            contorno.extend(ns)
            ex.Next()
        if len(contorno) > 2 and contorno[0] == contorno[-1]:
            contorno.pop()
        if len(contorno) < 3 or len(set(contorno)) != len(contorno):
            return None
        contornos.append(contorno)
    if len(contornos) != 1:
        return None
    contorno = contornos[0]
    if tri.HasUVNodes():
        pts = np.array([[tri.UVNode(i).X(), tri.UVNode(i).Y()] for i in contorno], float)
    else:
        try:
            proyecta = ShapeAnalysis_Surface(BRep_Tool.Surface_s(cara))
            trsf = loc.Transformation()
            pts = []
            for i in contorno:
                uv = proyecta.ValueOfUV(tri.Node(i).Transformed(trsf), 1e-6)
                pts.append([uv.X(), uv.Y()])
            pts = np.array(pts, float)
        except Exception:  # noqa: BLE001 — superficie sin proyección: mejor rendirse que inventar una malla mala
            return None
    vueltas = _cruz2(pts, np.roll(pts, -1, axis=0)).sum()
    if abs(float(vueltas)) == 0.0:
        return None
    if float(vueltas) < 0:    # antihorario en UV, como mallan las sanas
        contorno.reverse()
        pts = pts[::-1]
    tris = _triangular_poligono(pts)
    if not tris:
        return None
    nueva = Poly_Triangulation(len(contorno), len(tris), True)
    uv = {nodo: gp_Pnt2d(float(p[0]), float(p[1])) for nodo, p in zip(contorno, pts, strict=True)}
    for k, nodo in enumerate(contorno):
        nueva.SetNode(k + 1, tri.Node(nodo))
        nueva.SetUVNode(k + 1, uv[nodo])
    for k, (a, b, c) in enumerate(tris):
        nueva.SetTriangle(k + 1, Poly_Triangle(contorno[a], contorno[b], contorno[c]))
    return nueva


def _triangular_poligono(pts):
    """Triangulación por orejas de un polígono simple (pts Nx2 en sentido antihorario): tríos de índices. Contornos
    de caras abandonadas: decenas o cientos de nodos, un caso raro, así que el O(n²) no molesta."""
    resto = list(range(len(pts)))
    tris = []
    while len(resto) > 3:
        elegida = None
        for k in range(len(resto)):
            a, b, c = resto[k - 1], resto[k], resto[(k + 1) % len(resto)]
            if float(_cruz2(pts[c] - pts[b], pts[a] - pts[b])) <= 0.0:
                continue                       # no es un oído convexo
            otros = np.array([pts[i] for i in resto if i not in (a, b, c)], float)
            if len(otros) and bool(((_cruz2(pts[b] - pts[a], otros - pts[a]) > 0) &
                                    (_cruz2(pts[c] - pts[b], otros - pts[b]) > 0) &
                                    (_cruz2(pts[a] - pts[c], otros - pts[c]) > 0)).any()):
                continue                       # un punto dentro del oído
            elegida = k
            break
        if elegida is None:
            # solo quedan vértices colineales o enredados: soltar el más parecido a colineal (sin triángulo) o rendirse
            cruces = [abs(float(_cruz2(pts[resto[(k + 1) % len(resto)]] - pts[resto[k]],
                                       pts[resto[k - 1]] - pts[resto[k]]))) for k in range(len(resto))]
            escala = max(float(np.abs(pts - pts.mean(axis=0)).max()), 1e-9)
            if min(cruces) > 1e-9 * escala * escala:
                return []
            resto.pop(int(np.argmin(cruces)))
            continue
        a, b, c = resto[elegida - 1], resto[elegida], resto[(elegida + 1) % len(resto)]
        tris.append((a, b, c))
        resto.pop(elegida)
    tris.append((resto[0], resto[1], resto[2]))
    return tris


def _nodos_mundo(tri, loc):
    if loc.IsIdentity():     # B-337: una llamada a OCC por nodo y no cinco (la malla del visor siempre llega así)
        nodo = tri.Node
        return np.array([nodo(i).Coord() for i in range(1, tri.NbNodes() + 1)], float).reshape(-1, 3)
    trsf = loc.Transformation()
    return np.array([[p.X(), p.Y(), p.Z()] for p in
                     (tri.Node(i).Transformed(trsf) for i in range(1, tri.NbNodes() + 1))], float)


def _leer_en_bloque(triangulaciones):
    """[(nodos Nx3 sin ubicar, triángulos Kx3 desde 0)] de una lista de `Poly_Triangulation`, o None.
    VEL-11 (P-232): OCC → Python pedía una llamada por nodo y por triángulo (3 s de 4,8 en 1,8 M de triángulos). El
    escritor binario de OCC vuelca esas tablas en C++ y numpy las lee de una vez. Vía rápida (B-453): ante cualquier
    sorpresa del formato (o una triangulación repetida, que se escribe una sola vez), None y se lee de a uno."""
    # shortcut: el volcado retiene el GIL ~0,1 s por millón de triángulos; si un cuerpo pasa los 2 millones, partir la tanda
    if not triangulaciones:
        return []
    try:
        compuesto, armador = TopoDS_Compound(), BRep_Builder()
        armador.MakeCompound(compuesto)
        for tri in triangulaciones:
            cara = TopoDS_Face()
            armador.MakeFace(cara, tri)      # cara sin superficie: solo lleva la malla, la original no se toca
            armador.Add(compuesto, cara)
        salida = io.BytesIO()
        BinTools.Write_s(compuesto, salida)
        datos = salida.getvalue()
        marca = b"\nSurfaces 0\nTriangulations %d\n" % len(triangulaciones)
        p = datos.index(marca) + len(marca)
        partes = []
        for tri in triangulaciones:
            # nodos, triángulos, ¿UV?, ¿normales?, deflexión (8 bytes)
            n, k, uv, normales = struct.unpack_from("<iibb", datos, p)
            p += 18
            if (n, k) != (tri.NbNodes(), tri.NbTriangles()):
                return None
            nodos = np.frombuffer(datos, "<f8", 3 * n, p).reshape(-1, 3).astype(float)
            p += (40 if uv else 24) * n
            idx = np.frombuffer(datos, "<i4", 3 * k, p).reshape(-1, 3).astype(int) - 1
            p += 12 * k + (12 * n if normales else 0)
            partes.append((nodos, idx))
        return partes if datos.startswith(b"\nTShapes ", p) else None
    except Exception:  # noqa: BLE001 — vía rápida: se lee de a uno sin mostrar el error
        return None


def _indices_cara(cara, tri, loc, nodos=None, crudos=None):
    """Índices Kx3 de los triángulos de la cara con su orientación, sin los que apuntan a un nodo sin llenar.
    `nodos`: los de `_nodos_mundo`, si ya están. `crudos`: los de `_leer_en_bloque`."""
    idx = crudos if crudos is not None else (
        np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)], int).reshape(-1, 3) - 1)
    usados = np.zeros(tri.NbNodes(), bool)
    usados[idx] = True                      # P-232: más barato que np.unique
    if not usados.all():
        idx = idx[_nodos_de_la_cara(cara, _nodos_mundo(tri, loc) if nodos is None else nodos)[idx].all(axis=1)]
    if cara.Orientation() == TopAbs_REVERSED:
        idx = idx[:, [0, 2, 1]]
    return idx


def _malla_cara(cara, tri, loc, leida=None):
    """(triángulos Kx3x3 en coordenadas del mundo, índices Kx3): los índices se calculan una sola vez por cara (REN-06).
    `leida`: su par de `_leer_en_bloque`; con ubicación propia los nodos se leen de a uno, como siempre."""
    nodos, crudos = leida if leida is not None else (None, None)
    if nodos is None or not loc.IsIdentity():
        nodos = _nodos_mundo(tri, loc)
    idx = _indices_cara(cara, tri, loc, nodos, crudos)
    return nodos[idx], idx
def _triangulos_cara(cara, tri, loc):
    """Triángulos Kx3x3 en coordenadas del mundo, con el mismo orden y precisión de OCC."""
    return _malla_cara(cara, tri, loc)[0]


def _nodos_de_la_cara(cara, nodos):
    """B-151: en una cara muy fina el mallador de OCC abandona la cara a medias (por eso sobran nodos) y un triángulo
    puede apuntar a un nodo que nunca llenó: memoria basura que cae en cualquier lado. Máscara de los nodos que están
    en la caja de la cara."""
    caja = _caja_occ(cara, 1e-3, holgada=True)
    p0, p1 = caja.CornerMin(), caja.CornerMax()
    return ((nodos >= (p0.X(), p0.Y(), p0.Z())) & (nodos <= (p1.X(), p1.Y(), p1.Z()))).all(axis=1)


def teselar(forma, deflexion=0.05, angular=0.3, rehacer=False):
    """Devuelve (vertices Nx3, normales Nx3) como triángulos sueltos (3 filas por triángulo), float32.
    `rehacer`: ver `teselar_por_cara`. Equivale a la malla de visualización de Fusion (Preferencias › Gráficos)."""
    verts, norms = [], []
    for _cara, tris in teselar_por_cara(forma, deflexion, angular, rehacer):
        a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
        n = np.cross(b - a, c - a)
        largo = np.linalg.norm(n, axis=1, keepdims=True)
        largo[largo == 0] = 1.0
        n = n / largo
        verts.append(np.stack([a, b, c], axis=1).reshape(-1, 3))
        norms.append(np.repeat(n, 3, axis=0))
    if not verts:
        return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.float32)
    return np.concatenate(verts).astype(np.float32), np.concatenate(norms).astype(np.float32)


def teselar_aparte(forma, deflexion=0.05, angular=0.3):
    """Como `teselar`, pero sobre una copia de la topología que comparte la geometría: la malla guardada en `forma`
    queda intacta. Para los niveles de detalle a la distancia del visor (malla más gruesa para piezas que se ven
    chicas) sin pisar la malla que usan el dibujo de cerca y la elección de caras."""
    return teselar(BRepBuilderAPI_Copy(forma, False, False).Shape(), deflexion, angular)


def copia_sin_malla(forma):
    """Copia de la forma sin su triangulación: para mallarla de nuevo con otra calidad sin tocar la del documento."""
    return BRepBuilderAPI_Copy(forma, True, False).Shape()


def es_solida(forma):
    """True si la forma tiene sólidos y ninguna cara suelta: su malla tiene que cerrar."""
    return bool(solidos(forma)) and not TopExp_Explorer(forma, TopAbs_FACE, TopAbs_SOLID).More()


def triangulos_indexados(forma, deflexion=0.05, angular=0.3):
    """Vértices únicos + índices (para OBJ/STL) a partir del teselado."""
    v, _ = teselar(forma, deflexion, angular)
    if len(v) == 0:
        return v, np.zeros((0, 3), int)
    redondeo = np.round(v.astype(np.float64), 6)
    unicos, inversos = np.unique(redondeo, axis=0, return_inverse=True)
    return unicos, inversos.reshape(-1, 3)


def _aristas_unicas(forma):
    """Las aristas de una forma, sin repetir: TopExp visita una arista compartida una vez por cada cara."""
    mapa = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(forma, TopAbs_EDGE, mapa)
    return [TopoDS.Edge(mapa.FindKey(i)) for i in range(1, mapa.Size() + 1)]


def _rotar(v, eje, angulo_rad):
    """Rotación de Rodrigues del vector v alrededor de un eje unitario."""
    c, s = math.cos(angulo_rad), math.sin(angulo_rad)
    return v * c + np.cross(eje, v) * s + eje * float(eje @ v) * (1 - c)


def polilinea_arista(arista, deflexion=0.05):
    """Una arista como polilínea 3D (array Kx3); vacía si la arista es degenerada o rara."""
    if BRep_Tool.Degenerated_s(arista):
        return np.zeros((0, 3), np.float32)
    try:
        d = GCPnts_TangentialDeflection(BRepAdaptor_Curve(arista), 0.2, deflexion)
        return np.array([[p.X(), p.Y(), p.Z()] for p in (d.Value(i) for i in range(1, d.NbPoints() + 1))], np.float32)
    except Exception:  # noqa: BLE001
        return np.zeros((0, 3), np.float32)


def polilineas_aristas(forma, deflexion=0.05, *, finas=False):
    """Aristas como polilíneas 3D (lista de arrays Kx3) para dibujar el contorno de los cuerpos. `finas` (B-2447, el
    dibujo sobre la malla): las curvas libres (las hélices de una rosca) van 8 veces más finas que la malla; si no, sus
    cuerdas pasaban por debajo de las caras y se veían cortadas."""
    salida = []
    if finas:
        from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Ellipse, GeomAbs_Line

        from .render_cpu import deflexion_automatica
        fina = min(deflexion, deflexion_automatica(forma) / 8)
    # TopExp_Explorer visita una arista compartida una vez por cada cara: el mapa las deja únicas.
    mapa = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(forma, TopAbs_EDGE, mapa)
    for i in range(1, mapa.Size() + 1):
        arista = TopoDS.Edge(mapa.FindKey(i))
        if BRep_Tool.Degenerated_s(arista):
            continue
        try:
            curva = BRepAdaptor_Curve(arista)
            libre = finas and curva.GetType() not in (GeomAbs_Line, GeomAbs_Circle, GeomAbs_Ellipse)
            d = GCPnts_TangentialDeflection(curva, *((0.05, fina) if libre else (0.2, deflexion)))
            pts = [d.Value(i) for i in range(1, d.NbPoints() + 1)]
        except Exception:  # noqa: BLE001 — aristas raras: se omiten solo para el dibujo
            continue
        if len(pts) >= 2:
            salida.append(np.array([[p.X(), p.Y(), p.Z()] for p in pts], np.float32))
    return salida
