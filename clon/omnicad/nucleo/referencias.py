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
"""
import math
from collections import OrderedDict

import numpy as np


def _iniciar_opencascade():
    global BRepAdaptor_Curve, BRepAdaptor_Surface, BRepGProp, BRep_Tool, GProp_GProps
    global GeomAbs_BSplineCurve, GeomAbs_BSplineSurface, GeomAbs_Circle, GeomAbs_Cone, GeomAbs_Cylinder
    global GeomAbs_Ellipse, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
    global IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher, TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
    global TopAbs_VERTEX, TopExp, TopoDS, _CURVAS, _SUPERFICIES, _TIPOS_TOPO
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import (GeomAbs_BSplineCurve, GeomAbs_BSplineSurface, GeomAbs_Circle, GeomAbs_Cone,
                             GeomAbs_Cylinder, GeomAbs_Ellipse, GeomAbs_Line, GeomAbs_Plane, GeomAbs_Sphere,
                             GeomAbs_Torus)
    from OCP.GProp import GProp_GProps
    from OCP.OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_VERTEX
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


def referencia(cuerpo_id, sub, forma=None, caja=None, mapa=None):
    """Referencia serializable a una subforma de un cuerpo (con `forma` o su `caja`, la firma lleva la
    posición relativa a la caja envolvente). Con `forma` guarda además la POSICIÓN de la subforma entre las del
    cuerpo ("indice" y cuántas había, "de"): cambiar una cota no reordena la topología, y esa posición reconoce la
    misma cara o arista cuando la firma geométrica ya no alcanza (T-03 de la prueba de tortura). Quien arma muchas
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
    return ref


# ---------------------------------------------------------------- búsqueda
_GEOM_LIBRE = ("bspline", "otra")
_UMBRAL_POR_POSICION = 1.0      # distancia máxima para aceptar la subforma que ocupa la misma posición (ver `resolver`)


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


def resolver(forma, ref, umbral=0.35):
    """Subforma de `forma` que corresponde a la referencia, o None si ninguna se parece lo bastante.
    Se acepta la mejor candidata si está dentro del umbral, o si (hasta un umbral más amplio) le saca
    una ventaja clara a la segunda: así una referencia sobrevive a cambios grandes de cotas sin
    confundirse cuando hay dos candidatas parecidas.

    Si ninguna pasa por geometría absoluta, la referencia recuerda su posición ("indice") y el cuerpo tiene las
    mismas subformas ("de"), vale la que ocupa esa posición (con un umbral laxo). Si no y la referencia tiene
    posición relativa a la caja ("rel"),
    se reintenta SOLO con términos invariantes a un movimiento rígido (rel, área, largo, radio):
    cubre las referencias guardadas antes de que una unión mueva el componente (drive_joint)."""
    tipo = ref["tipo"]
    con_rel = "rel" in ref["firma"]
    caja, subs, firmas = _firmas(forma, tipo, con_rel)
    escala = max(math.dist(caja[0], caja[1]), 1e-6) if caja else 1.0
    distancias = sorted(((_distancia(tipo, ref["firma"], firmas[i], escala), i, sub) for i, sub in enumerate(subs)),
                        key=lambda x: (x[0], x[1]))
    if distancias and distancias[0][0] != math.inf:
        mejor_d, _, mejor = distancias[0]
        segunda = distancias[1][0] if len(distancias) > 1 else math.inf
        if mejor_d <= umbral:
            return mejor
        # B-252: la «ventaja clara» sola no alcanza si la topología cambió y la candidata está en otro lugar de la
        # caja: es otra cara que quedó sola (la referida desapareció), no la misma que se movió.
        f, g = ref["firma"], firmas[distancias[0][1]]
        misma_topologia = ref.get("de") is None or ref["de"] == len(subs)
        cerca = "rel" not in f or "rel" not in g or math.dist(f["rel"], g["rel"]) <= 0.25
        if mejor_d <= 1.2 and mejor_d < 0.5 * segunda and (misma_topologia or cerca):
            return mejor
    if "indice" in ref and ref.get("de") == len(subs) and 0 <= ref["indice"] < len(subs):
        # La topología no cambió (mismas subformas, mismo orden): la que ocupa la misma posición ES la misma, si
        # sigue siendo del mismo tipo y no cambió de lugar o de tamaño más allá de lo razonable.
        candidata = subs[ref["indice"]]
        if _distancia(tipo, ref["firma"], firmas[ref["indice"]], escala) <= _UMBRAL_POR_POSICION:
            return candidata
    if con_rel:
        # Modo invariante al movimiento rígido: compara solo lo que un giro o traslación no cambia.
        locales = sorted(((_distancia_local(tipo, ref["firma"], firmas[i]), i, sub) for i, sub in enumerate(subs)),
                         key=lambda x: (x[0], x[1]))
        locales = [x for x in locales if x[0] != math.inf]
        if locales and locales[0][0] <= 0.2 and (len(locales) == 1 or locales[0][0] < 0.5 * locales[1][0]):
            return locales[0][2]
    return None


def es_dudosa(forma, ref, i):
    """Para quien no puede quedarse con «la más parecida» (las tarjetas de plugin): True si la subforma `i` que dio
    `resolver` puede no ser la referida, porque otra se parece casi igual o porque cambió la cantidad de subformas y la
    elegida ya no está en el mismo lugar (una cara plana: en el mismo plano)."""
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
