# -*- coding: utf-8 -*-
"""P-501 · Cara plana desde un contorno de rectas y arcos (`sdk.geo.cara_plana`). Sin Qt."""
import math

from . import geometria as geo


def _vertice(i, v):
    if not isinstance(v, (list, tuple)) or len(v) not in (2, 3) or not all(
            isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v):
        raise geo.ErrorGeometria(f"Vértice {i}: tiene que ser (x, y) o (x, y, curvatura), con números.")
    return float(v[0]), float(v[1]), float(v[2]) if len(v) == 3 else 0.0


def cara_plana(contorno, plano="XY", desplazamiento=0.0):
    """Cara plana de un contorno cerrado de rectas y arcos. Equivale a dibujar Línea y Arco en un boceto de Fusion y
    tomar su perfil.

    contorno: vértices (x, y) en mm sobre el plano, o (x, y, curvatura); el último se une con el primero.
    `curvatura` es el «bulge» de DXF, tan(ángulo / 4) del arco que va de ese vértice al siguiente: 0 es una recta,
    1 una semicircunferencia, positiva da un arco antihorario (se abomba a la derecha de la cuerda) y negativa uno horario.
    plano: «XY», «XZ» o «YZ»; desplazamiento: mm del plano sobre su normal.
    La cara sale con la normal del plano, se recorra el contorno como se recorra."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.TopoDS import TopoDS
    if not isinstance(contorno, (list, tuple)):
        raise geo.ErrorGeometria("El contorno es una lista de vértices.")
    vertices = [_vertice(i, v) for i, v in enumerate(contorno, 1)]
    n = len(vertices)
    if n < 3 and not (n == 2 and any(v[2] for v in vertices)):
        raise geo.ErrorGeometria("El contorno necesita al menos 3 vértices (o 2 con un arco).")
    pl = geo.Plano(plano, desplazamiento)
    hilo, area = BRepBuilderAPI_MakeWire(), 0.0
    for i, (x, y, b) in enumerate(vertices):
        x2, y2, _ = vertices[(i + 1) % n]
        largo = math.hypot(x2 - x, y2 - y)
        if largo < 1e-9:
            raise geo.ErrorGeometria(f"Vértice {i + 1}: coincide con el siguiente.")
        area += (x * y2 - x2 * y) / 2
        if b == 0:
            arista = BRepBuilderAPI_MakeEdge(pl.pnt(x, y), pl.pnt(x2, y2)).Edge()
        else:
            # el punto medio del arco: desde el medio de la cuerda, hacia su derecha, una flecha de curvatura · cuerda / 2
            medio = pl.pnt((x + x2) / 2 + b * (y2 - y) / 2, (y + y2) / 2 - b * (x2 - x) / 2)
            arco = GC_MakeArcOfCircle(pl.pnt(x, y), medio, pl.pnt(x2, y2))
            if not arco.IsDone():
                raise geo.ErrorGeometria(f"Vértice {i + 1}: la curvatura {b:g} es muy chica para un arco; usá 0.")
            arista = BRepBuilderAPI_MakeEdge(arco.Value()).Edge()
            theta = 4 * math.atan(b)
            area += (largo / (2 * math.sin(theta / 2))) ** 2 / 2 * (theta - math.sin(theta))   # el segmento del arco
        hilo.Add(arista)
    if not hilo.IsDone():
        raise geo.ErrorGeometria("No se pudo cerrar el contorno.")
    cara = BRepBuilderAPI_MakeFace(hilo.Wire(), True)
    if not cara.IsDone() or not geo.es_valida(cara.Face()) or abs(area) < 1e-9:
        raise geo.ErrorGeometria("El contorno no encierra una superficie: se cruza a sí mismo o no tiene área.")
    return cara.Face() if area > 0 else TopoDS.Face(cara.Face().Reversed())
