# -*- coding: utf-8 -*-
"""
Referencias estables a caras, aristas y vértices de los cuerpos.

Fusion guarda referencias topológicas persistentes (`entityToken`, informe_analisis.md §5): un
empalme sigue apuntando a "su" arista aunque cambie una cota anterior. OpenCascade no trae
nombres persistentes, así que acá cada subforma se guarda con una FIRMA geométrica (tipo de
superficie o curva, centro, tamaño, normal o eje) y, al recalcular, se busca la subforma del
cuerpo nuevo que mejor coincide. Mientras los cambios sean moderados la referencia sobrevive;
si la geometría cambió demasiado, la operación avisa que la referencia se perdió (como el
"error de referencia" de Fusion).

Formato serializable de una referencia: {"tipo": "cara" | "arista" | "vertice", "cuerpo": id,
"firma": {...}}. Las referencias a planos, ejes, puntos y bocetos las resuelve `operaciones`.

B-2022: la referencia guarda además su "entorno" (qué caras la rodean, sin medidas): no cambia al editar una cota y
desempata donde la firma confunde; si no hay candidata clara, la referencia se pierde. Entre varias de igual entorno
(las instancias de un patrón) manda el número de orden. Sus medidas que un giro no cambia delatan un cuerpo girado.
Las referencias viejas (sin entorno) resuelven como siempre y el paso queda con aviso si la elegida es dudosa. Antes
del primer cambio de un diseño abierto se les guarda en "completada" los datos de una nueva (`completar`).
"""
import hashlib
import math
import re
from bisect import bisect_left
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar

import numpy as np


def _iniciar_opencascade():
    global BRepAdaptor_Curve, BRepAdaptor_Surface, BRepGProp, BRep_Tool, GProp_GProps
    global GeomAbs_BSplineCurve, GeomAbs_BSplineSurface, GeomAbs_Circle, GeomAbs_Cone, GeomAbs_Cylinder
    global GeomAbs_Ellipse, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
    global IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
    global BRepClass3d_SolidClassifier, gp_Pnt, TopAbs_OUT, TopAbs_VERTEX, TopExp, TopoDS, _CURVAS, _SUPERFICIES, _TIPOS_TOPO
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import (GeomAbs_BSplineCurve, GeomAbs_BSplineSurface, GeomAbs_Circle, GeomAbs_Cone,
                             GeomAbs_Cylinder, GeomAbs_Ellipse, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Sphere,
                             GeomAbs_Torus)
    from OCP.gp import gp_Pnt
    from OCP.GProp import GProp_GProps
    from OCP.OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_OUT, TopAbs_REVERSED, TopAbs_VERTEX
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    _SUPERFICIES = {GeomAbs_Plane: "plano", GeomAbs_Cylinder: "cilindro", GeomAbs_Cone: "cono",
                    GeomAbs_Sphere: "esfera", GeomAbs_Torus: "toro", GeomAbs_BSplineSurface: "bspline"}
    _CURVAS = {GeomAbs_Line: "linea", GeomAbs_Circle: "circulo", GeomAbs_Ellipse: "elipse",
               GeomAbs_BSplineCurve: "bspline"}
    _TIPOS_TOPO = {"cara": TopAbs_FACE, "arista": TopAbs_EDGE, "vertice": TopAbs_VERTEX}


_iniciar_opencascade()


def _xyz(p):
    return [float(p.X()), float(p.Y()), float(p.Z())]


def mapa_de_subformas(forma, tipo):
    """Mapa indexado de las subformas únicas (caras, aristas o vértices) de `forma`: el orden de `subformas`."""
    mapa = IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher()
    TopExp.MapShapes_s(forma, _TIPOS_TOPO[tipo], mapa)
    return mapa


def subformas(forma, tipo):
    """Caras, aristas o vértices ÚNICOS de la forma, en orden estable."""
    mapa = mapa_de_subformas(forma, tipo)
    conv = {"cara": TopoDS.Face, "arista": TopoDS.Edge, "vertice": TopoDS.Vertex}[tipo]
    return [conv(mapa.FindKey(i)) for i in range(1, mapa.Size() + 1)]


def es_degenerada(arista):
    """True si la arista no tiene curva (el polo de una esfera): no se puede elegir ni medir."""
    return BRep_Tool.Degenerated_s(arista)


def tipo_topologico(sub):
    t = sub.ShapeType()
    return {TopAbs_FACE: "cara", TopAbs_EDGE: "arista", TopAbs_VERTEX: "vertice"}.get(t)


# ---------------------------------------------------------------- firmas
def cara_libre(cara):
    """True si la superficie de la cara es de forma libre (B-spline u otra), como el filete de una rosca modelada."""
    return _SUPERFICIES.get(BRepAdaptor_Surface(cara).GetType(), "otra") in _GEOM_LIBRE


def firma_cara(cara):
    sup = BRepAdaptor_Surface(cara)
    tipo = _SUPERFICIES.get(sup.GetType(), "otra")
    p = GProp_GProps()
    BRepGProp.SurfaceProperties_s(cara, p)
    f = {"geom": tipo, "centro": _xyz(p.CentreOfMass()), "area": float(p.Mass())}
    if tipo == "plano":
        pln = sup.Plane()
        d = pln.Axis().Direction()
        n = np.array([d.X(), d.Y(), d.Z()])
        if not pln.Position().Direct():     # ejes indirectos (tapas de una revolución): la normal es −eje
            n = -n
        f["normal"] = (-n if cara.Orientation() == TopAbs_REVERSED else n).tolist()
    elif tipo in ("cilindro", "cono"):
        eje = (sup.Cylinder() if tipo == "cilindro" else sup.Cone()).Axis()
        f["eje"] = _xyz(eje.Direction())
        if tipo == "cilindro":
            f["radio"] = float(sup.Cylinder().Radius())
    elif tipo == "esfera":
        f["radio"] = float(sup.Sphere().Radius())
    return f


def firma_arista(arista):
    c = BRepAdaptor_Curve(arista)
    tipo = _CURVAS.get(c.GetType(), "otra")
    t0, t1 = c.FirstParameter(), c.LastParameter()
    p = GProp_GProps()
    BRepGProp.LinearProperties_s(arista, p)
    f = {"geom": tipo, "medio": _xyz(c.Value((t0 + t1) / 2)), "largo": float(p.Mass()),
         "extremos": sorted([_xyz(c.Value(t0)), _xyz(c.Value(t1))])}
    if tipo == "circulo":
        f["radio"] = float(c.Circle().Radius())
        f["centro"] = _xyz(c.Circle().Location())
    return f


def direccion_curva(arista):
    """Dirección unitaria de una arista recta según su curva (del primer al último parámetro). No depende de cómo se
    llegó a la arista (su orientación en una cara o en el sólido) y gira con el cuerpo: los `extremos` de la firma, en
    cambio, vienen ordenados y se dan vuelta cuando un giro hace cruzar la arista por un plano del mundo (B-283)."""
    c = BRepAdaptor_Curve(arista)
    d = np.asarray(_xyz(c.Value(c.LastParameter())), float) - np.asarray(_xyz(c.Value(c.FirstParameter())), float)
    return d / (np.linalg.norm(d) or 1.0)


def firma_vertice(vertice):
    return {"geom": "punto", "punto": _xyz(BRep_Tool.Pnt_s(vertice))}


