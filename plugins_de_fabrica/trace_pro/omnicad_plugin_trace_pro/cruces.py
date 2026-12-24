"""Cruces entre curvas del boceto: dos curvas ajustadas dentro de la tolerancia pueden cortarse cerca de
una punta aguda y dejar un perfil diminuto (astilla). Acá se las busca sobre lo que el boceto va a
construir (rectas, círculos y arcos por 3 puntos son exactos; una spline se mide por sus cuerdas) y se
reparan: una spline pegada a otra curva pasa a rectas en ese tramo y el borde que se cruza se vuelve a
ajustar con la mitad de tolerancia, hasta que no quede ningún cruce."""
import math

import numpy as np

from .ajuste import equilibrar
from .base import _pt

PASO = 0.4              # mm: largo máximo de cada pieza con la que se compara
LIBRE = 0.30            # mm: una spline a menos de esto de otra curva no es de fiar (la real se aparta de sus cuerdas hasta ~0,15)
SAGITA = 0.002          # mm: error de cuerda al muestrear un arco
SUAVE = math.cos(math.radians(155))     # dos curvas que se siguen casi derechas en una unión no se estorban
EPS = 1e-9
EXTREMO = np.cumsum(0.01 * 2.0 ** np.arange(12))     # mm: a estas distancias de cada extremo se parte la curva (0,01, 0,03, 0,07…)


def _arco3(p1, mid, p2):
    """(centro, radio, barrido firmado en rad, ángulo inicial) del arco que pasa por 3 puntos; None si están alineados."""
    (ax, ay), (bx, by), (cx, cy) = p1, mid, p2
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    a0, am, a1 = (math.atan2(y - uy, x - ux) for x, y in (p1, mid, p2))
    ida, vuelta = (am - a0) % (2 * math.pi), (a1 - a0) % (2 * math.pi)
    return (ux, uy), math.hypot(ax - ux, ay - uy), (vuelta if ida < vuelta else vuelta - 2 * math.pi), a0


def _paso_angular(radio):
    return min(PASO / radio, 2.0 * math.acos(max(0.0, 1.0 - SAGITA / radio))) if radio > SAGITA else math.pi / 6


def _polilinea(seg):
    """Segmento del modelo -> (puntos (k,2), es_spline, cerrada): la curva que el boceto va a construir."""
    tipo = seg["tipo"]
    if tipo == "linea":
        return np.array([seg["p1"], seg["p2"]], float), False, False
    if tipo == "circulo":
        (cx, cy), r = seg["centro"], seg["radio"]
        n = max(24, math.ceil(2 * math.pi / _paso_angular(r)))
        a = np.linspace(0.0, 2 * math.pi, n + 1)
        return np.column_stack([cx + r * np.cos(a), cy + r * np.sin(a)]), False, True
    if tipo == "arco":
        cx, cy = seg["centro"]
        am = math.atan2(seg["p1"][1] - cy, seg["p1"][0] - cx) + math.radians(seg["barrido"]) / 2.0
        mid = (cx + seg["radio"] * math.cos(am), cy + seg["radio"] * math.sin(am))      # el mismo punto medio que `entidades_boceto`
        arco = _arco3(seg["p1"], mid, seg["p2"])
        if arco is None:
            return np.array([seg["p1"], seg["p2"]], float), False, False
        (ux, uy), r, barrido, a0 = arco
        n = max(2, math.ceil(abs(barrido) / _paso_angular(r)))
        largo = abs(barrido) * r
        cerca = EXTREMO[EXTREMO < largo / 2.0] / largo           # el arco también más fino contra sus extremos
        a = a0 + barrido * np.unique(np.concatenate([np.arange(n + 1) / n, cerca, 1.0 - cerca]))
        pts = np.column_stack([ux + r * np.cos(a), uy + r * np.sin(a)])
        pts[0], pts[-1] = seg["p1"], seg["p2"]
        return pts, False, False
    pts = np.array(seg["puntos"], float)
    if tipo == "spline_cerrada":
        pts = np.vstack([pts, pts[:1]])
    return pts, True, tipo == "spline_cerrada"


def _extremos_finos(pts):
    """Polilínea (k,2) -> (con vértices muy juntos en la primera y la última cuerda, de qué cuerda es cada una).
    Dos curvas que salen de un mismo punto con casi el mismo rumbo se cortan a unas centésimas de milímetro de ahí,
    y con piezas largas ese cruce se pierde."""
    def lado(p, q):
        d = float(np.hypot(*(q - p)))
        h = EXTREMO[EXTREMO < d / 2.0]
        return p + np.outer(h / d, q - p) if d > 0 else np.empty((0, 2))
    ini, fin = lado(pts[0], pts[1]), lado(pts[-1], pts[-2])[::-1]
    m = len(pts) - 1
    if m == 1:
        return np.vstack([pts[:1], ini, fin, pts[1:]]), np.zeros(len(ini) + len(fin) + 1, int)
    orig = np.concatenate([np.zeros(len(ini) + 1, int), np.arange(1, m - 1), np.full(len(fin) + 1, m - 1)])
    return np.vstack([pts[:1], ini, pts[1:-1], fin, pts[-1:]]), orig


