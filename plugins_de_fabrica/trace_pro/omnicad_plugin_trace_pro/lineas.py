"""Solo trazo (1.4.0): la línea central de cada trazo grueso, con geometría limpia (una línea por trazo en
vez de los dos bordes). Puro: numpy y scipy, sin SDK.

Pasos: máscara de tinta -> adelgazado de Zhang-Suen (solo sobre los píxeles del borde) -> cruces y extremos
por número de cruces (las escaleras diagonales cuentan como línea) -> poda de rebabas -> trazos entre nodos
(cruces y extremos) -> círculos (varios trazos de una misma circunferencia dan UNA) -> rectas, arcos y splines
de pocos puntos con `ajuste` -> rectas casi horizontales o verticales, exactas. Los trazos que se tocan
comparten EXACTAMENTE el mismo punto del nodo. Método del demo aprobado (Zhang-Suen, número de cruces, poda de
rebabas, RDP); acá el adelgazado va por índices y la geometría reusa las primitivas del trazado de siempre."""
import itertools
import math
from dataclasses import replace

import numpy as np

from .ajuste import (
    _ajustar_circulo,
    _segmentos,
    _segmentos_cadena,
    _tangentes,
    extremos,
    fijar_extremo,
    muestrear_segmento,
)
from .base import ErrorTrazado, Umbrales, _pt

MAX_TRAZOS = 600            # más trazos que esto tarda medio minuto: se avisa en vez de colgar la ventana
TRAZOS_LENTOS = 150         # desde acá se avisa que va a tardar
MIN_ENTIDAD_MM = 0.3       # nada de entidades más chicas: es polvo, no dibujo
_SALTO_MAX = 4.0           # px: recorriendo una línea sin ramas nunca se salta más que esto
_K8 = np.ones((3, 3), bool)
_VEC = ((-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1))     # p2..p9 de Zhang-Suen
_SIGMA_PX = 1.5            # suavizado de la línea central (px): le saca la escalera al esqueleto
_COBERTURA_CIRCULO = 330.0  # grados que tiene que cubrir lo que se junta para ser un círculo
_LARGO_GROSOR = 1.2         # un tramo más corto que esto (en grosores) es una esquina chaflanada, no una entidad
_GIRO_RECTA_ARCO = 30.0     # grados: recta y arco que empalman a menos de esto son el borde de una esquina redonda
_GIRO_ARCO_ARCO = 12.0
_TOL_GROSOR = 0.3          # la tolerancia nunca baja de esta fracción del grosor del trazo (no depende de la resolución)
_TOL_SPLINE = 1.5          # la spline de pocos puntos puede apartarse 1,5 veces la tolerancia de la cadena
_GIRO_SUAVE = 2.5          # grados: una unión recta-arco que gira menos sigue siendo curva (la línea central tiembla más)
_GIRO_POLIGONO = 180.0      # las esquinas de verdad ya las separó el ajuste: una recta-recta que quedó dentro de un tramo es curva
_RADIO_ESQUINA = 1.2        # un arco con menos radio que esto (en grosores) entre dos rectas es una esquina viva
_GIRO_RECTO = 3.0           # grados entre dos cuerdas de un grosor: menos que esto es recta
_ANGULO_ORTOGONAL = 0.05   # tangente: hasta ~2,9° una recta se endereza a horizontal o vertical


def _mascara(tinta, nivel):
    """Tinta de verdad: píxeles sobre el umbral (algo más bajo que Otsu: una línea fina antialiasada no se
    corta) sin las manchas de polvo."""
    from scipy import ndimage as ndi
    tinta_px = tinta > 0.85 * nivel
    etiquetas, n = ndi.label(tinta_px, _K8)
    if n:
        minimo = max(12, round(4e-5 * tinta.size))
        grandes = np.bincount(etiquetas.ravel()) >= minimo
        grandes[0] = False
        tinta_px = grandes[etiquetas]
    return tinta_px


def adelgazar(masc):
    """Zhang-Suen sobre una máscara booleana. Igual que el clásico, pero cada pasada mira solo los píxeles
    que tocan el fondo (candidatos) y los vecinos de lo que se borra: el costo sigue al perímetro, no a la imagen."""
    s = np.pad(masc, 2).astype(np.uint8)
    ancho = s.shape[1]
    f = s.ravel()
    offs = np.array([dy * ancho + dx for dy, dx in _VEC])
    vecinos = sum(s[1 + dy:s.shape[0] - 1 + dy, 1 + dx:s.shape[1] - 1 + dx] for dy, dx in _VEC)
    ys, xs = np.nonzero((s[1:-1, 1:-1] == 1) & (vecinos < 8))
    cand = (ys + 1) * ancho + xs + 1
    while cand.size:
        hecho = False
        for paso in (0, 1):
            nb = f[cand[:, None] + offs]
            b = nb.sum(axis=1, dtype=np.int16)
            a = ((nb == 0) & (np.roll(nb, -1, axis=1) == 1)).sum(axis=1)
            p2, p4, p6, p8 = nb[:, 0], nb[:, 2], nb[:, 4], nb[:, 6]
            if paso == 0:
                m = (p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)
            else:
                m = (p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0)
            borrar = (b >= 2) & (b <= 6) & (a == 1) & m
            if borrar.any():
                hecho = True
                d = cand[borrar]
                f[d] = 0
                vec = (d[:, None] + offs).ravel()
                cand = np.unique(np.concatenate([cand[~borrar], vec[f[vec] == 1]]))
        if not hecho:
            break
    return s[2:-2, 2:-2].astype(bool)