_PUNTO_REPRESENTATIVO = {"cara": "centro", "arista": "medio", "vertice": "punto"}


def firma(sub, caja=None):
    """Firma geométrica. Con `caja` (caja envolvente del cuerpo) agrega "rel": la posición del punto
    representativo relativa a esa caja (0..1 por eje). Es lo que más ayuda cuando una cota cambia el
    tamaño del cuerpo: la arista "de arriba adelante" sigue arriba adelante aunque se mueva."""
    tipo = tipo_topologico(sub)
    f = {"cara": firma_cara, "arista": firma_arista, "vertice": firma_vertice}[tipo](sub)
    if caja is not None:
        p = np.asarray(f[_PUNTO_REPRESENTATIVO[tipo]], float)
        mn, mx = np.asarray(caja[0], float), np.asarray(caja[1], float)
        tam = mx - mn
        f["rel"] = [float((p[i] - mn[i]) / tam[i]) if tam[i] > 1e-9 else 0.5 for i in range(3)]
    return f


_NO_CUENTAN = ("entorno", "normales", "completada", "historia")


class Referencia(dict):
    """Una referencia recién creada. Es un dict, pero el "entorno" no cuenta al compararla: es la MISMA que la
    guardada sin él (un paso viejo), así la selección quita con un clic la cara que ya estaba elegida."""

    def __eq__(self, otra):
        if not isinstance(otra, dict):
            return NotImplemented
        return ({k: v for k, v in self.items() if k not in _NO_CUENTAN}
                == {k: v for k, v in otra.items() if k not in _NO_CUENTAN})

    def __ne__(self, otra):
        igual = self.__eq__(otra)
        return igual if igual is NotImplemented else not igual

    __hash__ = None


def referencia(cuerpo_id, sub, forma=None, caja=None, mapa=None):
    """Referencia serializable a una subforma de un cuerpo (con `forma` o su `caja`, la firma lleva la
    posición relativa a la caja envolvente). Con `forma` guarda además la POSICIÓN de la subforma entre las del
    cuerpo ("indice" y cuántas había, "de"): cambiar una cota no reordena la topología, y esa posición reconoce la
    misma cara o arista cuando la firma geométrica ya no alcanza (T-03 de la prueba de tortura). Con `forma` guarda
    también el "entorno" (B-2022): la vecindad sin medidas y las huellas del cuerpo, ver `_entornos`. Quien arma muchas
    referencias del mismo cuerpo (el visor, al pasar el ratón) puede pasar el `mapa` ya calculado de `mapa_de_subformas`."""
    from .geometria import caja_envolvente
    if caja is None and forma is not None:
        caja = caja_envolvente(forma)
    ref = {"tipo": tipo_topologico(sub), "cuerpo": cuerpo_id, "firma": firma(sub, caja)}
    if ref["firma"]["geom"] == "linea":     # B-283: el sentido de hoy (extremos ordenados), atado a la curva
        a, b = (np.asarray(p, float) for p in ref["firma"]["extremos"])
        ref["sentido"] = 1 if float(direccion_curva(sub) @ (b - a)) > 0 else -1
    if mapa is None and forma is not None:
        mapa = mapa_de_subformas(forma, ref["tipo"])
    if mapa is not None:
        posicion = mapa.FindIndex(sub)
        if posicion:
            ref["indice"], ref["de"] = posicion - 1, mapa.Size()
            if forma is not None:
                niveles, cuerpo, medidas, normales = _entornos(forma)
                nivel = niveles[ref["tipo"]]
                propio = nivel[posicion - 1]
                ordenes = []        # [n.º de orden entre las iguales, cuántas son] para vecindades de 1, 2 y 3 pasos
                for hasta, grupos in zip((1, 2, 3), _grupos(nivel), strict=True):
                    iguales = grupos[tuple(propio[:hasta])]
                    ordenes.append([bisect_left(iguales, posicion - 1), len(iguales)])
                rigidas = [round(float(x), 6) for x in medidas[ref["tipo"]][posicion - 1][:3]]
                m = ordenes[-1][0]      # dónde está la igual anterior (o la siguiente): delata que las demás se movieron
                vecina = None
                if len(iguales) > 1:
                    vecina = [round(float(x), 6) for x in medidas[ref["tipo"]][iguales[m - 1 if m else 1]][3:]]
                ref["entorno"] = [*propio, *cuerpo, ordenes, [*rigidas, _huella_geometria(forma)], vecina,
                                  _familia(medidas[ref["tipo"]], posicion - 1)]
                ref["normales"] = normales
    return Referencia(ref)


# ---------------------------------------------------------------- entorno (vecindad sin medidas)
_ENTORNOS = OrderedDict()   # id(forma) → (forma, {tipo: [(nivel 0, 1, 2) por subforma]}, huella del cuerpo)


_GRUPOS = OrderedDict()   # id(nivel) → (nivel, [{vecindad: índices} a 1, 2 y 3 pasos])


def _grupos(nivel):
    """Los índices con la misma vecindad, una vez por cuerpo: recorrerlos por referencia era cuadrático."""
    e = _GRUPOS.get(id(nivel))
    if e is None or e[0] is not nivel:
        tablas = [{}, {}, {}]
        for k, n in enumerate(nivel):
            for hasta, tabla in enumerate(tablas, 1):
                tabla.setdefault(tuple(n[:hasta]), []).append(k)
        e = _GRUPOS[id(nivel)] = nivel, tablas
        while len(_GRUPOS) > 48:      # 16 cuerpos × cara, arista y vértice
            _GRUPOS.popitem(last=False)
    return e[1]


def _huella(x):
    return hashlib.blake2b(repr(x).encode(), digest_size=4).hexdigest()


def _direccion(v, con_signo=True):
    d = tuple(round(float(c), 2) + 0.0 for c in v)
    return d if con_signo else max(d, tuple(-c + 0.0 for c in d))


def _con_vecinas(color, de_cara, caras_de):
    """Cada cara sumando las de al lado (un paso del refinamiento de colores de Weisfeiler-Lehman)."""
    return [_huella((color[i], sorted(color[j] for k in propias for j in caras_de[k] if j != i)))
            for i, propias in enumerate(de_cara)]