def _trocear(pts, paso=PASO):
    """Polilínea (k,2) -> piezas de a lo sumo `paso`: (inicios, finales, índice de la cuerda de cada una)."""
    pts, orig = _extremos_finos(pts)
    a, b = pts[:-1], pts[1:]
    n = np.maximum(1, np.ceil(np.hypot(*(b - a).T) / paso)).astype(int)
    cuerda = np.repeat(np.arange(len(a)), n)
    k = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    t = (k / n[cuerda])[:, None]
    dt = (1.0 / n[cuerda])[:, None]
    return a[cuerda] + (b[cuerda] - a[cuerda]) * t, a[cuerda] + (b[cuerda] - a[cuerda]) * (t + dt), orig[cuerda]


def _cruzan(a0, a1, b0, b1):
    d1, d2, r = a1 - a0, b1 - b0, b0 - a0
    den = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (r[:, 0] * d2[:, 1] - r[:, 1] * d2[:, 0]) / den
        u = (r[:, 0] * d1[:, 1] - r[:, 1] * d1[:, 0]) / den
    return (np.abs(den) > 1e-18) & (t > EPS) & (t < 1 - EPS) & (u > EPS) & (u < 1 - EPS)


def _punto_a_pieza(p, a, b):
    ab = b - a
    t = np.clip(((p - a) * ab).sum(axis=1) / np.maximum((ab * ab).sum(axis=1), 1e-30), 0.0, 1.0)
    return np.hypot(*(p - (a + t[:, None] * ab)).T)


def _distancia(a0, a1, b0, b1):
    """Distancia mínima entre piezas que no se cortan: la da alguno de los cuatro extremos."""
    return np.minimum.reduce([_punto_a_pieza(a0, b0, b1), _punto_a_pieza(a1, b0, b1),
                              _punto_a_pieza(b0, a0, a1), _punto_a_pieza(b1, a0, a1)])


def analizar(bordes, margen=True):
    """[[segmentos de cada borde]] -> (rectas, cruces). `cruces`: pares de bordes (i, j) con un cruce de verdad
    (i == j si un borde se corta a sí mismo). `rectas`: {(borde, segmento): cuerdas de spline que pasan a rectas},
    las que quedan a menos de LIBRE de otra curva que no es su continuación (solo con `margen`)."""
    formas = [(i, k, *_polilinea(seg)) for i, segmentos in enumerate(bordes) for k, seg in enumerate(segmentos)]
    if not formas:
        return {}, set()
    # a tamaños enormes (un ancho de metros) las piezas de PASO serían millones: se agrandan para que no pasen de ~400 mil
    paso = max(PASO, sum(float(np.hypot(*np.diff(f[2], axis=0).T).sum()) for f in formas) / 400_000)
    curvas, trozos = [], []
    for i, k, pts, es_spline, cerrada in formas:
        a, b, cuerda = _trocear(pts, paso)
        trozos.append((a, b, cuerda, len(curvas)))
        curvas.append((i, k, es_spline, cerrada, pts, len(a)))
    cur = np.concatenate([np.full(len(t[0]), t[3]) for t in trozos])
    sec = np.concatenate([np.arange(len(t[0])) for t in trozos])
    cuerda = np.concatenate([t[2] for t in trozos])
    p0, p1 = np.vstack([t[0] for t in trozos]), np.vstack([t[1] for t in trozos])
    n_cur = len(curvas)
    borde_de = np.array([c[0] for c in curvas])
    es_spline = np.array([c[2] for c in curvas])
    largo = np.array([c[5] for c in curvas])
    cerrada = np.array([c[3] for c in curvas])
    # extremos de cada curva y su rumbo hacia adentro (las cerradas no tienen)
    ext = np.zeros((n_cur, 2, 2))
    rumbo = np.zeros((n_cur, 2, 2))
    tiene = np.zeros((n_cur, 2), bool)
    for c, (_i, _k, _s, cer, pts, _n) in enumerate(curvas):
        if cer:
            continue
        for e, (p, q) in enumerate(((pts[0], pts[1]), (pts[-1], pts[-2]))):
            d = q - p
            largo_d = float(np.hypot(*d))
            if largo_d > 1e-12:
                ext[c, e], rumbo[c, e], tiene[c, e] = p, d / largo_d, True

    from scipy.spatial import cKDTree  # acá y no arriba: el plugin arranca más rápido
    arbol = cKDTree((p0 + p1) / 2.0)
    pares = arbol.query_pairs(paso + LIBRE, output_type="ndarray")
    cruces, rectas = set(), {}
    for desde in range(0, len(pares), 400_000):
        i, j = pares[desde:desde + 400_000].T
        ci, cj = cur[i], cur[j]
        cruza = _cruzan(p0[i], p1[i], p0[j], p1[j])
        misma = ci == cj
        # un borde que se corta a sí mismo: piezas lejos una de otra en la misma curva
        lejos = np.abs(sec[i] - sec[j]) >= 3
        lejos &= ~(cerrada[ci] & (largo[ci] - np.abs(sec[i] - sec[j]) < 3))
        real = cruza & (~misma | lejos)
        for a, b in zip(ci[real].tolist(), cj[real].tolist(), strict=True):
            cruces.add(tuple(sorted((int(borde_de[a]), int(borde_de[b])))))
        cerca = ~misma & ~cruza & (es_spline[ci] | es_spline[cj])
        if not margen or not cerca.any():
            continue
        i, j, ci, cj = i[cerca], j[cerca], ci[cerca], cj[cerca]
        cerca = _distancia(p0[i], p1[i], p0[j], p1[j]) < LIBRE
        i, j, ci, cj = i[cerca], j[cerca], ci[cerca], cj[cerca]
        suave = np.zeros(len(i), bool)
        for ea in (0, 1):
            for eb in (0, 1):
                igual = tiene[ci, ea] & tiene[cj, eb] & (np.hypot(*(ext[ci, ea] - ext[cj, eb]).T) < 1e-4)
                suave |= igual & ((rumbo[ci, ea] * rumbo[cj, eb]).sum(axis=1) < SUAVE)
        for pieza, c in ((i[~suave], ci[~suave]), (j[~suave], cj[~suave])):
            for p, k in zip(pieza.tolist(), c.tolist(), strict=True):
                if es_spline[k]:
                    rectas.setdefault((int(curvas[k][0]), int(curvas[k][1])), set()).add(int(cuerda[p]))
    return rectas, cruces


