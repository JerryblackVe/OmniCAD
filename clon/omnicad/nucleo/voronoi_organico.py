"""Voronoi orgánico (P-262): un sólido hecho cáscara hueca con un agujero redondeado por celda de Voronoi.

Equivale a lo que en Grasshopper se arma con Dendro o Weaverbird (Voronoi sobre la superficie, engrosar y
suavizar); Fusion no tiene un comando propio. Las aristas se redondean con un empalme y se arma un campo de
distancia (SDF, positivo adentro): cáscara de espesor `espesor` hacia adentro, intersecada en forma suave con una
red de nervios que siguen los bordes de celdas de Voronoi de tamaños muy distintos (pocas enormes, algunas medianas
y muchas chicas). Tetraedros en marcha en numpy la convierten en una malla estanca y un alisado de Taubin la deja
lisa. Sin Qt y sin timeline.
"""
import math

import numpy as np

from . import geometria as geo

# Topes de la grilla del campo: puntos cerca de la piel (los únicos que se calculan de verdad, en bloques de
# _BLOQUE³) y puntos en total (solo arreglos livianos de signo). Con más, el paso de la grilla crece y se avisa.
_TOPE_GRILLA = 4_500_000
_TOPE_TOTAL = 30_000_000
_BLOQUE = 4
_TOPE_MUESTRAS = 400_000


def _triangulos_fijos(m):
    """Los triángulos de `m` en un orden y con unas diagonales que dependen solo de sus vértices. El teselador desempata
    los cuadriláteros inscriptos en un círculo según el ruido de las coordenadas: la misma pieza movida daba otras
    diagonales y, sorteadas sobre ellas, otras celdas (B-1803)."""
    orden = np.lexsort(np.round(m.vertices, 6).T[::-1])
    rango = np.empty(len(orden), np.int64)
    rango[orden] = np.arange(len(orden))
    v = m.vertices[orden]
    p, caras, grupo = v.tolist(), rango[m.caras].tolist(), m.grupos.tolist()
    lados = {(f[i - 1], f[i]): k for k, f in enumerate(caras) for i in range(3)}

    def angulo(c, a, b):
        u, w = [x - y for x, y in zip(p[a], p[c], strict=True)], [x - y for x, y in zip(p[b], p[c], strict=True)]
        cruz = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        return math.atan2(math.hypot(*cruz), sum(x * y for x, y in zip(u, w, strict=True)))

    pila = [e for e in lados if e[0] < e[1]]
    while pila:                       # cada vuelta de diagonal baja la suma de sus vértices menores: termina
        a, b = pila.pop()
        i, j = lados.get((a, b)), lados.get((b, a))
        if i is None or j is None or grupo[i] != grupo[j]:
            continue
        c, d = sum(caras[i]) - a - b, sum(caras[j]) - a - b
        if min(c, d) > a or c == d or (c, d) in lados or (d, c) in lados:
            continue
        if abs(angulo(c, a, b) + angulo(d, a, b) - math.pi) > 1e-6:
            continue
        del lados[a, b], lados[b, a]
        caras[i], caras[j] = [a, d, c], [d, b, c]
        for k in (i, j):
            lados.update({(caras[k][n - 1], caras[k][n]): k for n in range(3)})
        pila += [tuple(sorted(e)) for e in ((a, d), (d, b), (b, c), (c, a))]
    c = np.array(caras, np.int64)
    c = np.take_along_axis(c, (c.argmin(1)[:, None] + np.arange(3)) % 3, 1)       # el menor primero, sin dar vuelta
    return v[c[np.lexsort(c.T[::-1])]]


def _muestras(m, paso, rng):
    """Puntos al azar sobre la malla (densidad 1/paso²) con la normal de cada uno."""
    t = _triangulos_fijos(m)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    areas = np.linalg.norm(n, axis=1) / 2
    cuantas = int(min(_TOPE_MUESTRAS, max(1000, areas.sum() / paso**2)))
    cual = rng.choice(len(t), size=cuantas, p=areas / areas.sum())
    r1, r2 = np.sqrt(rng.random(cuantas))[:, None], rng.random(cuantas)[:, None]
    a, b, c = t[cual, 0], t[cual, 1], t[cual, 2]
    puntos = (1 - r1) * a + r1 * (1 - r2) * b + r1 * r2 * c
    normales = n[cual] / np.maximum(2 * areas[cual], 1e-300)[:, None]
    return puntos, normales