def _entornos(forma):
    """({tipo: [(e0, e1, e2) por subforma, en el orden de `subformas`]}, huellas del cuerpo, {tipo: medidas}, normales).
    `e0` es el tipo de
    superficie o curva, su orientación y las caras de al lado; cada nivel suma las vecinas de un paso más. No usa
    medidas (ni posición, ni tamaño, ni radio): una cota editada no lo cambia, aunque reordene la topología.

    Del cuerpo van cuatro: sus vecindades sin orden, sus ejes del más corto al más largo y sus caras en orden, con y
    sin orientación. Si en orden coinciden sin orientación pero no con ella, el cuerpo se giró.

    `normales` son los autovalores de Σ n·nᵀ (normales planas y ejes de cilindros y conos): un giro los conserva y una
    cota que inclina una cara no, así que separan «se giró» de «cambió un ángulo» (B-2471).

    Las medidas son (tamaño, radio, distancia al centro del cuerpo, x, y, z del medio) por subforma, sacadas de sus
    vértices: girar o trasladar el cuerpo no cambia las tres primeras, venga en el orden que venga, y no cuestan una
    integral por cara."""
    e = _ENTORNOS.get(id(forma))
    if e is not None and e[0] is forma:
        _ENTORNOS.move_to_end(id(forma))
        return e[1:]
    from .geometria import caja_envolvente
    caras, aristas = subformas(forma, "cara"), subformas(forma, "arista")
    mapa = mapa_de_subformas(forma, "arista")
    mapa_v = mapa_de_subformas(forma, "vertice")

    def hijas(sub, m, tipo):
        dentro = mapa_de_subformas(sub, tipo)
        return [m.FindIndex(dentro.FindKey(i)) - 1 for i in range(1, dentro.Size() + 1)]

    de_cara = [hijas(c, mapa, "arista") for c in caras]
    caras_de = [[] for _ in aristas]
    for i, propias in enumerate(de_cara):
        for k in propias:
            caras_de[k].append(i)
    aristas_de = [[] for _ in range(mapa_v.Size())]
    base_a, puntos = [], _puntos(mapa_v)

    de_vertices, radios_a = [], []
    for k, a in enumerate(aristas):
        de_vertices.append(hijas(a, mapa_v, "vertice"))
        for v in de_vertices[k]:
            aristas_de[v].append(k)
        c = None if es_degenerada(a) else BRepAdaptor_Curve(a)
        geom = None if c is None else _CURVAS.get(c.GetType(), "otra")
        base_a.append((geom, _direccion(direccion_curva(a), False) if geom == "linea" else None))
        radios_a.append(c.Circle().Radius() if geom == "circulo" else 0.0)
    color, libre, radios_c = [], [], []
    suma = np.zeros((3, 3))
    for c in caras:
        sup = BRepAdaptor_Surface(c)
        geom = _SUPERFICIES.get(sup.GetType(), "otra")
        al_reves = c.Orientation() == TopAbs_REVERSED
        if geom == "plano":
            pln = sup.Plane()
            signo = -1.0 if al_reves == pln.Position().Direct() else 1.0
            resto = _direccion([signo * v for v in _xyz(pln.Axis().Direction())])
            suma += np.outer(_xyz(pln.Axis().Direction()), _xyz(pln.Axis().Direction()))
        elif geom in ("cilindro", "cono"):
            eje = (sup.Cylinder() if geom == "cilindro" else sup.Cone()).Axis()
            resto = (_direccion(_xyz(eje.Direction()), False), al_reves)
            suma += np.outer(_xyz(eje.Direction()), _xyz(eje.Direction()))
        else:
            resto = al_reves
        radios_c.append(sup.Cylinder().Radius() if geom == "cilindro" else
                        sup.Sphere().Radius() if geom == "esfera" else 0.0)
        color.append(_huella((geom, resto)))
        libre.append((geom, al_reves and geom != "plano", len(de_cara[len(libre)])))
    orientado = _huella(color)
    niveles = {"cara": [], "arista": [], "vertice": []}
    for _ in range(3):
        de_arista = [_huella((base_a[k], sorted(color[i] for i in caras_de[k]))) for k in range(len(aristas))]
        niveles["cara"].append(color)
        niveles["arista"].append(de_arista)
        niveles["vertice"].append([_huella(sorted(de_arista[k] for k in propias)) for propias in aristas_de])
        color = _con_vecinas(color, de_cara, caras_de)
    mn, mx = (np.asarray(p, float) for p in caja_envolvente(forma))
    ejes = np.argsort(np.round(mx - mn, 6), kind="stable").tolist()
    cuerpo = (_huella(sorted(niveles["cara"][2])), ejes, _huella(libre), orientado)
    de_cara_v = [sorted({v for k in propias for v in de_vertices[k]}) for propias in de_cara]
    medidas = {"cara": _medidas(puntos, de_cara_v, radios_c), "arista": _medidas(puntos, de_vertices, radios_a),
               "vertice": _medidas(puntos, [[v] for v in range(len(puntos))], [0.0] * len(puntos))}
    e = _ENTORNOS[id(forma)] = (forma, {t: list(zip(*v, strict=True)) for t, v in niveles.items()}, cuerpo, medidas,
                                [round(float(x), 4) for x in np.linalg.eigvalsh(suma)])
    while len(_ENTORNOS) > 16:
        _ENTORNOS.popitem(last=False)
    return e[1:]


def _puntos(mapa_de_vertices):
    """Coordenadas de los vértices del mapa, en su orden."""
    n = mapa_de_vertices.Size()
    return np.array([_xyz(BRep_Tool.Pnt_s(TopoDS.Vertex(mapa_de_vertices.FindKey(i)))) for i in range(1, n + 1)],
                    float).reshape(n, 3)


def _medidas(puntos, grupos, radios):
    """(tamaño, radio, distancia al centro, medio) de cada subforma, dados los índices de sus vértices en `puntos`."""
    n = len(grupos)
    cuantos = np.array([len(g) for g in grupos], int)
    de_quien = np.repeat(np.arange(n), cuantos)
    p = puntos[np.array([v for g in grupos for v in g], int)]
    medio = np.zeros((n, 3))
    np.add.at(medio, de_quien, p)
    medio /= np.maximum(cuantos, 1)[:, None]
    tamano = np.bincount(de_quien, np.linalg.norm(p - medio[de_quien], axis=1), minlength=n)
    centro = puntos.mean(axis=0) if len(puntos) else np.zeros(3)
    lejos = np.where(cuantos > 0, np.linalg.norm(medio - centro, axis=1), 0.0)
    return np.column_stack([tamano, np.asarray(radios, float), lejos, medio])


_GEOMETRIAS = OrderedDict()     # id(forma) → (forma, huella); ver `_huella_geometria`


def _huella_geometria(forma):
    """Dónde están los vértices del cuerpo, sin orden: igual aunque las caras vengan en otro orden, distinta si el
    cuerpo se giró, se movió o cambió una cota."""
    e = _GEOMETRIAS.get(id(forma))
    if e is None or e[0] is not forma:
        puntos = np.round(_puntos(mapa_de_subformas(forma, "vertice")), 3) + 0.0
        e = _GEOMETRIAS[id(forma)] = (forma, _huella(sorted(puntos.tolist())))
        while len(_GEOMETRIAS) > 16:
            _GEOMETRIAS.popitem(last=False)
    return e[1]


def _mismos_angulos(ref, normales):
    """¿Las caras guardan entre sí los ángulos que tenían? Sin el dato (referencia anterior a B-2471, o un archivo con
    otra cosa) se supone que sí, como antes."""
    antes = ref.get("normales")
    if not (isinstance(antes, list) and len(antes) == 3 and all(type(x) in (int, float) and abs(x) < 1e15 for x in antes)):
        return True
    return bool(np.allclose(antes, normales, rtol=0, atol=1e-3))


def _movida(ref, medidas, firmas, i, reordenado):
    """True si el cuerpo pudo haberse girado sin que lo vean las orientaciones del entorno (las caras vinieron en otro
    orden): hay subformas con las medidas rígidas de la referida y la elegida no es ninguna, o hay varias y las caras
    se reordenaron (con la elegida por su lugar, puede ser cualquiera de ellas)."""
    iguales = np.isclose(medidas[:, :3], ref["entorno"][8][:3], rtol=1e-6, atol=1e-5).all(axis=1)
    iguales &= np.array([g["geom"] == ref["firma"]["geom"] for g in firmas])
    otras = int(iguales.sum()) - bool(iguales[i])
    return bool(otras and (not iguales[i] or reordenado))


