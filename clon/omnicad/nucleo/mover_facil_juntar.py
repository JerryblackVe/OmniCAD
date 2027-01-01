# -*- coding: utf-8 -*-
"""
«Llevar a…» de «Mover fácil»: qué se puede tocar de una pieza (esquinas, bordes, caras, redondos) y
cómo moverla para que dos de esas partes queden juntas. Sin Qt.

Una parte («rasgo») es un dict: `clase` "punto" | "linea" (borde recto o eje) | "plano" (cara), el punto `p`, la
dirección `d` (de la línea, o hacia afuera de la cara), el `texto` que se le muestra al usuario y `dibujo` para
resaltarlo (Kx3: un punto, una polilínea o triángulos).
"""
from itertools import product

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Cylinder, GeomAbs_Line, GeomAbs_Plane
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from . import consultas
from . import referencias as refs
from .mover_facil import rotacion

Z = np.array([0.0, 0, 1])


def rasgo(clase, p, d, texto, dibujo=None, redondo=False):
    p = np.asarray(p, float)
    if d is not None:
        d = np.asarray(d, float) / (np.linalg.norm(d) or 1.0)
    return {"clase": clase, "p": p, "d": d, "texto": texto, "redondo": redondo,
            "dibujo": p[None] if dibujo is None else np.asarray(dibujo, float)}


def de_vertice(p):
    return rasgo("punto", p, None, "Esta esquina")


def de_arista(arista, poli):
    """(puntos, línea o None) de una arista: el medio de un borde, el centro de un círculo y el borde mismo."""
    # sin `refs.firma_arista`: medía el largo de cada borde, que acá no se usa, y con miles se notaba
    curva = BRepAdaptor_Curve(arista)
    medio = curva.Value((curva.FirstParameter() + curva.LastParameter()) / 2).Coord()
    if curva.GetType() == GeomAbs_Line:
        return ([rasgo("punto", medio, None, "El medio de este borde")],
                rasgo("linea", medio, refs.direccion_curva(arista), "Este borde", poli))
    if curva.GetType() == GeomAbs_Circle:
        centro, eje = consultas.eje_de_curva_circular(arista)
        return ([rasgo("punto", centro, None, "El centro de este círculo")],
                rasgo("linea", centro, eje, "Este círculo", poli, redondo=True))
    return [rasgo("punto", medio, None, "El medio de este borde")], None


def es_plana(cara):
    return BRepAdaptor_Surface(cara, False).GetType() == GeomAbs_Plane


def centros_de_agujeros(caras):
    """Centros de los círculos que son borde de un agujero: un contorno interior de una cara plana."""
    centros = []
    for cara in caras:
        if not es_plana(cara):                 # sin medirle el área a cada cara
            continue
        afuera = BRepTools.OuterWire_s(cara)
        hilos = TopExp_Explorer(cara, TopAbs_WIRE)
        while hilos.More():
            hilo = TopoDS.Wire(hilos.Current())
            hilos.Next()
            if hilo.IsSame(afuera):
                continue
            aristas = TopExp_Explorer(hilo, TopAbs_EDGE)
            while aristas.More():
                arista = TopoDS.Edge(aristas.Current())
                aristas.Next()
                circulo = consultas.eje_de_curva_circular(arista)       # None si no es un círculo
                if circulo:
                    centros.append(np.asarray(circulo[0], float))
    return centros


def cilindros(forma):
    """[(punto del eje, eje, radio, es un hueco, desde, hasta)] de las caras cilíndricas, para `Pieza.poner_cilindros`."""
    r, caras = [], TopExp_Explorer(forma, TopAbs_FACE)
    while caras.More():
        cara = TopoDS.Face(caras.Current())
        caras.Next()
        superficie = BRepAdaptor_Surface(cara)
        if superficie.GetType() != GeomAbs_Cylinder:
            continue
        c = superficie.Cylinder()
        eje = c.Axis()
        _u0, _u1, v0, v1 = BRepTools.UVBounds_s(cara)
        r.append((eje.Location().Coord(), eje.Direction().Coord(), c.Radius(),
                  (cara.Orientation() == TopAbs_REVERSED) == c.Direct(), v0, v1))
    return r


