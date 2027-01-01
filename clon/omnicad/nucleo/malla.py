# -*- coding: utf-8 -*-
"""
Espacio MALLA (pestaña Mesh de Fusion): cuerpos de malla triangular y sus herramientas.

Una `Malla` son triángulos indexados: vértices Nx3 (mm), caras Mx3 (sentido antihorario visto desde
afuera, así la normal apunta hacia afuera) y un grupo por cara (los Face Groups de Fusion).
Todas las funciones son puras: devuelven una malla nueva y no tocan la de entrada.

El cálculo es numpy/scipy. `manifold3d` (opcional, Apache-2.0) hace las booleanas de Combinar; sin él
se usa el kernel B-rep (más lento). La conversión a sólido usa OpenCascade.
"""
import base64
import heapq
import itertools
import math
import re
import struct
import unicodedata
import warnings
import xml.etree.ElementTree as ET
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np
from .. import nativo


def _iniciar_opencascade():
    global BRepBuilderAPI_Copy, BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace
    global BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire, BRepLib, BRep_Builder
    global ShapeUpgrade_UnifySameDomain, TopoDS_Shell, gp_Dir, gp_Pln, gp_Pnt
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_Copy, BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
                                    BRepBuilderAPI_MakeSolid, BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire)
    from OCP.BRepLib import BRepLib
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.TopoDS import TopoDS_Shell
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt


_iniciar_opencascade()

from . import geometria as geo

# scipy se importa adentro de cada función que lo usa (perezoso): cuesta ~0,4 s y la app lo importaba al arrancar
# (vía `io_archivos.abrir_externo`) aunque no se abra ninguna malla.

try:
    import manifold3d as _manifold
except ImportError:  # opcional: sin él, Combinar usa el kernel B-rep
    _manifold = None

UNIDADES = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "pulgadas": 25.4, "pies": 304.8}
_UNIDADES_3MF = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "meter": 1000.0,
                 "inch": 25.4, "foot": 304.8}
_NOMBRE_3MF = {"mm": "millimeter", "cm": "centimeter", "m": "meter", "pulgadas": "inch", "pies": "foot"}


def _factor(unidades):
    if unidades not in UNIDADES:
        raise geo.ErrorGeometria(f"Unidad desconocida: {unidades!r} (usá {', '.join(UNIDADES)}).")
    return UNIDADES[unidades]


class AvisoMalla(RuntimeWarning):
    """Aviso de una operación de malla que no falla pero conviene revisar; el timeline lo muestra en el paso."""


# Cambio de volumen (relativo) desde el que Remallar y Suavizar avisan: una pieza cerrada no debería cambiar tanto.
AVISO_VOLUMEN = 0.01


def _avisar_volumen(antes, despues, texto):
    """AvisoMalla si las dos mallas son cerradas y el volumen cambió más de AVISO_VOLUMEN. `texto` lleva {cambio}
    (p. ej. «+10,9 %»)."""
    if not (antes.es_cerrada() and despues.es_cerrada()) or not antes.volumen():
        return
    cambio = despues.volumen() / antes.volumen() - 1
    if abs(cambio) > AVISO_VOLUMEN:
        warnings.warn(texto.format(cambio=f"{100 * cambio:+.1f} %".replace(".", ",")), AvisoMalla, stacklevel=3)


# ---------------------------------------------------------------- modelo
class Malla:
    """Cuerpo de malla (Mesh Body): vértices Nx3 en mm, caras Mx3 y un grupo de caras por cara."""

    def __init__(self, vertices, caras, grupos=None):
        v = np.array(vertices, dtype=np.float64).reshape(-1, 3)
        c = np.array(caras, dtype=np.int64).reshape(-1, 3)
        g = np.zeros(len(c), np.int64) if grupos is None else np.array(grupos, dtype=np.int64).reshape(-1)
        if len(g) != len(c):
            raise geo.ErrorGeometria("Tiene que haber un grupo por cara.")
        if len(c) and (c.min() < 0 or c.max() >= len(v)):
            raise geo.ErrorGeometria("Hay caras con vértices inexistentes.")
        if not np.isfinite(v).all():
            raise geo.ErrorGeometria("La malla tiene coordenadas no finitas.")
        self.vertices, self.caras, self.grupos = v, c, g

    @classmethod
    def desde_triangulos(cls, triangulos, grupos=None):
        """Malla indexada a partir de triángulos sueltos (Mx3x3): une los vértices idénticos."""
        t = np.asarray(triangulos, dtype=np.float64).reshape(-1, 3, 3)
        if not len(t):
            return cls(np.zeros((0, 3)), np.zeros((0, 3), np.int64))
        p = np.ascontiguousarray(t.reshape(-1, 3))
        try:
            unicos, indices = nativo.disponible().unir_vertices(p)      # P-239: Rust, 0,1 s con 6 M de vértices
            unicos = unicos.reshape(-1, 3)
        except (AttributeError, ValueError):     # sin el módulo Rust (None) o uno viejo sin la función: numpy
            unicos, indices = _unir_vertices(p)
        return cls(unicos, indices.reshape(-1, 3), grupos)

    def __repr__(self):
        return f"Malla({len(self.vertices)} vértices, {len(self.caras)} caras, {len(np.unique(self.grupos))} grupos)"

    def copia(self):
        return Malla(self.vertices, self.caras, self.grupos)

    def triangulos(self):
        return self.vertices[self.caras]

    def normales_caras(self, unitarias=True):
        t = self.triangulos()
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        if unitarias:
            largo = np.linalg.norm(n, axis=1, keepdims=True)
            largo[largo == 0] = 1.0
            n = n / largo
        return n

    def areas_caras(self):
        return 0.5 * np.linalg.norm(self.normales_caras(False), axis=1)

    def area(self):
        return float(self.areas_caras().sum())

    def volumen(self):
        """Volumen encerrado, con signo (negativo si las normales apuntan hacia adentro)."""
        if not len(self.caras):
            return 0.0
        t = self.triangulos() - self.vertices.mean(axis=0)
        return float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6.0)

    def caja(self):
        """((xmin, ymin, zmin), (xmax, ymax, zmax)) de los vértices usados; None si está vacía."""
        if not len(self.caras):
            return None
        usados = self.vertices[np.unique(self.caras)]
        return tuple(tuple(map(float, x)) for x in caja_columnas(usados))

    def es_cerrada(self):
        """Estanca y orientada (Mesh Is Closed + Mesh Is Oriented de Fusion): cada arista la comparten
        exactamente dos caras que la recorren en sentidos opuestos, sin caras degeneradas."""
        c = self.caras
        if not len(c) or np.any((c[:, 0] == c[:, 1]) | (c[:, 1] == c[:, 2]) | (c[:, 0] == c[:, 2])):
            return False
        n = len(self.vertices)
        he = _medias_aristas(c)
        directa = np.sort(he[:, 0] * n + he[:, 1])
        if np.any(directa[1:] == directa[:-1]):
            return False
        # Sin repetidas, «cada media arista tiene su opuesta» equivale a que las opuestas sean el mismo conjunto
        # (dos ordenamientos; np.isin costaba 0,75 s con 327 k triángulos).
        return bool(np.array_equal(directa, np.sort(he[:, 1] * n + he[:, 0])))

    def a_dict(self):
        """Forma serializable a JSON (arrays comprimidos en base64) para la receta del proyecto."""
        # P-239: los tres arrays a la vez (zlib suelta el GIL): 0,76 s → 0,4 s con 2 M de caras
        with ThreadPoolExecutor(3) as hilos:
            v, c, g = hilos.map(_a_b64, (self.vertices.astype("<f8"), self.caras.astype("<i4"), self.grupos.astype("<i4")))
        return {"formato": "omnicad.malla/1", "n_vertices": len(self.vertices), "n_caras": len(self.caras),
                "vertices": v, "caras": c, "grupos": g}

    @classmethod
    def desde_dict(cls, datos):
        if datos.get("formato") not in ("omnicad.malla/1", "fusionclone.malla/1"):   # fusionclone: nombre anterior
            raise geo.ErrorGeometria("El dato guardado no es una malla de OmniCAD.")
        v = np.frombuffer(_de_b64(datos["vertices"]), "<f8").reshape(-1, 3)
        c = np.frombuffer(_de_b64(datos["caras"]), "<i4").reshape(-1, 3)
        g = np.frombuffer(_de_b64(datos["grupos"]), "<i4")
        if len(v) != datos["n_vertices"] or len(c) != datos["n_caras"]:
            raise geo.ErrorGeometria("La malla guardada está incompleta o dañada.")
        return cls(v, c, g)


def _unir_vertices(p):
    """Referencia numpy de `_rs.unir_vertices`: (vértices distintos de `p` (N×3) en orden de primera aparición, índice de
    cada fila en ellos). P-239: lexsort (estable) en vez de np.unique(axis=0), 4,8 s → 1,9 s con 6 M de filas."""
    o = np.lexsort((p[:, 2], p[:, 1], p[:, 0]))
    s = p[o]
    nuevo = np.ones(len(p), bool)
    np.any(s[1:] != s[:-1], axis=1, out=nuevo[1:])
    primero = o[nuevo]                       # el primero de cada tramo igual es su primera aparición
    orden = np.argsort(primero)
    rango = np.empty_like(orden)
    rango[orden] = np.arange(len(orden))
    inv = np.empty(len(p), np.int64)
    inv[o] = np.cumsum(nuevo) - 1
    return p[primero[orden]], rango[inv]


def _a_b64(arr):
    # P-239: nivel 1, no 6: 0,7 s en vez de 3,8 s con 2 M de caras, y el archivo solo crece un 1 %
    return base64.b64encode(zlib.compress(np.ascontiguousarray(arr).tobytes(), 1)).decode("ascii")


def _de_b64(texto):
    return zlib.decompress(base64.b64decode(texto))


def analizar(m):
    """Análisis rápido de Reparar [MESH-REPAIR]: si la malla es cerrada, orientada y de volumen positivo,
    y cuántos problemas tiene (aristas de borde, aristas no-manifold, caras degeneradas)."""
    c = m.caras
    topo = _Topo(c, len(m.vertices))
    _, _, mismo, _ = topo.pares()
    diag = _diagonal(m.vertices)
    degenerados = int(np.count_nonzero((c[:, 0] == c[:, 1]) | (c[:, 1] == c[:, 2]) | (c[:, 0] == c[:, 2])
                                       | (m.areas_caras() <= (1e-9 * diag) ** 2)))
    vol = m.volumen()
    return {"vertices": len(m.vertices), "caras": len(c), "grupos": int(len(np.unique(m.grupos))),
            "cerrada": m.es_cerrada(), "orientada": not bool(mismo.any()), "volumen_positivo": vol > 0,
            "aristas_borde": int(np.count_nonzero(topo.cuenta == 1)),
            "aristas_no_manifold": int(np.count_nonzero(topo.cuenta > 2)),
            "degenerados": degenerados, "cascaras": int(_cascaras(c, len(m.vertices))[0].max() + 1) if len(c) else 0,
            "volumen": vol, "area": m.area()}


def caja_columnas(v):
    """(mínimos, máximos) por columna de un arreglo (N, k) no vacío. P-239/P-254: `v.min(0)` sobre una malla (N, 3)
    recorre fila por fila y tarda ~15 veces más (6 M de vértices float32: 0,41 s contra 0,02 s)."""
    return (np.array([v[:, i].min() for i in range(v.shape[1])]),
            np.array([v[:, i].max() for i in range(v.shape[1])]))


# ---------------------------------------------------------------- topología
def _diagonal(v):
    if not len(v):
        return 0.0
    mn, mx = caja_columnas(v)
    return float(np.linalg.norm(mx - mn))


def _medias_aristas(caras):
    """Medias aristas (3M x 2): la cara k aporta las filas 3k..3k+2 = (v0,v1), (v1,v2), (v2,v0)."""
    return caras[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)