_FAMILIAS = OrderedDict()   # (id(medidas), cuáles) → (medidas, familia)


def _familia(medidas, i):
    """Dónde están las subformas del mismo tamaño y radio que la `i`, ella incluida (las instancias de un patrón son de
    la misma familia): una huella por lugar, o una sola de todas si son muchas, para no inflar el archivo."""
    propia = medidas[i, :2]     # lo mismo que `np.isclose(rtol=1e-6, atol=1e-5)`, sin su costo por llamada
    iguales = (np.abs(medidas[:, :2] - propia) <= 1e-5 + 1e-6 * np.abs(propia)).all(axis=1)
    # un recuadro de 687 aristas referencia a la misma familia cientos de veces: 1 s sin recordar las huellas
    clave = id(medidas), iguales.tobytes()
    if (hecha := _FAMILIAS.get(clave)) is None or hecha[0] is not medidas:
        lugares = sorted(_huella(x) for x in (np.round(medidas[iguales, 3:], 3) + 0.0).tolist())
        hecha = _FAMILIAS[clave] = medidas, lugares if len(lugares) <= 64 else [_huella(lugares)]
        while len(_FAMILIAS) > 64:
            _FAMILIAS.popitem(last=False)
    return list(hecha[1])


def _fuera(forma, punto):
    """True si el punto ya no toca el cuerpo: ahí se pudo haber quitado material."""
    return BRepClass3d_SolidClassifier(forma, gp_Pnt(*punto), 1e-6).State() == TopAbs_OUT


# ---------------------------------------------------------------- avisos de una referencia dudosa
_DUDAS = ContextVar("dudas_de_referencia", default=None)
_ABRIENDO = ContextVar("abriendo_proyecto", default=False)
_CERCA_CON_OTRO_ANGULO, _VENTAJA_CON_OTRO_ANGULO = 0.25, 3     # ver el final de `resolver`
_RAZON_DUDA = 1.5       # otra candidata a menos de 1,5 veces la distancia de la elegida: puede ser esa


@contextmanager
def sin_dudas():
    """Al abrir un proyecto no se avisa: nada cambió respecto de lo que el usuario guardó, y un diseño que anda bien
    no puede abrirse con avisos. El aviso sale cuando una edición recalcula el paso."""
    ficha = _ABRIENDO.set(True)
    try:
        yield
    finally:
        _ABRIENDO.reset(ficha)


@contextmanager
def anotar_dudas(avisos, paso="este paso", historia=None):
    """Mientras dura, toda referencia que `resolver` tome con duda deja en la lista `avisos` un renglón que nombra el
    `paso` a mirar.

    `historia(cuerpo)` = {"giros": […], "cortes": […]} de los pasos de antes, para lo que la geometría no dice (la
    referencia guarda la de cuando se eligió, "historia"): con otros giros avisa siempre (un cuerpo simétrico girado es
    idéntico a otro); con un corte nuevo avisa si lo elegido ya no está donde estaba (el corte pudo borrar la referida)."""
    ficha = _DUDAS.set((avisos, paso, historia))
    try:
        yield
    finally:
        _DUDAS.reset(ficha)


# La forma del aviso de una referencia dudosa: el archivo los guarda y al abrir vuelven (`proyecto._reponer_dudas`).
AVISO_DUDA = re.compile(r"Revisá (?:«[^»]*»|la referencia a)[^.]*puede haber tomado [^.]*\.")


def _anotar_si_es_dudosa(ref, i, distancias, siempre=False):
    """Lo que el entorno no asegura (y las referencias viejas, que no lo tienen) resuelve como siempre; si la elegida
    no es exacta y otra se le parece, o la posición dice otra, el paso queda con aviso."""
    dudas = _DUDAS.get()
    d = distancias[i]
    if dudas is None or _ABRIENDO.get() or (d <= 1e-6 and not siempre):
        return
    otra = min((x for k, x in enumerate(distancias) if k != i), default=math.inf)
    posicion = ref.get("indice", i) if ref.get("de") == len(distancias) else i
    if otra >= _RAZON_DUDA * d and posicion == i and not siempre:
        return
    avisos, paso, _historia = dudas
    otra_vez = {"cara": "otra cara", "arista": "otra arista", "vertice": "otro vértice"}[ref["tipo"]]
    texto = f"Revisá «{paso}»: puede haber tomado {otra_vez}."
    if texto not in avisos:
        avisos.append(texto)


def _cambios_de_historia(ref):
    """(se giró distinto, hay un corte nuevo, un patrón cambió de cantidad) entre la historia de `ref` y la de hoy; ver
    `anotar_dudas`."""
    dudas = _DUDAS.get()
    if not (dudas and dudas[2]):
        return False, False, False
    hoy = dudas[2](ref.get("cuerpo"))
    antes = ref.get("historia")          # del archivo: puede venir cualquier cosa
    antes = antes if isinstance(antes, dict) else {}
    cortes = antes.get("cortes")
    cortes = cortes if isinstance(cortes, list) else []
    return (antes.get("giros", []) != hoy["giros"], any(c not in cortes for c in hoy["cortes"]),
            antes.get("patrones", []) != hoy["patrones"])


# ---------------------------------------------------------------- búsqueda
_GEOM_LIBRE = ("bspline", "otra")
_UMBRAL_POR_POSICION = 1.0      # distancia máxima para aceptar la subforma que ocupa la misma posición (ver `resolver`)
_LEJOS = 0.45      # más allá, la gemela que señala el número de orden casi no puede ser la referida (ver `_por_entorno`)


def _distancia(tipo, f, g, escala):
    """Qué tan distintas son dos firmas (0 = iguales). `escala` normaliza por el tamaño del cuerpo.

    La firma guardada `f` libre ("bspline"/"otra") se compara con una candidata analítica, con un recargo: los
    .omnicad viejos guardan así las caras y aristas de una solevación, que ahora salen planas, rectas o circulares
    (solidos_crear._canonizar). Al revés no: una firma analítica guardada solo acepta su mismo tipo."""
    if f["geom"] != g["geom"]:
        if f["geom"] in _GEOM_LIBRE:
            return _distancia(tipo, dict(f, geom=g["geom"]), g, escala) + 0.05
        return math.inf
    if "rel" in f and "rel" in g:
        # Con posición relativa a la caja, la distancia absoluta pesa poco: así sobrevive a cambios de tamaño.
        rel = math.dist(f["rel"], g["rel"])
        escala = escala * 4
    else:
        rel = 0.0
    if tipo == "vertice":
        return rel + math.dist(f["punto"], g["punto"]) / escala
    if tipo == "arista":
        d = rel + math.dist(f["medio"], g["medio"]) / escala
        d += abs(f["largo"] - g["largo"]) / max(f["largo"], g["largo"], 1e-9) * (0.15 if rel or "rel" in f else 0.5)
        d += min(math.dist(f["extremos"][0], g["extremos"][0]) + math.dist(f["extremos"][1], g["extremos"][1]),
                 math.dist(f["extremos"][0], g["extremos"][1]) + math.dist(f["extremos"][1], g["extremos"][0])
                 ) / escala * 0.5
        if "radio" in f and "radio" in g:
            d += abs(f["radio"] - g["radio"]) / max(f["radio"], g["radio"], 1e-9) * 0.5
        return d
    d = rel + math.dist(f["centro"], g["centro"]) / escala
    d += abs(f["area"] - g["area"]) / max(f["area"], g["area"], 1e-9) * (0.15 if "rel" in f else 0.5)
    if "normal" in f and "normal" in g:
        coseno = float(np.dot(f["normal"], g["normal"]))
        if coseno < 0.5:            # una cara plana no se da vuelta: otra orientación es otra cara
            return math.inf
        d += (1 - coseno) * 2
    if "eje" in f and "eje" in g:
        d += (1 - abs(float(np.dot(f["eje"], g["eje"])))) * 2
    if "radio" in f and "radio" in g:
        d += abs(f["radio"] - g["radio"]) / max(f["radio"], g["radio"], 1e-9) * 0.5
    return d


