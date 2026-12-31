# -*- coding: utf-8 -*-
"""
Geometría de «Mover fácil» (MODIFICAR › Mover fácil): los imanes y el freno al tocar, sobre las mallas que ya dibuja el
visor. Sin Qt y sin OpenCascade: se corre en cada movimiento del mouse.

La posición de la pieza movida es (dx, dy, dz, giro): gira `giro` grados alrededor del eje vertical que pasa por su centro
y después se corre.
"""
import math
from itertools import product

import numpy as np

# Cuánto puede «meterse» una pieza en otra sin que cuente: tocarse no es chocar.
HOLGURA = 0.004
CERCA = 0.02          # a esta distancia o menos dos piezas se tocan (se pueden unir)
# shortcut: con más triángulos (mallas pesadas, típicas de un STL) la pieza choca como su caja: nunca queda metida, pero en
# una forma redonda frena un poco antes. Para frenar en la superficie haría falta un árbol de triángulos nativo.
TOPE_TRIANGULOS = 6000
_CARAS_CAJA = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
_RAYO = np.array([0.5773, 0.5779, 0.5769])      # torcido a propósito: no pasa justo por aristas de piezas derechas


class Pieza:
    """Una malla preparada: vértices sin repetir, triángulos y su caja. `caja`: la exacta del sólido, si se sabe."""

    def __init__(self, ident, nombre, sopa, caja=None, cerrada=True):
        sopa = np.asarray(sopa, float).reshape(-1, 3)
        self.es_caja = len(sopa) > 3 * TOPE_TRIANGULOS
        if self.es_caja:
            p = np.array(list(product(*zip(*(caja or (sopa.min(0), sopa.max(0))), strict=True))), float)
            sopa = np.concatenate([p[[a, b, c, a, c, d]] for a, b, c, d in _CARAS_CAJA])
        v, i = np.unique(np.round(sopa, 5), axis=0, return_inverse=True)
        self.id, self.nombre, self.cerrada = ident, nombre, cerrada
        self.v, self.t = v, i.reshape(-1, 3)
        self.mn, self.mx = (np.asarray(c, float) for c in (caja or (v.min(0), v.max(0))))
        self.centro = (self.mn + self.mx) / 2
        tris = v[self.t]
        self.tris, self.tmin, self.tmax = tris, tris.min(1), tris.max(1)


def matriz(pieza, pos):
    """4×4 de la posición `pos`: la misma que arma «Mover» con giro en Z alrededor del centro y después el corrimiento."""
    dx, dy, dz, giro = pos
    a = math.radians(giro)
    c, s = math.cos(a), math.sin(a)
    m = np.identity(4)
    m[:2, :2] = [[c, -s], [s, c]]
    m[:3, 3] = pieza.centro - m[:3, :3] @ pieza.centro + (dx, dy, dz)
    return m


def caja(pieza, pos):
    """(mínimo, máximo) de la pieza puesta en `pos`. En giros de a 90° sale de la caja exacta."""
    m = matriz(pieza, pos)
    if abs(pos[3] / 90 - round(pos[3] / 90)) < 1e-9:
        p = np.array([m[:3, :3] @ pieza.mn, m[:3, :3] @ pieza.mx]) + m[:3, 3]
    else:
        p = pieza.v @ m[:3, :3].T + m[:3, 3]
    return p.min(0), p.max(0)