def _cruces(sk):
    """(ys, xs, cn) de los píxeles del esqueleto: número de cruces (1 = extremo, 2 = línea, 3 o más = cruce).
    Con «vecinos >= 3» una escalera diagonal parecía un cruce; con este número cuenta 2."""
    s = np.pad(sk, 1).astype(np.uint8)
    ys, xs = np.nonzero(sk)
    nb = np.stack([s[ys + 1 + dy, xs + 1 + dx] for dy, dx in _VEC], axis=1)
    a = ((nb == 0) & (np.roll(nb, -1, axis=1) == 1)).sum(axis=1)
    b = nb.sum(axis=1)
    cn = np.where(b == 1, 1, a)
    cn = np.where(b == 8, 3, cn)
    return ys, xs, cn


def _mapa_cruces(sk):
    ys, xs, cn = _cruces(sk)
    mapa = np.zeros(sk.shape, np.uint8)
    mapa[ys, xs] = cn
    return mapa


_ANILLO = ((0, 0), (0, 1), (0, 2), (0, 3), (1, 3), (2, 3), (3, 3), (3, 2), (3, 1), (3, 0), (2, 0), (1, 0))


def _uniones(sk, mapa):
    """Píxeles de cruce con sus vecinos, contando los que al número de cruces se le escapan: Zhang-Suen puede dejar un
    cruce como un cuadradito de 2x2 en el que cada píxel cuenta 2 (una diagonal en la esquina de un rectángulo o sobre
    un círculo). Es cruce si alrededor del cuadradito salen tres ramas o más."""
    from scipy import ndimage as ndi
    junt = ndi.binary_dilation(mapa >= 3, _K8)
    s = np.pad(sk, 1)
    bloques = sk[:-1, :-1] & sk[1:, :-1] & sk[:-1, 1:] & sk[1:, 1:] & ~junt[:-1, :-1]
    for y, x in np.argwhere(bloques):
        anillo = [bool(s[y + dy, x + dx]) for dy, dx in _ANILLO]
        if sum(b and not anillo[i - 1] for i, b in enumerate(anillo)) >= 3:
            junt[max(y - 1, 0):y + 3, max(x - 1, 0):x + 3] = True
    return junt


def _podar(sk, largo):
    """Quita las rebabas: ramas de menos de `largo` píxeles que terminan en un extremo y salen de un cruce."""
    from scipy import ndimage as ndi
    for _ in range(3):
        mapa = _mapa_cruces(sk)
        junt = ndi.binary_dilation(mapa >= 3, _K8)
        if not junt.any():
            break
        etiquetas, n = ndi.label(sk & ~junt, _K8)
        if not n:
            break
        tam = np.bincount(etiquetas.ravel(), minlength=n + 1)
        con_extremo = np.bincount(etiquetas[(mapa == 1) & (etiquetas > 0)], minlength=n + 1) > 0
        toca = np.bincount(etiquetas[ndi.binary_dilation(junt, _K8, iterations=2) & (etiquetas > 0)],
                           minlength=n + 1) > 0
        quitar = (tam < largo) & con_extremo & toca
        quitar[0] = False
        if not quitar.any():
            break
        sk = adelgazar(sk & ~quitar[etiquetas])
    return sk


def _camino(pix, cerrado, extremo):
    """Píxeles (y, x) de una pieza simple -> sus coordenadas ordenadas (x, y). Abierta: por distancia (en pasos)
    desde su extremo; cerrada: caminando al vecino de al lado."""
    pts = {(int(y), int(x)) for y, x in pix}

    def vecinos(p):
        return [(p[0] + dy, p[1] + dx) for dy, dx in _VEC if (p[0] + dy, p[1] + dx) in pts]

    if not cerrado:
        dist = {extremo: 0}
        cola = [extremo]
        for p in cola:
            for q in vecinos(p):
                if q not in dist:
                    dist[q] = dist[p] + 1
                    cola.append(q)
        orden = sorted(dist, key=dist.get)
    else:
        orden = [next(iter(pts))]
        visto = set(orden)
        while True:
            cand = [q for q in vecinos(orden[-1]) if q not in visto]
            if not cand:
                break
            cand.sort(key=lambda q: abs(q[0] - orden[-1][0]) + abs(q[1] - orden[-1][1]))
            orden.append(cand[0])
            visto.add(cand[0])
    return np.array(orden, float)[:, ::-1]


def _nodo_en(etiquetas, y, x):
    return int(etiquetas[max(y - 1, 0):y + 2, max(x - 1, 0):x + 2].max())


def _piezas(resto):
    """Cada pieza de `resto` (el esqueleto sin los cruces) ya recorrida: (pts (x, y), cerrado, píxeles (y, x),
    ¿tiene ramas?). Una pieza con ramas no es un camino: el recorrido salta de una a otra (o deja píxeles sin ver)."""
    from scipy import ndimage as ndi
    piezas, _n = ndi.label(resto, _K8)
    mapa = _mapa_cruces(resto)        # los extremos de cada pieza, estén o no pegados a un nodo
    salida = []
    for i, caja in enumerate(ndi.find_objects(piezas)):
        pix = np.argwhere(piezas[caja] == i + 1) + [caja[0].start, caja[1].start]
        extremos_px = pix[mapa[pix[:, 0], pix[:, 1]] == 1]
        cerrado = len(extremos_px) == 0 and len(pix) > 2
        inicio = tuple(int(v) for v in (extremos_px[0] if len(extremos_px) else pix[0]))
        pts = _camino(pix, cerrado, inicio)
        recorrido = np.vstack([pts, pts[:1]]) if cerrado else pts
        saltos = np.hypot(*np.diff(recorrido, axis=0).T)
        ramas = bool((saltos > _SALTO_MAX).any()) or len(pts) < 0.9 * len(pix)
        salida.append((pts, cerrado, pix, ramas))
    return salida