_FIRMAS = OrderedDict()     # (id(forma), tipo, con caja) → (forma, caja, subformas, firmas); ver `_firmas`


def _firmas(forma, tipo, con_caja):
    """(caja, subformas, firmas) de un cuerpo, calculadas una sola vez: resolver 40 referencias en un cuerpo de 300
    aristas recalculaba ~12.000 firmas por paso. La entrada retiene la forma: su id no se recicla mientras está acá."""
    from .geometria import caja_envolvente
    clave = (id(forma), tipo, con_caja)
    e = _FIRMAS.get(clave)
    if e is None or e[0] is not forma:
        caja = caja_envolvente(forma)
        subs = subformas(forma, tipo)
        e = _FIRMAS[clave] = (forma, caja, subs, [firma(s, caja if con_caja else None) for s in subs])
        while len(_FIRMAS) > 16:
            _FIRMAS.popitem(last=False)
    else:
        _FIRMAS.move_to_end(clave)
    return e[1:]


def es_vieja(ref):
    """Referencia a una cara, arista o vértice sin "entorno" y que todavía no se intentó completar."""
    return (isinstance(ref, dict) and ref.get("tipo") in ("cara", "arista", "vertice")
            and isinstance(ref.get("firma"), dict) and "entorno" not in ref and "completada" not in ref)


def _al_dia(ref):
    """La referencia con lo de su "completada" en el lugar (del archivo solo se toman estos cuatro datos)."""
    c = ref.get("completada")
    if not isinstance(c, dict):
        return ref
    return {**ref, **{k: c[k] for k in ("firma", "indice", "de", "entorno", "normales", "historia") if k in c}}


def _mismo_soporte(f, g):
    """¿La firma `g` es de la misma recta, plano o eje que la guardada `f`? Una cota editada alarga la arista sobre su
    recta, corre la cara plana por su normal (igual de grande) o el cilindro por su eje; es raro que otra caiga ahí."""
    geom = f["geom"]
    if g["geom"] != geom:
        return False

    def sobre(v, direccion):
        d = np.asarray(direccion, float)
        largo = np.linalg.norm(d)
        return largo > 1e-9 and np.linalg.norm(np.cross(v, d / largo)) <= 1e-6

    def igual(clave):
        return clave in f and clave in g and np.allclose(f[clave], g[clave], rtol=1e-9, atol=1e-6)

    if geom == "punto":
        return igual("punto")
    if geom == "linea":
        d = np.subtract(*f["extremos"])
        return sobre(np.subtract(g["medio"], f["medio"]), d) and sobre(np.subtract(*g["extremos"]), d)
    if geom == "plano":
        return igual("normal") and igual("area") and sobre(np.subtract(g["centro"], f["centro"]), f["normal"])
    if geom == "cilindro":
        return igual("radio") and "eje" in f and sobre(g["eje"], f["eje"]) and sobre(
            np.subtract(g["centro"], f["centro"]), f["eje"])
    return geom == "circulo" and igual("radio") and igual("centro")


def completar(forma, ref):
    """La referencia vieja `ref` con "completada": lo que guardaría hoy una nueva de la subforma que resuelve en `forma`,
    el cuerpo tal como se abrió. Se da por segura si hoy no avisaría o si es la única subforma sobre su recta, plano o
    eje (un diseño guardado después de editarlo ya no coincide exacto). Si no, "completada" queda en None: sigue como
    vieja y no se vuelve a intentar contra un cuerpo ya editado."""
    dudas, ficha = [], _ABRIENDO.set(False)      # acá la duda cuenta aunque se esté abriendo
    try:
        with anotar_dudas(dudas):
            sub = resolver(forma, ref)
    finally:
        _ABRIENDO.reset(ficha)
    datos = None
    if sub is not None and dudas:
        _caja, subs, firmas = _firmas(forma, ref["tipo"], "rel" in ref["firma"])
        mismas = [s for s, g in zip(subs, firmas, strict=True) if _mismo_soporte(ref["firma"], g)]
        dudas = [] if len(mismas) == 1 and mismas[0].IsSame(sub) else dudas
    if sub is not None and not dudas:
        nueva = referencia(ref.get("cuerpo"), sub, forma)
        datos = {k: nueva[k] for k in ("firma", "indice", "de", "entorno", "normales") if k in nueva}
        igual = resolver(forma, {**ref, **datos})
        if igual is None or not igual.IsSame(sub):
            datos = None
    return {**ref, "completada": datos}


def _lados(arista, mapa, geom):
    """Entre qué superficies está la arista: (tipo, normal) de sus caras en el medio. En un círculo la normal va respecto
    del radio y del eje, así dos arcos del mismo círculo entre las mismas caras dan lo mismo."""
    from . import solidos_modificar as sm
    c = BRepAdaptor_Curve(arista)
    t = (c.FirstParameter() + c.LastParameter()) / 2
    lados = []
    for cara in sm._padres(mapa, arista):
        cara = TopoDS.Face(cara)
        n = sm._normal_en_arista(arista, cara, t)
        if geom == "circulo":
            radial = np.asarray(_xyz(c.Value(t))) - np.asarray(_xyz(c.Circle().Location()))
            radial = radial / (np.linalg.norm(radial) or 1.0)
            axial = float(n @ np.asarray(_xyz(c.Circle().Axis().Direction())))
            n = (float(n @ radial), abs(axial), 0.0)
        lados.append((int(BRepAdaptor_Surface(cara).GetType()), _direccion(n)))
    return tuple(sorted(lados))