def a_rectas(seg, cuerdas):
    """Spline -> segmentos: las cuerdas marcadas van como rectas y los tramos de dos o más cuerdas seguidas
    sin marcar siguen siendo spline."""
    pts = [list(p) for p in seg["puntos"]]
    cerrada = seg["tipo"] == "spline_cerrada"
    n = len(pts) if cerrada else len(pts) - 1               # cantidad de cuerdas
    marca = [k in cuerdas for k in range(n)]
    if cerrada:
        if all(marca):
            return [{"tipo": "linea", "p1": _pt(pts[k]), "p2": _pt(pts[(k + 1) % n])} for k in range(n)]
        f = next(k for k in range(n) if marca[k] and not marca[k - 1])        # arranca donde empieza una marcada
        pts, marca = pts[f:] + pts[:f], marca[f:] + marca[:f]
        pts.append(pts[0])
    salida, k = [], 0
    while k < n:
        k2 = k
        while k2 < n and marca[k2] == marca[k]:
            k2 += 1
        if marca[k] or k2 - k == 1:
            salida += [{"tipo": "linea", "p1": _pt(pts[m]), "p2": _pt(pts[m + 1])} for m in range(k, k2)]
        else:
            salida.append({"tipo": "spline", "puntos": equilibrar([_pt(p) for p in pts[k:k2 + 1]])})
        k = k2
    return salida


def reparar(bordes, ajustar, rondas=4, margen=True):
    """Deja los `bordes` ([{"segmentos": [...]}]) sin cruces. Cada ronda pasa a rectas las splines pegadas a otra
    curva y vuelve a ajustar con `ajustar(i, escala)` los bordes que se cortan, con la mitad de tolerancia que
    la ronda anterior. Con `margen=False` solo se tocan los bordes que se cruzan de verdad. Devuelve cuántos
    bordes siguen cruzados."""
    escala = [1.0] * len(bordes)
    for ronda in range(rondas + 1):
        rectas, cruces = analizar([b["segmentos"] for b in bordes], margen)
        for i in {i for i, _k in rectas}:
            nuevos = []
            for k, seg in enumerate(bordes[i]["segmentos"]):
                nuevos += a_rectas(seg, rectas[(i, k)]) if (i, k) in rectas else [seg]
            bordes[i]["segmentos"] = nuevos
        if not cruces or ronda == rondas:
            return len({i for par in cruces for i in par})
        for i in sorted({i for par in cruces for i in par}):
            escala[i] *= 0.5
            bordes[i]["segmentos"] = ajustar(i, escala[i])


def area_de_region(bordes, lazos):
    """Área (mm²) que va a tener el perfil de una región en el boceto: sus `lazos` ([[ [borde, adelante], ...]])
    sobre las curvas ajustadas de `bordes`. El lazo de afuera suma y los agujeros restan."""
    total = 0.0
    for lazo in lazos:
        pts = []
        for k, adelante in lazo:
            p = np.vstack([_polilinea(s)[0][:-1] if i < len(bordes[k]["segmentos"]) - 1 else _polilinea(s)[0]
                           for i, s in enumerate(bordes[k]["segmentos"])])
            p = p if adelante else p[::-1]
            pts.append(p if not pts else p[1:])
        x, y = np.vstack(pts).T
        total += 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    return total
