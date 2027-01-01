# -*- coding: utf-8 -*-
"""
Geometría de «Mover fácil» (MODIFICAR › Mover fácil): los imanes y el freno al tocar, sobre las mallas que ya dibuja el
visor. Sin Qt y sin OpenCascade: se corre en cada movimiento del mouse.

La posición de la pieza movida es (dx, dy, dz, rx, ry, rz): gira alrededor de su centro primero en X, después en Y y
después en Z (grados) y se corre. Es lo mismo que guarda un paso «Mover» libre, así que cualquier giro y corrimiento
entra ahí, se haya hecho con el punto de giro donde sea.
"""
import math
from itertools import product

import numpy as np

# Cuánto puede «meterse» una pieza en otra sin que cuente: tocarse no es chocar.
HOLGURA = 0.004
CERCA = 0.02          # a esta distancia o menos dos piezas se tocan (se pueden unir)
JUEGO = 0.01          # lo que puede sobrar el radio de un perno y todavía ser «del mismo diámetro»
# shortcut: con más triángulos (mallas pesadas, típicas de un STL) la pieza choca como su caja: nunca queda metida, pero en
# una forma redonda frena un poco antes. Para frenar en la superficie haría falta un árbol de triángulos nativo.
TOPE_TRIANGULOS = 6000
_CARAS_CAJA = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
_RAYO = np.array([0.5773, 0.5779, 0.5769])      # torcido a propósito: no pasa justo por aristas de piezas derechas


def _hacia_adentro(v, t):
    """Cuánto correr cada vértice para que todas sus caras entren 1 mm en el material: n·d = −1 por cada normal distinta.
    None si la malla es abierta o está dada vuelta."""
    lados, n = t[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), len(v)
    if not np.array_equal(np.sort(lados[:, 0] * n + lados[:, 1]), np.sort(lados[:, 1] * n + lados[:, 0])):
        return None
    tris = v[t] - v.mean(0)
    normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    if (tris[:, 0] * normal).sum() <= 0:
        return None
    area = np.linalg.norm(normal, axis=1)
    sirve = area > 1e-8                                    # una astilla no tiene normal confiable
    i, u = t[sirve].ravel(), np.repeat(normal[sirve] / area[sirve, None], 3, axis=0)
    q = np.rint(u * 1000).astype(np.int64) + 1000                   # cada normal distinta de cada vértice, una vez
    una = np.unique(((i * 2001 + q[:, 0]) * 2001 + q[:, 1]) * 2001 + q[:, 2], return_index=True)[1]
    i, u = i[una], u[una]
    suma = lambda x: np.bincount(i, x, n)  # noqa: E731
    m = np.stack([suma(u[:, j] * u[:, k]) for j in range(3) for k in range(3)], axis=1).reshape(n, 3, 3) + 1e-5 * np.identity(3)
    b = np.stack([suma(u[:, j]) for j in range(3)], axis=1)
    d = -np.linalg.solve(m, b[..., None])[..., 0]
    return d / np.maximum(1.0, np.linalg.norm(d, axis=1) / 5)[:, None]     # en una punta muy aguda no se escapa