def tramos(forma, ref, juntar=True):
    """B-2146: un paso de antes pudo partir la arista referida (una ranura en una arista larga). Devuelve los tramos que
    la reemplazan (misma recta o círculo, entre las mismas superficies, dentro de su largo de antes) o [] para resolver
    como siempre. Si se partió y queda afuera algún tramo (`juntar` False, o se sale del largo de antes), lo avisa."""
    ref = _al_dia(ref)
    f = ref["firma"]
    if ref["tipo"] != "arista" or f.get("geom") not in ("linea", "circulo") or type(ref.get("de")) is not int:
        return []
    _caja, subs, firmas = _firmas(forma, "arista", "rel" in f)
    # Partir una arista suma aristas; una cota editada no. Con el cuerpo girado, la misma recta puede ser de otra.
    if len(subs) <= ref["de"] or _cambios_de_historia(ref)[0]:
        return []
    medio, alcance = f["medio"], math.dist(f["extremos"][0], f["medio"]) + 1e-6
    sobre = [i for i, g in enumerate(firmas) if g["geom"] == f["geom"]      # la distancia primero: es lo barato
             and (math.dist(g["medio"], medio) <= alcance
                  or math.dist(g["medio"], medio) < math.dist(g["extremos"][0], g["medio"]) - 1e-6)
             and _mismo_soporte(f, g)]
    if len(sobre) < 2:
        return []
    with sin_dudas():
        elegida = resolver(forma, ref)
    from . import solidos_modificar as sm
    mapa = sm._ancestros(forma, TopAbs_EDGE, TopAbs_FACE)
    grupos = {}
    for i in sobre:
        grupos.setdefault(_lados(subs[i], mapa, f["geom"]), []).append(i)
    propio = next((g for g in grupos.values() if elegida is not None and any(subs[i].IsSame(elegida) for i in g)),
                  max(grupos.values(), key=lambda g: sum(firmas[i]["largo"] for i in g)))
    if len(propio) < 2:
        return []
    dentro = [i for i in propio if all(math.dist(p, medio) <= alcance for p in firmas[i]["extremos"])]
    if not juntar or len(dentro) < 2 or len(dentro) < len(propio):
        dudas = _DUDAS.get()
        if dudas is not None and not _ABRIENDO.get():
            texto = f"Revisá «{dudas[1]}»: la arista se partió y puede haber tomado un solo tramo."
            if texto not in dudas[0]:
                dudas[0].append(texto)
    return [subs[i] for i in dentro] if juntar and len(dentro) >= 2 else []


def resolver(forma, ref, umbral=0.35):
    """Subforma de `forma` que corresponde a la referencia, o None si ninguna se puede dar por buena. Con "entorno"
    manda la vecindad (`_por_entorno`); sin él, la firma sola (`_por_firma`), con aviso si es dudosa."""
    ref = _al_dia(ref)
    tipo = ref["tipo"]
    caja, subs, firmas = _firmas(forma, tipo, "rel" in ref["firma"])
    escala = max(math.dist(caja[0], caja[1]), 1e-6) if caja else 1.0
    entorno = ref.get("entorno")
    if not _entorno_valido(entorno):
        entorno = None
    movido, cortado, repartido = _cambios_de_historia(ref)
    # B-2588: la arista intacta se reconoce sin medir su parecido contra todas (225 bordes: 160 ms)
    if tipo == "arista" and entorno and not movido and umbral >= 1e-6:
        i = _identica(ref["firma"], firmas, escala)
        if i is not None and entorno[8][3] == _huella_geometria(forma):
            return subs[i]
    distancias = [_distancia(tipo, ref["firma"], g, escala) for g in firmas]
    i = de_firma = _por_firma(ref, subs, firmas, distancias, umbral)
    avisar = False      # True: avisa siempre; False: solo si la geometría la hace dudosa
    seguro = reordenado = faltan = girado = inclinado = False
    tope = 0            # hasta qué nivel coincide la vecindad más parecida
    # La geometría del cuerpo no cambió (a lo sumo el orden de sus caras) y la referida está en su lugar: es esa, sin
    # calcular el entorno ni avisar.
    if entorno and not movido and i is not None and distancias[i] <= 1e-6 and entorno[8][3] == _huella_geometria(forma):
        return subs[i]
    if entorno:
        niveles, cuerpo, medidas, normales = _entornos(forma)
        # Girado: las normales del entorno ya no dicen nada; vale la firma sola y el paso queda con aviso siempre.
        inclinado = not _mismos_angulos(ref, normales)      # cambió un ángulo (B-2471)
        girado = avisar = entorno[5] == cuerpo[2] and entorno[6] != cuerpo[3] and not inclinado
        reordenado = ref.get("de") == len(subs) and entorno[6] != cuerpo[3]
        geom = ref["firma"]["geom"]       # otra superficie o curva no compite (salvo las firmas libres viejas)
        hondo = [next((n for n in (3, 2, 1) if list(e[:n]) == entorno[:n]), 0)
                 if geom in (g["geom"], *_GEOM_LIBRE) else 0 for e, g in zip(niveles[tipo], firmas, strict=True)]
        # Quedan menos iguales que antes (o ninguna con su vecindad): la referida puede no estar.
        tope = max(hondo, default=0)
        faltan = not tope or entorno[7][tope - 1][1] > hondo.count(tope)
        # Cambió cuántas iguales hay y la vecina ya no está: las instancias se repartieron de nuevo (patrón circular
        # de 4 a 6: en el lugar de la referida cae otra).
        if tope and entorno[9] is not None and entorno[7][tope - 1][1] != hondo.count(tope):
            quedan = medidas[tipo][[n == tope for n in hondo], 3:]
            avisar = avisar or not np.isclose(quedan, entorno[9][:3], rtol=0, atol=1e-5).all(axis=1).any()
        # Idéntica y en su lugar (medida absoluta, no dentro de la caja): es esa si ninguna de su tamaño se corrió
        # (como mucho aparecieron o desaparecieron, y sin que un patrón cambiara de cantidad). Si alguna se corrió o el
        # patrón se repartió de nuevo, otra pudo caer en su lugar y sigue el camino de abajo.
        if not (movido or girado or reordenado):
            quietas = [k for k, g in enumerate(firmas)
                       if _quieta(ref, g, con_tamano=True) and _mismo_soporte(ref["firma"], g)]
            if len(quietas) == 1:
                antes, hoy = set(entorno[10]), set(_familia(medidas[tipo], quietas[0]))
                if antes == hoy or not repartido and (antes <= hoy or hoy <= antes):
                    return subs[quietas[0]]
        # Idéntica y en su lugar, sin que el cuerpo girara: es esa. El entorno desempata, no la destrona (un agujero en
        # una cara vecina le cambia la vecindad y ganaba otra que no se le parece). Entre instancias iguales a fondo
        # (un patrón) sigue mandando el número de orden: otra pudo caer en su lugar.
        if (not (movido or girado or reordenado) and i is not None and distancias[i] <= 1e-6
                and (hondo[i] < tope or entorno[7][2][1] == 1)):
            return subs[i]
        if tope and not girado:
            i, seguro, dudosa = _por_entorno(ref, firmas, distancias, i, hondo, cuerpo, movido)
            # Un patrón cambió de cantidad, hay más iguales que antes (y solo de primer nivel) y la elegida no está en la
            # posición que tenía la referida: en su lugar pudo caer otra instancia.
            avisar = avisar or dudosa or bool(repartido and tope == 1 and i != ref.get("indice")
                                              and hondo.count(1) > entorno[7][0][1])
    if i is None:
        return _convertida(ref, subs, firmas)
    if faltan and not _quieta(ref, firmas[i]):      # y la elegida no está donde estaba: es otra o se movió
        avisar = True
    if entorno and _movida(ref, medidas[tipo], firmas, i, reordenado):
        avisar = True
    en_su_posicion = ref.get("de") == len(subs) and ref.get("indice") == i
    if not entorno and ref.get("de") is not None:
        j = ref.get("indice")
        if ref["de"] != len(subs):      # referencia vieja: cambió la cantidad y la elegida no está donde estaba
            avisar = not _quieta(ref, firmas[i])
        elif type(j) is int and j != i and 0 <= j < len(subs):
            # Está exacta, pero en la posición que tenía hay ahora otra igual: otra instancia cayó donde estaba la
            # referida, o el cuerpo se giró.
            avisar = distancias[i] <= 1e-6 and _gemelas(firmas[i], firmas[j])
    # Con un corte nuevo, la elegida que no está donde estaba es dudosa si el corte pudo llevarse ese lugar.
    quitado = (cortado and not _quieta(ref, firmas[i], con_tamano=True)
               and _fuera(forma, ref["firma"][_PUNTO_REPRESENTATIVO[tipo]]))
    avisar = avisar or movido or quitado
    # Nada señala a otra: la historia dice que no hubo giro, patrón con otra cantidad ni corte que se llevara el lugar,
    # la vecindad coincide a dos niveles o más y no quedan menos iguales que antes, el número de orden apunta a la
    # elegida, la firma también (salvo que su vecindad fuera única y lo siga siendo) y ninguna otra quedó justo en el
    # lugar de la referida. Lo que cambió son medidas y avisar ahí es ruido. Sin historia no se sabe.
    dudas = _DUDAS.get()
    firme = (tope >= 2 and not (girado or movido or quitado or repartido or faltan) and bool(dudas and dudas[2])
             and i == _del_orden(entorno, hondo)
             and (i == de_firma or entorno[7][tope - 1][1] == 1 == hondo.count(tope))
             and not any(k != i and _quieta(ref, g, con_tamano=True) for k, g in enumerate(firmas)))
    # B-2471: al cambiar un ángulo, las caras de al lado miran a otro lado y la vecindad no puede coincidir. Con las
    # mismas subformas, la elegida en su posición, que además es la de la firma y sin ninguna otra ni cerca, es ella.
    otra = min((d for k, d in enumerate(distancias) if k != i), default=math.inf)
    firme = firme or (inclinado and not (movido or quitado or repartido) and bool(dudas and dudas[2])
                      and en_su_posicion and i == de_firma
                      and distancias[i] <= _CERCA_CON_OTRO_ANGULO and otra >= _VENTAJA_CON_OTRO_ANGULO * distancias[i])
    if not firme and (avisar or not (seguro or (en_su_posicion and _quieta(ref, firmas[i], con_tamano=True)))):
        _anotar_si_es_dudosa(ref, i, distancias, avisar)
    return subs[i]