def _grafo(sk):
    """Esqueleto -> (nodos {id: (x, y)}, trazos). Un nodo es un cruce (varios píxeles juntos, su centro); un trazo
    es el camino entre dos nodos o extremos: {"pts" (x, y) con el nodo en la punta que toca, "a", "b", "cerrado"}."""
    from scipy import ndimage as ndi
    mapa = _mapa_cruces(sk)
    junt = ndi.binary_dilation(mapa >= 3, _K8)
    for vuelta in range(8):
        piezas = _piezas(sk & ~junt)
        malas = [pix for _pts, _c, pix, ramas in piezas if ramas]
        if not malas:
            break
        if not vuelta:       # solo si algo sale mal: lo que hoy sale bien no cambia
            junt = _uniones(sk, mapa)
            continue
        # dos ramas que salen de un cruce casi juntas quedan pegadas: el cruce crece hasta separarlas
        mal = np.zeros(sk.shape, bool)
        pix = np.vstack(malas)
        mal[pix[:, 0], pix[:, 1]] = True
        crecido = junt | (ndi.binary_dilation(junt, _K8) & ndi.binary_dilation(mal, _K8))
        if (crecido == junt).all():
            break
        junt = crecido
    if any(ramas for *_resto, ramas in piezas):      # nunca devolver un zigzag como si fuera el dibujo
        raise ErrorTrazado("No se pudieron separar los trazos.",
                           "Probá separando esas figuras en la imagen, o sin «Solo trazo».")
    en_nodo = junt & sk
    nodo_lab, n_nodos = ndi.label(en_nodo, _K8)
    nodos = {}
    if n_nodos:
        centros = ndi.center_of_mass(en_nodo, nodo_lab, range(1, n_nodos + 1))
        nodos = {i + 1: np.array([cx, cy]) for i, (cy, cx) in enumerate(centros)}
    trazos = []
    for pts, cerrado, _pix, _ramas in piezas:
        a = b = None
        if not cerrado:
            a = _nodo_en(nodo_lab, int(pts[0][1]), int(pts[0][0])) or None
            b = _nodo_en(nodo_lab, int(pts[-1][1]), int(pts[-1][0])) or None
            if len(pts) == 1:      # un solo píxel entre dos nodos pegados
                x0, y0 = int(pts[0][0]), int(pts[0][1])
                vistos = sorted({int(v) for v in nodo_lab[max(y0 - 1, 0):y0 + 2, max(x0 - 1, 0):x0 + 2].ravel() if v})
                a, b = (vistos + [None, None])[:2]
        if a is not None:
            pts = np.vstack([nodos[a], pts])
        if b is not None:
            pts = np.vstack([pts, nodos[b]])
        trazos.append({"pts": pts, "a": a, "b": b, "cerrado": cerrado})
    return nodos, trazos


def _largo(p):
    return float(np.hypot(*np.diff(p, axis=0).T).sum()) if len(p) > 1 else 0.0


def _invertir(t):
    t["pts"] = t["pts"][::-1]
    t["a"], t["b"] = t["b"], t["a"]


def _contraer(trazos, nodos, minimo):
    """Dos nodos unidos por un trazo de menos de `minimo` píxeles son un solo cruce (dos líneas gruesas que se
    cruzan dejan dos nodos pegados); un lazo de un nodo consigo mismo así de chico es polvo."""
    while True:
        cand = [(_largo(t["pts"]), i) for i, t in enumerate(trazos)
                if t["a"] is not None and t["b"] is not None and t["a"] != t["b"]]
        cand = [c for c in cand if c[0] < minimo]
        if not cand:
            break
        _l, i = min(cand)
        t = trazos.pop(i)
        a, b = t["a"], t["b"]
        nodos[a] = (nodos[a] + nodos[b]) / 2.0
        del nodos[b]
        for u in trazos:
            u["a"] = a if u["a"] == b else u["a"]
            u["b"] = a if u["b"] == b else u["b"]
    trazos[:] = [t for t in trazos
                 if not (t["a"] is not None and t["a"] == t["b"] and _largo(t["pts"]) < 3.0 * minimo)]


def _unir_grado_2(trazos, nodos):
    """Un nodo donde solo se tocan dos puntas no es un cruce: los dos trazos son uno (o un lazo cerrado)."""
    cambio = True
    while cambio:
        cambio = False
        incidencia = {}
        for i, t in enumerate(trazos):
            for lado in ("a", "b"):
                if t[lado] is not None:
                    incidencia.setdefault(t[lado], []).append((i, lado))
        for nid, lista in incidencia.items():
            if len(lista) != 2:
                continue
            (i, li), (j, lj) = lista
            if i == j:
                t = trazos[i]
                t.update(pts=t["pts"][:-1], a=None, b=None, cerrado=True)
            else:
                ti, tj = trazos[i], trazos[j]
                if li == "a":
                    _invertir(ti)
                if lj == "b":
                    _invertir(tj)
                trazos[i] = {"pts": np.vstack([ti["pts"], tj["pts"][1:]]), "a": ti["a"], "b": tj["b"],
                             "cerrado": False}
                trazos.pop(j)
            del nodos[nid]
            cambio = True
            break


def _remuestrear(p, cerrado):
    """A un punto por píxel (sin repetidos) y suavizado; los extremos de una cadena abierta no se corren."""
    from scipy.ndimage import gaussian_filter1d
    q = np.vstack([p, p[:1]]) if cerrado else p
    paso = np.hypot(*np.diff(q, axis=0).T)
    q = np.vstack([q[:1], q[1:][paso > 1e-9]])
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
    if len(q) < 2 or s[-1] < 1e-9:
        return None
    u = np.linspace(0.0, s[-1], max(3, round(s[-1]) + 1))
    r = np.column_stack([np.interp(u, s, q[:, 0]), np.interp(u, s, q[:, 1])])
    if cerrado:
        r = r[:-1]
    if len(r) >= 5:
        r = gaussian_filter1d(r, _SIGMA_PX, axis=0, mode="wrap" if cerrado else "nearest")
    return r