class Pieza:
    """Una malla preparada: vértices sin repetir, triángulos y su caja. `caja`: la exacta del sólido, si se sabe. Un grupo
    da una tupla de mallas: cada pieza se suelda sola, así las caras apoyadas entre ellas no se mezclan."""

    def __init__(self, ident, nombre, sopa, caja=None, cerrada=True):
        sopas = [np.asarray(s, float).reshape(-1, 3) for s in (sopa if isinstance(sopa, tuple) else (sopa,))]
        self.es_caja = sum(map(len, sopas)) > 3 * TOPE_TRIANGULOS
        vs, ts, corre, fino, self.partes, desde = [], [], [], [], [], 0
        for s in sopas:
            if self.es_caja:
                extremos = caja if caja is not None and len(sopas) == 1 else (s.min(0), s.max(0))
                p = np.array(list(product(*zip(*extremos, strict=True))), float)
                s = np.concatenate([p[[a, b, c, a, c, d]] for a, b, c, d in _CARAS_CAJA])
            v, i = np.unique(np.round(s, 5), axis=0, return_inverse=True)
            t = i.reshape(-1, 3)
            lado, d = v.max(0) - v.min(0), _hacia_adentro(v, t) if cerrada else None
            tope = 0.25 * lado.min()                        # más fina que la holgura: no se da vuelta
            if d is None:                                   # abierta o dada vuelta: se achica hacia el centro de su caja
                d, tope = -(v - (v.max(0) + v.min(0)) / 2) * 2 / np.maximum(lado, 0.04), np.inf
            self.partes.append(slice(desde, desde + len(v)))
            vs.append(v)
            ts.append(t + desde)
            corre.append(d)
            fino.append(np.full(len(v), tope))
            desde += len(v)
        v = np.concatenate(vs)
        self.id, self.nombre, self.cerrada = ident, nombre, cerrada
        self.v, self.t = v, np.concatenate(ts)
        self.corre, self.fino = np.concatenate(corre), np.concatenate(fino)
        self.mn, self.mx = (np.asarray(c, float) for c in (caja or (v.min(0), v.max(0))))
        self.centro = (self.mn + self.mx) / 2
        tris = v[self.t]
        self.tris, self.tmin, self.tmax = tris, tris.min(1), tris.max(1)
        self.cilindros = []

    def poner_cilindros(self, lista):
        """Los redondos de la forma [(punto del eje, eje, radio, es un hueco, desde, hasta)], con sus vértices en la malla.
        `adentro`: hasta dónde se meten las facetas hacia el eje."""
        for p, u, r, hueco, t0, t1 in () if self.es_caja else lista:
            p, u = np.asarray(p, float), np.asarray(u, float)
            w = self.v - p
            t = w @ u
            en = (np.abs(np.linalg.norm(w - t[:, None] * u, axis=1) - r) < 2e-3) & (t > t0 - 2e-3) & (t < t1 + 2e-3)
            pared = en[self.t].all(1) & (np.ptp(t[self.t], axis=1) > 1e-3)    # las tapas y el fondo cruzan el eje
            tris = self.t[pared]
            if len(tris):
                medios = (w[tris] + w[tris[:, [1, 2, 0]]]) / 2
                adentro = np.linalg.norm(medios - (medios @ u)[..., None] * u, axis=2).min()
                self.cilindros.append({"p": p, "u": u, "r": r, "hueco": hueco, "t": (t0, t1), "v": np.nonzero(en)[0],
                                       "adentro": float(adentro), "dentro": en[self.t].all(1), "pared": pared})