class _Topo:
    """Medias aristas, aristas sin orientar y vecindad de caras."""

    def __init__(self, caras, n_vertices):
        n = max(int(n_vertices), 1)
        self.he = _medias_aristas(caras)
        lo, hi = np.minimum(self.he[:, 0], self.he[:, 1]), np.maximum(self.he[:, 0], self.he[:, 1])
        unicas, inv, self.cuenta = np.unique(lo * n + hi, return_inverse=True, return_counts=True)
        self.inv = inv.reshape(-1)
        self.aristas = np.stack([unicas // n, unicas % n], axis=1)
        orden = np.argsort(self.inv, kind="stable")
        io = self.inv[orden]
        seguidos = io[1:] == io[:-1]
        self.h1, self.h2 = orden[:-1][seguidos], orden[1:][seguidos]   # medias aristas de la misma arista

    def pares(self, solo_manifold=True):
        """(cara1, cara2, mismo_sentido, id de arista) de las caras vecinas por una arista."""
        h1, h2 = self.h1, self.h2
        if solo_manifold:
            ok = self.cuenta[self.inv[h1]] == 2
            h1, h2 = h1[ok], h2[ok]
        return h1 // 3, h2 // 3, self.he[h1, 0] == self.he[h2, 0], self.inv[h1]

    def libres(self):
        """Medias aristas de borde (su arista la usa una sola cara)."""
        return self.he[self.cuenta[self.inv] == 1]


def _reetiquetar(etiquetas):
    """Etiquetas 0..k-1 en orden de primera aparición."""
    etiquetas = np.asarray(etiquetas)
    if not len(etiquetas):
        return etiquetas.astype(np.int64)
    _, primero, inv = np.unique(etiquetas, return_index=True, return_inverse=True)
    rango = np.argsort(np.argsort(primero))
    return rango[inv.reshape(-1)].astype(np.int64)


def _cascaras(c, n_vertices):
    """Cáscara (componente conexa por aristas) de cada cara y si cada cáscara es cerrada."""
    M = len(c)
    if not M:
        return np.zeros(0, np.int64), np.zeros(0, bool)
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    topo = _Topo(c, n_vertices)
    grafo = coo_matrix((np.ones(len(topo.h1)), (topo.h1 // 3, topo.h2 // 3)), shape=(M, M))
    etiqueta = _reetiquetar(connected_components(grafo, directed=False)[1])
    cerrada = np.ones(etiqueta.max() + 1, bool)
    cerrada[etiqueta[np.flatnonzero(topo.cuenta[topo.inv] != 2) // 3]] = False
    return etiqueta, cerrada


def _compactar(v, c, g):
    """Malla sin los vértices que no usa ninguna cara (conserva el orden)."""
    c = np.asarray(c, np.int64).reshape(-1, 3)
    usados = np.zeros(len(v), bool)
    usados[c.ravel()] = True
    nuevo = np.cumsum(usados) - 1
    return Malla(v[usados], nuevo[c], g)


def _invertir(c, mascara):
    c = c.copy()
    c[mascara] = c[mascara][:, [0, 2, 1]]
    return c


def _numero_de_giro(p, tris):
    """Número de giro de un punto respecto de triángulos cerrados (suma de ángulos sólidos / 4π)."""
    a, b, c = tris[:, 0] - p, tris[:, 1] - p, tris[:, 2] - p
    la, lb, lc = (np.linalg.norm(x, axis=1) for x in (a, b, c))
    num = np.einsum("ij,ij->i", a, np.cross(b, c))
    den = la * lb * lc + np.einsum("ij,ij->i", a, b) * lc + np.einsum("ij,ij->i", b, c) * la \
        + np.einsum("ij,ij->i", c, a) * lb
    return float(np.arctan2(num, den).sum() / (2 * np.pi))


def _anidamiento(v, c, etiqueta, cerrada):
    """Profundidad de cada cáscara cerrada (cuántas otras la contienen) y su contenedora inmediata."""
    k = len(cerrada)
    prof, padre = np.zeros(k, np.int64), np.full(k, -1)
    cerradas = np.flatnonzero(cerrada)
    if len(cerradas) < 2:
        return prof, padre
    tris = v[c]
    orden = np.argsort(etiqueta, kind="stable")
    cortes = np.searchsorted(etiqueta[orden], np.arange(k + 1))
    caras_de = [orden[cortes[i]:cortes[i + 1]] for i in range(k)]
    bmin, bmax = np.full((k, 3), np.inf), np.full((k, 3), -np.inf)
    np.minimum.at(bmin, etiqueta, tris.min(1))
    np.maximum.at(bmax, etiqueta, tris.max(1))
    t = tris - v.mean(0)
    vol = np.abs(np.bincount(etiqueta, np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])), k))
    tol = 1e-9 * (_diagonal(v) or 1.0)
    for i in cerradas:
        p = tris[caras_de[i][0]].mean(0)
        dentro = (np.all(bmin[cerradas] <= bmin[i] + tol, 1) & np.all(bmax[cerradas] >= bmax[i] - tol, 1)
                  & (cerradas != i))
        contenedoras = [j for j in cerradas[dentro] if abs(_numero_de_giro(p, tris[caras_de[j]])) > 0.5]
        prof[i] = len(contenedoras)
        if contenedoras:
            padre[i] = min(contenedoras, key=lambda j: vol[j])
    return prof, padre


def _orientar_consistente(c, n_vertices):
    """Da vuelta las caras necesarias para que las vecinas recorran cada arista en sentidos opuestos."""
    M = len(c)
    if not M:
        return c
    from scipy.sparse import coo_matrix, csr_matrix
    from scipy.sparse.csgraph import breadth_first_order, connected_components
    f1, f2, mismo, _ = _Topo(c, n_vertices).pares()
    clave = np.minimum(f1, f2) * M + np.maximum(f1, f2)
    _, unicos = np.unique(clave, return_index=True)
    f1, f2, mismo = f1[unicos], f2[unicos], mismo[unicos]
    _, comp = connected_components(coo_matrix((np.ones(len(f1)), (f1, f2)), shape=(M, M)), directed=False)
    raices = np.unique(comp, return_index=True)[1]
    filas = np.r_[f1, f2, np.full(len(raices), M)]
    cols = np.r_[f2, f1, raices]
    datos = np.r_[mismo, mismo, np.zeros(len(raices), bool)].astype(np.int8) + 1
    grafo = csr_matrix((datos, (filas, cols)), shape=(M + 1, M + 1))
    orden, pred = breadth_first_order(grafo, M, directed=True, return_predecessors=True)
    nodos = orden[1:]
    rel = (np.asarray(grafo[nodos, pred[nodos]]).ravel() == 2).tolist()
    girar = [False] * (M + 1)
    for i, p, r in zip(nodos.tolist(), pred[nodos].tolist(), rel, strict=True):
        girar[i] = girar[p] ^ r
    return _invertir(c, np.array(girar[:M], bool))


def _orientar_hacia_afuera(v, c):
    """Invierte las cáscaras cerradas con el signo de volumen equivocado: positivo las exteriores,
    negativo las que están dentro de otra (los huecos de un cuerpo vaciado)."""
    if not len(c):
        return c
    etiqueta, cerrada = _cascaras(c, len(v))
    prof, _ = _anidamiento(v, c, etiqueta, cerrada)
    t = v[c] - v.mean(0)
    vol = np.bincount(etiqueta, np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])), len(cerrada))
    deseado = np.where(prof % 2 == 0, 1.0, -1.0)
    return _invertir(c, (cerrada & (vol * deseado < 0))[etiqueta])


# ---------------------------------------------------------------- triangulación de polígonos (tapas y agujeros)
def _cruz(o, a, b):
    return (a[..., 0] - o[..., 0]) * (b[..., 1] - o[..., 1]) - (a[..., 1] - o[..., 1]) * (b[..., 0] - o[..., 0])


def _area_2d(P):
    Q = np.roll(P, -1, axis=0)
    return 0.5 * float(np.sum(P[:, 0] * Q[:, 1] - Q[:, 0] * P[:, 1]))


def _punto_en_poligono(p, P):
    X, Y = P[:, 0], P[:, 1]
    X2, Y2 = np.roll(X, -1), np.roll(Y, -1)
    with np.errstate(divide="ignore", invalid="ignore"):
        cruza = ((Y > p[1]) != (Y2 > p[1])) & (p[0] < (X2 - X) * (p[1] - Y) / (Y2 - Y) + X)
    return bool(np.count_nonzero(cruza) % 2)


def _localmente_adentro(xy, pol, j, q):
    """¿La dirección hacia q sale de pol[j] hacia el interior del polígono (antihorario)?"""
    a, p, b = xy[pol[j - 1]], xy[pol[j]], xy[pol[(j + 1) % len(pol)]]
    if _cruz(a, p, b) >= 0:
        return _cruz(p, b, q) >= 0 and _cruz(p, q, a) >= 0
    return _cruz(p, b, q) >= 0 or _cruz(p, q, a) >= 0


def _anillos(xy, anillos):
    """Extremos (E0, E1) de las aristas de varios anillos cerrados."""
    e0 = [xy[a] for a in anillos]
    e1 = [xy[np.roll(a, -1)] for a in anillos]
    return np.concatenate(e0), np.concatenate(e1)


def _puentear(xy, exterior, agujeros):
    """Une los agujeros (horarios) al exterior (antihorario) con puentes de ida y vuelta (como earcut)."""
    pol = list(exterior)
    agujeros = sorted(agujeros, key=lambda a: -xy[a, 0].max())
    for n_ag, ag in enumerate(agujeros):
        k = int(np.argmax(xy[ag, 0]))
        h, hp = ag[k], xy[ag[k]]
        E0, E1 = _anillos(xy, [np.array(pol)] + [np.array(a) for a in agujeros[n_ag:]])
        P = xy[pol]
        elegido = None
        for j in np.argsort(np.linalg.norm(P - hp, axis=1))[:64].tolist():
            p = P[j]
            if not _localmente_adentro(xy, pol, j, hp):
                continue
            o1, o2 = _cruz(p, hp, E0), _cruz(p, hp, E1)
            o3, o4 = _cruz(E0, E1, p), _cruz(E0, E1, hp)
            if np.any((o1 * o2 < 0) & (o3 * o4 < 0)):
                continue
            elegido = j
            break
        if elegido is None:
            elegido = int(np.argmin(np.linalg.norm(P - hp, axis=1)))
        ciclo = list(ag[k:]) + list(ag[:k]) + [h]
        pol = pol[:elegido + 1] + ciclo + [pol[elegido]] + pol[elegido + 1:]
    return pol


def _orejas(xy, pol):
    """Triangulación por recorte de orejas de un polígono antihorario (admite puentes repetidos). FL-8: lista enlazada
    (al cortar una oreja se recalculan solo sus dos vecinos) y los vértices cóncavos en una grilla, para probar cada
    oreja solo contra los que caen en su caja (40 agujeros, 3448 vértices: 1,1 s → 0,19 s)."""
    pol = list(pol)
    m = len(pol)
    P = xy[pol]
    x0, y0 = P.min(0)
    escala = float(np.ptp(P, axis=0).max()) or 1.0
    eps = 1e-14 * escala * escala
    tol = 1e-12 * escala
    X, Y = P[:, 0].tolist(), P[:, 1].tolist()
    prv, nxt = [(j - 1) % m for j in range(m)], [(j + 1) % m for j in range(m)]

    def cruz(a, b, c):
        return (X[b] - X[a]) * (Y[c] - Y[a]) - (Y[b] - Y[a]) * (X[c] - X[a])

    celda = escala / max(int(m ** 0.5), 1)
    grilla = {}

    def a_grilla(j):
        grilla.setdefault((int((X[j] - x0) / celda), int((Y[j] - y0) / celda)), []).append(j)

    conv = [cruz(prv[j], j, nxt[j]) for j in range(m)]
    reflejo = [c <= eps for c in conv]
    for j in range(m):
        if reflejo[j]:
            a_grilla(j)

    def es_oreja(a, b, c):
        """¿Ningún vértice cóncavo (salvo los que coinciden con a, b o c) cae dentro o sobre el triángulo abc?"""
        ax, ay, bx, by, cx, cy = X[a], Y[a], X[b], Y[b], X[c], Y[c]
        xmin, xmax = min(ax, bx, cx) - tol, max(ax, bx, cx) + tol
        ymin, ymax = min(ay, by, cy) - tol, max(ay, by, cy) + tol
        for i in range(int((xmin - x0) / celda), int((xmax - x0) / celda) + 1):
            for k in range(int((ymin - y0) / celda), int((ymax - y0) / celda) + 1):
                for r in grilla.get((i, k), ()):
                    rx, ry = X[r], Y[r]
                    if not (xmin <= rx <= xmax and ymin <= ry <= ymax) or not reflejo[r] or r == a or r == c:
                        continue
                    if ((bx - ax) * (ry - ay) - (by - ay) * (rx - ax) >= -eps
                            and (cx - bx) * (ry - by) - (cy - by) * (rx - bx) >= -eps
                            and (ax - cx) * (ry - cy) - (ay - cy) * (rx - cx) >= -eps
                            and not any(abs(rx - X[v]) <= tol and abs(ry - Y[v]) <= tol for v in (a, b, c))):
                        return False
        return True

    tris, j, quedan, cabeza = [], 0, m, 0
    while quedan > 3:
        elegido, k = None, j
        for _ in range(quedan):
            if conv[k] > eps and es_oreja(prv[k], k, nxt[k]):
                elegido = k
                break
            k = nxt[k]
        if elegido is None:                 # polígono numéricamente roto: se corta la oreja más convexa
            vivos, k = [], cabeza
            for _ in range(quedan):
                vivos.append(k)
                k = nxt[k]
            elegido = max(vivos, key=lambda v: conv[v])
        a, c = prv[elegido], nxt[elegido]
        tris.append((pol[a], pol[elegido], pol[c]))
        nxt[a], prv[c] = c, a
        reflejo[elegido] = False
        quedan -= 1
        for v in (a, c):
            conv[v] = cruz(prv[v], v, nxt[v])
            if conv[v] <= eps and not reflejo[v]:       # no debería pasar (cortar una oreja no achica el ángulo
                a_grilla(v)                             # del vecino por debajo de 0), pero si pasa, se sigue probando
            reflejo[v] = conv[v] <= eps
        if elegido == cabeza:               # mismo orden que el recorte sobre la lista vieja: mismos triángulos que antes
            cabeza = j = c
        else:
            j = a
    tris.append((pol[cabeza], pol[nxt[cabeza]], pol[nxt[nxt[cabeza]]]))
    return tris


def _triangular_2d(xy, contornos):
    """Triangula regiones 2D limitadas por contornos cerrados (listas de índices a xy). Los exteriores y
    los agujeros se deducen por anidamiento (par/impar). Triángulos antihorarios (K x 3)."""
    contornos = [np.asarray(k, np.int64) for k in contornos if len(k) >= 3]
    if not contornos:
        return np.zeros((0, 3), np.int64)
    escala = float(np.ptp(xy, axis=0).max()) or 1.0
    areas = np.array([_area_2d(xy[k]) for k in contornos])
    utiles = [i for i in range(len(contornos)) if abs(areas[i]) > 1e-14 * escala * escala]
    if not utiles:                          # todo degenerado: abanico para no dejar el agujero abierto
        k = contornos[0]
        return np.array([(k[0], k[i], k[i + 1]) for i in range(1, len(k) - 1)], np.int64)
    contornos, areas = [contornos[i] for i in utiles], areas[utiles]
    n = len(contornos)
    contiene = np.zeros((n, n), bool)
    cajas = [(xy[k].min(0), xy[k].max(0)) for k in contornos]
    for i in range(n):
        p = xy[contornos[i][0]]
        for j in range(n):
            if j != i and abs(areas[j]) > abs(areas[i]) and (cajas[j][0] <= p).all() and (p <= cajas[j][1]).all():
                contiene[j, i] = _punto_en_poligono(p, xy[contornos[j]])
    prof = contiene.sum(0)
    tris = []
    for e in range(n):
        if prof[e] % 2:
            continue
        ext = contornos[e] if areas[e] > 0 else contornos[e][::-1]
        hijos = [h for h in range(n) if contiene[e, h] and prof[h] == prof[e] + 1]
        ags = [list(contornos[h] if areas[h] < 0 else contornos[h][::-1]) for h in hijos]
        pol = _puentear(xy, list(ext), ags) if ags else list(ext)
        tris.extend(_orejas(xy, pol))
    return np.array(tris, np.int64).reshape(-1, 3)


def _base(normal):
    """Ejes u, w del plano con u × w = normal."""
    n = np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    u = np.cross(n, (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0))
    u /= np.linalg.norm(u)
    return u, np.cross(n, u)


def _triangular_lazos(v, lazos, normal):
    """Triangula lazos de vértices (casi) contenidos en un plano: caras con la normal del lado de `normal`."""
    u, w = _base(normal)
    todos = np.concatenate([np.asarray(lz, np.int64) for lz in lazos])
    xy = np.stack([v[todos] @ u, v[todos] @ w], axis=1)
    xy -= xy.mean(0)
    contornos, ini = [], 0
    for lz in lazos:
        contornos.append(np.arange(ini, ini + len(lz)))
        ini += len(lz)
    tris = _triangular_2d(xy, contornos)
    return todos[tris] if len(tris) else np.zeros((0, 3), np.int64)


def _lazos(medias):
    """Encadena medias aristas (a→b) en lazos cerrados [v0, v1, ...] (v_i → v_i+1). Las cadenas abiertas
    se descartan."""
    sig = {}
    for a, b in np.asarray(medias).tolist():
        sig.setdefault(a, []).append(b)
    lazos = []
    tope = len(medias) + 1
    for a0 in list(sig):
        while sig.get(a0):
            lazo, a = [a0], a0
            while True:
                lista = sig.get(a)
                if not lista or len(lazo) > tope:
                    lazo = None
                    break
                b = lista.pop()
                if b == a0:
                    break
                lazo.append(b)
                a = b
            if lazo and len(lazo) >= 3:
                lazos.append(lazo)
    return lazos


def _normal_poligono(P):
    c = P.mean(0)
    return np.cross(P - c, np.roll(P, -1, axis=0) - c).sum(0)


def _tapar_lazo(v, lazo):
    """Caras que tapan un lazo de borde (recorrido en el sentido de sus medias aristas libres)."""
    pol = np.asarray(lazo[::-1], np.int64)
    normal = _normal_poligono(v[pol])
    if np.linalg.norm(normal) <= 1e-12 * (_diagonal(v[pol]) ** 2 or 1.0):
        return np.array([(pol[0], pol[i], pol[i + 1]) for i in range(1, len(pol) - 1)], np.int64)
    return _triangular_lazos(v, [pol], normal)


def _rellenar_lazos(v, c, g, lazos):
    """Tapa cada lazo con triángulos (Close Holes); cada tapa es un grupo nuevo."""
    siguiente = int(g.max()) + 1 if len(g) else 0
    nuevas, grupos = [c], [g]
    for lazo in lazos:
        tapa = _tapar_lazo(v, lazo)
        nuevas.append(tapa)
        grupos.append(np.full(len(tapa), siguiente))
        siguiente += 1
    return np.vstack(nuevas), np.concatenate(grupos)


# ---------------------------------------------------------------- lectura y escritura
_DT_STL = np.dtype([("normal", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])


def leer_stl(ruta, *, unidades="mm"):
    """Insertar malla desde STL ASCII o binario [MESH-INSERT-MESH]. `unidades`: en qué unidad está el archivo."""
    f = _factor(unidades)
    datos = Path(ruta).read_bytes()
    n = struct.unpack_from("<I", datos, 80)[0] if len(datos) >= 84 else -1
    if n >= 0 and len(datos) == 84 + 50 * n:
        tris = np.frombuffer(datos, _DT_STL, n, 84)["v"].astype(np.float64)
    elif datos.lstrip()[:5].lower() == b"solid":
        numeros = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", datos)
        try:
            tris = np.array(numeros, dtype=np.float64).reshape(-1, 3, 3)
        except ValueError as e:
            raise geo.ErrorGeometria("El STL ASCII tiene datos inválidos.") from e
    elif n >= 0 and len(datos) > 84 + 50 * n:
        tris = np.frombuffer(datos, _DT_STL, n, 84)["v"].astype(np.float64)
    else:
        raise geo.ErrorGeometria("El archivo no es un STL válido.")
    if not len(tris):
        raise geo.ErrorGeometria("El STL no tiene triángulos.")
    return Malla.desde_triangulos(tris * f)


def _lista_mallas(m):
    return list(m) if isinstance(m, (list, tuple)) else [m]


def _nombre_limpio(nombre):
    """Nombre de cuerpo en una sola línea, sin caracteres de control ni sustitutos (puede venir de un archivo ajeno)."""
    return "".join(ch if ch.isprintable() else " " for ch in str(nombre)).strip()


def _nombre_ascii(nombre):
    plano = unicodedata.normalize("NFKD", _nombre_limpio(nombre)).encode("ascii", "ignore").decode()
    return plano.strip() or "cuerpo"


def _hexa(color):
    return "#" + "".join(f"{round(255 * min(1.0, max(0.0, float(x)))):02X}" for x in color[:3])


def escribir_stl(m, ruta, *, binario=True, unidades="mm", nombres=None):
    """Guardar como malla STL binario o ASCII [MESH-SAVE-AS-MESH]. El binario guarda float32 (norma STL);
    el ASCII guarda los float64 completos. `m`: una malla o una lista (un cuerpo cada una); `nombres`: uno por malla.
    ASCII: un bloque `solid <nombre>` por malla (sin tildes). El STL no tiene color y el binario tampoco tiene
    cuerpos: los nombres solo van, recortados, en su cabecera de 80 bytes. Devuelve la cantidad de triángulos."""
    mallas = _lista_mallas(m)
    nombres = [_nombre_ascii(n) for n in nombres] if nombres else None
    bloques = [(malla.triangulos() / _factor(unidades), malla.normales_caras()) for malla in mallas]
    total = sum(len(t) for t, _n in bloques)
    if binario:
        cabecera = "OmniCAD STL" + (": " + ", ".join(nombres) if nombres else "")
        with open(ruta, "wb") as fh:
            fh.write(cabecera.encode("ascii")[:80].ljust(80, b" "))
            fh.write(struct.pack("<I", total))
            for t, n in bloques:
                reg = np.zeros(len(t), _DT_STL)
                reg["normal"], reg["v"] = n, t
                fh.write(reg.tobytes())
    else:
        lineas = []
        for (t, n), nombre in zip(bloques, nombres or ["omnicad"] * len(bloques), strict=True):
            lineas.append(f"solid {nombre}")
            for nn, tt in zip(n.tolist(), t.tolist(), strict=True):
                lineas.append(f"  facet normal {nn[0]:.6e} {nn[1]:.6e} {nn[2]:.6e}\n    outer loop")
                lineas.extend(f"      vertex {p[0]!r} {p[1]!r} {p[2]!r}" for p in tt)
                lineas.append("    endloop\n  endfacet")
            lineas.append(f"endsolid {nombre}")
        Path(ruta).write_text("\n".join(lineas) + "\n", encoding="ascii", newline="\n")
    return total


def leer_obj(ruta, *, unidades="mm"):
    """Insertar malla desde OBJ [MESH-INSERT-MESH]: polígonos en abanico; cada 'g'/'o' es un grupo de caras."""
    f = _factor(unidades)
    verts, caras, nombres = [], [], []
    actual = None
    with open(ruta, encoding="utf-8", errors="replace") as fh:
        for linea in fh:
            p = linea.split()
            if not p:
                continue
            try:
                if p[0] == "v":
                    verts.append((float(p[1]), float(p[2]), float(p[3])))
                elif p[0] == "f":
                    idx = [int(tok.split("/")[0]) for tok in p[1:]]
                    idx = [i - 1 if i > 0 else len(verts) + i for i in idx]
                    for k in range(1, len(idx) - 1):
                        caras.append((idx[0], idx[k], idx[k + 1]))
                        nombres.append(actual)
                elif p[0] in ("g", "o"):
                    actual = " ".join(p[1:]) or None
            except (ValueError, IndexError) as e:
                raise geo.ErrorGeometria(f"El OBJ tiene una línea inválida: {linea.strip()[:60]}") from e
    if not caras:
        raise geo.ErrorGeometria("El OBJ no tiene caras.")
    ids = {}
    for nombre in dict.fromkeys(nombres):
        coincide = re.fullmatch(r"grupo_(-?\d+)", nombre or "")
        if coincide:
            ids[nombre] = int(coincide.group(1))
    siguiente = max(ids.values(), default=-1) + 1
    for nombre in dict.fromkeys(nombres):
        if nombre not in ids:
            ids[nombre], siguiente = siguiente, siguiente + 1
    return Malla(np.array(verts) * f, caras, [ids[nm] for nm in nombres])


def escribir_obj(m, ruta, *, unidades="mm", nombres=None, colores=None):
    """Guardar como OBJ [MESH-SAVE-AS-MESH]. Una malla: un 'g grupo_N' por grupo de caras. Una lista: un objeto
    `o <nombre>` por malla con su grupo (se recuperan al leer, aun con nombres repetidos). `colores` (r, g, b 0..1,
    uno por malla): escribe al lado el `.mtl` del mismo nombre y un `usemtl` por objeto."""
    mallas = _lista_mallas(m)
    nombres = nombres or ["malla"] * len(mallas)
    ruta = Path(ruta)
    lineas = [f"# OmniCAD OBJ, unidades: {unidades}"]
    materiales = {}
    if colores:
        lineas.append(f"mtllib {ruta.with_suffix('.mtl').name}")
    base = 1
    for k, malla in enumerate(mallas):
        # Una barra al final de la línea la uniría con la siguiente (norma OBJ).
        lineas.append(f"o {_nombre_limpio(nombres[k]).rstrip(chr(92)).strip() or 'cuerpo'}")
        lineas += [f"v {x!r} {y!r} {z!r}" for x, y, z in (malla.vertices / _factor(unidades)).tolist()]
        if colores:
            material = f"color_{_hexa(colores[k])[1:]}"
            materiales[material] = colores[k]
            lineas.append(f"usemtl {material}")
        grupos = malla.grupos.tolist() if not isinstance(m, (list, tuple)) else [k] * len(malla.caras)
        previo = None
        for (a, b, c), g in zip((malla.caras + base).tolist(), grupos, strict=True):
            if g != previo:
                lineas.append(f"g grupo_{g}")
                previo = g
            lineas.append(f"f {a} {b} {c}")
        base += len(malla.vertices)
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8", newline="\n")
    if colores:
        mtl = ["# OmniCAD MTL"]
        for material, color in materiales.items():
            mtl += [f"newmtl {material}", "Kd " + " ".join(f"{float(x):.6f}" for x in color[:3])]
        ruta.with_suffix(".mtl").write_text("\n".join(mtl) + "\n", encoding="utf-8", newline="\n")
    return sum(len(malla.caras) for malla in mallas)


_TIPOS_3MF = ('<?xml version="1.0" encoding="UTF-8"?>\n'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
              '</Types>')
_RELS_3MF = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
             'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
_REL_MINIATURA = ('<Relationship Target="/Metadata/thumbnail.png" Id="rel1" '
                  'Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"/>')
_NS_3MF = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"

# Tope de cada miembro del ZIP al abrir un .3mf (512 MB): el archivo es de OTRO (o hostil) y un miembro
# declarado gigante no puede quedarse con toda la memoria (zip bomb). Misma idea que TOPE_MIEMBRO_ZIP del
# proyecto .omnicad, pero nucleo/ no conoce ErrorProyecto: falla con geo.ErrorGeometria, como el resto
# de los errores de formato de este módulo.
TOPE_MIEMBRO_3MF = 512 * 1024 * 1024


def _leer_miembro_3mf(z, nombre):
    """Lee un miembro del ZIP del 3MF con tope (`TOPE_MIEMBRO_3MF`): un archivo hostil falla con un
    error claro en vez de descomprimir una zip bomb en la RAM."""
    if z.getinfo(nombre).file_size > TOPE_MIEMBRO_3MF:
        raise geo.ErrorGeometria(f"3MF: «{nombre}» {z.getinfo(nombre).file_size} bytes, tope {TOPE_MIEMBRO_3MF}")
    return z.read(nombre)


def escribir_3mf(m, ruta, *, unidades="mm", nombres=None, colores=None, miniatura_png=None):
    """Guardar como 3MF [MESH-SAVE-AS-MESH]: un objeto por malla (`m` es una malla o una lista de mallas: así cada
    cuerpo exportado queda como una pieza aparte), unidad declarada en el archivo. `nombres` va en `name` de cada
    `<object>`; `colores` (r, g, b 0..1) va en `m:colorgroup` (extensión Materials), uno por color distinto:
    OrcaSlicer y Bambu Studio leen ese elemento, con ese prefijo, y no `basematerials`. `miniatura_png` es la imagen
    del paquete (3MF Core 6.1): la muestran el explorador de archivos y el laminador. Devuelve los triángulos."""
    mallas = _lista_mallas(m)
    hexas = [_hexa(c) for c in colores] if colores else []
    grupos = {h: i for i, h in enumerate(dict.fromkeys(hexas), 1)}        # los id de recursos son únicos
    ids = range(len(grupos) + 1, len(grupos) + len(mallas) + 1)
    ns_color = ' xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02"' if grupos else ""
    partes = ['<?xml version="1.0" encoding="UTF-8"?>',
              f'<model unit="{_NOMBRE_3MF[unidades]}" xml:lang="es-AR" xmlns="{_NS_3MF}"{ns_color}>',
              '<metadata name="Application">OmniCAD</metadata>', "<resources>"]
    partes += [f'<m:colorgroup id="{i}"><m:color color="{h}"/></m:colorgroup>' for h, i in grupos.items()]
    for k, (oid, malla) in enumerate(zip(ids, mallas, strict=True)):
        atributos = f" name={quoteattr(_nombre_limpio(nombres[k]))}" if nombres else ""
        if hexas:
            atributos += f' pid="{grupos[hexas[k]]}" pindex="0"'
        partes.append(f'<object id="{oid}" type="model"{atributos}><mesh><vertices>')
        partes += [f'<vertex x="{x!r}" y="{y!r}" z="{z!r}"/>'
                   for x, y, z in (malla.vertices / _factor(unidades)).tolist()]
        partes.append("</vertices><triangles>")
        partes += [f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in malla.caras.tolist()]
        partes.append("</triangles></mesh></object>")
    partes.append("</resources><build>" + "".join(f'<item objectid="{k}"/>' for k in ids)
                  + "</build></model>")
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        tipos, rels = _TIPOS_3MF, _RELS_3MF
        if miniatura_png:
            tipos = tipos.replace("</Types>", '<Default Extension="png" ContentType="image/png"/></Types>')
            rels = rels.replace("</Relationships>", _REL_MINIATURA + "</Relationships>")
            z.writestr("Metadata/thumbnail.png", miniatura_png, zipfile.ZIP_STORED)
        z.writestr("[Content_Types].xml", tipos)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", "\n".join(partes))
    return sum(len(malla.caras) for malla in mallas)


def _transformada_3mf(texto):
    """Matriz 4x3 de 3MF (p' = p·M + t); identidad si no hay atributo."""
    if not texto:
        return np.vstack([np.eye(3), np.zeros(3)])
    return np.array(texto.split(), float).reshape(4, 3)


def _xml_3mf(contenido):
    """3MF usa UTF-8. Rechaza entidades y DTD antes de invocar ElementTree."""
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeError:
        raise geo.ErrorGeometria("3MF: XML no es UTF-8") from None
    if "\x00" in texto or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", texto, re.I):
        raise geo.ErrorGeometria("3MF: XML con DTD o entidad prohibida")
    return ET.fromstring(texto)


def leer_3mf(ruta, *, unidades=None, tope_triangulos=None):
    """Insertar malla desde 3MF [MESH-INSERT-MESH]. Usa la unidad declarada en el archivo salvo que se
    indique `unidades`. Aplica las transformadas del armado y de los componentes; un grupo por objeto."""
    try:
        with zipfile.ZipFile(ruta) as z:
            nombre = "3D/3dmodel.model"
            if "_rels/.rels" in z.namelist():
                for r in _xml_3mf(_leer_miembro_3mf(z, "_rels/.rels")).iter():
                    if r.get("Type", "").endswith("/3dmodel") and r.get("Target"):
                        nombre = r.get("Target").lstrip("/")
            raiz = _xml_3mf(_leer_miembro_3mf(z, nombre))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise geo.ErrorGeometria(f"El archivo no es un 3MF válido: {e}") from e
    ns = raiz.tag[1:].split("}")[0] if raiz.tag.startswith("{") else ""

    def q(etiqueta):
        return f"{{{ns}}}{etiqueta}" if ns else etiqueta

    if unidades is not None:
        f = _factor(unidades)
    else:
        unidad = raiz.get("unit", "millimeter")
        if unidad not in _UNIDADES_3MF:
            raise geo.ErrorGeometria(f"Unidad 3MF desconocida: {unidad}")
        f = _UNIDADES_3MF[unidad]
    objetos = {o.get("id"): o for o in raiz.iter(q("object"))}
    tris, grupos = [], []
    cantidad = 0

    def agregar(oid, T, profundidad):
        nonlocal cantidad
        if not np.isfinite(T).all():
            raise geo.ErrorGeometria("3MF: transformada no finita")
        obj = objetos.get(oid)
        if obj is None or profundidad > 16:
            raise geo.ErrorGeometria(f"3MF: objeto inexistente o anidado: {oid}")
        malla = obj.find(q("mesh"))
        comps = obj.find(q("components"))
        if malla is None and (comps is None or len(comps) == 0):
            raise geo.ErrorGeometria("3MF: objeto sin malla ni componentes")
        if malla is not None:
            vertices, triangulos = malla.find(q("vertices")), malla.find(q("triangles"))
            if vertices is None or triangulos is None:
                raise geo.ErrorGeometria("3MF: malla incompleta")
            if len(triangulos) == 0:
                raise geo.ErrorGeometria("3MF: malla sin triángulos")
            cantidad += len(triangulos)
            if tope_triangulos is not None and cantidad > tope_triangulos:
                raise geo.ErrorGeometria("3MF: demasiados triángulos")
            V = np.array([(float(e.get("x")), float(e.get("y")), float(e.get("z")))
                          for e in vertices], float).reshape(-1, 3)
            C = np.array([(int(e.get("v1")), int(e.get("v2")), int(e.get("v3")))
                          for e in triangulos], np.int64).reshape(-1, 3)
            if not np.isfinite(V).all():
                raise geo.ErrorGeometria("3MF: coordenada no finita")
            if len(C) and (C.min() < 0 or C.max() >= len(V)):
                raise geo.ErrorGeometria("3MF: índice fuera de rango")
            with np.errstate(over="ignore", invalid="ignore"):
                if np.linalg.det(T[:3]) < 0:
                    C = C[:, [0, 2, 1]]
                transformados = (V @ T[:3] + T[3])[C] * f
            if not np.isfinite(transformados).all():
                raise geo.ErrorGeometria("3MF: coordenada no finita")
            tris.append(transformados)
            grupos.append(np.full(len(C), len(grupos)))
        for comp in comps if comps is not None else []:
            Tc = _transformada_3mf(comp.get("transform"))
            agregar(comp.get("objectid"), np.vstack([Tc[:3] @ T[:3], Tc[3] @ T[:3] + T[3]]), profundidad + 1)

    armado = raiz.find(q("build"))
    try:
        for item in armado if armado is not None else []:
            agregar(item.get("objectid"), _transformada_3mf(item.get("transform")), 0)
    except (TypeError, ValueError, IndexError, OverflowError) as e:
        raise geo.ErrorGeometria("El 3MF tiene datos de malla inválidos") from e
    if not tris:
        raise geo.ErrorGeometria("El 3MF no tiene mallas.")
    return Malla.desde_triangulos(np.concatenate(tris), np.concatenate(grupos))


_TIPOS_PLY = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2",
              "ushort": "u2", "uint16": "u2", "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
              "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}


def _abanico(idx):
    return [(idx[0], idx[k], idx[k + 1]) for k in range(1, len(idx) - 1)]


def _ply_lista_caras(props):
    for i, (nombre, _tipo, cuenta) in enumerate(props):
        if cuenta is not None and nombre in ("vertex_indices", "vertex_index"):
            return i
    raise geo.ErrorGeometria("El PLY no tiene la lista 'vertex_indices'.")


def _ply_vertices(arr_o_columnas, nombres):
    try:
        return np.stack([np.asarray(arr_o_columnas[nombres.index(k)], float) for k in "xyz"], axis=1)
    except ValueError as e:
        raise geo.ErrorGeometria("El PLY no tiene las coordenadas x, y, z.") from e


def _ply_ascii(cuerpo, elementos):
    lineas = [ln for ln in cuerpo.decode("ascii", "replace").splitlines() if ln.strip()]
    pos, V, C = 0, None, []
    for nombre, n, props in elementos:
        bloque = lineas[pos:pos + n]
        pos += n
        if nombre == "vertex":
            arr = np.array([ln.split()[:len(props)] for ln in bloque], float).reshape(n, len(props))
            V = _ply_vertices(arr.T, [p[0] for p in props])
        elif nombre == "face":
            k_lista = _ply_lista_caras(props)
            for ln in bloque:
                t, i = ln.split(), 0
                for k, (_nombre, _tipo, cuenta) in enumerate(props):
                    if cuenta is None:
                        i += 1
                        continue
                    cant = int(t[i])
                    if k == k_lista:
                        C.extend(_abanico([int(x) for x in t[i + 1:i + 1 + cant]]))
                    i += 1 + cant
    return V, C


def _ply_binario(cuerpo, elementos, orden):
    off, V, C = 0, None, []
    for nombre, n, props in elementos:
        if all(cuenta is None for _n, _t, cuenta in props):
            dt = np.dtype([(pn, orden + tp) for pn, tp, _c in props])
            arr = np.frombuffer(cuerpo, dt, n, off)
            off += n * dt.itemsize
            if nombre == "vertex":
                V = _ply_vertices([arr[p[0]] for p in props], [p[0] for p in props])
            continue
        k_lista = _ply_lista_caras(props) if nombre == "face" else -1
        campos = []
        for pn, tp, cuenta in props:
            campos += [(pn, orden + tp)] if cuenta is None else [(pn + "__n", orden + cuenta), (pn, orden + tp, 3)]
        dt = np.dtype(campos)
        if off + n * dt.itemsize <= len(cuerpo):          # camino rápido: todas las listas de 3
            arr = np.frombuffer(cuerpo, dt, n, off)
            if all(np.all(arr[pn + "__n"] == 3) for pn, _t, cuenta in props if cuenta is not None):
                off += n * dt.itemsize
                if k_lista >= 0:
                    C.extend(map(tuple, arr[props[k_lista][0]].astype(np.int64).tolist()))
                continue
        for _ in range(n):                                  # camino general: polígonos de largo variable
            for k, (_pn, tp, cuenta) in enumerate(props):
                if cuenta is None:
                    off += np.dtype(tp).itemsize
                    continue
                cant = int(np.frombuffer(cuerpo, orden + cuenta, 1, off)[0])
                off += np.dtype(cuenta).itemsize
                lista = np.frombuffer(cuerpo, orden + tp, cant, off).astype(np.int64).tolist()
                off += cant * np.dtype(tp).itemsize
                if k == k_lista:
                    C.extend(_abanico(lista))
    return V, C


def leer_ply(ruta, *, unidades="mm"):
    """Insertar malla desde PLY ASCII o binario (little/big endian); polígonos en abanico."""
    f = _factor(unidades)
    datos = Path(ruta).read_bytes()
    fin = datos.find(b"end_header")
    if not datos.startswith(b"ply") or fin < 0:
        raise geo.ErrorGeometria("El archivo no es un PLY válido.")
    formato, elementos = None, []
    try:
        for linea in datos[:fin].decode("ascii", "replace").splitlines():
            p = linea.split()
            if not p:
                continue
            if p[0] == "format":
                formato = p[1]
            elif p[0] == "element":
                elementos.append((p[1], int(p[2]), []))
            elif p[0] == "property":
                if p[1] == "list":
                    elementos[-1][2].append((p[4], _TIPOS_PLY[p[3]], _TIPOS_PLY[p[2]]))
                else:
                    elementos[-1][2].append((p[2], _TIPOS_PLY[p[1]], None))
        cuerpo = datos[datos.index(b"\n", fin) + 1:]
        if formato == "ascii":
            V, C = _ply_ascii(cuerpo, elementos)
        elif formato in ("binary_little_endian", "binary_big_endian"):
            V, C = _ply_binario(cuerpo, elementos, "<" if formato == "binary_little_endian" else ">")
        else:
            raise geo.ErrorGeometria(f"Formato PLY no soportado: {formato}")
    except (KeyError, IndexError, ValueError) as e:
        raise geo.ErrorGeometria(f"PLY dañado o tipo no soportado: {e}") from e
    if V is None or not C:
        raise geo.ErrorGeometria("El PLY no tiene vértices o caras.")
    return Malla(V * f, C)


def escribir_ply(m, ruta, *, binario=True, unidades="mm"):
    """Guarda como PLY (vértices en double, caras como lista de 3 índices)."""
    v = m.vertices / _factor(unidades)
    cab = ["ply", f"format {'binary_little_endian' if binario else 'ascii'} 1.0",
           f"comment OmniCAD, unidades: {unidades}", f"element vertex {len(v)}",
           "property double x", "property double y", "property double z",
           f"element face {len(m.caras)}", "property list uchar int vertex_indices", "end_header"]
    if binario:
        caras = np.zeros(len(m.caras), np.dtype([("n", "u1"), ("i", "<i4", 3)]))
        caras["n"], caras["i"] = 3, m.caras
        with open(ruta, "wb") as fh:
            fh.write(("\n".join(cab) + "\n").encode("ascii"))
            fh.write(v.astype("<f8").tobytes())
            fh.write(caras.tobytes())
    else:
        lineas = cab + [f"{x!r} {y!r} {z!r}" for x, y, z in v.tolist()]
        lineas += [f"3 {a} {b} {c}" for a, b, c in m.caras.tolist()]
        Path(ruta).write_text("\n".join(lineas) + "\n", encoding="ascii")
    return len(m.caras)


_LECTORES = {".stl": leer_stl, ".obj": leer_obj, ".3mf": leer_3mf, ".ply": leer_ply}
_ESCRITORES = {".stl": escribir_stl, ".obj": escribir_obj, ".3mf": escribir_3mf, ".ply": escribir_ply}


def leer(ruta, **opciones):
    """Lee una malla eligiendo el formato por la extensión (.stl, .obj, .3mf, .ply)."""
    ext = Path(ruta).suffix.lower()
    if ext not in _LECTORES:
        raise geo.ErrorGeometria(f"Formato de malla no soportado: {ext}")
    return _LECTORES[ext](ruta, **opciones)


def escribir(m, ruta, **opciones):
    """Guarda una malla eligiendo el formato por la extensión (.stl, .obj, .3mf, .ply)."""
    ext = Path(ruta).suffix.lower()
    if ext not in _ESCRITORES:
        raise geo.ErrorGeometria(f"Formato de malla no soportado: {ext}")
    return _ESCRITORES[ext](m, ruta, **opciones)


# ---------------------------------------------------------------- desde B-rep
_REFINAMIENTO = {"bajo": (2e-3, 30.0), "medio": (5e-4, 15.0), "alto": (1e-4, 8.0)}


def desde_brep(forma, *, refinamiento="medio", desviacion=None, angulo=None,
               longitud_maxima=0.0, relacion_aspecto=0.0):
    """Teselar [MESH-TESSELLATE]: sólido o superficie → malla, un grupo de caras por cara B-rep.
    refinamiento 'bajo' | 'medio' | 'alto' (desvío = 0,2 % / 0,05 % / 0,01 % de la diagonal de la caja y
    30° / 15° / 8°; Fusion no publica sus valores) o 'personalizado'. `desviacion` (mm, Surface Deviation)
    y `angulo` (grados, Normal Deviation) pisan al preset. Guardar como malla también admite
    `longitud_maxima` (mm) y `relacion_aspecto` (arista mayor / altura menor); 0 desactiva cada límite."""
    if refinamiento not in (*_REFINAMIENTO, "personalizado"):
        raise geo.ErrorGeometria(f"Refinamiento desconocido: {refinamiento}")
    if refinamiento == "personalizado" and desviacion is None and angulo is None:
        raise geo.ErrorGeometria("Personalizado: falta desviación o ángulo.")
    caja = geo.caja_envolvente(forma) if forma is not None else None
    if caja is None:
        raise geo.ErrorGeometria("La forma no tiene geometría para teselar.")
    diag = float(np.linalg.norm(np.subtract(caja[1], caja[0])))
    frac, ang = _REFINAMIENTO.get(refinamiento, _REFINAMIENTO["medio"])
    desv = float(desviacion) if desviacion is not None else frac * diag
    ang = float(angulo) if angulo is not None else ang
    if not math.isfinite(desv) or desv <= 0 or not 0 < ang < 180:
        raise geo.ErrorGeometria("Desviación > 0 y ángulo entre 0° y 180°.")
    copia = BRepBuilderAPI_Copy(forma, True, False).Shape()   # sin la malla de visualización previa
    tris, grupos = [], []
    for k, (_cara, t) in enumerate(geo.teselar_por_cara(copia, desv, math.radians(ang))):
        tris.append(t)
        grupos.append(np.full(len(t), k))
    if not tris:
        raise geo.ErrorGeometria("La forma no tiene caras para teselar.")
    m = Malla.desde_triangulos(np.concatenate(tris), np.concatenate(grupos))
    return refinar_triangulos(_soldar(m, 1e-7 * diag), longitud_maxima=longitud_maxima,
                              relacion_aspecto=relacion_aspecto)


def _mejorar_diagonales(ed):
    """Quita astillas cambiando solo diagonales coplanares dentro del mismo grupo, sin alterar la superficie."""
    for a, b in ed.aristas().tolist():
        comunes = sorted(ed.vf[a] & ed.vf[b])
        if len(comunes) != 2 or ed.g[comunes[0]] != ed.g[comunes[1]]:
            continue
        opuestos = [x for f in comunes for x in ed.c[f] if x not in (a, b)]
        if len(set(opuestos)) != 2:
            continue
        t = ed.v[np.array([ed.c[f] for f in comunes])]
        normales = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        areas = np.linalg.norm(normales, axis=1)
        if np.any(areas == 0) or np.dot(*normales) < (1 - 1e-12) * np.prod(areas):
            continue
        c, d = opuestos
        nuevos = ed.v[np.array([[a, c, d], [b, c, d]])]
        areas_nuevas = np.linalg.norm(np.cross(nuevos[:, 1] - nuevos[:, 0], nuevos[:, 2] - nuevos[:, 0]), axis=1)
        if np.any(areas_nuevas == 0):
            continue
        antes = np.sum((t[:, [1, 2, 0]] - t) ** 2, axis=(1, 2)) / areas
        despues = np.sum((nuevos[:, [1, 2, 0]] - nuevos) ** 2, axis=(1, 2)) / areas_nuevas
        if despues.sum() < antes.sum() * (1 - 1e-12):
            ed.voltear(a, b)


def _relajar_planos(ed):
    """Distribuye vértices interiores solo dentro de un plano; congela pliegues y límites de grupos."""
    caras = np.asarray(ed.c)
    t = ed.v[caras]
    normales = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    normales /= np.maximum(np.linalg.norm(normales, axis=1, keepdims=True), 1e-300)
    for x, incidentes in enumerate(ed.vf):
        fs = sorted(incidentes)
        ed.fijo[x] = (not fs or len({ed.g[f] for f in fs}) != 1
                      or np.any(normales[fs] @ normales[fs[0]] < 1 - 1e-12))
    anteriores = ed.v.copy()
    _relajar(ed, None, True, 1)
    t = ed.v[caras]
    nuevas = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    if np.any(np.einsum("ij,ij->i", normales, nuevas) <= ed.area_min):
        ed.v[:] = anteriores


def refinar_triangulos(m, *, longitud_maxima=0.0, relacion_aspecto=0.0):
    """Controles de Guardar como malla [MESH-SAVE-AS-MESH]: divide aristas compartidas sin abrir grietas
    ni mover la superficie teselada. 0 desactiva el límite. La relación es arista mayor / altura menor;
    si la geometría no permite alcanzarla por subdivisión, falla en vez de exportar incumpliéndola."""
    if not math.isfinite(longitud_maxima) or longitud_maxima < 0:
        raise geo.ErrorGeometria("Longitud máxima ≥ 0 y finita (0 = sin tope).")
    if not math.isfinite(relacion_aspecto) or (relacion_aspecto != 0 and relacion_aspecto <= 2 / math.sqrt(3)):
        raise geo.ErrorGeometria("Relación de aspecto > 1,154701 (0 = libre).")
    if not longitud_maxima and not relacion_aspecto:
        return m
    for _ in range(24):
        t = m.triangulos()
        largos = np.linalg.norm(t[:, [1, 2, 0]] - t, axis=2)
        mayor = largos.max(1)
        malas = mayor > longitud_maxima * (1 + 1e-12) if longitud_maxima else np.zeros(len(t), bool)
        if relacion_aspecto:
            doble_area = 2 * m.areas_caras()
            if np.any(doble_area == 0):
                raise geo.ErrorGeometria("Sin área no se puede medir el aspecto.")
            malas |= mayor ** 2 > relacion_aspecto * doble_area * (1 + 1e-12)
        if not malas.any():
            return m
        j = largos[malas].argmax(1)
        caras = m.caras[malas]
        aristas = np.unique(np.sort(np.stack([caras[np.arange(len(j)), j],
                                              caras[np.arange(len(j)), (j + 1) % 3]], axis=1), axis=1), axis=0)
        if len(m.caras) + 2 * len(aristas) > TRIANGULOS_MAXIMOS_REMALLADO:
            raise geo.ErrorGeometria("El refinado supera los 100.000 triángulos.")
        ed = _Editor(m.vertices, m.caras, m.grupos)
        for a, b in aristas.tolist():
            ed.dividir(a, b)
        if relacion_aspecto:
            _mejorar_diagonales(ed)
            _relajar_planos(ed)
        m = ed.exportar()
    raise geo.ErrorGeometria("No se alcanzaron los límites de subdivisión.")


# ---------------------------------------------------------------- reparar
TOPE_PARES_SOLDAR = 20_000_000     # pares de vértices a unir (~1 GB); más que eso agota la memoria y cierra la app


def _soldar(m, tolerancia):
    """Une los vértices a menos de `tolerancia` (0 = idénticos) y quita las caras que quedan degeneradas."""
    v, c = m.vertices, m.caras
    if not len(c):
        return m.copia()
    if tolerancia > 0:
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        from scipy.spatial import cKDTree
        arbol = cKDTree(v)
        # Pares estimados con ~1000 vértices de muestra: contarlos todos tarda minutos con una distancia grande.
        muestra = v[::max(1, len(v) // 1000)]
        vecinos = arbol.query_ball_point(muestra, tolerancia, return_length=True).mean() - 1
        # El segundo término deja soldar una sopa de triángulos enorme (pocos vecinos por vértice, muchos pares).
        if vecinos * len(v) / 2 > max(TOPE_PARES_SOLDAR, 20 * len(v)):
            raise geo.ErrorGeometria("Distancia demasiado grande: usá una menor.")
        pares = arbol.query_pairs(tolerancia, output_type="ndarray")
        if len(pares):
            N = len(v)
            ncomp, etiqueta = connected_components(
                coo_matrix((np.ones(len(pares)), (pares[:, 0], pares[:, 1])), shape=(N, N)), directed=False)
            rep = np.full(ncomp, N)
            np.minimum.at(rep, etiqueta, np.arange(N))
            c = rep[etiqueta][c]
    else:
        _, primero, inv = np.unique(v, axis=0, return_index=True, return_inverse=True)
        c = primero[inv.reshape(-1)][c]
    ok = (c[:, 0] != c[:, 1]) & (c[:, 1] != c[:, 2]) & (c[:, 0] != c[:, 2])
    return _compactar(v, c[ok], m.grupos[ok])


def _quitar_pliegues(m):
    """Saca los pares de caras con los mismos tres vértices y sentidos opuestos (una solapa sin volumen: deja una
    arista compartida por cuatro caras). Cada par se anula arista por arista, así que no abre la malla."""
    c = m.caras
    # +1 o −1 según el sentido de la cara respecto del orden creciente de sus vértices
    signo = np.sign(c[:, 1] - c[:, 0]) * np.sign(c[:, 2] - c[:, 0]) * np.sign(c[:, 2] - c[:, 1])
    _, terna = np.unique(np.sort(c, axis=1), axis=0, return_inverse=True)
    terna = terna.ravel()
    sobra = np.bincount(terna, signo)[terna]         # lo que queda de cada terna después de anular pares
    ok = sobra * signo > 0
    orden = np.lexsort((~ok, terna))                 # de cada terna, |sobra| caras del sentido que gana
    puesto = np.empty(len(c), np.int64)
    puesto[orden] = np.arange(len(c)) - np.searchsorted(terna[orden], terna[orden])
    ok &= puesto < np.abs(sobra)
    return m if ok.all() else _compactar(m.vertices, c[ok], m.grupos[ok])


def sanear_exportada(m):
    """B-2475 / B-2479: la malla de un sólido, como la va a leer un laminador (vértices iguales en float32 = uno solo).
    El mallador deja en los polos de las esferas de los empalmes triángulos con dos vértices en el mismo punto: otro
    programa los ve como aristas abiertas o sobrantes. Quitar esos no abre nada (sus otras dos aristas se anulan entre
    sí); el de tres vértices alineados se saca volteando su arista larga. Solo mueve vértices (0,0001 mm como mucho)
    si sin eso la malla queda abierta."""
    if not len(m.caras):
        return m
    v32 = m.vertices.astype(np.float32).astype(np.float64)
    soldada = Malla.desde_triangulos(v32[m.caras])
    unicos, c = soldada.vertices, soldada.caras
    ok = (c[:, 0] != c[:, 1]) & (c[:, 1] != c[:, 2]) & (c[:, 0] != c[:, 2])
    originales = np.empty_like(unicos)
    originales[c.ravel()] = m.vertices[m.caras.ravel()]      # las coordenadas sin redondear (STL ASCII, 3MF, OBJ)
    limpia = _compactar(originales, c[ok], m.grupos[ok])
    if not limpia.es_cerrada():
        limpia = _quitar_pliegues(limpia)
        if not limpia.es_cerrada():  # `exportar._cierra` la da por buena soldando a 0,0001 mm: el archivo, igual
            junta = _soldar(limpia, 1e-4)
            limpia = junta if junta.es_cerrada() else limpia
    redonda = Malla(limpia.vertices.astype(np.float32), limpia.caras, limpia.grupos)
    corregida = _corregir_degenerados(redonda)
    return limpia if corregida is redonda else corregida


def _sin_degenerados(m):
    """Quita las caras con índices repetidos o área ~0."""
    c = m.caras
    ok = (c[:, 0] != c[:, 1]) & (c[:, 1] != c[:, 2]) & (c[:, 0] != c[:, 2])
    ok &= m.areas_caras() > (1e-9 * (_diagonal(m.vertices) or 1.0)) ** 2
    return _compactar(m.vertices, c[ok], m.grupos[ok])


def _corregir_degenerados(m, altura=0.0, vueltas=10):
    """Caras de área ~0 con tres vértices distintos (alineados): se voltea su arista más larga con la
    vecina (quedan dos triángulos sanos); si no hay vecina, se quita. `altura` (mm): también cuenta como
    alineada la cara cuya altura sobre su arista más larga es menor (B-1038). La cara cuya vecina también es mala
    espera a la vuelta siguiente (hasta `vueltas`): quitarla abría la malla."""
    v, c = m.vertices, m.caras.copy()
    areas = m.areas_caras()
    largo = np.max([np.linalg.norm(v[c[:, (r + 1) % 3]] - v[c[:, r]], axis=1) for r in range(3)], axis=0)
    malas = np.flatnonzero((areas <= (1e-9 * (_diagonal(v) or 1.0)) ** 2) | (2 * areas < altura * largo))
    if not len(malas):
        return m
    ternas = []                             # (cara, i, j, k): i-j es su arista más larga
    for f in malas.tolist():
        cf = c[f].tolist()
        largos = [np.linalg.norm(v[cf[(r + 1) % 3]] - v[cf[r]]) for r in range(3)]
        r = int(np.argmax(largos))
        ternas.append((f, cf[r], cf[(r + 1) % 3], cf[(r + 2) % 3]))
    # Dueño de cada media arista j→i buscada (la última cara que la tiene, como antes); solo de esas: armar el
    # diccionario de las 3M medias aristas costaba lo mismo con una sola cara degenerada.
    n = len(v)
    he = _medias_aristas(c)
    codigos = he[:, 0].astype(np.int64) * n + he[:, 1]
    hallados = np.flatnonzero(np.isin(codigos, [j * n + i for _f, i, j, _k in ternas]))
    duenio = {(int(he[h, 0]), int(he[h, 1])): int(h) // 3 for h in hallados}
    tocadas, quitar, esperan = set(), [], []
    for f, i, j, k in ternas:
        vecina = duenio.get((j, i))
        if vecina is None:
            quitar.append(f)
            continue
        if vecina in tocadas or f in tocadas or areas[vecina] <= areas[f]:
            esperan.append(f)
            continue
        cv = c[vecina].tolist()
        d = next(x for x in cv if x not in (i, j))
        c[f], c[vecina] = (i, d, k), (d, j, k)
        tocadas.update((f, vecina))
    ok = np.ones(len(c), bool)
    ok[quitar] = False
    if esperan and tocadas and vueltas > 1:
        return _corregir_degenerados(_compactar(v, c[ok], m.grupos[ok]), altura, vueltas - 1)
    ok[esperan] = False
    return _compactar(v, c[ok], m.grupos[ok])


def _quitar_duplicadas(m):
    """Deja una sola cara por terna de vértices (las caras dobles se quitan)."""
    _, primero = np.unique(np.sort(m.caras, axis=1), axis=0, return_index=True)
    primero = np.sort(primero)
    return Malla(m.vertices, m.caras[primero], m.grupos[primero])


def _quitar_cascaras_chicas(m, umbral):
    """Quita las cáscaras cuyo área es menor que `umbral` (fracción del área total)."""
    if umbral <= 0 or not len(m.caras):
        return m
    etiqueta, _ = _cascaras(m.caras, len(m.vertices))
    areas = m.areas_caras()
    por_cascara = np.bincount(etiqueta, areas)
    ok = por_cascara[etiqueta] >= umbral * areas.sum()
    return _compactar(m.vertices, m.caras[ok], m.grupos[ok])


def reparar(m, *, tipo="cerrar_agujeros", tolerancia=None, umbral_cascara=0.001, densidad=1.0):
    """Reparar [MESH-REPAIR]. Tipos:
    - 'unir_vertices': une los vértices a menos de `tolerancia` y quita las caras que se degeneran.
    - 'cerrar_agujeros' (Close Holes): une vértices idénticos, orienta las normales de forma consistente,
      tapa los agujeros (recorte de orejas por lazo de borde) y deja el volumen positivo.
    - 'coser_y_quitar' (Stitch and Remove): además cose con `tolerancia`, corrige caras degeneradas, quita
      caras dobles y cáscaras con menos de `umbral_cascara` del área total.
    - 'reconstruir' (Rebuild): 'coser_y_quitar' + remallado uniforme con `densidad` (con el tope del remallado:
      si se pasa, pide reducir la malla antes).
    tolerancia: mm (por defecto una millonésima de la diagonal de la caja)."""
    tipos = ("cerrar_agujeros", "unir_vertices", "coser_y_quitar", "reconstruir")
    if tipo not in tipos:
        raise geo.ErrorGeometria(f"Tipo de reparación desconocido: {tipo}")
    if not len(m.caras):
        raise geo.ErrorGeometria("La malla está vacía.")
    tol = 1e-6 * _diagonal(m.vertices) if tolerancia is None else float(tolerancia)
    if tol < 0:
        raise geo.ErrorGeometria("La tolerancia no puede ser negativa.")
    if tipo == "unir_vertices":
        return _soldar(m, tol)
    if tipo == "cerrar_agujeros":
        r = _soldar(m, 0.0)
    else:
        r = _quitar_cascaras_chicas(_quitar_duplicadas(_corregir_degenerados(_soldar(m, tol))), umbral_cascara)
    v, g = r.vertices, r.grupos
    c = _orientar_consistente(r.caras, len(v))
    c, g = _rellenar_lazos(v, c, g, _lazos(_Topo(c, len(v)).libres()))
    r = Malla(v, _orientar_hacia_afuera(v, c), g)
    if tipo != "reconstruir":
        return r
    try:
        return remallar(r, densidad=densidad)
    except _RemalladoExcesivo as e:     # Reparar no tiene densidad: lo que baja la cuenta es reducir la malla antes
        if e.pico_maximo is not None:
            raise geo.ErrorGeometria(f"Reconstruir pasaría de {_miles(e.pico_maximo)} triángulos.") from None
        if not (e.triangulos and math.isfinite(e.triangulos)):
            raise
        raise geo.ErrorGeometria(f"Reconstruir: {_miles(e.triangulos)} triángulos, "
                                 f"máx {_miles(TRIANGULOS_MAXIMOS_REMALLADO)}.") from None


# ---------------------------------------------------------------- grupos de caras
def generar_grupos(m, *, angulo=30.0, tamano_minimo=0.0):
    """Generar grupos de caras, método rápido [MESH-GENERATE-FACE-GROUPS]: crecimiento de regiones que une
    caras vecinas cuyas normales difieren menos de `angulo` (Angle Threshold). `tamano_minimo`
    (Minimum Face Group Size): fracción 0-1 del área total; los grupos más chicos se suman al vecino con
    el que comparten más borde."""
    if not 0 < angulo < 180:
        raise geo.ErrorGeometria("El ángulo debe estar entre 0° y 180°.")
    if not 0 <= tamano_minimo < 1:
        raise geo.ErrorGeometria("El tamaño mínimo es una fracción entre 0 y 1.")
    M = len(m.caras)
    if not M:
        return m.copia()
    topo = _Topo(m.caras, len(m.vertices))
    f1, f2, _, arista = topo.pares()
    n = m.normales_caras()
    juntas = np.einsum("ij,ij->i", n[f1], n[f2]) >= math.cos(math.radians(angulo))
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    grafo = coo_matrix((np.ones(int(juntas.sum())), (f1[juntas], f2[juntas])), shape=(M, M))
    etiqueta = _reetiquetar(connected_components(grafo, directed=False)[1])
    if tamano_minimo > 0:
        areas = m.areas_caras()
        umbral = tamano_minimo * areas.sum()
        largo = np.linalg.norm(m.vertices[topo.aristas[arista, 0]] - m.vertices[topo.aristas[arista, 1]], axis=1)
        aislados = set()
        while True:
            k = int(etiqueta.max()) + 1
            ag = np.bincount(etiqueta, areas, k)
            chicos = [i for i in np.argsort(ag).tolist() if 0 < ag[i] < umbral and i not in aislados]
            if not chicos:
                break
            g0 = chicos[0]
            la, lb = etiqueta[f1], etiqueta[f2]
            borde = (la == g0) != (lb == g0)
            if not borde.any():
                aislados.add(g0)
                continue
            otros = np.where(la[borde] == g0, lb[borde], la[borde])
            etiqueta[etiqueta == g0] = int(np.argmax(np.bincount(otros, largo[borde], k)))
        etiqueta = _reetiquetar(etiqueta)
    return Malla(m.vertices, m.caras, etiqueta)


def combinar_grupos(m, ids):
    """Combinar grupos de caras [MESH-COMBINE-FACE-GROUPS]: todos pasan al id más chico. Tienen que estar
    unidos por aristas compartidas (como en Fusion)."""
    ids = np.unique(np.asarray(list(ids), np.int64))
    if len(ids) < 2:
        raise geo.ErrorGeometria("Elegí al menos dos grupos para combinar.")
    faltan = np.setdiff1d(ids, m.grupos)
    if len(faltan):
        raise geo.ErrorGeometria(f"La malla no tiene los grupos {faltan.tolist()}.")
    f1, f2, _, _ = _Topo(m.caras, len(m.vertices)).pares(solo_manifold=False)
    ga, gb = m.grupos[f1], m.grupos[f2]
    sel = np.isin(ga, ids) & np.isin(gb, ids) & (ga != gb)
    a, b = np.searchsorted(ids, ga[sel]), np.searchsorted(ids, gb[sel])
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    ncomp, _ = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(len(ids), len(ids))),
                                    directed=False)
    if ncomp > 1:
        raise geo.ErrorGeometria("Los grupos deben estar unidos por aristas.")
    g = m.grupos.copy()
    g[np.isin(g, ids)] = ids[0]
    return Malla(m.vertices, m.caras, g)


def crear_grupo(m, ids_caras=(), ids_grupos=()):
    """Crear grupo de caras [MESH-CREATE-FACE-GROUP]: los triángulos elegidos —por su número de cara, o los de
    grupos enteros— pasan a un grupo nuevo. A diferencia de combinar, no exige que estén unidos entre sí."""
    c = np.unique(np.asarray(list(ids_caras), np.int64))
    gs = np.unique(np.asarray(list(ids_grupos), np.int64))
    if not len(c) and not len(gs):
        raise geo.ErrorGeometria("Elegí caras o grupos para el grupo nuevo.")
    if len(c) and (c.min() < 0 or c.max() >= len(m.caras)):
        raise geo.ErrorGeometria("Las caras elegidas no existen en la malla.")
    if len(gs):
        faltan = np.setdiff1d(gs, m.grupos)
        if len(faltan):
            raise geo.ErrorGeometria(f"La malla no tiene los grupos {faltan.tolist()}.")
    sel = np.isin(m.grupos, gs)
    sel[c] = True
    g = m.grupos.copy()
    g[sel] = int(g.max()) + 1
    return Malla(m.vertices, m.caras, g)


# ---------------------------------------------------------------- edición por aristas (reducir, remallar)
class _Editor:
    """Malla editable (colapsar, dividir y voltear aristas) que usan Reducir y Remallar."""

    def __init__(self, v, c, g):
        self.v = np.array(v, float)
        self.nv = len(self.v)
        self.c = [list(f) for f in np.asarray(c).tolist()]
        self.g = list(np.asarray(g).tolist())
        self.viva = [True] * len(self.c)
        self.vivo = [True] * self.nv
        self.fijo = [False] * self.nv
        self.vf = [set() for _ in range(self.nv)]
        for i, f in enumerate(self.c):
            for x in f:
                self.vf[x].add(i)
        self.rasgo, self.vr = set(), {}      # aristas (a<b) a respetar y sus vecinos por vértice
        self.area_min = (1e-9 * (_diagonal(self.v) or 1.0)) ** 2

    def _nuevo_vertice(self, p):
        if self.nv == len(self.v):
            self.v = np.vstack([self.v, np.zeros((max(self.nv, 16), 3))])
        self.v[self.nv] = p
        self.nv += 1
        self.vf.append(set())
        self.vivo.append(True)
        self.fijo.append(False)
        return self.nv - 1

    def poner_rasgo(self, a, b):
        self.rasgo.add((min(a, b), max(a, b)))
        self.vr.setdefault(a, set()).add(b)
        self.vr.setdefault(b, set()).add(a)

    def _quitar_rasgo(self, a, b):
        self.rasgo.discard((min(a, b), max(a, b)))
        self.vr.get(a, set()).discard(b)
        self.vr.get(b, set()).discard(a)

    def es_rasgo(self, a, b):
        return (min(a, b), max(a, b)) in self.rasgo

    def grado_rasgo(self, a):
        return len(self.vr.get(a, ()))

    def vecinos(self, a):
        s = set()
        for f in self.vf[a]:
            s.update(self.c[f])
        s.discard(a)
        return s

    def en_borde(self, a):
        return any(len(self.vf[a] & self.vf[b]) == 1 for b in self.vecinos(a))

    def _opuesto(self, f, x, y):
        cf = self.c[f]
        for r in range(3):
            if cf[r] == x and cf[(r + 1) % 3] == y:
                return cf[(r + 2) % 3]
        return None

    def _sin_pliegues(self, caras, mover, p, umbral=0.2):
        if not caras:
            return True
        F = np.array([self.c[f] for f in caras])
        P = self.v[F]
        Q = P.copy()
        for x in mover:
            Q[F == x] = p
        antes = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        despues = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
        la, ld = np.linalg.norm(antes, axis=1), np.linalg.norm(despues, axis=1)
        return bool(np.all((ld > self.area_min) & (np.einsum("ij,ij->i", antes, despues) > umbral * la * ld)))

    def colapsable(self, a, b, p):
        comunes = self.vf[a] & self.vf[b]
        if len(comunes) not in (1, 2):
            return False
        opuestos = {x for f in comunes for x in self.c[f]} - {a, b}
        na, nb = self.vecinos(a), self.vecinos(b)
        if (na & nb) != opuestos or len((na | nb) - {a, b}) < 3:
            return False
        if len(comunes) == 2 and self.en_borde(a) and self.en_borde(b):
            return False
        if any(len(self.vecinos(o)) <= 3 for o in opuestos):
            return False
        return self._sin_pliegues(list((self.vf[a] | self.vf[b]) - comunes), (a, b), p)

    def colapsar(self, a, b, p):
        """Une b en a (a queda en p). Devuelve cuántas caras desaparecen."""
        comunes = self.vf[a] & self.vf[b]
        for f in comunes:
            self.viva[f] = False
            for x in self.c[f]:
                self.vf[x].discard(f)
        for f in self.vf[b]:
            cf = self.c[f]
            cf[cf.index(b)] = a
            self.vf[a].add(f)
        self.vf[b] = set()
        self.vivo[b] = False
        self.v[a] = p
        for x in self.vr.pop(b, set()):
            self._quitar_rasgo(b, x)
            if x != a:
                self.poner_rasgo(a, x)
        return len(comunes)

    def dividir(self, a, b):
        m = self._nuevo_vertice((self.v[a] + self.v[b]) / 2)
        for f in list(self.vf[a] & self.vf[b]):
            cf = self.c[f]
            r = next(r for r in range(3) if {cf[r], cf[(r + 1) % 3]} == {a, b})
            x, y, z = cf[r], cf[(r + 1) % 3], cf[(r + 2) % 3]
            self.c[f] = [x, m, z]
            self.vf[y].discard(f)
            self.vf[m].add(f)
            self.c.append([m, y, z])
            self.g.append(self.g[f])
            self.viva.append(True)
            for w in (m, y, z):
                self.vf[w].add(len(self.c) - 1)
        if self.es_rasgo(a, b):
            self._quitar_rasgo(a, b)
            self.poner_rasgo(a, m)
            self.poner_rasgo(m, b)
        return m

    def voltear(self, a, b):
        comunes = list(self.vf[a] & self.vf[b])
        if len(comunes) != 2:
            return False
        f1, f2 = comunes
        o1 = self._opuesto(f1, a, b)
        if o1 is None:
            f1, f2 = f2, f1
            o1 = self._opuesto(f1, a, b)
        o2 = self._opuesto(f2, b, a)
        if o1 is None or o2 is None or o1 == o2 or o2 in self.vecinos(o1):
            return False
        nuevas = [[a, o2, o1], [o2, b, o1]]
        P = self.v[np.array([self.c[f1], self.c[f2]])]
        n_viejo = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]).sum(0)
        Q = self.v[np.array(nuevas)]
        n_nuevo = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
        largo = np.linalg.norm(n_nuevo, axis=1)
        if np.any(largo <= self.area_min) or np.any(n_nuevo @ n_viejo <= 0.3 * largo * np.linalg.norm(n_viejo)):
            return False
        self.c[f1], self.c[f2] = nuevas
        self.vf[b].discard(f1)
        self.vf[o2].add(f1)
        self.vf[a].discard(f2)
        self.vf[o1].add(f2)
        return True

    def caras_vivas(self):
        return np.array([f for f, viva in zip(self.c, self.viva, strict=True) if viva], np.int64).reshape(-1, 3)

    def aristas(self):
        F = self.caras_vivas()
        e = np.sort(F[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
        return np.unique(e, axis=0)

    def exportar(self):
        g = np.array([x for x, viva in zip(self.g, self.viva, strict=True) if viva], np.int64)
        return _compactar(self.v[:self.nv], self.caras_vivas(), g)


def _optimo_qem(Q, pa, pb):
    """Costo y punto óptimo de colapsar aristas con cuádricas Q (Kx4x4): resuelve el sistema 3x3 y, si es
    singular, elige entre los extremos y el punto medio."""
    A, b, cc = Q[:, :3, :3], Q[:, :3, 3], Q[:, 3, 3]

    def costo(p):
        return np.einsum("ki,kij,kj->k", p, A, p) + 2 * np.einsum("ki,ki->k", b, p) + cc

    medio = (pa + pb) / 2
    escala = np.maximum(np.einsum("kii->k", A) / 3, 1e-300)
    ok = np.abs(np.linalg.det(A)) > 1e-9 * escala ** 3
    opt = medio.copy()
    if ok.any():
        opt[ok] = np.linalg.solve(A[ok], -b[ok][..., None])[..., 0]
    ok &= np.linalg.norm(opt - medio, axis=1) <= 2 * np.linalg.norm(pb - pa, axis=1)
    candidatos = [pa, pb, medio, opt]
    costos = np.stack([costo(p) for p in candidatos])
    costos[3, ~ok] = np.inf
    mejor = np.argmin(costos, axis=0)
    puntos = np.stack(candidatos)[mejor, np.arange(len(pa))]
    return np.maximum(costos[mejor, np.arange(len(pa))], 0.0), puntos


def _cuadricas(v, c, g, peso=1e3):
    """Cuádricas de error por vértice: planos de las caras + planos de penalización perpendiculares en los
    bordes abiertos y en los bordes entre grupos (para que no se deformen)."""
    nf = np.cross(v[c[:, 1]] - v[c[:, 0]], v[c[:, 2]] - v[c[:, 0]])
    largo = np.linalg.norm(nf, axis=1, keepdims=True)
    largo[largo == 0] = 1.0
    nf = nf / largo
    planos = np.c_[nf, -np.einsum("ij,ij->i", nf, v[c[:, 0]])]
    Q = np.zeros((len(v), 4, 4))
    K = planos[:, :, None] * planos[:, None, :]
    for k in range(3):
        np.add.at(Q, c[:, k], K)
    topo = _Topo(c, len(v))
    libres = np.flatnonzero(topo.cuenta[topo.inv] == 1)
    f1, f2, _, _ = topo.pares()
    distintos = np.flatnonzero(g[f1] != g[f2])
    h1 = topo.h1[topo.cuenta[topo.inv[topo.h1]] == 2]
    h2 = topo.h2[topo.cuenta[topo.inv[topo.h2]] == 2]
    hes = np.r_[libres, h1[distintos], h2[distintos]]
    if len(hes):
        a, b = topo.he[hes, 0], topo.he[hes, 1]
        pn = np.cross(v[b] - v[a], nf[hes // 3])
        lp = np.linalg.norm(pn, axis=1, keepdims=True)
        lp[lp == 0] = 1.0
        pn = pn / lp
        pl = np.c_[pn, -np.einsum("ij,ij->i", pn, v[a])]
        Kp = peso * pl[:, :, None] * pl[:, None, :]
        np.add.at(Q, a, Kp)
        np.add.at(Q, b, Kp)
    return Q


def reducir(m, *, objetivo_caras=None, proporcion=None, tolerancia=None, preservar_bordes=True):
    """Reducir [MESH-REDUCE]: decimación por colapso de aristas con error cuadrático (Garland-Heckbert).
    Tipos de Fusion: Face Count (`objetivo_caras`), Proportion (`proporcion` 0-1 de las caras actuales) y
    Tolerance (`tolerancia`: desvío máximo en mm; se puede combinar con los otros como segundo límite).
    Los bordes entre grupos se protegen con planos de penalización; con `preservar_bordes` los bordes
    abiertos no se tocan. Si no quedan colapsos válidos puede terminar por encima del objetivo."""
    if objetivo_caras is None and proporcion is None and tolerancia is None:
        raise geo.ErrorGeometria("Sin objetivo_caras, proporcion ni tolerancia.")
    M = len(m.caras)
    if not M:
        raise geo.ErrorGeometria("La malla está vacía.")
    if proporcion is not None and not 0 < proporcion <= 1:
        raise geo.ErrorGeometria("La proporción tiene que estar entre 0 y 1.")
    if objetivo_caras is not None and objetivo_caras < 4:
        raise geo.ErrorGeometria("El objetivo necesita al menos 4 caras.")
    if tolerancia is not None and tolerancia < 0:
        raise geo.ErrorGeometria("La tolerancia no puede ser negativa.")
    objetivo = 4
    if proporcion is not None:
        objetivo = max(4, int(round(M * proporcion)))
    elif objetivo_caras is not None:
        objetivo = int(objetivo_caras)
    tol2 = np.inf if tolerancia is None else float(tolerancia) ** 2
    if objetivo >= M and tolerancia is None:
        return m.copia()
    base = _sin_degenerados(m)
    v, c, g = base.vertices, base.caras, base.grupos
    ed = _Editor(v, c, g)
    Q = _cuadricas(v, c, g)
    frontera = np.zeros(len(v), bool)
    if preservar_bordes:
        frontera[_Topo(c, len(v)).libres().ravel()] = True
    version = [0] * len(v)
    contador = itertools.count()
    aristas = np.unique(np.sort(_medias_aristas(c), axis=1), axis=0)
    costos, puntos = _optimo_qem(Q[aristas[:, 0]] + Q[aristas[:, 1]], v[aristas[:, 0]], v[aristas[:, 1]])
    monton = [(cst, next(contador), a, b, 0, 0, p) for cst, (a, b), p in
              zip(costos.tolist(), aristas.tolist(), puntos, strict=True)]
    heapq.heapify(monton)
    vivas = len(c)
    while vivas > objetivo and monton:
        cst, _, a, b, va, vb, p = heapq.heappop(monton)
        if not (ed.vivo[a] and ed.vivo[b]) or version[a] != va or version[b] != vb:
            continue
        if cst > tol2:
            break
        if frontera[a] or frontera[b] or not ed.colapsable(a, b, p):
            continue
        vivas -= ed.colapsar(a, b, p)
        Q[a] += Q[b]
        version[a] += 1
        version[b] = -1
        vec = [x for x in ed.vecinos(a) if ed.vivo[x]]
        if vec:
            cs, ps = _optimo_qem(Q[a][None] + Q[vec], np.repeat(ed.v[a][None], len(vec), 0), ed.v[vec])
            for x, cx, px in zip(vec, cs.tolist(), ps, strict=True):
                heapq.heappush(monton, (cx, next(contador), a, x, version[a], version[x], px))
    return ed.exportar()


# ---------------------------------------------------------------- remallado isótropo
def _mas_cercano_tri(p, a, b, c):
    """Punto más cercano de cada triángulo (a, b, c) a cada punto p (Ericson, vectorizado)."""
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = np.einsum("ij,ij->i", ab, ap), np.einsum("ij,ij->i", ac, ap)
    bp = p - b
    d3, d4 = np.einsum("ij,ij->i", ab, bp), np.einsum("ij,ij->i", ac, bp)
    cp = p - c
    d5, d6 = np.einsum("ij,ij->i", ab, cp), np.einsum("ij,ij->i", ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    with np.errstate(divide="ignore", invalid="ignore"):
        denom = va + vb + vc
        res = a + ab * (vb / denom)[:, None] + ac * (vc / denom)[:, None]
        hecho = np.zeros(len(p), bool)
        casos = [
            ((d1 <= 0) & (d2 <= 0), a),
            ((d3 >= 0) & (d4 <= d3), b),
            ((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + ab * (d1 / (d1 - d3))[:, None]),
            ((d6 >= 0) & (d5 <= d6), c),
            ((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + ac * (d2 / (d2 - d6))[:, None]),
            ((va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0), b + (c - b) * ((d4 - d3) / ((d4 - d3) + (d5 - d6)))[:, None]),
        ]
        for mascara, valor in casos:
            sel = mascara & ~hecho
            res[sel] = valor[sel]
            hecho |= sel
    return res


def _partir_largos(T, largo, maximo):
    """Parte los triángulos T (K×3×3) por la mitad de su arista más larga hasta que ninguna pase de `largo`, sin
    cambiar la superficie. Si los pedazos pasarían de `maximo`, deja el resto sin partir."""
    listos, hechos = [], 0
    while len(T):
        L = np.linalg.norm(T[:, [1, 2, 0]] - T, axis=2)          # aristas 0-1, 1-2 y 2-0
        j = L.argmax(1)
        ok = ~(L[np.arange(len(T)), j] > largo)
        listos.append(T[ok])
        hechos += int(ok.sum())
        T, j = T[~ok], j[~ok]
        if hechos + 2 * len(T) > maximo:
            listos.append(T)
            break
        R = np.take_along_axis(T, ((np.arange(3) + j[:, None]) % 3)[:, :, None], axis=1)   # la más larga: 0-1
        m = (R[:, 0] + R[:, 1]) / 2
        T = np.concatenate([np.stack([R[:, 0], m, R[:, 2]], 1), np.stack([m, R[:, 1], R[:, 2]], 1)])
    return np.concatenate(listos)


class _Referencia:
    """Superficie de referencia para proyectar puntos (punto más cercano entre los k triángulos de centro
    más próximo). Con `largo`, antes se parten los triángulos con aristas de más de 2·largo (la superficie es la
    misma): en las astillas de un teselado (un cilindro tiene triángulos de 100 × 2 mm) el centro más próximo no es
    el del triángulo más cercano y se proyectaba sobre otro. Medido, cilindro R20 × 100 teselado (232 triángulos):
    con longitud 2,5 terminaba con 2,2 veces los triángulos estimados en 14 s y ahora con 1,06 veces en 5,5 s; con
    longitud 1, 5,3 veces en 195 s contra 1,02 veces en 48 s."""

    def __init__(self, v, c, k=10, largo=None):
        from scipy.spatial import cKDTree
        self.tris = v[c] if largo is None else _partir_largos(v[c], 2 * largo, 2 * TRIANGULOS_MAXIMOS_REMALLADO)
        self.arbol = cKDTree(self.tris.mean(1))
        self.k = min(k, len(self.tris))

    def mas_cercano(self, puntos):
        _, idx = self.arbol.query(puntos, k=self.k)
        idx = np.asarray(idx).reshape(len(puntos), self.k)
        P = np.repeat(puntos, self.k, axis=0)
        T = self.tris[idx.ravel()]
        Q = _mas_cercano_tri(P, T[:, 0], T[:, 1], T[:, 2])
        d = np.linalg.norm(Q - P, axis=1).reshape(-1, self.k)
        j = np.argmin(d, axis=1)
        filas = np.arange(len(puntos))
        return d[filas, j], Q.reshape(-1, self.k, 3)[filas, j]


def _relajar(ed, ref, bordes_fijos, pasos):
    """Suavizado tangencial (con proyección sobre `ref`) o, sin referencia, laplaciano (membrana)."""
    F = ed.caras_vivas()
    n = ed.nv
    e = np.unique(np.sort(F[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1), axis=0)
    from scipy.sparse import coo_matrix
    A = coo_matrix((np.ones(2 * len(e)), (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()
    grado = np.asarray(A.sum(1)).ravel()
    he = F[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    clave = np.minimum(he[:, 0], he[:, 1]) * n + np.maximum(he[:, 0], he[:, 1])
    _, inv, cuenta = np.unique(clave, return_inverse=True, return_counts=True)
    borde = np.zeros(n, bool)
    borde[he[cuenta[inv.reshape(-1)] == 1].ravel()] = True
    libres = (grado > 0) & ~np.array(ed.fijo) & ~np.array([ed.grado_rasgo(i) > 0 for i in range(n)])
    if bordes_fijos:
        libres &= ~borde
    if not libres.any():
        return
    V = ed.v[:n]
    for _ in range(pasos):
        centro = (A @ V) / np.maximum(grado, 1)[:, None]
        d = centro - V
        if ref is not None:
            nv = np.zeros((n, 3))
            nf = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
            for k in range(3):
                np.add.at(nv, F[:, k], nf)
            nv /= np.maximum(np.linalg.norm(nv, axis=1, keepdims=True), 1e-300)
            d -= np.einsum("ij,ij->i", d, nv)[:, None] * nv
        V[libres] += 0.5 * d[libres]
        if ref is not None:
            V[libres] = ref.mas_cercano(V[libres])[1]


class _Desborde(Exception):
    """La división de una vuelta pasó el techo de caras vivas (args[0]: cuántas había)."""


def _remallar_nucleo(ed, largo, iteraciones, ref, bordes_fijos, pasos_relajar=1, techo=None):
    alto, bajo = 4 / 3 * largo, 4 / 5 * largo
    for _ in range(iteraciones):
        for _ronda in range(_RONDAS_DIVISION):                   # dividir aristas largas
            e = ed.aristas()
            L = np.linalg.norm(ed.v[e[:, 0]] - ed.v[e[:, 1]], axis=1)
            sel = np.flatnonzero(L > alto)
            if not len(sel):
                break
            # lo que crece es la división (puede duplicar las caras en cada ronda): se mira en cada corte, y como al
            # dividir no muere ninguna cara, las vivas son len(ed.c) menos las muertas de antes
            tope = math.inf if techo is None else techo + len(ed.c) - sum(ed.viva)
            for a, b in e[sel[np.argsort(-np.round(L[sel], 9), kind="stable")]].tolist():
                comunes = ed.vf[a] & ed.vf[b]
                if not comunes or (bordes_fijos and len(comunes) == 1):
                    continue
                ed.dividir(a, b)
                if len(ed.c) > tope:
                    raise _Desborde(techo + len(ed.c) - tope)
        e = ed.aristas()                                         # colapsar aristas cortas
        L = np.linalg.norm(ed.v[e[:, 0]] - ed.v[e[:, 1]], axis=1)
        sel = np.flatnonzero(L < bajo)
        for a, b in e[sel[np.argsort(np.round(L[sel], 9), kind="stable")]].tolist():
            if not (ed.vivo[a] and ed.vivo[b]) or not (ed.vf[a] & ed.vf[b]):
                continue
            if np.linalg.norm(ed.v[a] - ed.v[b]) >= bajo:
                continue
            quitar_a, quitar_b = _removible(ed, a, b, bordes_fijos), _removible(ed, b, a, bordes_fijos)
            if quitar_b:
                queda, sale = a, b
            elif quitar_a:
                queda, sale = b, a
            else:
                continue
            ambos_libres = quitar_a and quitar_b and ed.grado_rasgo(a) == 0 and ed.grado_rasgo(b) == 0
            p = (ed.v[a] + ed.v[b]) / 2 if ambos_libres else ed.v[queda].copy()
            vec = list((ed.vecinos(a) | ed.vecinos(b)) - {a, b})
            if np.any(np.linalg.norm(ed.v[vec] - p, axis=1) > alto):
                continue
            if ed.colapsable(queda, sale, p):
                ed.colapsar(queda, sale, p)
        for a, b in ed.aristas().tolist():                       # voltear hacia valencia 6 (4 en el borde)
            if ed.es_rasgo(a, b):
                continue
            comunes = list(ed.vf[a] & ed.vf[b])
            if len(comunes) != 2 or ed.g[comunes[0]] != ed.g[comunes[1]]:
                continue
            o = [x for f in comunes for x in ed.c[f] if x not in (a, b)]
            if len(o) != 2:
                continue
            val = [len(ed.vecinos(x)) for x in (a, b, o[0], o[1])]
            obj = [4 if ed.en_borde(x) else 6 for x in (a, b, o[0], o[1])]
            antes = sum(abs(x - y) for x, y in zip(val, obj, strict=True))
            val = [val[0] - 1, val[1] - 1, val[2] + 1, val[3] + 1]
            if sum(abs(x - y) for x, y in zip(val, obj, strict=True)) < antes:
                ed.voltear(a, b)
        _relajar(ed, ref, bordes_fijos, pasos_relajar)


def _removible(ed, x, otro, bordes_fijos):
    """¿Se puede eliminar x colapsándolo sobre `otro` sin romper rasgos ni bordes fijos?"""
    if ed.fijo[x] or (bordes_fijos and ed.en_borde(x)):
        return False
    grado = ed.grado_rasgo(x)
    return grado == 0 or (grado == 2 and ed.es_rasgo(x, otro))


def _preparar_rasgos(ed, m, *, preservar_bordes, angulo_vivo):
    """Marca como rasgo los bordes entre grupos, las aristas vivas (> angulo_vivo) y, si el borde no se
    congela, los bordes abiertos; fija las esquinas y los vértices no-manifold."""
    topo = _Topo(m.caras, len(m.vertices))
    f1, f2, _, arista = topo.pares()
    marcar = m.grupos[f1] != m.grupos[f2]
    if angulo_vivo is not None:
        n = m.normales_caras()
        marcar |= np.einsum("ij,ij->i", n[f1], n[f2]) < math.cos(math.radians(angulo_vivo))
    ids = arista[marcar].tolist()
    if not preservar_bordes:
        ids += np.flatnonzero(topo.cuenta == 1).tolist()
    for a, b in topo.aristas[ids].tolist():
        ed.poner_rasgo(a, b)
    for x in topo.aristas[topo.cuenta > 2].ravel().tolist():
        ed.fijo[x] = True
    for x in list(ed.vr):
        if ed.grado_rasgo(x) not in (0, 2):
            ed.fijo[x] = True


# Triángulos máximos que puede dar un remallado (estimados antes de calcular): ≈ 45 s en esta implementación
# (medido: 0,4 ms por triángulo; densidad 20 en una esfera dio 101.106 triángulos en 44 s).
TRIANGULOS_MAXIMOS_REMALLADO = 100_000
# Techos por si el estimado se queda corto. Las primeras vueltas dividen de más y colapsan en las siguientes; con
# astillas (teselados de cilindros) mucho más. Medido: un cilindro R20 × 100 con estimado 95.000 llegó a 494.560 caras
# en medio de la 1.ª vuelta, terminó las vueltas con 233.742 · 211.780 · 143.312 · 114.772 y dio 104.810 (107 s,
# 1,2 GB el proceso); una barra R5 × 300 (refinamiento alto, agujas de 300 × 0,5 mm) con estimado 20.000 duplicaba las
# caras en cada ronda hasta 1.183.380 (1 GB) y habría tardado 172 s. El resultado dio entre 0,92 y 1,14 veces el
# estimado (y 2 veces en esa barra con estimado 5.000). La división nunca pasa de TECHO_TRANSITORIO caras vivas (se mira
# en cada corte: memoria), el resultado no pasa de TECHO_REMALLADO, y desde la 2.ª vuelta, si la cuenta crece a un
# ritmo que la llevaría por encima de TECHO_REMALLADO al final, se corta ahí.
TECHO_TRANSITORIO = 600_000
TECHO_REMALLADO = 130_000
_RONDAS_DIVISION = 12        # rondas de división de aristas largas por vuelta (_remallar_nucleo)
# Caras máximas al terminar la división de la 1.ª vuelta (_pico_division, calculado antes de remallar). En las astillas
# de un teselado CAD (triángulos largos y finos) esa división pasa de largo el resultado y es lo que más tarda: el
# tiempo es ≈ 0,1 s por cada 1.000 caras del pico más ≈ 0,26 s por cada 1.000 del resultado. Medido (teselado y
# densidad → pico, tiempo): barra R5 × 300 alto, 500 → 131.420, 16,5 s; 1000 → 393.928, 49,8 s; 2350 → 394.004, 56 s;
# cilindro R20 × 100 medio, 1000 → 124.008, 25,8 s; 4000 → 494.560, 106 s; esfera R10 medio, 19 → 120.476, 37,6 s.
PICO_MAXIMO_REMALLADO = 150_000


def _pico_division(T, fijas, alto, rondas, maximo):
    """Caras que deja la división de aristas largas de la 1.ª vuelta de _remallar_nucleo sobre los triángulos T (K×3×3),
    sin el editor: cada triángulo se divide solo (una arista se parte igual desde sus dos caras). Por ronda se parten
    las aristas de más de `alto` que había al empezarla, de la más larga a la más corta; `fijas` (K×3, arista j =
    vértices j y j+1) son los bordes que no se dividen. Da lo mismo que el editor (medido en barras, cilindros, toros
    y esferas teselados). Deja de contar al pasar de `maximo`."""
    hechos = 0
    for _ in range(rondas):
        L = np.linalg.norm(T[:, [1, 2, 0]] - T, axis=2)
        pend = (L > alto) & ~fijas
        listos = ~pend.any(1)
        hechos += int(listos.sum())
        T, fijas, pend, L = T[~listos], fijas[~listos], pend[~listos], L[~listos]
        while len(T) and pend.any():
            si = pend.any(1)
            quietos = (T[~si], fijas[~si], pend[~si], L[~si])
            j = np.where(pend[si], L[si], -1.0).argmax(1)
            rot = (np.arange(3) + j[:, None]) % 3                   # la arista que se parte queda como la 0 (x, y)
            t = np.take_along_axis(T[si], rot[:, :, None], 1)
            f, p, lg = (np.take_along_axis(a[si], rot, 1) for a in (fijas, pend, L))
            x, y, z = t[:, 0], t[:, 1], t[:, 2]
            m = (x + y) / 2
            mz, no = np.linalg.norm(z - m, axis=1), np.zeros(len(t), bool)
            hijo_a = (np.stack([x, m, z], 1), np.stack([no, no, f[:, 2]], 1), np.stack([no, no, p[:, 2]], 1),
                      np.stack([lg[:, 0] / 2, mz, lg[:, 2]], 1))            # [x, m, z]
            hijo_b = (np.stack([m, y, z], 1), np.stack([no, f[:, 1], no], 1), np.stack([no, p[:, 1], no], 1),
                      np.stack([lg[:, 0] / 2, lg[:, 1], mz], 1))            # [m, y, z]
            T, fijas, pend, L = (np.concatenate(x3) for x3 in zip(quietos, hijo_a, hijo_b, strict=True))
            if hechos + len(T) > maximo:
                return hechos + len(T)
        if not len(T):
            break
    return hechos + len(T)


def _excedente_bordes(bordes, largo):
    """Triángulos de más por ronda de división que dejan los bordes abiertos fijos («Preservar bordes») de largos
    `bordes` con el largo objetivo `largo`. Un borde de n aristas máximas (n = largo del borde / (4/3 · largo)) no se
    divide: con n > 2 el triángulo que lo toca siempre tiene otra arista larga, que se divide en cada ronda y llena de
    triángulos los extremos (abanicos); con n > 1,5 las tiras angostas ya crecen algo. Medido por ronda y por borde
    (tiras de 1 mm de ancho, el peor caso, y placas): 0,09 con n = 1,9 y 2,05; 0,28 con 2,8; 0,54 a 1,1 con 2,98;
    2,05 con 3,3; 2,8 con 4; 4,3 con 5; 11,4 con 8; 29 con 15. Se suma 0,15 + n · mín(0,6 · (n − 2), n / 4), que
    queda por encima de todo eso (al menos 1,3 veces)."""
    n = np.asarray(bordes, float) / (4 / 3 * largo)
    n = n[n > 1.5]
    return float((0.15 + n * np.minimum(0.6 * np.maximum(n - 2, 0.0), n / 4)).sum())


def _estimado_remallado(area, bordes, largo, rondas):
    """Triángulos que dará el remallado: área / área de un equilátero de lado `largo` más el excedente de los bordes
    fijos en las `rondas` de división. Medido: lo real dio entre 0,92 y 1,14 veces esto (esfera, cubo, caja y
    cilindro teselados, casquete abierto) y menos en las tiras y placas con bordes fijos largos."""
    return area / (math.sqrt(3) / 4) / largo / largo + rondas * _excedente_bordes(bordes, largo)


class _RemalladoExcesivo(geo.ErrorGeometria):
    """El remallado pasaría (o pasó) del tope; `triangulos` (o `pico_maximo`, si lo que se pasa es el pico de la
    división) deja que Reparar › Reconstruir dé su propio consejo."""

    def __init__(self, mensaje, triangulos=None, pico_maximo=None):
        super().__init__(mensaje)
        self.triangulos = triangulos
        self.pico_maximo = pico_maximo


_POR_BORDES = "con «Preservar bordes» los bordes abiertos largos no se dividen y sus extremos se llenan de triángulos"


def _miles(n):
    return f"{n:,.0f}".replace(",", ".")


def _tres_cifras(x, abajo):
    """x con 3 cifras significativas, redondeado hacia abajo o hacia arriba (el lado que entra en el tope)."""
    e = 10.0 ** (math.floor(math.log10(x)) - 2)
    v = (math.floor(x / e) if abajo else math.ceil(x / e)) * e
    return _miles(v) if v >= 1000 else f"{v:.3g}".replace(".", ",")


def _exigir_tamano_remallado(area, bordes, largo, rondas, densidad, longitud, pico=None, pico_maximo=None):
    """Frena antes de calcular si el estimado (_estimado_remallado) pasa de TRIANGULOS_MAXIMOS_REMALLADO o, con
    `pico` (largo → caras al terminar la división de la 1.ª vuelta, ver _pico_division), si ese pico pasa de
    `pico_maximo`. El consejo da el largo (o la densidad) con que entra en los dos topes, contando los bordes fijos."""
    maximo = TRIANGULOS_MAXIMOS_REMALLADO
    estimado = _estimado_remallado(area, bordes, largo, rondas)
    pico0 = pico(largo) if pico is not None else 0
    if estimado <= maximo and pico0 <= (pico_maximo or 0):
        return
    hi = largo
    if estimado > maximo:
        lo, hi = largo, 2 * largo       # el estimado baja al subir el largo: se busca el largo más chico que entra
        while _estimado_remallado(area, bordes, hi, rondas) > maximo:
            lo, hi = hi, 2 * hi
        for _ in range(60):
            medio = (lo + hi) / 2
            lo, hi = (lo, medio) if _estimado_remallado(area, bordes, medio, rondas) <= maximo else (medio, hi)
    if pico is not None and pico(hi) > pico_maximo:     # el pico también baja al subir el largo (por escalones)
        lo, hi = hi, 2 * hi
        while pico(hi) > pico_maximo:
            lo, hi = hi, 2 * hi
        for _ in range(16):    # sobra para 3 cifras; cada vuelta simula la división (≈ 0,1 s)
            medio = (lo + hi) / 2
            lo, hi = (lo, medio) if pico(medio) <= pico_maximo else (medio, hi)
    if longitud is not None:
        numero = f"subí la longitud a {_tres_cifras(hi, abajo=False)} mm o más"
    else:   # largo = media / √densidad → la densidad que da `hi` es densidad · (largo / hi)²
        numero = f"bajá la densidad a {_tres_cifras(densidad * (largo / hi) ** 2, abajo=True)} o menos"
    if estimado <= maximo:      # el pico se deja de contar al pasar el máximo: no se da una cuenta
        raise _RemalladoExcesivo(f"El remallado pasaría de {_miles(pico_maximo)} triángulos (el máximo) al dividir las "
                                 f"aristas largas (astillas de un teselado: triángulos largos y finos): {numero}.",
                                 pico_maximo=pico_maximo)
    solo_area = _estimado_remallado(area, (), largo, rondas)
    consejo = f"{_POR_BORDES}: desactivalo o {numero}" if solo_area <= maximo else numero
    raise _RemalladoExcesivo(f"El remallado daría unos {_miles(estimado)} triángulos y el máximo es "
                             f"{_miles(maximo)}: {consejo}.", estimado)


def remallar(m, *, densidad=1.0, longitud=None, preservar_bordes=True, preservar_aristas_vivas=True,
             angulo_vivo=30.0, iteraciones=5):
    """Remallar uniforme [MESH-REMESH] (remallado isótropo tipo Botsch-Kobbelt): divide aristas largas,
    colapsa cortas, voltea aristas hacia valencia 6 y relaja los vértices en el plano tangente,
    proyectándolos sobre la malla original. `densidad` > 1 da más caras (largo objetivo = largo medio /
    √densidad); `longitud` fija el largo objetivo en mm. Preserva los bordes entre grupos, las aristas
    vivas (Preserve Sharp Edges, > `angulo_vivo`) y, con `preservar_bordes`, los bordes abiertos intactos.
    Si el estimado pasa de TRIANGULOS_MAXIMOS_REMALLADO triángulos, o la división de la 1.ª vuelta pasaría de
    PICO_MAXIMO_REMALLADO (astillas de un teselado, ver _pico_division), falla antes de calcular. Si igual crece de más,
    se corta (ver TECHO_TRANSITORIO): el resultado nunca tiene más de TECHO_REMALLADO triángulos (salvo que la malla
    de entrada ya tuviera más). Si el volumen de una malla cerrada cambia más de AVISO_VOLUMEN, avisa (AvisoMalla):
    aristas largas contra paredes finas o curvas cerradas."""
    if not len(m.caras):
        raise geo.ErrorGeometria("La malla está vacía.")
    if not (densidad > 0 and math.isfinite(densidad)) or \
            (longitud is not None and not (longitud > 0 and math.isfinite(longitud))):
        raise geo.ErrorGeometria("Densidad y longitud positivas y finitas.")
    if iteraciones < 1:
        raise geo.ErrorGeometria("Hace falta al menos una iteración.")
    base = _sin_degenerados(m)
    if not len(base.caras) or not np.isfinite(base.vertices).all():
        raise geo.ErrorGeometria("Sin caras con área o coordenadas no finitas.")
    topo = _Topo(base.caras, len(base.vertices))
    largos = np.linalg.norm(base.vertices[topo.aristas[:, 0]] - base.vertices[topo.aristas[:, 1]], axis=1)
    largo = float(longitud) if longitud is not None else float(largos.mean()) / math.sqrt(densidad)
    bordes = largos[topo.cuenta == 1] if preservar_bordes else largos[:0]     # sin preservar, se dividen
    fijas = ((topo.cuenta[topo.inv] == 1) & preservar_bordes).reshape(-1, 3)    # aristas j, j+1 de cada cara
    pico_maximo = max(PICO_MAXIMO_REMALLADO, len(base.caras))       # una malla grande que no crece no se frena
    tris = base.vertices[base.caras]

    def pico(x):
        return _pico_division(tris, fijas, 4 / 3 * x, _RONDAS_DIVISION, pico_maximo)
    _exigir_tamano_remallado(base.area(), bordes, largo, _RONDAS_DIVISION * int(iteraciones), densidad, longitud,
                             pico, pico_maximo)
    ed = _Editor(base.vertices, base.caras, base.grupos)
    _preparar_rasgos(ed, base, preservar_bordes=preservar_bordes,
                     angulo_vivo=angulo_vivo if preservar_aristas_vivas else None)
    ref = _Referencia(base.vertices, base.caras, largo=largo)
    vueltas, antes = int(iteraciones), len(base.caras)
    for k in range(1, vueltas + 1):                     # de a una vuelta (es lo mismo) para mirar cuánto creció
        try:
            _remallar_nucleo(ed, largo, 1, ref, preservar_bordes, techo=max(TECHO_TRANSITORIO, len(base.caras)))
        except _Desborde as d:
            cortar = d.args[0]
        else:
            vivas = sum(ed.viva)
            creciendo = k > 1 and vivas > antes         # la 1.ª vuelta siempre divide de más: no cuenta
            al_final = vivas + (vueltas - k) * (vivas - antes) if creciendo else vivas    # si sigue creciendo así
            pasa = (creciendo or k == vueltas) and al_final > max(TECHO_REMALLADO, len(base.caras))
            cortar, antes = (vivas if pasa else None), vivas
        if cortar is not None:
            numero = "subí la longitud" if longitud is not None else "bajá la densidad"
            consejo = (f"{_POR_BORDES}: desactivalo o {numero}" if (bordes > 1.5 * 4 / 3 * largo).any()
                       else numero)
            raise _RemalladoExcesivo(f"El remallado se cortó en la vuelta {k} de {vueltas} con {_miles(cortar)} "
                                     f"triángulos: crece más de lo estimado (el máximo es "
                                     f"{_miles(TRIANGULOS_MAXIMOS_REMALLADO)}): {consejo}.", cortar)
    r = ed.exportar()
    _avisar_volumen(m, r, f"Remallar cambió el volumen un {{cambio}} (aristas de {largo:.3g} mm): ".replace(".", ",")
                    + "la densidad es baja para el detalle de la pieza (paredes finas, curvas cerradas); "
                    + ("bajá la longitud." if longitud is not None else "subí la densidad."))
    return r


# ---------------------------------------------------------------- cortar, vaciar, combinar
def cortar_plano(m, punto, normal, *, tipo="recortar", rellenar=True, invertir=False):
    """Corte por plano [MESH-PLANE-CUT]. tipo 'recortar' (Trim: queda el lado hacia donde apunta la normal;
    `invertir` = Flip), 'partir' (Split Body: devuelve (lado de la normal, lado opuesto)) o 'partir_caras'
    (Split Faces: una sola malla con las caras cortadas). `rellenar` tapa el corte con la triangulación
    del contorno (Fill Type 'Minimal'); la tapa es un grupo de caras nuevo."""
    if tipo not in ("recortar", "partir", "partir_caras"):
        raise geo.ErrorGeometria(f"Tipo de corte desconocido: {tipo}")
    n = np.asarray(normal, float)
    if np.linalg.norm(n) < 1e-12:
        raise geo.ErrorGeometria("La normal del plano no puede ser nula.")
    n = n / np.linalg.norm(n) * (-1.0 if invertir else 1.0)
    v, c, g = m.vertices, m.caras, m.grupos
    if not len(c):
        raise geo.ErrorGeometria("La malla está vacía.")
    N = len(v)
    d = (v - np.asarray(punto, float)) @ n
    d[np.abs(d) <= 1e-9 * max(_diagonal(v), 1.0)] = 0.0
    s = np.sign(d).astype(np.int64)
    he = _medias_aristas(c)
    cruza = s[he[:, 0]] * s[he[:, 1]] < 0
    lo, hi = np.minimum(he[cruza, 0], he[cruza, 1]), np.maximum(he[cruza, 0], he[cruza, 1])
    claves, unicas = np.unique(lo * N + hi, return_index=True)
    lo, hi = lo[unicas], hi[unicas]
    t = d[lo] / (d[lo] - d[hi])
    V = np.vstack([v, v[lo] + t[:, None] * (v[hi] - v[lo])])
    D = np.r_[d, np.zeros(len(claves))]
    nuevo = dict(zip(claves.tolist(), range(N, N + len(claves)), strict=True))
    sc = s[c]
    plana = (sc == 0).all(1)
    plana_pos = plana & (m.normales_caras(False) @ n < 0)
    pos = (((sc >= 0).all(1) & (sc > 0).any(1)) | plana_pos)
    neg = (((sc <= 0).all(1) & (sc < 0).any(1)) | (plana & ~plana_pos))
    lados = {1: ([c[pos]], [g[pos]]), -1: ([c[neg]], [g[neg]])}
    for f in np.flatnonzero(~(pos | neg)).tolist():
        cara = c[f].tolist()
        polis = {1: [], -1: []}
        for k in range(3):
            i, j = cara[k], cara[(k + 1) % 3]
            if s[i] >= 0:
                polis[1].append(i)
            if s[i] <= 0:
                polis[-1].append(i)
            if s[i] * s[j] < 0:
                q = nuevo[min(i, j) * N + max(i, j)]
                polis[1].append(q)
                polis[-1].append(q)
        for lado, poli in polis.items():
            if len(poli) >= 3:
                tri = _abanico(poli)
                lados[lado][0].append(np.array(tri, np.int64))
                lados[lado][1].append(np.full(len(tri), g[f]))
    grupo_tapa = int(g.max()) + 1

    def armar(lado, normal_tapa):
        C, G = np.vstack(lados[lado][0]), np.concatenate(lados[lado][1])
        if rellenar and len(C):
            libres = _Topo(C, len(V)).libres()
            sobre = libres[(D[libres[:, 0]] == 0) & (D[libres[:, 1]] == 0)]
            lazos = _lazos(sobre)
            if lazos:
                tapa = _triangular_lazos(V, [np.array(lz[::-1]) for lz in lazos], normal_tapa)
                C, G = np.vstack([C, tapa]), np.r_[G, np.full(len(tapa), grupo_tapa)]
        return _compactar(V, C, G)

    if tipo == "partir_caras":
        return _compactar(V, np.vstack(lados[1][0] + lados[-1][0]), np.concatenate(lados[1][1] + lados[-1][1]))
    arriba = armar(1, -n)
    if tipo == "recortar":
        if not len(arriba.caras):
            raise geo.ErrorGeometria("Del lado que se conserva no queda malla.")
        return arriba
    abajo = armar(-1, n)
    if not len(arriba.caras) or not len(abajo.caras):
        raise geo.ErrorGeometria("El plano no corta la malla.")
    return arriba, abajo


def vaciar(m, espesor, *, exigir_hueco=True):
    """Vaciar [MESH-SHELL] (aproximado): cada vértice se desplaza hacia adentro `espesor` mm (el desfase que
    mejor respeta los planos de sus caras, así las paredes planas quedan exactas), esa copia se invierte
    y se suma como cáscara interior (grupos nuevos). No resuelve autointersecciones: avisa con
    AvisoMalla si la cáscara interior se pliega o se acerca a la exterior, y falla si no puede quedar hueco
    (`exigir_hueco=False`, los pasos guardados antes de B-802: avisa y hace la malla como entonces, B-2008)."""
    if espesor <= 0:
        raise geo.ErrorGeometria("El espesor tiene que ser positivo.")
    if not m.es_cerrada():
        raise geo.ErrorGeometria("Para vaciar, la malla tiene que ser cerrada.")
    v, c, g = m.vertices, m.caras, m.grupos
    # B-802: un hueco a `espesor` de la pared no existe si la pieza mide en alguna dirección el doble o menos (ejes
    # del mundo y propios, por si está girada); antes salía una malla inválida con solo un aviso.
    puntos = v[np.unique(c)]
    ejes = np.vstack([np.eye(3), np.linalg.eigh(np.cov(puntos.T))[1].T])
    ancho = float(np.ptp(puntos @ ejes.T, axis=0).min())
    if 2 * espesor >= ancho * (1 - 1e-9):
        mensaje = f"Sin hueco: usá menos de {ancho / 2:.4g} mm."
        if exigir_hueco:
            raise geo.ErrorGeometria(mensaje)
        warnings.warn(mensaje, AvisoMalla, stacklevel=2)
    nf = m.normales_caras(False)
    nu = nf / np.maximum(np.linalg.norm(nf, axis=1), 1e-300)[:, None]
    # Pesos = ángulo de cada cara en el vértice (no depende de cómo esté teselada cada cara).
    t = v[c]
    angulos = np.zeros((len(c), 3))
    for k in range(3):
        e1, e2 = t[:, (k + 1) % 3] - t[:, k], t[:, (k + 2) % 3] - t[:, k]
        angulos[:, k] = np.arctan2(np.linalg.norm(np.cross(e1, e2), axis=1), np.einsum("ij,ij->i", e1, e2))
    A, s, normal = np.zeros((len(v), 3, 3)), np.zeros((len(v), 3)), np.zeros((len(v), 3))
    for k in range(3):
        w = angulos[:, k]
        np.add.at(A, c[:, k], w[:, None, None] * nu[:, :, None] * nu[:, None, :])
        np.add.at(s, c[:, k], w[:, None] * nu)
    # Desfase que deja cada plano vecino a `espesor` (mínimos cuadrados): exacto en aristas y esquinas.
    o = -espesor * np.einsum("nij,nj->ni", np.linalg.pinv(A, rcond=1e-2, hermitian=True), s)
    # En zonas lisas va por la normal pesada por ángulos (sin el ruido tangencial del ajuste).
    normal = s / np.maximum(np.linalg.norm(s, axis=1, keepdims=True), 1e-300)
    cos_min = np.full(len(v), np.inf)
    for k in range(3):
        np.minimum.at(cos_min, c[:, k], np.einsum("ij,ij->i", nu, normal[c[:, k]]))
    liso = cos_min > math.cos(math.radians(20))
    o[liso] = -espesor * normal[liso]
    largo = np.linalg.norm(o, axis=1)
    exceso = largo > 3 * espesor
    o[exceso] *= (3 * espesor / largo[exceso])[:, None]
    interior = v + o
    ti = interior[c]
    plegadas = int(np.count_nonzero(np.einsum("ij,ij->i", np.cross(ti[:, 1] - ti[:, 0], ti[:, 2] - ti[:, 0]), nf) <= 0))
    distancia, _ = _Referencia(v, c).mas_cercano(interior[np.unique(c)])
    if plegadas or np.any(distancia < 0.8 * espesor):
        warnings.warn(f"Vaciar: con {espesor} mm la cáscara interior se autointersecta o se pliega "
                      f"({plegadas} caras invertidas); usá un espesor menor.", AvisoMalla, stacklevel=2)
    return Malla(np.vstack([v, interior]), np.vstack([c, c[:, [0, 2, 1]] + len(v)]),
                 np.r_[g, g + int(g.max()) + 1])


def combinar(mallas, *, operacion="unir", motor="auto"):
    """Combinar [MESH-COMBINE]: la primera malla es el cuerpo objetivo y el resto herramientas.
    'unir' (Join), 'cortar' (Cut) e 'intersecar' (Intersect) son booleanas reales y exigen mallas cerradas;
    'fusionar' (Merge) junta las mallas sin tocarlas (conserva las estructuras internas).
    motor: 'manifold' (paquete manifold3d, conserva los grupos), 'brep' (kernel OpenCascade: convierte a
    sólido prismático, opera y vuelve a teselar; más lento y regenera los grupos) o 'auto'. En automático,
    una unión que conserva el área interna de un contacto sin solape se reintenta con B-rep (hasta 50.000
    triángulos por entrada), que suelda el contacto aunque las tapas tengan triangulaciones distintas."""
    mallas = list(mallas)
    if operacion not in ("unir", "cortar", "intersecar", "fusionar"):
        raise geo.ErrorGeometria(f"Operación desconocida: {operacion}")
    if motor not in ("auto", "manifold", "brep"):
        raise geo.ErrorGeometria(f"Motor desconocido: {motor}")
    if not mallas:
        raise geo.ErrorGeometria("No hay mallas para combinar.")
    if operacion == "fusionar":
        V, C, G, base, desfase = [], [], [], 0, 0
        for mm in mallas:
            V.append(mm.vertices)
            C.append(mm.caras + base)
            G.append(mm.grupos + desfase)
            base += len(mm.vertices)
            desfase = int(np.concatenate(G).max()) + 1 if len(mm.grupos) else desfase
        return Malla(np.vstack(V), np.vstack(C), np.concatenate(G))
    if len(mallas) < 2:
        raise geo.ErrorGeometria("Combinar: objetivo y 1 o más herramientas.")
    for i, mm in enumerate(mallas):
        if not mm.es_cerrada():
            raise geo.ErrorGeometria(f"La malla {i + 1} no es cerrada (estanca).")
    if motor == "manifold" and _manifold is None:
        raise geo.ErrorGeometria("Falta el paquete opcional manifold3d.")
    if motor == "brep" or _manifold is None:
        return _combinar_brep(mallas, operacion)
    resultado = _combinar_manifold(mallas, operacion)
    if motor == "auto" and operacion == "unir" and _contacto_sin_soldar(mallas, resultado):
        return _combinar_brep(mallas, operacion)
    return resultado


def _contacto_sin_soldar(mallas, resultado):
    """Manifold puede conservar ambas tapas del corte: volumen sumado y área sin quitar el contacto."""
    from scipy.spatial import cKDTree

    if not math.isclose(resultado.volumen(), sum(m.volumen() for m in mallas), rel_tol=1e-9, abs_tol=1e-9):
        return False
    area_intacta = math.isclose(resultado.area(), sum(m.area() for m in mallas), rel_tol=1e-9, abs_tol=1e-9)
    if not area_intacta and len(np.unique(_cascaras(resultado.caras, len(resultado.vertices))[0])) <= 1:
        return False
    cajas = [np.asarray(m.caja()) for m in mallas]
    for i, a in enumerate(cajas):
        for j, b in enumerate(cajas[i + 1:], i + 1):
            tolerancia = 1e-9 * max(float(np.linalg.norm(a[1] - a[0])), float(np.linalg.norm(b[1] - b[0])), 1.0)
            if np.all(np.minimum(a[1], b[1]) - np.maximum(a[0], b[0]) >= -tolerancia):
                distancias, _ = cKDTree(mallas[i].vertices).query(mallas[j].vertices, distance_upper_bound=tolerancia)
                if np.any(np.isfinite(distancias)):
                    return True
    return False


def _combinar_manifold(mallas, operacion):
    objetos, desfase = [], 0
    for i, mm in enumerate(mallas):
        ids = mm.grupos - int(mm.grupos.min()) + desfase if i else mm.grupos - min(int(mm.grupos.min()), 0)
        desfase = int(ids.max()) + 1
        malla64 = _manifold.Mesh64(vert_properties=np.ascontiguousarray(mm.vertices),
                                   tri_verts=np.ascontiguousarray(mm.caras, dtype=np.uint64),
                                   face_id=np.ascontiguousarray(ids, dtype=np.uint64))
        obj = _manifold.Manifold(malla64)
        if obj.status() != _manifold.Error.NoError:
            raise geo.ErrorGeometria(f"manifold3d rechazó la malla {i + 1}: {obj.status().name}")
        objetos.append(obj)
    resultado = objetos[0]
    for obj in objetos[1:]:
        resultado = {"unir": resultado + obj, "cortar": resultado - obj, "intersecar": resultado ^ obj}[operacion]
    salida = resultado.to_mesh64()
    C = np.asarray(salida.tri_verts, np.int64).reshape(-1, 3)
    if not len(C):
        raise geo.ErrorGeometria("El resultado de la combinación quedó vacío.")
    V = np.asarray(salida.vert_properties, float)[:, :3]
    fid = np.asarray(salida.face_id, np.int64)
    return Malla(V, C, fid if len(fid) == len(C) else None)


def _combinar_brep(mallas, operacion):
    formas = [a_brep(mm, metodo="prismatico") for mm in mallas]
    resultado = formas[0]
    for f in formas[1:]:
        resultado = geo.booleano(resultado, f, operacion)
    if geo.esta_vacia(resultado):
        raise geo.ErrorGeometria("El resultado de la combinación quedó vacío.")
    return desde_brep(resultado, refinamiento="personalizado", desviacion=1e-3, angulo=15.0)


# ---------------------------------------------------------------- suavizar, normales, separar, escalar, alinear
def _adyacencia(v, c):
    """Matriz de vecinos con peso 1/largo de la arista (Fujiwara): con pesos iguales un vértice unido por una arista
    larga viaja hacia el otro extremo. Medido, botella reducida (caras de hasta 64 mm), Suavizar 0,5 × 5: el vértice
    que más se movía, 9,3 mm con pesos iguales y 0,82 mm con 1/largo."""
    from scipy.sparse import coo_matrix
    e = np.unique(np.sort(_medias_aristas(c), axis=1), axis=0)
    w = 1.0 / np.maximum(np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1), 1e-9 * (_diagonal(v) or 1.0))
    n = len(v)
    return coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()


def suavizar(m, *, intensidad=0.5, iteraciones=10, grupos=None):
    """Suavizar [MESH-SMOOTH] con el filtro de Taubin (λ|μ), que no encoge la malla como el laplaciano
    simple, y vecinos pesados por 1/largo de arista. `intensidad` 0-1 (Smoothness de Fusion). Los vértices de
    borde quedan fijos; con `grupos` solo se mueven los vértices rodeados por caras de esos grupos. Redondea las
    aristas vivas (las convexas pierden material y las cóncavas lo ganan): si el volumen de una malla cerrada
    cambia más de AVISO_VOLUMEN, avisa (AvisoMalla)."""
    if not 0 <= intensidad <= 1:
        raise geo.ErrorGeometria("La intensidad va de 0 a 1.")
    if iteraciones < 1:
        raise geo.ErrorGeometria("Hace falta al menos una iteración.")
    if intensidad == 0 or not len(m.caras):
        return m.copia()
    lam = 0.6 * intensidad
    mu = 1.0 / (0.1 - 1.0 / lam)
    n = len(m.vertices)
    A = _adyacencia(m.vertices, m.caras)
    peso = np.asarray(A.sum(1)).ravel()
    movibles = peso > 0
    movibles[_Topo(m.caras, n).libres().ravel()] = False
    if grupos is not None:
        fuera = ~np.isin(m.grupos, list(grupos))
        movibles[np.unique(m.caras[fuera])] = False
    v = m.vertices.copy()
    for _ in range(int(iteraciones)):
        for factor in (lam, mu):
            delta = (A @ v) / np.maximum(peso, 1e-300)[:, None] - v
            v[movibles] += factor * delta[movibles]
    r = Malla(v, m.caras, m.grupos)
    _avisar_volumen(m, r, "Suavizar cambió el volumen un {cambio}: redondea las aristas vivas (las convexas pierden "
                          "material y las cóncavas lo ganan); bajá la intensidad o las iteraciones.")
    return r


def invertir_normales(m, caras=None, grupos=None):
    """Invertir normal [MESH-REVERSE-NORMAL]: de toda la malla, de las `caras` indicadas (índices o
    máscara) o de los `grupos` indicados."""
    mascara = np.ones(len(m.caras), bool)
    if caras is not None:
        sel = np.asarray(caras)
        mascara = sel.astype(bool) if sel.dtype == bool else np.isin(np.arange(len(m.caras)), sel)
    if grupos is not None:
        mascara &= np.isin(m.grupos, list(grupos))
    return Malla(m.vertices, _invertir(m.caras, mascara), m.grupos)


def separar(m, *, tipo="cascaras", grupos=None):
    """Separar [MESH-SEPARATE]: 'cascaras' (Mesh Shells: una malla por componente conexa) o 'grupos'
    (All Face Groups: una por grupo; con `grupos`, una por grupo elegido más otra con el resto)."""
    if tipo == "cascaras":
        etiqueta = _cascaras(m.caras, len(m.vertices))[0]
    elif tipo == "grupos":
        if grupos is None:
            etiqueta = _reetiquetar(m.grupos)
        else:
            sel = list(dict.fromkeys(grupos))
            faltan = set(sel) - set(m.grupos.tolist())
            if faltan:
                raise geo.ErrorGeometria(f"La malla no tiene los grupos {sorted(faltan)}.")
            etiqueta = np.full(len(m.caras), len(sel))
            for i, gid in enumerate(sel):
                etiqueta[m.grupos == gid] = i
    else:
        raise geo.ErrorGeometria(f"Tipo de separación desconocido: {tipo}")
    if not len(m.caras):
        return []
    return [_compactar(m.vertices, m.caras[etiqueta == k], m.grupos[etiqueta == k])
            for k in range(int(etiqueta.max()) + 1) if np.any(etiqueta == k)]


def escalar(m, fx, fy=None, fz=None, punto=(0.0, 0.0, 0.0)):
    """Escalar malla [MESH-SCALE-MESH] desde `punto`: uniforme (solo fx) o no uniforme (fx, fy, fz).
    Un factor negativo espeja; las caras se reordenan para que las normales sigan hacia afuera."""
    f = np.array([fx, fx if fy is None else fy, fx if fz is None else fz], float)
    if not np.all(np.isfinite(f)) or np.any(f == 0):
        raise geo.ErrorGeometria("Escala: factores finitos y distintos de 0.")
    p = np.asarray(punto, float)
    c = m.caras if np.prod(f) > 0 else m.caras[:, [0, 2, 1]]
    return Malla((m.vertices - p) * f + p, c, m.grupos)


def _rotacion_entre(a, b):
    """Matriz de rotación que lleva el vector unitario a sobre b."""
    eje = np.cross(a, b)
    s, cos = float(np.linalg.norm(eje)), float(a @ b)
    if s < 1e-12:
        if cos > 0:
            return np.eye(3)
        perp = np.cross(a, (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0))
        perp /= np.linalg.norm(perp)
        return 2 * np.outer(perp, perp) - np.eye(3)
    k = eje / s
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + s * K + (1 - cos) * K @ K


def alinear_a_plano(m, caras, plano, *, invertir=False):
    """Alinear malla [MESH-ALIGN]: mueve el cuerpo para que las `caras` elegidas (índice o lista; su normal
    y centro promediados por área) queden apoyadas sobre `plano` (geo.Plano) con la normal opuesta a la del
    plano, o sea el cuerpo del lado hacia donde apunta el plano. `invertir` = Flip (gira 180°)."""
    idx = np.atleast_1d(np.asarray(caras, np.int64))
    if not len(idx) or idx.min() < 0 or idx.max() >= len(m.caras):
        raise geo.ErrorGeometria("Las caras elegidas no existen en la malla.")
    nf = m.normales_caras(False)[idx]
    normal = nf.sum(0)
    if np.linalg.norm(normal) < 1e-12:
        raise geo.ErrorGeometria("Las caras elegidas no definen una dirección.")
    normal /= np.linalg.norm(normal)
    areas = np.linalg.norm(nf, axis=1)
    centro = (m.triangulos()[idx].mean(1) * areas[:, None]).sum(0) / areas.sum()
    pn = np.asarray(plano.normal, float)
    R = _rotacion_entre(normal, pn if invertir else -pn)
    v = (m.vertices - centro) @ R.T + centro
    v += pn * float((np.asarray(plano.origen, float) - centro) @ pn)
    return Malla(v, m.caras, m.grupos)


def borrar_y_rellenar(m, caras, *, tipo="uniforme", densidad=1.0):
    """Borrar y rellenar [MESH-ERASE-FILL]: quita las `caras` y tapa los agujeros que eso abre.
    'minimo' (Minimal: triángulos del contorno, pueden ser largos y finos) o 'uniforme' (Uniform: además
    remalla el parche con aristas del largo del contorno / √densidad, como una membrana tensa)."""
    if tipo not in ("uniforme", "minimo"):
        raise geo.ErrorGeometria(f"Tipo de relleno desconocido: {tipo}")
    if densidad <= 0:
        raise geo.ErrorGeometria("La densidad tiene que ser positiva.")
    idx = np.unique(np.atleast_1d(np.asarray(caras, np.int64)))
    if not len(idx) or idx.min() < 0 or idx.max() >= len(m.caras):
        raise geo.ErrorGeometria("Las caras elegidas no existen en la malla.")
    quedan = np.ones(len(m.caras), bool)
    quedan[idx] = False
    if not quedan.any():
        raise geo.ErrorGeometria("No se pueden borrar todas las caras.")
    v, c, g = m.vertices, m.caras[quedan], m.grupos[quedan]
    N = len(v)
    antes = _Topo(m.caras, N).libres()
    antes = set((antes[:, 0] * N + antes[:, 1]).tolist())
    lazos = [lz for lz in _lazos(_Topo(c, N).libres())
             if any(a * N + b not in antes for a, b in zip(lz, lz[1:] + lz[:1], strict=True))]
    if tipo == "minimo":
        c, g = _rellenar_lazos(v, c, g, lazos)
        return _compactar(v, c, g)
    siguiente = int(g.max()) + 1 if len(g) else 0
    for lazo in lazos:
        tapa = _tapar_lazo(v, lazo)
        largo = float(np.mean(np.linalg.norm(v[lazo] - v[np.roll(lazo, -1)], axis=1))) / math.sqrt(densidad)
        ed = _Editor(v, tapa, np.full(len(tapa), siguiente))
        _remallar_nucleo(ed, largo, 4, None, bordes_fijos=True, pasos_relajar=10)
        F = ed.caras_vivas()
        v = ed.v[:ed.nv]
        c = np.vstack([c, F])
        g = np.r_[g, np.full(len(F), siguiente)]
        siguiente += 1
    return _compactar(v, c, g)


# ---------------------------------------------------------------- a sólido
def a_brep(m, *, metodo="facetado", max_triangulos=50000):
    """Convertir malla [MESH-CONVERT-TO-SOLID], métodos Facetado y Prismático. Facetado: una cara plana
    por triángulo, con aristas y vértices compartidos (lo mismo que coser con BRepBuilderAPI_Sewing, sin
    buscar coincidencias). Si la malla es cerrada da un sólido (las cáscaras internas quedan como huecos);
    si no, una superficie (cáscaras abiertas), como Fusion. Prismático: además une las caras coplanares
    vecinas del mismo grupo (ShapeUpgrade_UnifySameDomain; no reconoce cilindros ni conos)."""
    if metodo not in ("facetado", "prismatico"):
        raise geo.ErrorGeometria(f"Método de conversión desconocido: {metodo}")
    # B-1038: una cara con altura bajo la tolerancia del kernel deja aristas encimadas (el B-rep se autointersecta)
    base = _sin_degenerados(_corregir_degenerados(m, altura=1e-6))
    v, c, g = base.vertices, base.caras, base.grupos
    if not len(c):
        raise geo.ErrorGeometria("La malla está vacía.")
    if len(c) > max_triangulos:
        raise geo.ErrorGeometria(f"{len(c)} triángulos pasan del máximo ({max_triangulos}).")
    puntos = [gp_Pnt(*p) for p in v.tolist()]
    vertices = [BRepBuilderAPI_MakeVertex(p).Vertex() for p in puntos]
    aristas = {}
    normales = base.normales_caras()
    caras_occ = []
    for k, (a, b, cc) in enumerate(c.tolist()):
        alambre = BRepBuilderAPI_MakeWire()
        for i, j in ((a, b), (b, cc), (cc, a)):
            clave = (i, j) if i < j else (j, i)
            if clave not in aristas:
                aristas[clave] = BRepBuilderAPI_MakeEdge(vertices[clave[0]], vertices[clave[1]]).Edge()
            alambre.Add(aristas[clave])
        plano = gp_Pln(puntos[a], gp_Dir(*normales[k].tolist()))
        caras_occ.append(BRepBuilderAPI_MakeFace(plano, alambre.Wire(), True).Face())
    etiqueta, cerrada = _cascaras(c, len(v))
    constructor = BRep_Builder()
    cascaras = []
    for k in range(len(cerrada)):
        sh = TopoDS_Shell()
        constructor.MakeShell(sh)
        for f in np.flatnonzero(etiqueta == k).tolist():
            constructor.Add(sh, caras_occ[f])
        sh.Closed(bool(cerrada[k]))
        cascaras.append(sh)
    if cerrada.all() and base.es_cerrada():
        prof, padre = _anidamiento(v, c, etiqueta, cerrada)
        solidos = []
        for k in np.flatnonzero(prof % 2 == 0).tolist():
            hacer = BRepBuilderAPI_MakeSolid(cascaras[k])
            for h in np.flatnonzero(padre == k).tolist():
                hacer.Add(cascaras[h])
            solido = hacer.Solid()
            BRepLib.OrientClosedSolid_s(solido)
            solidos.append(solido)
        forma = solidos[0] if len(solidos) == 1 else geo.compuesto(solidos)
    else:
        forma = cascaras[0] if len(cascaras) == 1 else geo.compuesto(cascaras)
    if metodo == "prismatico":
        unificar = ShapeUpgrade_UnifySameDomain(forma, True, True, False)
        topo = _Topo(c, len(v))
        f1, f2, _, arista = topo.pares()
        for a, b in topo.aristas[arista[g[f1] != g[f2]]].tolist():
            unificar.KeepShape(aristas[(a, b)])
        unificar.Build()
        forma = unificar.Shape()
    if not geo.es_valida(forma):
        raise geo.ErrorGeometria("La conversión dio un cuerpo inválido.")
    return forma


# ---------------------------------------------------------------- limpieza (Malla › Limpiar de Blender)
# Las opciones replican las de Blender › Malla › Limpiar (Merge by Distance, Degenerate Dissolve, Delete Loose, Fill
# Holes, Recalculate Normals); el código es propio. «Triángulos a cuadriláteros» no está: `Malla` es solo de triángulos.
def _exigir_no_vacia(m):
    if not len(m.caras):
        raise geo.ErrorGeometria("La malla está vacía.")


def _distancia_valida(distancia, que="La distancia"):
    d = float(distancia)
    if not (d >= 0 and math.isfinite(d)):
        raise geo.ErrorGeometria(f"{que} tiene que ser 0 o más (mm).")
    return d


def fusionar_por_distancia(m, distancia=0.0):
    """Fusionar por distancia (Merge by Distance de Blender): une los vértices a `distancia` mm o menos (0 = solo los
    idénticos; en cadena: si A está cerca de B y B de C, quedan los tres en uno, en la posición del de menor índice),
    quita las caras que quedan con un vértice repetido y los vértices que ya no usa ninguna cara. Conserva los grupos."""
    _exigir_no_vacia(m)
    return _soldar(m, _distancia_valida(distancia))


def _quitar_caras_dobles(m):
    """Caras con los mismos tres vértices: si todas recorren el triángulo en el mismo sentido queda una; si hay de los
    dos sentidos (una «aleta» sin volumen) se quitan todas."""
    c = m.caras
    if len(c) < 2:
        return m
    _, inv, cuenta = np.unique(np.sort(c, axis=1), axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    if cuenta.max() < 2:
        return m
    orden = np.argsort(c, axis=1)
    par = orden[:, 1] == (orden[:, 0] + 1) % 3          # permutación par = mismo sentido que la terna ordenada
    quitar = np.zeros(len(c), bool)
    for k in np.flatnonzero(cuenta > 1).tolist():
        caras = np.flatnonzero(inv == k)
        if par[caras].all() or not par[caras].any():
            quitar[caras[1:]] = True
        else:
            quitar[caras] = True
    return _compactar(m.vertices, c[~quitar], m.grupos[~quitar])


def disolver_degenerados(m, distancia=None):
    """Disolver degenerados (Degenerate Dissolve de Blender): colapsa las aristas de largo `distancia` mm o menos (los
    extremos de cada grupo de aristas cortas se juntan en su punto medio) y arregla lo que queda sin área: quita las
    caras con un vértice repetido, voltea la arista larga de los triángulos de vértices alineados (astillas) con su
    vecina o, sin vecina, los quita, y saca las caras dobles. distancia: por defecto una millonésima de la diagonal."""
    _exigir_no_vacia(m)
    v, c, g = m.vertices, m.caras, m.grupos
    d = 1e-6 * (_diagonal(v) or 1.0) if distancia is None else _distancia_valida(distancia)
    topo = _Topo(c, len(v))
    a, b = topo.aristas[:, 0], topo.aristas[:, 1]
    cortas = np.linalg.norm(v[a] - v[b], axis=1) <= d
    if cortas.any():
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        N = len(v)
        ncomp, etiqueta = connected_components(
            coo_matrix((np.ones(int(cortas.sum())), (a[cortas], b[cortas])), shape=(N, N)), directed=False)
        suma = np.zeros((ncomp, 3))
        np.add.at(suma, etiqueta, v)
        v, c = suma / np.bincount(etiqueta, minlength=ncomp)[:, None], etiqueta[c]
    ok = (c[:, 0] != c[:, 1]) & (c[:, 1] != c[:, 2]) & (c[:, 0] != c[:, 2])
    r = _compactar(v, c[ok], g[ok])
    for _ in range(4):                                  # voltear una astilla puede dejar otra: unas pocas pasadas
        antes = len(r.caras)
        r = _corregir_degenerados(r)
        if len(r.caras) == antes and not np.any(r.areas_caras() <= (1e-9 * (_diagonal(r.vertices) or 1.0)) ** 2):
            break
    r = _quitar_caras_dobles(r)
    if not len(r.caras):
        raise geo.ErrorGeometria("Disolver degenerados no dejó ninguna cara.")
    return r


def borrar_sueltos(m, *, caras_aisladas=True, area_minima=0.0):
    """Borrar sueltos (Delete Loose de Blender): quita los vértices que no usa ninguna cara, con `caras_aisladas` los
    triángulos que no comparten ninguna arista con otro (en una malla de triángulos son los sueltos de Blender) y,
    con `area_minima` > 0, las cáscaras (partes conexas) de área menor que esa fracción (0 a 1) del área total, como
    los restos sueltos de un escaneo."""
    _exigir_no_vacia(m)
    if not 0 <= area_minima < 1:
        raise geo.ErrorGeometria("El área mínima es una fracción entre 0 y 1.")
    c = m.caras
    ok = np.ones(len(c), bool)
    if caras_aisladas:
        topo = _Topo(c, len(m.vertices))
        ok = ~(topo.cuenta[topo.inv] == 1).reshape(-1, 3).all(1)
    r = _quitar_cascaras_chicas(_compactar(m.vertices, c[ok], m.grupos[ok]), area_minima)
    if not len(r.caras):
        raise geo.ErrorGeometria("Borrar sueltos quitaría toda la malla.")
    return r


def rellenar_huecos(m, *, lados_maximos=0):
    """Rellenar huecos (Fill Holes de Blender): tapa cada agujero (lazo de aristas de borde) con la triangulación de su
    contorno; cada tapa es un grupo de caras nuevo. lados_maximos: solo los agujeros de hasta esa cantidad de lados (0 =
    todos, como «Sides» de Blender). Un borde que no cierra un lazo (normales mezcladas: recalculalas antes) queda
    abierto."""
    _exigir_no_vacia(m)
    if int(lados_maximos) != lados_maximos or lados_maximos < 0:
        raise geo.ErrorGeometria("Lados máximos: entero de 0 o más (0 = todos).")
    v, c, g = m.vertices, m.caras, m.grupos
    lazos = _lazos(_Topo(c, len(v)).libres())
    if lados_maximos:
        lazos = [lz for lz in lazos if len(lz) <= lados_maximos]
    c, g = _rellenar_lazos(v, c, g, lazos)
    return Malla(v, c, g)


def recalcular_normales(m, *, hacia_adentro=False):
    """Recalcular normales (Recalculate Outside / Inside de Blender): orienta los triángulos de cada cáscara de forma
    consistente (las vecinas recorren la arista compartida en sentidos opuestos) y hacia afuera: las cáscaras cerradas
    con volumen positivo (las que están dentro de otra, negativo: son huecos) y las abiertas según el volumen que
    encierran respecto de su propio centro. hacia_adentro: todas al revés (Recalculate Inside)."""
    _exigir_no_vacia(m)
    v = m.vertices
    c = _orientar_hacia_afuera(v, _orientar_consistente(m.caras, len(v)))
    etiqueta, cerrada = _cascaras(c, len(v))
    if not cerrada.all():
        t = v[c]
        areas = 0.5 * np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1) + 1e-300
        k = len(cerrada)
        centro = np.stack([np.bincount(etiqueta, areas * t.mean(1)[:, i], k) for i in range(3)], 1)
        centro /= np.bincount(etiqueta, areas, k)[:, None]
        rel = t - centro[etiqueta][:, None, :]
        vol = np.bincount(etiqueta, np.einsum("ij,ij->i", rel[:, 0], np.cross(rel[:, 1], rel[:, 2])), k)
        c = _invertir(c, (~cerrada & (vol < 0))[etiqueta])
    if hacia_adentro:
        c = c[:, [0, 2, 1]]
    return Malla(v, c, m.grupos)


def limpiar(m, *, fusionar=True, distancia=0.001, degenerados=True, sueltos=True, area_minima=0.0, normales=True,
            rellenar=False, lados_maximos=0):
    """Limpiar malla (Blender › Malla › Limpiar, en un solo paso y en este orden): fusionar por distancia
    (`distancia` mm), disolver degenerados (aristas de `distancia` o menos y triángulos sin área), borrar sueltos
    (vértices sin caras, triángulos aislados y, con `area_minima`, cáscaras chicas), recalcular normales hacia afuera y
    rellenar huecos de hasta `lados_maximos` lados (0 = todos; si además se recalculan las normales, se vuelven a
    orientar con las tapas puestas). Triángulos a cuadriláteros no está: la malla de OmniCAD es solo de triángulos."""
    if not (fusionar or degenerados or sueltos or normales or rellenar):
        raise geo.ErrorGeometria("Elegí al menos un paso de limpieza.")
    _exigir_no_vacia(m)
    d = _distancia_valida(distancia)
    r = m
    if fusionar:
        r = fusionar_por_distancia(r, d)
    if degenerados:
        r = disolver_degenerados(r, d)
    if sueltos:
        r = borrar_sueltos(r, area_minima=area_minima)
    if normales:
        r = recalcular_normales(r)
    if rellenar:
        r = rellenar_huecos(r, lados_maximos=lados_maximos)
        if normales:
            r = recalcular_normales(r)
    return r if r is not m else m.copia()