def _aristas(m, paso):
    """Puntos cada `paso` sobre las aristas que separan dos caras B-rep distintas (hacen de marco)."""
    c = m.caras
    medias = np.concatenate([c[:, [0, 1]], c[:, [1, 2]], c[:, [2, 0]]])
    grupo = np.tile(m.grupos, 3)
    clave = np.sort(medias, axis=1)
    _, inv = np.unique(clave, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    distintos = np.zeros(inv.max() + 1, bool)
    primero = np.full(inv.max() + 1, -1)
    primero[inv] = grupo
    distintos[inv[grupo != primero[inv]]] = True
    segmentos = np.unique(clave[distintos[inv]], axis=0)
    if not len(segmentos):
        return np.zeros((0, 3))
    a, b = m.vertices[segmentos[:, 0]], m.vertices[segmentos[:, 1]]
    partes = np.maximum(1, np.ceil(np.linalg.norm(b - a, axis=1) / paso)).astype(int)
    fila = np.repeat(np.arange(len(a)), partes + 1)
    s = (np.arange(len(fila)) - np.repeat(np.cumsum(partes + 1) - (partes + 1), partes + 1)) / partes[fila]
    return a[fila] + s[:, None] * (b[fila] - a[fila])


def _lloyd(puntos, peso, celdas, rng, vueltas=2):
    """Centros de celda: más densos donde pesa más (cerca de las aristas); pocas vueltas de Lloyd con peso, para
    que las celdas queden parejas pero de tamaños distintos, como en una espuma."""
    from scipy.spatial import cKDTree
    s = puntos[rng.choice(len(puntos), celdas, replace=False, p=peso / peso.sum())]
    arbol = cKDTree(puntos)
    for _ in range(vueltas):
        cerca = cKDTree(s).query(puntos)[1]
        cuenta = np.bincount(cerca, peso, celdas)[:, None]
        suma = np.column_stack([np.bincount(cerca, peso * puntos[:, i], celdas) for i in range(3)])
        centro = np.where(cuenta > 0, suma / np.maximum(cuenta, 1e-300), s)
        s = puntos[arbol.query(centro)[1]]       # el centroide se vuelve a apoyar sobre la piel
    return s


def _sitios(puntos, peso, celdas, lado, rng):
    """Centros y radios de las celdas: ~1,5 enormes por cara (agujero del 40–50 % del lado), algunas medianas lejos
    de las aristas y el resto chicas, más densas en las aristas. Devuelve (sitios, radios)."""
    from scipy.spatial import cKDTree
    grandes = min(9, celdas // 6)
    radios = np.concatenate([rng.uniform(0.24, 0.28, grandes), rng.uniform(0.11, 0.16, min(12, celdas // 6))]) * lado
    lejos_borde = 1 / peso**2                    # las grandes, en medio de las caras (como en la foto)
    sitios, r_ok = [], []
    for r in radios:
        for c in rng.choice(len(puntos), 64, p=lejos_borde / lejos_borde.sum()):
            if all(np.linalg.norm(puntos[c] - s) >= 0.95 * (r + rs) for s, rs in zip(sitios, r_ok, strict=True)):
                sitios.append(puntos[c])
                r_ok.append(r)
                break
    libre = np.ones(len(puntos), bool)
    if sitios:
        d, i = cKDTree(sitios).query(puntos)
        libre = d > np.asarray(r_ok)[i]
    chicas = min(celdas - len(sitios), int(libre.sum()) // 8)
    if chicas < 2:
        raise geo.ErrorGeometria("Muy pocas celdas para este sólido: subí la cantidad.")
    s = _lloyd(puntos[libre], peso[libre], chicas, rng)
    r_chico = cKDTree(s).query(s, k=2)[0][:, 1] / 2      # media distancia a la vecina más cercana
    return np.concatenate([np.reshape(sitios, (-1, 3)), s]), np.concatenate([r_ok, r_chico])


def _mallar(campo, n, lo, h):
    """Superficie `campo` = 0 (positivo adentro) por tetraedros en marcha: 6 tetraedros de Kuhn por cubo de la
    grilla, iguales en todos los cubos, así las caras vecinas coinciden y la malla sale estanca. En numpy (sin
    VTK: el instalador no lo trae) y solo en los cubos que cruzan la superficie."""
    from itertools import permutations
    paso = np.array([n[1] * n[2], n[2], 1])
    pos = (campo > 0).reshape(n)
    esq = [pos[dx:n[0] - 1 + dx, dy:n[1] - 1 + dy, dz:n[2] - 1 + dz] for dx in (0, 1) for dy in (0, 1) for dz in (0, 1)]
    cruza = np.logical_or.reduce(esq) & ~np.logical_and.reduce(esq)
    ci, cj, ck = np.nonzero(cruza)
    base = ci * paso[0] + cj * paso[1] + ck
    tets, signo = [], []
    for orden in permutations(range(3)):     # del vértice (0,0,0) al (1,1,1) por cada orden de los ejes
        e, idx, ejes = np.zeros(3, int), [0], []
        for eje in orden:
            e[eje] += 1
            idx.append(int(e @ paso))
            ejes.append(np.eye(3)[eje])
        tets.append(idx)
        signo.append(np.linalg.det(np.cumsum(ejes, 0)) > 0)
    T = (base[:, None, None] + np.array(tets)[None]).reshape(-1, 4)
    adentro = campo[T] > 0
    cuenta = adentro.sum(1)
    orden = np.argsort(~adentro, axis=1, kind="stable")       # los de adentro primero
    T = np.take_along_axis(T, orden, 1)
    # Orientación: con el tetraedro positivo y un orden par, los triángulos de abajo miran hacia afuera del
    # material; si no, se dan vuelta.
    impar = sum(orden[:, i] > orden[:, j] for i in range(4) for j in range(i + 1, 4)) % 2 == 1
    al_reves = impar ^ ~np.tile(signo, len(base))
    uno, tres, dos = T[cuenta == 1], T[cuenta == 3], T[cuenta == 2]
    vuelta = np.concatenate([al_reves[cuenta == 1], al_reves[cuenta == 3], al_reves[cuenta == 2], al_reves[cuenta == 2]])
    # Cada triángulo, como 3 aristas (adentro, afuera) de la grilla.
    tri = np.concatenate([
        np.stack([uno[:, [0, 1]], uno[:, [0, 2]], uno[:, [0, 3]]], 1),
        np.stack([tres[:, [0, 3]], tres[:, [1, 3]], tres[:, [2, 3]]], 1),
        np.stack([dos[:, [0, 2]], dos[:, [0, 3]], dos[:, [1, 3]]], 1),
        np.stack([dos[:, [0, 2]], dos[:, [1, 3]], dos[:, [1, 2]]], 1)])
    claves, caras = np.unique(np.sort(tri, axis=2).reshape(-1, 2) @ np.array([len(campo), 1]), return_inverse=True)
    a, b = claves // len(campo), claves % len(campo)
    adentro_a = campo[a] > 0
    a, b = np.where(adentro_a, a, b), np.where(adentro_a, b, a)
    t = (campo[a] / (campo[a] - campo[b]))[:, None]
    punto = lambda i: lo + h * np.stack(np.unravel_index(i, n), -1)   # noqa: E731
    v = punto(a) + t * (punto(b) - punto(a))
    caras = caras.reshape(-1, 3)
    caras[vuelta] = caras[vuelta][:, ::-1]
    return v, caras


def _alisar(v, caras, vueltas):
    """Alisado de Taubin (λ/μ): piel lisa de plástico sin encoger la pieza."""
    from scipy.sparse import coo_matrix
    i = np.concatenate([caras[:, 0], caras[:, 1], caras[:, 2], caras[:, 1], caras[:, 2], caras[:, 0]])
    j = np.concatenate([caras[:, 1], caras[:, 2], caras[:, 0], caras[:, 0], caras[:, 1], caras[:, 2]])
    A = coo_matrix((np.ones(len(i)), (i, j)), shape=(len(v), len(v))).tocsr()
    A.data[:] = 1                                   # cada arista vecina cuenta una vez
    grado = np.asarray(A.sum(1))
    for _ in range(vueltas):
        for f in (0.5, -0.53):
            v = v + f * (A @ v / grado - v)
    return v


def _redondear(forma, radio):
    """Empalme de radio `radio` en todas las aristas (la piel redondeada de la foto), o None si el kernel no puede."""
    from .solidos_modificar import empalme
    try:
        r = empalme(forma, [{"aristas": geo._aristas_unicas(forma), "tipo": "constante", "radio": radio}])
    except Exception:  # noqa: BLE001 — sin redondeo se sigue con la forma original
        return None
    return r if r is not None and geo.es_valida(r) else None


def _min_suave(valores, k):
    """Mínimo suave (log-sum-exp) por fila con radio k (número o uno por fila): redondea las esquinas del agujero."""
    m = valores.min(axis=1, keepdims=True)
    k = np.maximum(np.broadcast_to(np.asarray(k, float).reshape(-1, 1), m.shape), 1e-12)
    return (m - k * np.log(np.exp(-(valores - m) / k).sum(axis=1, keepdims=True)))[:, 0]


def _unir_suave(a, b, k):
    """Mínimo de dos distancias con redondeo solo donde se acercan a menos de k."""
    minimo = np.minimum(a, b)
    if k > 0:
        mezcla = np.maximum(k - np.abs(a - b), 0) / k
        minimo -= mezcla**2 * k / 4
    return minimo


def _cascara(sd, espesor):
    """Distancia negativa en una piel de `espesor` hacia adentro del sólido."""
    return np.abs(sd + espesor / 2) - espesor / 2


def _grilla(caja, h, margen):
    lo, hi = caja[0] - margen, caja[1] + margen
    return lo, np.ceil((hi - lo) / h).astype(int) + 1


def _distancia_grilla(puntos, normales, lo, n, h, cota, es_interior=None):
    """Distancia con signo (+ afuera), índices de la banda y pies sobre la superficie."""
    from scipy.ndimage import label
    from scipy.spatial import cKDTree

    arbol = cKDTree(puntos)
    nb = -(-n // _BLOQUE)
    centros = lo + h * (_BLOQUE * np.stack(np.meshgrid(*map(np.arange, nb), indexing="ij"), -1).reshape(-1, 3)
                        + (_BLOQUE - 1) / 2)
    activo = np.isfinite(arbol.query(centros, distance_upper_bound=cota + 0.87 * (_BLOQUE - 1) * h, workers=-1)[0])
    activo = activo.reshape(nb).repeat(_BLOQUE, 0).repeat(_BLOQUE, 1).repeat(_BLOQUE, 2)[:n[0], :n[1], :n[2]]
    ia = np.flatnonzero(activo)
    P = lo + h * np.stack(np.unravel_index(ia, n), -1)
    # Primero aproximada; después exacta por tandas. Fuera de cota/2 solo se necesita el signo.
    aprox = arbol.query(P, distance_upper_bound=cota, workers=-1, eps=1)[0]
    d, cual = np.full(len(P), np.inf), np.full(len(P), len(puntos))
    limites = np.linspace(0, cota, 8)[1:]
    de_tanda = np.searchsorted(limites, aprox)
    for k, hasta in enumerate(limites):
        tanda = de_tanda == k
        d[tanda], cual[tanda] = arbol.query(P[tanda], distance_upper_bound=hasta * (1 + 1e-9), workers=-1)
    cual = np.minimum(cual, len(puntos) - 1)
    q = puntos[cual]
    normal = ((P - q) * normales[cual]).sum(1)
    de_costado = d**2 - normal**2 > (h / 2) ** 2
    q = np.where(de_costado[:, None], q, P - normal[:, None] * normales[cual])
    sd = np.zeros(int(np.prod(n)), np.float32)
    sd[ia] = np.where(de_costado, np.where(normal > 0, d, -d), normal)
    lejos = np.ones(len(sd), bool)
    lejos[ia] = ~np.isfinite(d)
    grupos_lejos, cuantos = label(lejos.reshape(n))
    if es_interior is None:  # el Voronoi orgánico solo usa la banda que rodea la piel
        cara_grilla = np.concatenate([grupos_lejos[[0, -1]].ravel(), grupos_lejos[:, [0, -1]].ravel(),
                                      grupos_lejos[:, :, [0, -1]].ravel()])
        afuera = np.isin(grupos_lejos, cara_grilla[cara_grilla > 0]).reshape(-1)
        sd[lejos] = np.where(afuera[lejos], cota, -cota)
    elif cuantos:
        # Una cavidad cerrada también está afuera: clasificar una muestra de cada región lejana.
        grupos, ejemplos = np.unique(grupos_lejos.ravel(), return_index=True)
        signos = np.ones(cuantos + 1, np.float32)
        for g, i in zip(grupos, ejemplos, strict=True):
            if g and es_interior(lo + h * np.asarray(np.unravel_index(i, n))):
                signos[g] = -1
        sd[lejos] = cota * signos[grupos_lejos.ravel()[lejos]]
    return sd, ia, q


def _distancia_cuerpo(forma, solidos, lo, n, h, piel, k, malla=None):
    """Distancia en una banda mayor que la piel; conserva también los huecos cerrados del sólido original."""
    from .consultas import dentro_solidos
    from .malla import caja_columnas, desde_brep

    m = malla if malla is not None else desde_brep(forma, refinamiento="personalizado", desviacion=h / 10, angulo=10)
    if not m.es_cerrada():
        raise geo.ErrorGeometria("No se pudo teselar cerrado el cuerpo.")
    if len(m.vertices) == 8 and len(m.caras) == 12:
        a, b = caja_columnas(m.vertices)
        caras = m.triangulos()
        if ((caras == a).all(axis=1) | (caras == b).all(axis=1)).any(axis=1).all():
            # En una caja alineada la distancia es exacta; no hace falta muestrear sus seis planos.
            ejes = np.ix_(*(o + h * np.arange(ni) for o, ni in zip(lo, n, strict=True)))
            x, y, z = [np.maximum(ai - e, e - bi) for ai, bi, e in zip(a, b, ejes, strict=True)]
            return (np.sqrt(sum(np.maximum(0, q)**2 for q in (x, y, z))) +
                    np.minimum(0, np.maximum(np.maximum(x, y), z))).ravel().astype(np.float32)
    puntos, normales = _muestras(m, h / 2, np.random.default_rng(42))
    cota = 2 * (piel + k + 2 * h)
    return _distancia_grilla(puntos, normales, lo, n, h, cota, es_interior=lambda p: dentro_solidos(solidos, p))[0]


def cascara_organica(forma, celdas=120, espesor=2.0, agujero=85.0, suavidad=50.0, semilla=42, espesor_min=0.8,
                     avisar=None, *, piel=0):
    """Cáscara hueca de `forma` (sólido OCC) con un agujero redondeado por celda de Voronoi sobre toda la piel.

    celdas: cantidad total de celdas (2 a 500), más chicas cerca de las aristas.
    espesor: espesor de pared en mm (hacia adentro).
    agujero: tamaño del agujero en % de la celda (10 a 90).
    suavidad: 0 a 100 %: redondeo de las aristas (al 100 %, radio del 45 % del lado menor), de los agujeros y
        de las uniones entre nervio y cáscara.
    semilla: semilla reproducible del reparto de celdas.
    espesor_min: pared más fina imprimible en mm: los nervios no bajan de ahí y, al terminar, se mide la pared.
    avisar: función que recibe los avisos de 1 renglón (grilla al tope, pared por debajo del mínimo), o None.
    piel: cierre exterior opcional de ese espesor en mm, conservando el hueco interior.
    Devuelve una `malla.Malla` estanca de una sola pieza.
    """
    from scipy.ndimage import gaussian_filter, label
    from scipy.spatial import cKDTree

    from . import malla as ml
    if not 2 <= int(celdas) <= 500:
        raise geo.ErrorGeometria("Celdas: entre 2 y 500.")
    if not (math.isfinite(espesor) and espesor > 0):
        raise geo.ErrorGeometria("El espesor de pared debe ser positivo.")
    if not 10 <= agujero <= 90:
        raise geo.ErrorGeometria("Tamaño de agujero: entre 10 % y 90 %.")
    if not 0 <= suavidad <= 100:
        raise geo.ErrorGeometria("Suavidad: entre 0 % y 100 %.")
    if not (math.isfinite(espesor_min) and espesor_min >= 0):
        raise geo.ErrorGeometria("El espesor mínimo no puede ser negativo.")
    avisar = avisar or (lambda texto: None)
    solidos = geo.solidos(forma)
    if not solidos:
        raise geo.ErrorGeometria("Voronoi orgánico necesita un sólido.")
    caja = np.array(geo.caja_envolvente(forma), float)
    tam = caja[1] - caja[0]
    if espesor * 2 >= tam.min():
        raise geo.ErrorGeometria(f"Espesor: menor que {tam.min() / 2:.3g} mm (mitad del lado menor).")
    if not 0 <= piel < tam.min() / 2:
        raise geo.ErrorGeometria("La piel debe ser menor que medio cuerpo.")
    rng = np.random.default_rng(int(semilla))
    base = ml.desde_brep(forma, refinamiento="alto")
    radio = suavidad / 100 * 0.45 * tam.min()          # 50 % de suavidad: radio del 22,5 % del lado menor
    con_aristas = len(np.unique(base.grupos)) > 1      # una esfera no tiene qué redondear (el intento cuesta 1,8 s)
    redondeada = _redondear(forma, radio) if radio > espesor and con_aristas else None
    m = ml.desde_brep(redondeada, refinamiento="alto") if redondeada is not None else base

    # Paso de la grilla según el tamaño y el espesor: 3 pasos en la pared (el alisado hace el resto). Solo cuentan
    # los puntos cerca de la piel (a menos de `cota`, redondeado a bloques); si el tope no deja, se avisa (con menos
    # de 1,6 pasos la pared ni se resuelve).
    pared = min(espesor, piel) if piel else espesor
    margen = espesor
    k3 = max(suavidad / 100 * espesor, 1e-9)                      # unión suave nervio-cáscara (3D)
    t = m.triangulos()
    area = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1).sum() / 2
    h = pared / 3
    while (area * 2 * (max(piel, espesor) + k3 + 4 * h) / h**3 > _TOPE_GRILLA  # banda de ±cota
           or np.prod(tam + 2 * margen) / h**3 > _TOPE_TOTAL):
        h *= 1.05
    cota = max(piel, espesor) + k3 + 4 * h
    if h > pared / 1.6:
        raise geo.ErrorGeometria(f"Pared muy fina para este tamaño: mínimo {1.6 * h:.2g} mm.")
    if h > pared / 3 * 1.001:
        avisar(f"Pieza grande para esta pared: la grilla da {pared / h:.1f} pasos en el espesor (lo justo son 3); "
               f"la pared puede salir despareja.")
    if espesor < espesor_min:
        avisar(f"La pared de {espesor:.2g} mm es más fina que el mínimo imprimible ({espesor_min:.2g} mm).")
    puntos, normales = _muestras(m, h / 2, rng)
    bordes = _aristas(base, h / 3)     # aristas vivas del sólido original: ahí las celdas son más chicas
    cerca_borde = cKDTree(bordes).query(puntos, workers=-1)[0] if len(bordes) else np.full(len(puntos), np.inf)
    peso = 1 + 10 * np.exp(-cerca_borde / (0.1 * tam.min()))
    lado = math.sqrt(area / 6)          # cubo de igual área
    sitios, radios = _sitios(puntos, peso, int(celdas), lado, rng)

    lo, n = _grilla(caja, h, margen + (.37 * h if piel else 0))
    sd, ia, q = _distancia_grilla(puntos, normales, lo, n, h, cota)
    if suavidad > 0:      # alisa lo que queda del muestreo (sigma en puntos de grilla)
        sd = gaussian_filter(sd.reshape(n), 0.6, mode="nearest").reshape(-1)
    cascara = -_cascara(sd, espesor)
    campo = cascara.copy()
    en_banda = np.abs(sd[ia] + espesor / 2) < espesor / 2 + k3 + 2 * h    # la banda queda adentro de los bloques
    banda, q = ia[en_banda], q[en_banda]
    # Nervios: distancia al borde de la celda en el diagrama de potencia (cada celda pesa su radio²: las grandes
    # empujan a las chicas), como mínimo suave de las bisectrices con las vecinas. La potencia |q - s|² - r² es la
    # distancia en 4D a los sitios levantados a (s, √(R² - r²)), así un árbol KD da las vecinas en orden.
    kk = min(8, len(sitios))
    alto = np.sqrt(radios.max() ** 2 - radios**2)
    dist, idx = cKDTree(np.column_stack([sitios, alto])).query(np.column_stack([q, np.zeros(len(q))]),
                                                               k=kk, workers=-1)
    s1 = sitios[idx[:, 0]]
    sep = np.linalg.norm(sitios[idx[:, 1:]] - s1[:, None], axis=2)
    exceso = dist[:, 1:] ** 2 - dist[:, :1] ** 2
    bis = exceso / np.maximum(2 * sep, 1e-12)
    # Radio de la celda mezclado con las vecinas según cuánto más lejos están en potencia: continuo de un lado y
    # del otro del nervio (si saltara, el nervio cambiaría de ancho justo en su centro y saldrían bultos).
    r_tipico = np.median(radios)
    peso_vecina = np.exp(-np.column_stack([np.zeros(len(dist)), exceso]) / r_tipico**2)
    escala = (radios[idx] * peso_vecina).sum(1) / peso_vecina.sum(1)
    # Radio de redondeo como el nervio (no como la celda): en una celda enorme, k grande cerraría el agujero
    # (el mínimo suave baja k·ln(vecinas) en el medio).
    ancho = np.sqrt(escala * r_tipico)
    r = _min_suave(bis, max(suavidad, 1) / 100 * 0.75 * ancho)
    # Piso del nervio: medio espesor mínimo más lo que se comen la unión suave (k3/4) y el alisado (h/2).
    t = np.maximum((1 - agujero / 100) * ancho, max(0.75 * h, espesor_min / 2 + k3 / 4 + h / 2))
    nervio = t - r
    campo[banda] = _unir_suave(cascara[banda], nervio, k3)      # intersección (positivo = material)
    if suavidad > 0:      # piel de plástico: sin la textura de las muestras ni quiebres en los nervios
        campo = gaussian_filter(campo.reshape(n), 0.8, mode="nearest").reshape(-1)
    if piel:
        exterior = _distancia_cuerpo(forma, solidos, lo, n, h, piel, k3, base)
        campo = np.minimum(-exterior, -_unir_suave(-campo, _cascara(exterior, piel), k3))
    # Una sola pieza: fuera las astillas sueltas y adentro los huecos cerrados (los de la grilla, en 6 vecinos).
    grupos, cuantos = label(campo.reshape(n) > 0)
    if not cuantos:
        raise geo.ErrorGeometria("Sin material: bajá el agujero o subí el espesor.")
    grupos = grupos.reshape(-1)
    tamanos = np.bincount(grupos)[1:]
    if tamanos.max() < 0.9 * tamanos.sum():     # una parte más fina que la pared se cae: decirlo, no esconderlo
        avisar(f"Se descartó el {100 * (1 - tamanos.max() / tamanos.sum()):.0f} % del material (partes sueltas): "
               f"hay zonas más finas que la pared; bajá el espesor.")
    campo[(grupos > 0) & (grupos != np.argmax(tamanos) + 1)] = -h
    if not piel:
        vacio = label(campo.reshape(n) <= 0)[0]
        borde = np.unique(np.concatenate([vacio[[0, -1]].ravel(), vacio[:, [0, -1]].ravel(), vacio[:, :, [0, -1]].ravel()]))
        campo[(vacio.reshape(-1) > 0) & ~np.isin(vacio.reshape(-1), borde)] = h
    campo[campo == 0] = -1e-9
    v, caras = _mallar(campo, n, lo, h)
    if suavidad > 0:
        v = _alisar(v, caras, max(1, round(suavidad / 5)))
    malla = ml.Malla(v, caras)
    if espesor_min > 0:
        # Pared más fina por rayos; el 1 % más bajo se descarta: son rayos que rozan el canto redondeado de un
        # agujero (cuerda corta, no pared fina).
        from .revision import espesores
        fina = float(np.nanpercentile(espesores(malla)[1], 1))
        if fina < espesor_min:
            avisar(f"Pared más fina: {fina:.2g} mm, menos que el mínimo imprimible de {espesor_min:.2g} mm: "
                   f"bajá el agujero o subí el espesor.")
    return malla