def _cruza(p, q, tris, fondo=0):
    """¿Algún segmento p→q atraviesa algún triángulo? Con muchos, parte el espacio en dos y prueba cada mitad."""
    if not len(p) or not len(tris):
        return False
    if len(p) * len(tris) > 20000 and fondo < 14:
        lo, hi = tris.min((0, 1)), tris.max((0, 1))
        eje = int(np.argmax(hi - lo))
        medio = (lo[eje] + hi[eje]) / 2
        smin, smax = np.minimum(p[:, eje], q[:, eje]), np.maximum(p[:, eje], q[:, eje])
        tmin, tmax = tris[:, :, eje].min(1), tris[:, :, eje].max(1)
        partes = [(smin <= medio, tmin <= medio), (smax >= medio, tmax >= medio)]
        if all(s.sum() * t.sum() < 0.9 * len(p) * len(tris) for s, t in partes):
            return any(_cruza(p[s], q[s], tris[t], fondo + 1) for s, t in partes)
    for i in range(0, len(p), max(1, 200000 // len(tris))):      # por tandas: la memoria no crece sin tope
        j = i + max(1, 200000 // len(tris))
        o, d = p[i:j, None, :], (q[i:j] - p[i:j])[:, None, :]
        e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
        h = np.cross(d, e2[None])
        det = (h * e1).sum(-1)
        bien = np.abs(det) > 1e-10
        inv = np.where(bien, 1.0 / np.where(bien, det, 1.0), 0.0)
        s = o - tris[None, :, 0]
        u = (s * h).sum(-1) * inv
        r = np.cross(s, e1[None])
        v = (d * r).sum(-1) * inv
        t = (r * e2[None]).sum(-1) * inv
        if np.any(bien & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 1e-9) & (t < 1 - 1e-9)):
            return True
    return False


def _adentro(punto, tris):
    """Rayo desde `punto`: adentro si cruza la malla cerrada una cantidad impar de veces."""
    e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    h = np.cross(_RAYO, e2)
    det = (h * e1).sum(-1)
    bien = np.abs(det) > 1e-10
    inv = np.where(bien, 1.0 / np.where(bien, det, 1.0), 0.0)
    s = punto - tris[:, 0]
    u = (s * h).sum(-1) * inv
    r = np.cross(s, e1)
    v = (r @ _RAYO) * inv
    t = (r * e2).sum(-1) * inv
    return int(np.sum(bien & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0))) % 2 == 1


def _aristas(t, n):
    """Pares de índices sin repetir de los triángulos `t`."""
    par = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    codigo = np.unique(par[:, 0].astype(np.int64) * n + par[:, 1])
    return np.stack([codigo // n, codigo % n], axis=1)


def chocan(a, pos, b, holgura=HOLGURA):
    """¿La pieza `a` en `pos` se mete dentro de `b` más que `holgura`? Con holgura negativa, ¿está a esa distancia?"""
    mn, mx = caja(a, pos)
    if np.any(np.minimum(mx, b.mx) - np.maximum(mn, b.mn) < min(0.0, holgura)):
        return False
    m = matriz(a, pos)
    va = a.v @ m[:3, :3].T + m[:3, 3]
    # `a` se achica (o agranda) esa holgura hacia su centro: así las caras que solo se apoyan no cuentan
    centro, lado = (mn + mx) / 2, np.maximum(mx - mn, 1e-9)
    va = centro + (va - centro) * np.maximum(0.0, 1 - 2 * holgura / lado)
    lo, hi = np.maximum(va.min(0), b.mn) - 1e-6, np.minimum(va.max(0), b.mx) + 1e-6
    if np.any(hi < lo):
        return False
    tris_a = va[a.t]
    en_a = np.all((tris_a.max(1) >= lo) & (tris_a.min(1) <= hi), axis=1)
    en_b = np.all((b.tmax >= lo) & (b.tmin <= hi), axis=1)
    if en_a.any() and en_b.any():
        ea, eb = _aristas(a.t[en_a], len(va)), _aristas(b.t[en_b], len(b.v))
        if _cruza(va[ea[:, 0]], va[ea[:, 1]], b.tris[en_b]) or _cruza(b.v[eb[:, 0]], b.v[eb[:, 1]], tris_a[en_a]):
            return True
    # sin cruces de superficies, una puede estar entera dentro de la otra
    if b.cerrada and np.all(va.min(0) >= b.mn) and np.all(va.max(0) <= b.mx) and _adentro(va[0], b.tris):
        return True
    return bool(a.cerrada and np.all(b.mn >= va.min(0)) and np.all(b.mx <= va.max(0)) and _adentro(b.v[0], tris_a))


def se_tocan(a, pos, b):
    """¿Están apoyadas cara contra cara (o encimadas)? Una esquina o una arista sola no alcanza para unirlas."""
    mn, mx = caja(a, pos)
    comun = np.minimum(mx, b.mx) - np.maximum(mn, b.mn)
    return bool(np.all(comun >= -CERCA) and np.sum(comun > CERCA) >= 2 and chocan(a, pos, b, -CERCA))


def frenar(desde, hasta, libre, precision=0.001):
    """Lleva la posición de `desde` (libre) hacia `hasta` sin atravesar: primero derecho y, lo que no se pueda, eje por
    eje (así la pieza se desliza contra la pared en vez de quedarse pegada). `libre(pos)` dice si ahí no choca."""
    desde, hasta = np.asarray(desde, float), np.asarray(hasta, float)
    if libre(hasta):
        return hasta
    r = desde
    for ejes in ((0, 1, 2), (0,), (1,), (2,)):
        meta = r.copy()
        meta[list(ejes)] = hasta[list(ejes)]
        largo = float(np.linalg.norm(meta - r))
        if largo < precision:
            continue
        if libre(meta):
            r = meta
            continue
        a, b = 0.0, 1.0
        while (b - a) * largo > precision:
            medio = (a + b) / 2
            a, b = (medio, b) if libre(r + (meta - r) * medio) else (a, medio)
        r = r + (meta - r) * a
    redondo = np.round(r, 2)          # el contacto de piezas con medidas redondas queda en el número justo
    return redondo if libre(redondo) else r


def imanes(mn, mx, otras, umbral, ejes=(0, 1)):
    """Lo que falta para que la caja (mn, mx) quede alineada o apoyada en otra, por eje. `otras`: [(nombre, mn, mx)].
    Devuelve (corrección de 3, [(eje, coordenada, texto, nombre)]). La cama imanta su centro (X, Y) y su altura 0 (Z)."""
    centro = (mn + mx) / 2
    corr, hallados = np.zeros(3), []
    for eje in ejes:
        cands = [(-mn[eje], 0.0, 1, "la cama", None)] if eje == 2 else [(-centro[eje], 0.0, 3, "centro de la cama", None)]
        for nombre, omn, omx in otras:
            oc = (omn[eje] + omx[eje]) / 2
            for mio, suyo, orden, que in ((mn[eje], omx[eje], 0, "cara"), (mx[eje], omn[eje], 0, "cara"),
                                          (mn[eje], omn[eje], 2, "borde"), (mx[eje], omx[eje], 2, "borde"),
                                          (centro[eje], oc, 3, "centro")):
                cands.append((suyo - mio, suyo, orden, f"{que} de {nombre}", nombre))
        cands = [c for c in cands if abs(c[0]) < umbral]
        if cands:
            d, coord, _o, texto, nombre = min(cands, key=lambda c: (round(abs(c[0]), 6), c[2]))
            corr[eje] = d
            hallados.append((eje, float(coord), texto, nombre))
    return corr, hallados