def punta_redonda(rasgo_, cilindros, m):
    """(cilindro, hacia dónde sale) si lo tocado es la punta de un redondo macizo de la pieza puesta con `m`: su cara, su
    círculo o su centro. None si no."""
    for c in cilindros:
        p, u = m[:3, :3] @ c["p"] + m[:3, 3], m[:3, :3] @ c["u"]
        w = rasgo_["p"] - p
        t = float(w @ u)
        if (c["hueco"] or np.linalg.norm(w - t * u) > 1e-3
                or rasgo_["d"] is not None and abs(rasgo_["d"] @ u) < 1 - 5e-7):
            continue
        for punta, n in zip(c["t"], (-u, u), strict=True):
            if abs(t - punta) < 1e-3:
                return c, n


def por_la_pared(rasgo_, pieza, m):
    """(cilindro, [(centro de cada punta, hacia dónde sale)]) si lo tocado es la pared de un redondo macizo que da toda
    la vuelta: la cara curva o su costura. None si no. Un canto redondeado o media caña no son un perno."""
    pared = rasgo_.get("pared")
    if pared is None and not (rasgo_["clase"] == "linea" and not rasgo_["redondo"]):
        return None
    for c in pieza.cilindros:
        p, u = m[:3, :3] @ c["p"] + m[:3, 3], m[:3, :3] @ c["u"]
        if c["hueco"]:
            continue
        if pared is not None:
            w, d, r = pared["p"] - p, pared["d"], 0.0
        else:
            w, d, r = rasgo_["dibujo"] - p, rasgo_["d"], c["r"]
        if abs(d @ u) < 1 - 5e-7 or np.any(np.abs(np.linalg.norm(w - (w @ u)[..., None] * u, axis=-1) - r) > 2e-3):
            continue
        lado = pieza.v[c["v"]] - c["p"]
        e1 = _perpendicular(c["u"])
        angulos = np.sort(np.arctan2(lado @ np.cross(c["u"], e1), lado @ e1))
        if np.diff(angulos, append=angulos[0] + 2 * np.pi).max() < np.pi / 2:
            return c, [(p + u * t, u * s) for t, s in zip(c["t"], (-1, 1), strict=True)]


def agujero_tocado(rasgo_, cilindros):
    """El hueco redondo al que pertenece lo tocado (su borde, su pared o su centro), o None."""
    de_borde = rasgo_.get("agujero") or rasgo_["texto"] == "El centro del agujero"
    if not (de_borde or rasgo_["clase"] == "linea" and rasgo_["redondo"]):
        return None
    hallados = []
    for c in cilindros:
        w = rasgo_["p"] - c["p"]
        t = float(w @ c["u"])
        if not c["hueco"] or np.linalg.norm(w - t * c["u"]) > 1e-3 or not c["t"][0] - 1e-3 <= t <= c["t"][1] + 1e-3:
            continue
        if len(rasgo_["dibujo"]) > 1:             # un borde o una pared: del mismo radio que el hueco
            lado = rasgo_["dibujo"] - c["p"]
            radios = np.linalg.norm(lado - (lado @ c["u"])[:, None] * c["u"], axis=1)
            if abs(float(radios.max()) - c["r"]) > 0.01:
                continue
        hallados.append((min(abs(t - x) for x in c["t"]), len(hallados), c))
    return min(hallados)[2] if hallados else None


def al_ras(punta, salida, boca, afuera):
    """La matriz que lleva la punta (centro `punta`, que sale hacia `salida`) al centro de la boca, mirando `afuera`."""
    return _corrimiento(boca - punta) @ _entre(salida, afuera, punta)


def de_cara(cara, triangulos):
    """La cara como se la junta: plana, redonda (su eje) o, si es curva, su centro."""
    f = refs.firma_cara(cara)
    tris = np.asarray(triangulos, float).reshape(-1, 3)
    if f["geom"] == "plano":
        return rasgo("plano", f["centro"], f["normal"], "Esta cara", tris)
    if f["geom"] in ("cilindro", "cono"):
        o, d = consultas.eje_cara(cara, f["geom"])
        return rasgo("linea", o + d * float((np.asarray(f["centro"]) - o) @ d), d, "Este redondo", tris, redondo=True)
    return rasgo("punto", f["centro"], None, "El centro de esta cara", tris)