def _identica(f, firmas, escala):
    """La arista que `_por_firma` daría con distancia ≤ 1e-6, midiendo solo las que tienen el punto medio ahí: las demás
    ya distan más (`_distancia` suma al menos la separación de los medios sobre 4 × `escala`). None: camino normal."""
    try:
        medio, tol = f["medio"], 4e-6 * escala
        cerca = [(_distancia("arista", f, g, escala), i) for i, g in enumerate(firmas) if math.dist(medio, g["medio"]) <= tol]
        d, i = min(cerca, default=(math.inf, None))
    except Exception:  # noqa: BLE001 — vía rápida: ante cualquier falla, la comparación completa de siempre
        return None
    return i if d <= 1e-6 else None


def _convertida(ref, subs, firmas):
    """La subforma que ocupa el mismo lugar de la topología y de la caja que la referida, pero cambió entre curva o
    superficie analítica y libre (B-2041: una escala no uniforme hace elipse del círculo y no reordena nada), o None."""
    i, f = ref.get("indice"), ref["firma"]
    if ref.get("de") != len(subs) or type(i) is not int or not 0 <= i < len(subs):
        return None
    g = firmas[i]
    if (f["geom"] in _GEOM_LIBRE) == (g["geom"] in _GEOM_LIBRE) or "rel" not in f or "rel" not in g:
        return None
    return subs[i] if math.dist(f["rel"], g["rel"]) <= 1e-3 else None


def _quieta(ref, g, con_tamano=False):
    """True si la subforma de firma `g` está donde estaba la referida (su centro) y, con `con_tamano`, mide lo mismo."""
    f, punto = ref["firma"], _PUNTO_REPRESENTATIVO[ref["tipo"]]
    if math.dist(f.get("centro", f[punto]), g.get("centro", g[punto])) > 1e-6:
        return False
    clave = "area" if ref["tipo"] == "cara" else "largo"
    return not con_tamano or abs(f.get(clave, 0.0) - g.get(clave, 0.0)) <= 1e-6


def _gemelas(f, g):
    """Dos subformas del mismo tipo, tamaño y radio."""
    return f["geom"] == g["geom"] and all(math.isclose(f.get(k, 0.0), g.get(k, 0.0), rel_tol=1e-6, abs_tol=1e-6)
                                          for k in ("area", "largo", "radio"))


def _entorno_valido(e):
    """Lo que viene de un archivo puede ser cualquier cosa: sin la forma esperada se ignora."""
    if not (isinstance(e, list) and len(e) == 11 and isinstance(e[10], list) and all(type(x) is str for x in e[10])):
        return False
    ordenes, rigidas, vecina = e[7], e[8], e[9]

    def numeros(x, n):
        return isinstance(x, list) and len(x) >= n and all(type(v) in (int, float) and abs(v) < 1e15 for v in x[:n])

    return ((vecina is None or numeros(vecina, 3)) and isinstance(ordenes, list) and len(ordenes) == 3
            and all(isinstance(o, list) and len(o) == 2 and all(type(x) is int and x >= 0 for x in o) for o in ordenes)
            and numeros(rigidas, 3) and len(rigidas) == 4)


def _del_orden(entorno, hondo):
    """Índice que señala el número de orden entre las de vecindad más parecida, o None si ya no hay tantas."""
    tope = max(hondo)
    mejores = [k for k, n in enumerate(hondo) if n == tope]
    m = entorno[7][tope - 1][0]
    return mejores[m] if m < len(mejores) else None


def _por_entorno(ref, firmas, distancias, i, hondo, cuerpo, movido):
    """(índice o None, seguro, avisar) entre las subformas cuya vecindad coincide hasta más lejos. `i` es la que daría
    la sola firma.

    Entre iguales (las instancias de un patrón, dos agujeros idénticos) manda el número de orden: mover, repetir o
    achicar las instancias no lo cambia, y el lugar sí (otra instancia cae donde estaba la referida). Si el orden y el
    lugar dicen cosas distintas, avisa. Vale el lugar, si es exacto, cuando cambió cuántas iguales hay o las caras del
    cuerpo vinieron en otro orden."""
    entorno = ref["entorno"]
    tope = max(hondo)
    mejores = [k for k, n in enumerate(hondo) if n == tope]
    cuantas = entorno[7][tope - 1][1]
    orden = _del_orden(entorno, hondo)
    falta = orden is None       # quedan menos iguales que su número de orden: puede no estar
    if len(mejores) == 1:
        k = mejores[0]
        if entorno[3] == cuerpo[0]:
            # Cambió cuál es el lado más largo: podría ser un giro, y entonces se mira si es dudosa.
            return k, entorno[4] == cuerpo[1], falta
        # La de la firma es exacta y sigue en su posición: la de la vecindad es otra. Vale la exacta, con aviso.
        intacta = (i is not None and not movido and distancias[i] <= 1e-6 and ref.get("indice") == i
                   and ref.get("de") == len(distancias))
        return (i if i == k or intacta else None), False, falta or (intacta and i != k)
    if i not in mejores:
        return None, False, False      # la firma no la encuentra entre las iguales: se perdió
    # El número de orden desempata entre gemelas (las instancias de un patrón). No vale si la de la firma se parece
    # mucho más a la referida y la que señala es de otra forma (comparten solo una vecindad pobre), o quedó lejos sin que
    # el cuerpo se girara (OpenCascade repartió las instancias en otro orden): ahí la de la firma, con aviso.
    if orden is not None and distancias[i] < 0.5 * distancias[orden]:
        if not _gemelas(firmas[i], firmas[orden]):
            return i, False, False
        if not movido and distancias[orden] > _LEJOS:
            return i, False, True
    if orden is not None:
        if i == orden:
            # La cara o arista se movió (ni en su lugar ni en su lugar dentro de la caja) y hay otras iguales: el orden
            # que da OpenCascade depende a veces de la posición, así que ni el número de orden la asegura.
            f, g = ref["firma"], firmas[i]
            quieta = _quieta(ref, g) or ("rel" in f and math.dist(f["rel"], g["rel"]) <= 0.01)
            # La firma, el número de orden y la posición entre todas señalan la misma, y hay las mismas iguales: es esa.
            entera = cuantas == len(mejores) and ref.get("de") == len(distancias) and ref.get("indice") == i
            return i, False, not (quieta or entera)
        exacta = distancias[i] <= 1e-6
        reordenado = ref.get("de") == len(distancias) and entorno[6] != cuerpo[3]
        if exacta and (cuantas != len(mejores) or reordenado):   # el que sigue en su lugar
            return i, False, True
        return orden, False, True
    otra = min(distancias[k] for k in mejores if k != i)
    clara = distancias[i] <= 1e-6 or distancias[i] < 0.5 * otra
    misma_posicion = ref.get("de") == len(distancias) and ref.get("indice") == i
    return (i if clara or misma_posicion else None), False, falta