class Contorno:
    """Las aristas de una malla que vale dibujar: las vivas (un quiebre de más de 35°) y, según desde dónde se mira, las
    de la silueta. Se prepara una vez; en cada cuadro solo se eligen."""

    def __init__(self, sopa):
        sopa = np.asarray(sopa, float).reshape(-1, 3)
        self.v, i = np.unique(np.round(sopa, 4), axis=0, return_inverse=True)
        self.t = i.reshape(-1, 3)
        tris = self.v[self.t]
        n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        self.n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
        todos = np.sort(self.t[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
        self.pares, cual, veces = np.unique(todos, axis=0, return_inverse=True, return_counts=True)
        orden = np.argsort(cual.reshape(-1), kind="stable") // 3        # el triángulo de cada lado, agrupado por arista
        primero = np.concatenate([[0], np.cumsum(veces)[:-1]])
        self.a = orden[primero]
        self.b = np.where(veces > 1, orden[np.minimum(primero + 1, len(orden) - 1)], -1)
        self.viva = (self.b >= 0) & ((self.n[self.a] * self.n[self.b]).sum(1) < math.cos(math.radians(35)))

    def visibles(self, m, mirada):
        """(triángulos que miran a la cámara, segmentos a dibujar), con la malla llevada por la matriz `m`."""
        v = self.v @ m[:3, :3].T + m[:3, 3]
        frente = self.n @ m[:3, :3].T @ mirada < -1e-9
        fa, fb = frente[self.a], frente[self.b] & (self.b >= 0)
        ver = (fa != fb) | (self.viva & (fa | fb)) | (self.b < 0)        # el borde de una malla abierta, siempre
        return frente, v[self.pares[ver]].reshape(-1, 3), v[self.t]


def rotacion(eje, grados):
    """3×3 del giro de `grados` alrededor de la dirección `eje`."""
    x, y, z = np.asarray(eje, float) / (np.linalg.norm(eje) or 1.0)
    a = math.radians(grados)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.identity(3) + math.sin(a) * k + (1 - math.cos(a)) * (k @ k)


def matriz(pieza, pos):
    """4×4 de la posición `pos`."""
    r = rotacion((0, 0, 1), pos[5]) @ rotacion((0, 1, 0), pos[4]) @ rotacion((1, 0, 0), pos[3])
    m = np.identity(4)
    m[:3, :3] = r
    m[:3, 3] = pieza.centro - r @ pieza.centro + pos[:3]
    return m


def posicion(pieza, m):
    """La posición (dx, dy, dz, rx, ry, rz) que arma la matriz rígida `m`."""
    r = m[:3, :3]
    if abs(r[2, 0]) < 1 - 1e-9:
        giros = (math.atan2(r[2, 1], r[2, 2]), math.asin(-r[2, 0]), math.atan2(r[1, 0], r[0, 0]))
    else:                        # inclinada justo 90° en Y: los otros dos giros son el mismo, va todo a Z
        giros = (0.0, -math.copysign(math.pi / 2, r[2, 0]), math.atan2(-r[0, 1], r[1, 1]))
    d = r @ pieza.centro + m[:3, 3] - pieza.centro
    giros = [round(math.degrees(g), 6) for g in giros]
    # la misma matriz se escribe de dos maneras: va la de ángulos más chicos (135° en Y, y no 180 / 45 / 180)
    otra = [giros[0] + 180, 180 - giros[1], giros[2] + 180]
    giros = min(giros, otra, key=lambda g: sum(abs((x + 180) % 360 - 180) for x in g))
    return np.array([*d, *(g % 360 for g in giros)])


def girar_sobre(pieza, pos, punto, eje, grados):
    """La posición que queda al girar la pieza puesta en `pos` alrededor del eje (`punto`, `eje`)."""
    g = np.identity(4)
    g[:3, :3] = rotacion(eje, grados)
    g[:3, 3] = np.asarray(punto, float) - g[:3, :3] @ punto
    return posicion(pieza, g @ matriz(pieza, pos))


def caja(pieza, pos):
    """(mínimo, máximo) de la pieza puesta en `pos`. Si los giros dejan los lados derechos, sale de la caja exacta."""
    m = matriz(pieza, pos)
    if np.all((np.abs(m[:3, :3]) < 1e-9) | (np.abs(np.abs(m[:3, :3]) - 1) < 1e-9)):
        p = np.array([m[:3, :3] @ pieza.mn, m[:3, :3] @ pieza.mx]) + m[:3, 3]
    else:
        p = pieza.v @ m[:3, :3].T + m[:3, 3]
    return p.min(0), p.max(0)


def _encajes(a, m, b):
    """Los pares (perno, agujero, cuánto se aparta un eje del otro, de quién es el perno) de redondos de `a` (puesta con la
    matriz `m`) y `b` con ejes paralelos y el perno entero dentro del agujero. El perno viene en el mundo."""
    for ca in a.cilindros:
        p, u = m[:3, :3] @ ca["p"] + m[:3, 3], m[:3, :3] @ ca["u"]
        for cb in b.cilindros:
            if ca["hueco"] == cb["hueco"] or abs(u @ cb["u"]) < 1 - 5e-7:
                continue
            perno, agujero = (cb, ca) if ca["hueco"] else (ca, cb)
            eje, otro = (cb["p"], cb["u"]), (p, u)
            puntas = [otro[0] + otro[1] * t - eje[0] for t in ca["t"]]
            d = max(float(np.linalg.norm(w - (w @ eje[1]) * eje[1])) for w in puntas)
            if d + perno["r"] <= agujero["r"] + JUEGO:
                yield (dict(cb) if ca["hueco"] else ca | {"p": p, "u": u}), agujero, d, ca["hueco"]


def _recoger(v, perno, radio):
    """Los vértices del perno, a lo sumo a `radio` de su eje."""
    w = v[perno["v"]] - perno["p"]
    largo = (w @ perno["u"])[:, None] * perno["u"]
    lado = w - largo
    r = np.maximum(np.linalg.norm(lado, axis=1), 1e-12)[:, None]
    v[perno["v"]] = perno["p"] + largo + lado * np.minimum(1.0, max(0.0, radio) / r)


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
    # las caras de `a` entran (o salen) esa holgura en su material: así las que solo se apoyan no cuentan
    va = (a.v + a.corre * np.minimum(holgura, a.fino)[:, None]) @ m[:3, :3].T + m[:3, 3]
    # Un perno en su agujero: las facetas de uno y otro no coinciden y se cruzan aunque las formas no. Solo entre esos dos
    # redondos, los vértices del perno van por dentro de las facetas del agujero; lo demás choca como siempre.
    vb, tris_b, imposible = b.v, b.tris, None
    for perno, agujero, d, en_b in _encajes(a, m, b):
        # el primer par: los triángulos del perno y la pared de su agujero quedan uno adentro de la otra, no se cruzan
        # (salvo preguntando si se tocan, con holgura negativa: ahí el cruce es justamente lo que se busca)
        imposible = None if holgura < 0 else imposible or ((agujero["pared"], perno["dentro"]) if en_b else (perno["dentro"], agujero["pared"]))
        # si el achicado es el agujero, sus paredes se corren esa holgura; con holgura negativa, que se toquen
        radio = agujero["adentro"] - d - 0.001 - (max(0.0, holgura) if en_b else 0.0) + 2 * max(0.0, -holgura)
        if en_b:
            vb = b.v.copy() if vb is b.v else vb
            _recoger(vb, perno, radio)
            tris_b = vb[b.t]
        else:
            _recoger(va, perno, radio)
    lo, hi = np.maximum(va.min(0), b.mn) - 1e-6, np.minimum(va.max(0), b.mx) + 1e-6
    if np.any(hi < lo):
        return False
    tris_a = va[a.t]
    en_a = np.all((tris_a.max(1) >= lo) & (tris_a.min(1) <= hi), axis=1)
    en_b = np.all((b.tmax >= lo) & (b.tmin <= hi), axis=1)
    if en_a.any() and en_b.any():
        grupos = [(en_a, en_b)]
        if imposible is not None:
            en_pa, en_pb = imposible
            grupos = [(en_a & en_pa, en_b & ~en_pb), (en_a & ~en_pa, en_b)]
        for ga, gb in grupos:
            if not (ga.any() and gb.any()):
                continue
            ea, eb = _aristas(a.t[ga], len(va)), _aristas(b.t[gb], len(vb))
            if _cruza(va[ea[:, 0]], va[ea[:, 1]], tris_b[gb]) or _cruza(vb[eb[:, 0]], vb[eb[:, 1]], tris_a[ga]):
                return True
    # sin cruces de superficies, una puede estar entera dentro de la otra
    if b.cerrada and any(np.all(va[s] >= b.mn) and np.all(va[s] <= b.mx) and _adentro(va[s.start], tris_b) for s in a.partes):
        return True
    return bool(a.cerrada and np.all(b.mn >= va.min(0)) and np.all(b.mx <= va.max(0)) and _adentro(vb[0], tris_a))


def se_tocan(a, pos, b):
    """¿Están apoyadas cara contra cara (o encimadas)? Una esquina o una arista sola no alcanza para unirlas."""
    mn, mx = caja(a, pos)
    comun = np.minimum(mx, b.mx) - np.maximum(mn, b.mn)
    return bool(np.all(comun >= -CERCA) and np.sum(comun > CERCA) >= 2 and chocan(a, pos, b, -CERCA))


def _paso(a, mn, mx, b):
    """Cada cuánto mirar en el camino para que ninguna pared se saltee."""
    return float(np.clip(0.5 * min((mx - mn).min(), (b.mx - b.mn).min()), 0.25, 5.0))


def avance(a, desde, hasta, otras, holgura=HOLGURA, precision=0.004):
    """Hasta dónde se puede llevar `a` en línea recta de `desde` a `hasta` (mismos giros) sin meterse en ninguna de
    `otras`: (fracción del camino de 0 a 1, la pieza que frena o None). Mira todo el camino, no solo el final."""
    desde, hasta = np.asarray(desde, float), np.asarray(hasta, float)
    v = hasta[:3] - desde[:3]
    largo = float(np.linalg.norm(v))
    if largo < 1e-12:
        return 1.0, None
    mn, mx = caja(a, desde)
    tope, frena = 1.0, None
    for b in otras:
        t0, t1 = 0.0, tope                       # el tramo en que las dos cajas se cruzan: fuera de ahí no hay nada
        for eje in range(3):
            lo, hi = b.mn[eje] - mx[eje], b.mx[eje] - mn[eje]
            if abs(v[eje]) < 1e-12:
                if lo >= 0 or hi <= 0:
                    t1 = -1.0
            else:
                x, y = sorted((lo / v[eje], hi / v[eje]))
                t0, t1 = max(t0, x), min(t1, y)
        if t1 < t0:
            continue
        n = min(400, int(math.ceil((t1 - t0) * largo / _paso(a, mn, mx, b))) + 1)
        libre = t0 if t0 > 0 else 0.0
        for t in np.linspace(t0, t1, n + 1):
            if not chocan(a, desde + (hasta - desde) * t, b, holgura):
                libre = float(t)
                continue
            malo = float(t)
            while (malo - libre) * largo > precision:
                medio = (libre + malo) / 2
                libre, malo = (libre, medio) if chocan(a, desde + (hasta - desde) * medio, b, holgura) else (medio, malo)
            tope, frena = libre, b
            break
    return tope, frena


def giro_libre(a, pos, punto, eje, grados, otras):
    """La primera pieza contra la que chocaría al girar `grados` sobre (`punto`, `eje`), mirando el recorrido, o None."""
    mn, mx = caja(a, pos)
    radio = float(np.linalg.norm(np.maximum(np.abs(mx - punto), np.abs(mn - punto))))
    for b in otras:
        cerca = np.maximum(0, np.maximum(b.mn - punto, punto - b.mx))
        if np.linalg.norm(cerca) > radio:        # nunca llega hasta ahí
            continue
        n = min(120, max(1, int(math.ceil(math.radians(abs(grados)) * radio / _paso(a, mn, mx, b)))))
        for k in range(1, n + 1):
            if chocan(a, girar_sobre(a, pos, punto, eje, grados * k / n), b):
                return b
    return None


def frenar(a, desde, hasta, otras, precision=0.004):
    """Lleva la posición de `desde` (libre) hacia `hasta` sin atravesar: primero derecho y, lo que no se pueda, eje por
    eje (así la pieza se desliza contra la pared en vez de quedarse pegada). Devuelve (posición, pieza que frenó o None)."""
    desde, hasta = np.asarray(desde, float), np.asarray(hasta, float)
    r, frena = desde, None
    for ejes in ((0, 1, 2), (0,), (1,), (2,)):
        meta = r.copy()
        meta[list(ejes)] = hasta[list(ejes)]
        t, b = avance(a, r, meta, otras, precision=precision)
        r = r + (meta - r) * t
        frena = frena or b
        if t == 1.0 and len(ejes) == 3:
            return hasta, None
    # el contacto de piezas con medidas redondas queda en el número justo. Las facetas de un redondo dejan meterse hasta su
    # flecha: ahí va el número más redondo que quede de ese lado hacia de donde venía (el de afuera), sin pasar la flecha
    flecha = max((c["r"] - c["adentro"] for p in (a, frena) if p is not None for c in p.cilindros if not c["hueco"]),
                 default=0.0)
    atras = np.where(np.abs(r[:3] - desde[:3]) > 1e-9, np.sign(desde[:3] - r[:3]), 0.0)
    xyz = np.round(r[:3], 2)
    for e in np.nonzero(atras)[0]:
        for paso in (1.0, 0.1, 0.01):
            x = math.ceil(r[e] * atras[e] / paso - 0.05) * paso * atras[e]
            if abs(x - r[e]) <= flecha + 0.005:
                xyz[e] = x
                break
    for cand in (xyz, np.round(r[:3], 2)):
        redondo = np.array([*cand, *r[3:]])
        if not any(chocan(a, redondo, b) for b in otras):
            r = redondo
            break
    return r, (frena if np.linalg.norm(r[:3] - hasta[:3]) > 1e-3 else None)


def iman_de_agujero(a, pos, otras, umbral, ejes):
    """Lo que falta para que un perno de `a` quede en el eje (derecho o inclinado) de un agujero de `otras` que le quede a
    menos de `umbral`, moviendo solo los `ejes` que se pueden. (corrección de 3, ejes que cambia, nombre) o None: a lo
    largo del agujero mandan los otros imanes (la cara al ras)."""
    m, mejor, corto = matriz(a, pos), None, umbral
    for ca in a.cilindros:
        if ca["hueco"]:
            continue
        p, u = m[:3, :3] @ ca["p"] + m[:3, 3], m[:3, :3] @ ca["u"]
        for b in otras:
            for cb in b.cilindros:
                if not cb["hueco"] or abs(u @ cb["u"]) < 1 - 5e-7 or ca["r"] > cb["r"] + JUEGO:
                    continue
                falta = cb["p"] - p
                falta -= (falta @ cb["u"]) * cb["u"]
                lejos = float(np.linalg.norm(falta))
                if lejos < corto:
                    corr = np.zeros(3)
                    corr[list(ejes)] = falta[list(ejes)]
                    if np.linalg.norm(falta - corr) <= JUEGO:       # lo que no se puede mover ya tiene que estar en su lugar
                        cruzan = [e for e in ejes if abs(cb["u"][e]) < 1 - 5e-7]
                        mejor, corto = (corr, cruzan, b.nombre), lejos
    return mejor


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
        # el centro con centro de otra pieza tira más fuerte: es lo que se busca y, si no, lo tapan sus bordes
        fuerza = lambda c: 1.6 if c[2] == 3 and c[4] else 1.0  # noqa: E731
        cands = [c for c in cands if abs(c[0]) < umbral * fuerza(c)]
        if cands:
            d, coord, _o, texto, nombre = min(cands, key=lambda c: (round(abs(c[0]) / fuerza(c), 6), c[2]))
            corr[eje] = d
            hallados.append((eje, float(coord), texto, nombre))
    return corr, hallados