def _evaluar_spline(ctrl, n):
    """Puntos de la spline cúbica que pasa por `ctrl` (parámetro por cuerda y nudos promediados, como la spline
    de ajuste del boceto)."""
    from scipy.interpolate import make_interp_spline
    m = len(ctrl)
    cuerda = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(ctrl, axis=0).T))])
    if m == 2 or cuerda[-1] < 1e-12:
        return np.linspace(ctrl[0], ctrl[-1], n)
    u = cuerda / cuerda[-1]
    p = min(3, m - 1)
    nudos = np.concatenate([np.zeros(p + 1), [u[j:j + p].mean() for j in range(1, m - p)], np.ones(p + 1)])
    return make_interp_spline(u, ctrl, k=p, t=nudos)(np.linspace(0.0, 1.0, n))


def puntos_de_spline(p, tol):
    """Los pocos puntos de `p` (cadena densa) por los que pasa una spline que no se aparta más de `tol`: se parte
    de los dos extremos y se suma, de a uno, el punto más lejos de la curva (o el tramo que la curva se come),
    así la curva no ondula entre puntos."""
    from scipy.spatial import cKDTree
    n = len(p)
    if n < 3:
        return p
    arbol = cKDTree(p)
    idx = [0, n - 1]
    for _ in range(80):
        curva = _evaluar_spline(p[idx], 12 * len(idx) + 60)
        lejos, _i = cKDTree(curva).query(p)
        k = int(np.argmax(lejos))
        peor_curva, cerca = arbol.query(curva)
        if lejos[k] <= tol and peor_curva.max() <= tol:
            break
        if lejos[k] <= tol:
            k = int(cerca[int(np.argmax(peor_curva))])
        if k in idx:
            sig = [j for j in idx if j > k]
            k = (k + (sig[0] if sig else n - 1)) // 2
            if k in idx:
                break
        idx = sorted({*idx, k})
    return p[idx]


def _arco_entre(pts, tol):
    """Arco único por los puntos `pts` (de un extremo al otro) si todos caen sobre una circunferencia, si no None."""
    aj = _ajustar_circulo(pts) if len(pts) >= 5 else None
    if not aj or not _sobre(pts, aj[0], aj[1], tol) or aj[3] > _COBERTURA_CIRCULO:
        return None
    (cx, cy), r = aj[0], aj[1]
    ang = np.unwrap(np.arctan2(pts[:, 1] - cy, pts[:, 0] - cx))
    barrido = math.degrees(float(ang[-1] - ang[0]))
    if abs(barrido) < 5.0:
        return None
    return {"tipo": "arco", "centro": _pt((cx, cy)), "radio": round(r, 5), "p1": _pt(pts[0]), "p2": _pt(pts[-1]),
            "barrido": round(barrido, 5)}


def _unir_arcos(propios, p, tol):
    """Arcos seguidos que son una misma circunferencia (el ajuste voraz parte una esquina redonda en dos) -> uno."""
    salida, i = [], 0
    while i < len(propios):
        s = propios[i]
        if s["tipo"] == "arco" and i + 1 < len(propios) and propios[i + 1]["tipo"] == "arco":
            ini = int(np.argmin(np.hypot(*(p - s["p1"]).T)))
            fin = int(np.argmin(np.hypot(*(p - propios[i + 1]["p2"]).T)))
            unido = _arco_entre(p[ini:fin + 1], tol) if fin > ini else None
            if unido is not None:
                unido["p1"], unido["p2"] = s["p1"], propios[i + 1]["p2"]      # las puntas no se mueven: son nodos
                salida.append(unido)
                i += 2
                continue
        salida.append(s)
        i += 1
    return salida


def _limpio(segs, minimo):
    """¿Quedan pocas rectas y arcos casi tangentes, todos largos? (el borde de una banda redondeada: recta + arco)."""
    if not 1 <= len(segs) <= 3 or any(s["tipo"] not in ("linea", "arco") for s in segs):
        return False
    if all(s["tipo"] == "linea" for s in segs) or any(_largo_seg(s) < minimo for s in segs):
        return False
    for a, b in itertools.pairwise(segs):
        giro = abs(math.degrees((_tangentes(b)[0] - _tangentes(a)[1] + math.pi) % (2 * math.pi) - math.pi))
        if giro > (_GIRO_ARCO_ARCO if a["tipo"] == b["tipo"] == "arco" else _GIRO_RECTA_ARCO):
            return False
    return True


def _corridas(clase):
    """[(clase, i0, i1)] de las corridas seguidas de igual clase (i1 inclusive)."""
    salida, i0 = [], 0
    for i in range(1, len(clase) + 1):
        if i == len(clase) or clase[i] != clase[i0]:
            salida.append([int(clase[i0]), i0, i - 1])
            i0 = i
    return salida


