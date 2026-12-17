# -*- coding: utf-8 -*-
"""Lo del núcleo que usa `sdk_codec` (P-516, P-532) para que una forma OpenCascade cruce entre procesos: BREP binario y
partes nombradas por índice. OCP se importa al usarse: un proceso que no toca formas no lo carga. Sin Qt."""
import io
import sys


def es_forma(x):
    if "OCP" not in sys.modules:
        return False
    from OCP.TopoDS import TopoDS_Shape
    return isinstance(x, TopoDS_Shape)


def forma_a_bytes(forma):
    from OCP.BinTools import BinTools
    flujo = io.BytesIO()
    BinTools.Write_s(forma, flujo)
    return flujo.getvalue()


def tipada(forma):
    """La forma con su clase OCP exacta (`TopoDS_Solid`, `TopoDS_Face`...) según su `ShapeType`, no `TopoDS_Shape` pelado:
    así el plugin puede pasarla a las API de OCP que piden el tipo concreto (API 2)."""
    from OCP.TopoDS import TopoDS
    conversor = _TIPOS.get(forma.ShapeType().name)
    if conversor is None:
        return forma
    return (getattr(TopoDS, conversor, None) or getattr(TopoDS, conversor + "_s"))(forma)   # el sufijo `_s` según la versión de OCP


_TIPOS = {"TopAbs_COMPOUND": "Compound", "TopAbs_COMPSOLID": "CompSolid", "TopAbs_SOLID": "Solid",
          "TopAbs_SHELL": "Shell", "TopAbs_FACE": "Face", "TopAbs_WIRE": "Wire", "TopAbs_EDGE": "Edge",
          "TopAbs_VERTEX": "Vertex"}


def forma_de_bytes(datos):
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape
    forma = TopoDS_Shape()
    BinTools.Read_s(forma, io.BytesIO(datos))
    if forma.IsNull():
        return None
    return tipada(forma)


def partes(forma):
    """Mapa indexado (1..n) de todas las partes de la forma: con él se nombra una cara o arista de una forma ya mandada."""
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as Mapa
    from OCP.TopExp import TopExp
    mapa = Mapa()
    TopExp.MapShapes_s(forma, mapa)
    return mapa


def orientada(forma, orientacion):
    """La forma con esa orientación (el número de `TopAbs_Orientation`) y su clase exacta."""
    from OCP.TopAbs import TopAbs_Orientation
    return tipada(forma.Oriented(TopAbs_Orientation(orientacion)))