def de_caja(mn, mx):
    """(puntos, líneas, caras) de una caja: lo que se puede tocar de una malla."""
    lados = list(zip(mn, mx, strict=True))
    esquinas = np.array(list(product(*lados)), float)
    puntos = [de_vertice(p) for p in esquinas]
    lineas, caras = [], []
    for i in range(8):
        for eje in (4, 2, 1):
            if not i & eje:
                a, b = esquinas[i], esquinas[i + eje]
                puntos.append(rasgo("punto", (a + b) / 2, None, "El medio de este borde"))
                lineas.append(rasgo("linea", (a + b) / 2, b - a, "Este borde", [a, b]))
    for eje in range(3):
        for lado, signo in ((0, -1), (1, 1)):
            c = esquinas[[((i >> (2 - eje)) & 1) == lado for i in range(8)]]
            n = np.zeros(3)
            n[eje] = signo
            caras.append(rasgo("plano", c.mean(0), n, "Esta cara", c[[0, 1, 3, 0, 3, 2]]))
            puntos.append(rasgo("punto", c.mean(0), n, "El centro de esta cara") | {"cara": caras[-1]["dibujo"]})
    return puntos, lineas, caras


# ---------------------------------------------------------------- juntar

def _giro(punto, eje, grados):
    m = np.identity(4)
    m[:3, :3] = rotacion(eje, grados)
    m[:3, 3] = punto - m[:3, :3] @ punto
    return m


def _corrimiento(v):
    m = np.identity(4)
    m[:3, 3] = v
    return m


def _perpendicular(u):
    """Un eje a 90° de `u`: el vertical si se puede (dar media vuelta sobre la cama no pone la pieza patas arriba)."""
    for e in (Z, np.array([1.0, 0, 0])):
        p = e - u * float(e @ u)
        if np.linalg.norm(p) > 0.5:
            return p / np.linalg.norm(p)
    return np.array([0.0, 1, 0])


def _entre(a, b, sobre):
    """El giro más corto que lleva la dirección `a` a la `b`, hecho alrededor del punto `sobre`."""
    eje = np.cross(a, b)
    largo = float(np.linalg.norm(eje))
    if largo < 1e-9:
        return np.identity(4) if a @ b > 0 else _giro(sobre, _perpendicular(a), 180)
    return _giro(sobre, eje / largo, np.degrees(np.arctan2(largo, a @ b)))


NO_SE_PUEDE = {("plano", "linea"): "Una cara no va contra un borde: tocá otra cara, un punto o la cama"}


def como_destino(b):
    """El centro de una cara como destino es la cara, y además se centra en él."""
    if b["clase"] != "punto" or b["d"] is None:
        return b
    return b | {"clase": "plano", "toque": b["p"], "centrar": True, "dibujo": b.get("cara", b["dibujo"])}