def _clases_por_giro(p, s, cuerda, minimo):
    """Clase de cada punto de la cadena: 0 recta, +1 curva a la izquierda, -1 a la derecha (por el giro entre dos
    cuerdas seguidas). Las rectas más cortas que `minimo` y las curvas más cortas que `minimo` se pegan a la
    vecina; una curva corta entre dos rectas queda como 2: una esquina."""
    from scipy import ndimage

    n = len(p)
    k = max(2, round(cuerda / (s[-1] / (n - 1))))
    if n <= 2 * k + 2:
        return None
    v1, v2 = p[k:-k] - p[:-2 * k], p[2 * k:] - p[k:-k]
    giro = np.degrees(np.arctan2(v1[:, 0] * v2[:, 1] - v1[:, 1] * v2[:, 0], (v1 * v2).sum(axis=1)))
    c = np.where(giro > _GIRO_RECTO, 1, np.where(giro < -_GIRO_RECTO, -1, 0))
    clase = np.concatenate([np.full(k, c[0]), c, np.full(k, c[-1])])
    clase = ndimage.median_filter(clase, size=2 * (k // 2) + 1, mode="nearest")
    for _ in range(2 * n):
        cor = _corridas(clase)
        if len(cor) == 1:
            break
        cambio = False
        for j in sorted(range(len(cor)), key=lambda v: s[cor[v][2]] - s[cor[v][1]]):      # la más corta primero
            cl, i0, i1 = cor[j]
            if cl == 2 or s[i1] - s[i0] >= minimo:
                continue
            ant, sig = (cor[j - 1] if j else None), (cor[j + 1] if j + 1 < len(cor) else None)
            if cl != 0 and ant and sig and ant[0] == 0 and sig[0] == 0:
                clase[i0:i1 + 1] = 2                                    # esquina entre dos rectas
                cambio = True
                break
            vec = [v for v in (ant, sig) if v and v[0] != 2]
            if not vec:
                if cl == 0 and (ant is None or sig is None):
                    clase[i0:i1 + 1] = 2                              # la punta que queda tras una esquina del extremo
                    cambio = True
                    break
                continue
            ref = max(vec, key=lambda v: s[v[2]] - s[v[1]])
            clase[i0:i1 + 1] = ref[0]
            cambio = True
            break
        if not cambio:
            break
    return clase


def _ajuste_tangente(p, grosor, tol, minimo):
    """Rectas y arcos (hasta 6) para una cadena que son pocos tramos rectos y redondeados que empalman: las
    puntas redondeadas de una banda, una esquina con su radio. Cada tramo se ajusta por separado (recta por
    PCA, arco por círculo) y las uniones son la tangente o el cruce; si algo no cierra (un tramo que no es
    ni recta ni círculo, un empalme torcido, la forma ajustada se aparta más de `tol` de la cadena) devuelve None
    y la cadena queda como spline."""
    from scipy.spatial import cKDTree

    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    if s[-1] < 2 * minimo:
        return None
    clase = _clases_por_giro(p, s, grosor, minimo)
    if clase is None:
        return None
    prims = []                       # (tipo, parametros, i0, i1, signo)
    cor = _corridas(clase)
    for j, (cl, i0, i1) in enumerate(cor):
        q = p[i0:i1 + 1]
        if cl == 2:
            continue
        if len(q) < 3:
            return None
        if cl == 0:
            c = q.mean(axis=0)
            d = np.linalg.svd(q - c, full_matrices=False)[2][0]
            if float(np.abs((q - c) @ np.array([-d[1], d[0]])).max()) > tol:
                return None
            prims.append(("linea", (c, d), i0, i1, 0))
        else:
            aj = _ajustar_circulo(q) if len(q) >= 5 else None
            if not aj or not _sobre(q, aj[0], aj[1], tol) or aj[3] > _COBERTURA_CIRCULO:
                return None
            if aj[1] < _RADIO_ESQUINA * grosor and prims and prims[-1][0] == "linea" \
                    and j + 1 < len(cor) and cor[j + 1][0] == 0:
                continue                 # la línea central de una esquina viva sale redondeada por el suavizado
            prims.append(("arco", (np.array(aj[0]), aj[1]), i0, i1, cl))
    if not 1 <= len(prims) <= 6 or not any(t == "arco" for t, *_ in prims):
        return None
    pts_u = [p[0]]                    # uniones: extremos exactos y, adentro, tangente o cruce
    for (ta, pa, _a0, a1, _sa), (tb, pb, _b0, _b1, _sb) in itertools.pairwise(prims):
        b = p[a1]
        if ta == tb == "linea":
            (c1, d1), (c2, d2) = pa, pb
            den = d1[0] * d2[1] - d1[1] * d2[0]
            if abs(den) < 1e-9:
                return None
            j = c1 + d1 * (((c2[0] - c1[0]) * d2[1] - (c2[1] - c1[1]) * d2[0]) / den)
        elif "linea" in (ta, tb):
            c, d = pa if ta == "linea" else pb
            cen, r = pb if ta == "linea" else pa
            pie = c + d * float(np.dot(cen - c, d))                      # la tangente: el pie del centro sobre la recta
            if abs(math.dist(pie, cen) - r) > tol:
                return None
            j = cen + (pie - cen) * (r / max(math.dist(pie, cen), 1e-12))
        else:
            (c1, r1), (c2, r2) = pa, pb
            dv = c2 - c1
            dd = float(np.hypot(*dv))
            if not (0 < dd <= r1 + r2 and dd >= abs(r1 - r2)):
                return None
            a = (r1 * r1 - r2 * r2 + dd * dd) / (2 * dd)
            h = math.sqrt(max(r1 * r1 - a * a, 0.0))
            base, perp = c1 + a * dv / dd, np.array([-dv[1], dv[0]]) / dd
            j = min((base + h * perp, base - h * perp), key=lambda q: math.dist(q, b))
        if math.dist(j, b) > 2.0 * grosor + tol:
            return None
        pts_u.append(j)
    pts_u.append(p[-1])
    segs = []
    for (t, par, _i0, _i1, sg), a, z in zip(prims, pts_u[:-1], pts_u[1:], strict=True):
        if t == "linea":
            segs.append({"tipo": "linea", "p1": _pt(a), "p2": _pt(z)})
        else:
            segs.append({"tipo": "arco", "centro": _pt(par[0]), "radio": round(par[1], 5), "p1": _pt(a), "p2": _pt(z),
                         "barrido": float(sg)})
            fijar_extremo(segs[-1], True, z)
    if any(s_["tipo"] == "arco" and not 3.0 <= abs(s_["barrido"]) <= _COBERTURA_CIRCULO for s_ in segs):
        return None
    if any(_largo_seg(s_) < minimo for s_ in segs):
        return None
    for a, b in itertools.pairwise(segs):
        if a["tipo"] == b["tipo"] == "linea":
            continue                                                     # esquina viva: no empalma
        giro = abs(math.degrees((_tangentes(b)[0] - _tangentes(a)[1] + math.pi) % (2 * math.pi) - math.pi))
        if giro > (_GIRO_ARCO_ARCO if a["tipo"] == b["tipo"] == "arco" else _GIRO_RECTA_ARCO):
            return None
    denso = np.vstack([muestrear_segmento(s_, max(tol / 2.0, 0.05)) for s_ in segs])
    if max(float(cKDTree(denso).query(p)[0].max()), float(cKDTree(p).query(denso)[0].max())) > 1.3 * tol:
        return None
    return segs


def _tramo_pocos(propios, cadena, umb, tol_arco, minimo, grosor=0.0):
    """Tramo de curva entre esquinas: si es una circunferencia, un arco; si son pocas rectas y arcos que empalman
    (una esquina o punta redonda), esos mismos; si no, una spline de pocos puntos (la cadena densa de los contornos
    se cambia por los pocos puntos que no se apartan de ella)."""
    p = np.array(cadena, float)
    p[0], p[-1] = extremos(propios[0])[0], extremos(propios[-1])[1]
    unico = _arco_entre(p, tol_arco)
    if unico is not None:
        return [unico]
    segs = _unir_arcos(propios, p, tol_arco)
    tang = _ajuste_tangente(p, grosor, tol_arco, minimo) if grosor else None
    if tang is not None:
        return tang
    if _limpio(segs, minimo):
        return segs
    return [{"tipo": "spline", "puntos": [_pt(q) for q in puntos_de_spline(p, _TOL_SPLINE * umb.tol)]}]


def _sobre(pts, centro, radio, tol):
    """¿Los puntos están sobre la circunferencia? El 90 % a menos de `tol` y ninguno a más de 3 veces (las
    puntas pegadas a un nodo se tuercen un poco hacia él)."""
    res = np.abs(np.hypot(pts[:, 0] - centro[0], pts[:, 1] - centro[1]) - radio)
    return float(np.percentile(res, 90)) <= tol and float(res.max()) <= 3.0 * tol


def _arco_de_trazo(tz, centro, radio, nodo_mm):
    """Arco de la circunferencia (`centro`, `radio`) que recorre el trazo, de su nodo inicial al final."""
    pts = np.array(tz["mm"], float)
    if tz["a"] is not None:
        pts[0] = nodo_mm[tz["a"]]
    if tz["b"] is not None:
        pts[-1] = nodo_mm[tz["b"]]
    ang = np.unwrap(np.arctan2(pts[:, 1] - centro[1], pts[:, 0] - centro[0]))
    barrido = math.degrees(float(ang[-1] - ang[0]))
    return {"tipo": "arco", "centro": _pt(centro), "radio": round(radio, 5), "p1": _pt(pts[0]), "p2": _pt(pts[-1]),
            "barrido": round(barrido, 5)}


def _circulos(trazos, nodo_mm, t):
    """Trazos que, juntos, dan la vuelta entera por una misma circunferencia (un círculo atravesado o con tallos
    queda partido en arcos en cada nodo). Sin nodos: un círculo. Con nodos (otros trazos lo tocan): arcos con el
    MISMO centro y radio, de nodo a nodo, y los nodos se apoyan en la circunferencia. Devuelve [(segmentos,
    abierto)] y marca en cada trazo usado `usado`."""
    tol = 1.6 * t
    cand = []
    for k, tz in enumerate(trazos):
        pts = tz["mm"]
        if len(pts) < 8:
            continue
        aj = _ajustar_circulo(pts)
        if aj and aj[1] >= 3.0 * t and aj[3] >= 20.0 and _sobre(pts, aj[0], aj[1], tol):
            cand.append((aj[3], k, aj[0], aj[1]))
    salida = []
    for _cob, k, (cx, cy), r in sorted(cand, reverse=True):
        if trazos[k].get("usado"):
            continue
        grupo = [j for j, tz in enumerate(trazos) if not tz.get("usado") and j != k
                 and _sobre(tz["mm"], (cx, cy), r, tol)]
        grupo.append(k)
        todos = np.vstack([trazos[j]["mm"] for j in grupo])
        aj = _ajustar_circulo(todos)
        if not aj or aj[3] < _COBERTURA_CIRCULO or not _sobre(todos, aj[0], aj[1], tol):
            continue
        (cx, cy), r = aj[0], aj[1]
        for j in grupo:
            trazos[j]["usado"] = True
            for nid in (trazos[j]["a"], trazos[j]["b"]):
                if nid is not None:
                    d = np.array(nodo_mm[nid]) - (cx, cy)
                    largo = float(np.hypot(*d))
                    if largo > 1e-9:
                        nodo_mm[nid] = _pt(np.array([cx, cy]) + d * (r / largo))
        con_nodos = [trazos[j] for j in grupo if trazos[j]["a"] is not None or trazos[j]["b"] is not None]
        if not con_nodos:
            salida.append(([{"tipo": "circulo", "centro": _pt((cx, cy)), "radio": round(r, 5)}], False))
            continue
        for j in grupo:
            arco = _arco_de_trazo(trazos[j], (cx, cy), r, nodo_mm)
            if abs(arco["barrido"]) >= 359.0:        # un lazo que sale y vuelve al mismo nodo: da la vuelta entera
                salida.append(([{"tipo": "circulo", "centro": arco["centro"], "radio": arco["radio"]}], False))
            elif abs(arco["barrido"]) > 1e-6:
                salida.append(([arco], True))
    return salida


def _mover(seg, es_fin, valor):
    if seg["tipo"] in ("linea", "arco"):
        fijar_extremo(seg, es_fin, valor)
    elif "puntos" in seg:
        seg["puntos"][-1 if es_fin else 0] = _pt(valor)


def _largo_seg(s):
    if s["tipo"] == "circulo":
        return 2.0 * math.pi * s["radio"]
    if s["tipo"] == "linea":
        return math.dist(s["p1"], s["p2"])
    if s["tipo"] == "arco":
        return abs(math.radians(s["barrido"])) * s["radio"]
    return sum(math.dist(a, b) for a, b in itertools.pairwise(s["puntos"]))


def _cruce_rectas(a, b):
    """Punto donde se cortan las rectas de los segmentos `a` y `b` (líneas), o None si son casi paralelas."""
    (x1, y1), (x2, y2), (x3, y3), (x4, y4) = a["p1"], a["p2"], b["p1"], b["p2"]
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-9 * max(1.0, math.dist(a["p1"], a["p2"]) * math.dist(b["p1"], b["p2"])):
        return None
    u = (x1 * y2 - y1 * x2)
    v = (x3 * y4 - y3 * x4)
    return [(u * (x3 - x4) - (x1 - x2) * v) / den, (u * (y3 - y4) - (y1 - y2) * v) / den]


def _sin_diminutos(segs, cerrado, minimo=MIN_ENTIDAD_MM):
    """Quita los segmentos de menos de `minimo` (el polvo; con trazo grueso, lo que mide menos que el trazo: es una
    esquina chaflanada): los vecinos se juntan en el medio del que sale, o en la esquina viva si son dos rectas.
    Un trazo que queda sin nada devuelve []."""
    segs = list(segs)
    while len(segs) >= 1:
        i = next((k for k, s in enumerate(segs) if _largo_seg(s) < minimo), None)
        if i is None:
            break
        s = segs.pop(i)
        e = extremos(s)
        if e[0] is None or not segs:
            continue
        ant = segs[i - 1] if i > 0 or cerrado else None
        sig = segs[i] if i < len(segs) else (segs[0] if cerrado else None)
        # en la punta de un trazo abierto el vecino se queda con el extremo (es un nodo: no se corre)
        medio = e[0] if ant is None else e[1] if sig is None else \
            [(e[0][0] + e[1][0]) / 2.0, (e[0][1] + e[1][1]) / 2.0]
        if ant is not None and sig is not None and ant["tipo"] == sig["tipo"] == "linea":
            esquina = _cruce_rectas(ant, sig)
            if esquina is not None and math.dist(esquina, medio) <= 2.0 * max(minimo, _largo_seg(s)):
                medio = esquina
        if ant is not None:
            _mover(ant, True, medio)
        if sig is not None:
            _mover(sig, False, medio)
    return segs


def _ortogonales(grupos, tope):
    """Las rectas casi horizontales (o verticales) quedan exactamente horizontales (o verticales): sus dos
    extremos comparten la coordenada, y los puntos que otros trazos comparten se mueven juntos."""
    def clave(p):
        return (round(p[0], 5), round(p[1], 5))

    registro, rectas = {}, []
    for segs in grupos:
        for s in segs:
            ini, fin = extremos(s)
            if ini is None:
                continue
            registro.setdefault(clave(ini), []).append((s, False))
            registro.setdefault(clave(fin), []).append((s, True))
            if s["tipo"] == "linea":
                rectas.append(s)
    padre = [{}, {}]            # unión de puntos por eje: x (0) e y (1)
    rango = [{}, {}]

    def raiz(eje, k):
        while padre[eje].setdefault(k, k) != k:
            padre[eje][k] = padre[eje][padre[eje][k]]
            k = padre[eje][k]
        return k

    for s in sorted(rectas, key=_largo_seg, reverse=True):
        a, b = clave(s["p1"]), clave(s["p2"])
        dx, dy = abs(s["p2"][0] - s["p1"][0]), abs(s["p2"][1] - s["p1"][1])
        for eje, desvio, largo in ((1, dy, dx), (0, dx, dy)):
            if desvio <= tope and desvio <= _ANGULO_ORTOGONAL * largo:
                ra, rb = raiz(eje, a), raiz(eje, b)
                lo = min(rango[eje].get(ra, (a[eje], a[eje]))[0], rango[eje].get(rb, (b[eje], b[eje]))[0])
                hi = max(rango[eje].get(ra, (a[eje], a[eje]))[1], rango[eje].get(rb, (b[eje], b[eje]))[1])
                if ra == rb or hi - lo <= tope:
                    padre[eje][rb] = ra
                    rango[eje][ra] = (lo, hi)
    for k, lista in registro.items():
        nuevo = list(k)
        for eje in (0, 1):
            if k in padre[eje]:
                lo, hi = rango[eje].get(raiz(eje, k), (k[eje], k[eje]))
                nuevo[eje] = round((lo + hi) / 2.0, 5)
        if tuple(nuevo) != k:
            for s, es_fin in lista:
                _mover(s, es_fin, nuevo)


def _firma(segs):
    """Qué dibuja un trazo (extremos y un punto del medio de cada segmento): dos trazos iguales dan la misma."""
    def de(s):
        if s["tipo"] == "circulo":
            return ("c", *s["centro"], s["radio"])
        ini, fin = extremos(s)
        medio = (*s["centro"], round(s["barrido"], 1)) if s["tipo"] == "arco" else (s["puntos"][len(s["puntos"]) // 2] if "puntos" in s else ())
        return (*sorted((tuple(ini), tuple(fin))), tuple(medio))
    return frozenset(de(s) for s in segs)


def trazar(tinta, nivel, escala, alto_px, tol, avisar=None):
    """Imagen de tinta (0..255) -> (contornos del modelo, info). Un contorno por trazo, con `abierto` si no cierra;
    `tol` es la tolerancia del ajuste en mm."""
    from scipy import ndimage as ndi

    def paso(frac, texto):
        if avisar is not None:
            avisar(frac, texto)

    paso(0.25, "Buscando la tinta…")
    tinta_px = _mascara(tinta, nivel)
    if not tinta_px.any():
        raise ErrorTrazado("No se encontró nada para trazar.", "Probá con otra imagen o con más detalle.")
    ys, xs = np.nonzero(tinta_px)
    y0, x0 = int(ys.min()) - 1, int(xs.min()) - 1       # con 1 px de fondo alrededor: una recta suelta no queda como un rectángulo entero
    tinta_px = np.pad(tinta_px[y0 + 1:int(ys.max()) + 1, x0 + 1:int(xs.max()) + 1], 1)
    paso(0.35, "Adelgazando los trazos…")
    sk = adelgazar(tinta_px)
    edt = ndi.distance_transform_edt(tinta_px)
    ancho_trazo = max(1.0, 2.0 * float(np.median(edt[sk])) - 1.0)        # grosor medio de la línea, en píxeles
    rellenos = int(ndi.label(edt > 1.5 * ancho_trazo)[1])      # tinta más ancha que 3 trazos: un relleno, no una línea
    del edt
    sk = _podar(sk, max(5.0, 2.0 * ancho_trazo))
    paso(0.5, "Uniendo los trazos…")
    nodos, trazos = _grafo(sk)
    _contraer(trazos, nodos, max(2.0, 1.2 * ancho_trazo))
    _unir_grado_2(trazos, nodos)
    trazos = [t for t in trazos if t["a"] is not None or t["b"] is not None
              or _largo(t["pts"]) >= max(6.0, 1.5 * ancho_trazo)]
    if not trazos:
        raise ErrorTrazado("No se encontró nada para trazar.", "Probá con otra imagen o con más detalle.")
    if len(trazos) > MAX_TRAZOS:
        raise ErrorTrazado(f"Hay {len(trazos)} trazos: el tope es {MAX_TRAZOS}.", "«Solo trazo» no sigue más trazos que ese tope: probá con una imagen más simple.")
    avisos = []
    if len(trazos) > TRAZOS_LENTOS:
        avisos.append(f"Hay {len(trazos)} trazos: «Solo trazo» va a tardar un rato.")
    if rellenos:
        avisos.append(f"{rellenos} zona(s) rellena(s) de tinta sin trazar: «Solo trazo» sigue líneas, no rellenos.")

    def a_mm(p):
        p = np.asarray(p, float)
        return np.column_stack([(p[..., 0] + x0 + 0.5) * escala, (alto_px - (p[..., 1] + y0 + 0.5)) * escala])

    nodo_mm = {nid: _pt(a_mm(p[None])[0]) for nid, p in nodos.items()}
    utiles = []
    for t in trazos:
        pts = t["pts"].copy()
        if t["a"] is not None:
            pts[0] = nodos[t["a"]]
        if t["b"] is not None:
            pts[-1] = nodos[t["b"]]
        r = _remuestrear(pts, t["cerrado"])
        if r is None or len(r) < 2:
            continue
        t["mm"] = a_mm(r)
        utiles.append(t)
    trazos = utiles
    grosor_mm = ancho_trazo * escala
    paso(0.7, "Buscando círculos…")
    # el esqueleto se corre cerca de los cruces una fracción del grosor: para decir «es un círculo» se tolera eso
    circulos = _circulos(trazos, nodo_mm, max(tol, _TOL_GROSOR * grosor_mm))
    umb = replace(Umbrales.desde_tol(tol), giro_suave=_GIRO_SUAVE, giro_poligono=_GIRO_POLIGONO)
    minimo_lazo = max(MIN_ENTIDAD_MM, 1.5 * grosor_mm)      # un lazo más chico que el trazo es un hueco del cruce
    minimo_seg = max(MIN_ENTIDAD_MM, _LARGO_GROSOR * grosor_mm)
    tol_arco = max(tol, _TOL_GROSOR * grosor_mm)

    def tramo(propios, cadena, u):
        return _tramo_pocos(propios, cadena, u, tol_arco, minimo_seg, grosor_mm)

    grupos, abiertos = [], []
    paso(0.8, "Ajustando rectas, arcos y curvas…")
    for t in trazos:
        if t.get("usado"):
            continue
        pts = t["mm"].copy()
        if t["a"] is not None:
            pts[0] = nodo_mm[t["a"]]
        if t["b"] is not None:
            pts[-1] = nodo_mm[t["b"]]
        if t["cerrado"] and (len(pts) < 3 or float(np.ptp(pts, axis=0).max()) < minimo_lazo):
            continue
        segs = _segmentos(pts, umb) if t["cerrado"] else _segmentos_cadena(pts, umb, spline=tramo)
        segs = _sin_diminutos(segs, t["cerrado"], minimo_seg)
        if segs:
            grupos.append(segs)
            abiertos.append(not t["cerrado"])
    grupos = [segs for segs, _a in circulos] + grupos
    abiertos = [a for _s, a in circulos] + abiertos
    _ortogonales(grupos, 2.0 * tol)
    contornos, vistos = [], set()
    for segs, abierto in zip(grupos, abiertos, strict=True):
        if segs[0]["tipo"] == "circulo" and len(segs) == 1 and 2.0 * segs[0]["radio"] < minimo_lazo:
            continue
        firma = _firma(segs)
        if firma in vistos:
            continue
        vistos.add(firma)
        contornos.append({"id": len(contornos), "padre": None, "agujero": False, "abierto": abierto,
                          "area_mm2": 0.0, "segmentos": segs})
    if not contornos:
        raise ErrorTrazado("No se encontró nada para trazar.", "Probá con otra imagen o con más detalle.")
    return contornos, {"nodos": len(nodo_mm), "circulos": len(circulos), "grosor_px": round(ancho_trazo, 2),
                       "avisos": avisos}