def _por_firma(ref, subs, firmas, distancias, umbral):
    """Índice de la subforma cuya firma corresponde a la referencia, o None. Se acepta la mejor candidata si está
    dentro del umbral, o si (hasta un umbral más amplio) le saca una ventaja clara a la segunda: así una referencia sobrevive a cambios grandes de cotas sin
    confundirse cuando hay dos candidatas parecidas.

    Si ninguna pasa por geometría absoluta, la referencia recuerda su posición ("indice") y el cuerpo tiene las
    mismas subformas ("de"), vale la que ocupa esa posición (con un umbral laxo). Si no y la referencia tiene
    posición relativa a la caja ("rel"),
    se reintenta SOLO con términos invariantes a un movimiento rígido (rel, área, largo, radio):
    cubre las referencias guardadas antes de que una unión mueva el componente (drive_joint)."""
    tipo = ref["tipo"]
    orden = sorted(range(len(subs)), key=lambda i: (distancias[i], i))
    if orden and distancias[orden[0]] != math.inf:
        mejor = orden[0]
        mejor_d = distancias[mejor]
        segunda = distancias[orden[1]] if len(orden) > 1 else math.inf
        if mejor_d <= umbral:
            return mejor
        # B-252: la «ventaja clara» sola no alcanza si la topología cambió y la candidata está en otro lugar de la
        # caja: es otra cara que quedó sola (la referida desapareció), no la misma que se movió.
        f, g = ref["firma"], firmas[mejor]
        misma_topologia = ref.get("de") is None or ref["de"] == len(subs)
        cerca = "rel" not in f or "rel" not in g or math.dist(f["rel"], g["rel"]) <= 0.25
        if mejor_d <= 1.2 and mejor_d < 0.5 * segunda and (misma_topologia or cerca):
            return mejor
    if "indice" in ref and ref.get("de") == len(subs) and 0 <= ref["indice"] < len(subs):
        # La topología no cambió (mismas subformas, mismo orden): la que ocupa la misma posición ES la misma, si
        # sigue siendo del mismo tipo y no cambió de lugar o de tamaño más allá de lo razonable.
        if distancias[ref["indice"]] <= _UMBRAL_POR_POSICION:
            return ref["indice"]
    if "rel" in ref["firma"]:
        # Modo invariante al movimiento rígido: compara solo lo que un giro o traslación no cambia.
        locales = sorted((_distancia_local(tipo, ref["firma"], g), i) for i, g in enumerate(firmas))
        locales = [x for x in locales if x[0] != math.inf]
        if locales and locales[0][0] <= 0.2 and (len(locales) == 1 or locales[0][0] < 0.5 * locales[1][0]):
            return locales[0][1]
    return None


def es_dudosa(forma, ref, i):
    """Para quien no puede quedarse con «la más parecida» (las tarjetas de plugin): True si la subforma `i` que dio
    `resolver` puede no ser la referida, porque otra se parece casi igual o porque cambió la cantidad de subformas y la
    elegida ya no está en el mismo lugar (una cara plana: en el mismo plano)."""
    ref = _al_dia(ref)
    tipo, f = ref["tipo"], ref["firma"]
    caja, subs, firmas = _firmas(forma, tipo, "rel" in f)
    # Con la misma cantidad de subformas, la única igual dentro del cuerpo es esa, aunque el cuerpo se haya movido
    # entero. Si cambió la cantidad, «igual dentro del cuerpo» puede ser la de otra pieza más chica: no alcanza.
    if "rel" in f and ref.get("de") == len(subs):
        iguales = [k for k, g in enumerate(firmas) if _distancia_local(tipo, f, g) <= 1e-6]
        if iguales == [i]:
            return False
    escala = max(math.dist(caja[0], caja[1]), 1e-6) if caja else 1.0
    d = [_distancia(tipo, f, g, escala) for g in firmas]
    if any(k != i and d[i] >= 0.5 * otra for k, otra in enumerate(d) if otra != math.inf):
        return True
    if ref.get("de") in (None, len(subs)):
        return False
    g, tolerancia = firmas[i], 1e-4 * escala
    if "normal" in f and "normal" in g:
        return abs(float(np.dot(np.subtract(g["centro"], f["centro"]), f["normal"]))) > tolerancia
    clave = _PUNTO_REPRESENTATIVO[tipo]
    return math.dist(f[clave], g[clave]) > tolerancia


def _distancia_local(tipo, f, g):
    """Solo términos invariantes a un movimiento rígido (rel, área/largo, radio); math.inf si otra geom."""
    if f["geom"] != g["geom"] or ("rel" not in f or "rel" not in g):
        return math.inf
    d = math.dist(f["rel"], g["rel"])
    if tipo == "arista":
        d += abs(f["largo"] - g["largo"]) / max(f["largo"], g["largo"], 1e-9) * 0.5
    elif tipo == "cara":
        d += abs(f["area"] - g["area"]) / max(f["area"], g["area"], 1e-9) * 0.5
    if "radio" in f and "radio" in g:
        d += abs(f["radio"] - g["radio"]) / max(f["radio"], g["radio"], 1e-9) * 0.5
    return d


def resolver_varias(forma, refs, umbral=0.35):
    """Resuelve varias referencias del mismo cuerpo sin repetir subformas. Devuelve (subformas, perdidas)."""
    salida, perdidas = [], 0
    for ref in refs:
        sub = resolver(forma, ref, umbral)
        if sub is None or any(sub.IsSame(u) for u in salida):
            perdidas += 1
            continue
        salida.append(sub)
    return salida, perdidas


def punto_de_vertice(v):
    return np.array(_xyz(BRep_Tool.Pnt_s(v)))