def juntar(a, b):
    """Formas de llevar el rasgo `a` (de la pieza que se mueve) sobre `b` (el destino), de la preferida a la menos:
    (matrices 4×4 sobre lo que se ve ahora, eje de la unión). La unión queda donde va a parar `a["p"]`. Las siguientes
    giran sobre la unión, por si la
    primera queda metida en algo. Cara con cara se arrima derecho (sin centrar, que hundiría la pieza) y, si así no
    llegan a tocarse, va al centro de la cara. Esquina o medio de borde contra otro igual solo se traslada: no gira.
    Lanza ValueError con el motivo si esas dos partes no se juntan."""
    b = como_destino(b)
    ca, cb, pa, pb = a["clase"], b["clase"], a["p"], b["p"]
    if (ca, cb) in NO_SE_PUEDE:
        raise ValueError(NO_SE_PUEDE[ca, cb])
    eje = b["d"] if cb != "punto" else a["d"] if ca != "punto" else Z
    primeras = [np.identity(4)]
    if cb == "plano" and (ca == "plano" or ca == "punto" and a["d"] is not None):    # el centro de una cara es esa cara
        primeras = [_entre(a["d"], -eje, pa)]
    elif ca == "linea" and cb == "linea":
        s = 1.0 if a["d"] @ eje >= 0 else -1.0
        primeras = [_entre(a["d"], s * eje, pa), _entre(a["d"], -s * eje, pa)]
    elif ca == "linea" and cb == "plano":
        acostada = a["d"] - eje * float(a["d"] @ eje)
        if np.linalg.norm(acostada) < 1e-6:
            acostada = _perpendicular(eje)
        primeras = [_entre(a["d"], acostada / np.linalg.norm(acostada), pa)]
    falta = pb - pa                                   # el giro deja fijo el punto de `a`
    if cb == "plano":                                 # una parte suelta va adonde se tocó; cara con cara se arrima
        if ca == "plano":
            traslados = [falta] if b.get("centrar") else [eje * float(falta @ eje), falta]
        else:
            traslados = [b["toque"] - pa if "toque" in b else eje * float(falta @ eje)]
    elif cb == "linea":
        traslados = [falta - eje * float(falta @ eje)]
        if ca == "linea":          # los medios juntos; si ahí no entra (un perno en su agujero), sin correrlo a lo largo
            traslados.insert(0, falta)
    elif ca == "plano":
        eje = a["d"]
        traslados = [eje * float(falta @ eje)]
    elif ca == "linea":
        traslados = [falta - eje * float(falta @ eje)]
    else:
        traslados = [falta]
    sueltos = ("Esta esquina", "El medio de este borde")
    if ca == cb == "punto" and a["texto"] in sueltos and b["texto"] in sueltos:
        return [_corrimiento(falta)], eje
    matrices = []
    for vuelta in (0, 180, 90, 270):
        for primera in primeras:
            for t in traslados:
                m = _corrimiento(t) @ primera
                matrices.append(_giro(pa + t, eje, vuelta) @ m)
    if ca == cb == "punto":                # parada no entra (quedaría bajo la cama o metida): se prueba dada vuelta
        matrices += [_giro(pb, lado, 180) @ m for lado in ((1, 0, 0), (0, 1, 0)) for m in matrices[:4]]
    return matrices, eje


def dar_vuelta(union, clase, vertices):
    """Media vuelta sobre la unión: `union` = (punto, eje). Si era contra una cara, después se vuelve a apoyar del
    mismo lado (no atraviesa). `vertices`: los de la pieza como está ahora."""
    p, u = union
    m = _giro(p, _perpendicular(u), 180)
    if clase == "plano":
        v = vertices @ m[:3, :3].T + m[:3, 3]
        m = _corrimiento(u * float(p @ u - (v @ u).min())) @ m
    return m


def lugares(eje, propios, obstaculos, cara, tope=150):
    """Corrimientos sobre el plano de normal `eje` para buscarle lugar libre a una pieza de vértices `propios`, del más
    corto al más largo: pegada a cada `obstaculo` (sus vértices), al borde de la `cara` (sus vértices, o None si es la
    cama) y en una grilla sobre ella. El centro de la pieza no sale de la cara."""
    u = _perpendicular(eje)
    base = np.array([u, np.cross(eje, u)])
    mio = propios @ base.T
    mn, mx = mio.min(0), mio.max(0)
    centro = (mn + mx) / 2
    opciones = [{0.0} for _ in range(2)]
    cajas = [(q.min(0), q.max(0)) for q in (o @ base.T for o in obstaculos)]
    for omn, omx in cajas:
        for k in range(2):
            opciones[k] |= {float(omn[k] - mx[k]), float(omx[k] - mn[k])}
    lo, hi = np.full(2, -np.inf), np.full(2, np.inf)
    if cara is not None:
        en_cara = cara @ base.T
        lo, hi = en_cara.min(0), en_cara.max(0)
        for k in range(2):
            opciones[k] |= {float(lo[k] - mn[k]), float(hi[k] - mx[k]),
                            *(np.linspace(lo[k], hi[k], 7) - centro[k]).tolist()}
    ejes = [[x for x in opciones[k] if lo[k] - 1e-6 <= centro[k] + x <= hi[k] + 1e-6] for k in range(2)]
    pares = sorted(product(*ejes), key=lambda p: p[0] ** 2 + p[1] ** 2)[:tope]
    return [np.array(p) @ base for p in pares if p != (0.0, 0.0)]
