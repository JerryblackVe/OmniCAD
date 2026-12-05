"""Voronoi orgánico (P-262): un sólido hecho cáscara hueca con un agujero redondeado por celda de Voronoi.

Equivale a lo que en Grasshopper se arma con Dendro o Weaverbird (Voronoi sobre la superficie, engrosar y
suavizar); Fusion no tiene un comando propio. Las aristas se redondean con un empalme y se arma un campo de
distancia (SDF, positivo adentro): cáscara de espesor `espesor` hacia adentro, intersecada en forma suave con una
red de nervios que siguen los bordes de las celdas de Voronoi sobre toda la piel (más chicas cerca de las aristas).
`manifold3d` (Manifold.level_set) lo convierte en una malla estanca. Sin Qt y sin timeline.
"""
import math

import numpy as np

from . import geometria as geo

# Tope de puntos de la grilla del campo: con más, el paso de la grilla crece (y la pieza sale más gruesa).
_TOPE_GRILLA = 1_200_000
_TOPE_MUESTRAS = 400_000


def _muestras(m, paso, rng):
    """Puntos al azar sobre la malla (densidad 1/paso²) con la normal de cada uno."""
    t = m.triangulos()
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


def _sitios(puntos, peso, celdas, rng, vueltas=2):
    """Centros de celda sobre toda la piel: más densos donde pesa más (cerca de las aristas); pocas vueltas de
    Lloyd con peso, para que las celdas queden parejas pero de tamaños distintos, como en una espuma."""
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


def cascara_organica(forma, celdas=120, espesor=2.0, agujero=85.0, suavidad=50.0, semilla=42):
    """Cáscara hueca de `forma` (sólido OCC) con un agujero redondeado por celda de Voronoi sobre toda la piel.

    celdas: cantidad total de celdas (2 a 500), más chicas cerca de las aristas.
    espesor: espesor de pared en mm (hacia adentro).
    agujero: tamaño del agujero en % de la celda (10 a 90).
    suavidad: 0 a 100 %: redondeo de las aristas (al 100 %, radio del 45 % del lado menor), de los agujeros y
        de las uniones entre nervio y cáscara.
    semilla: semilla reproducible del reparto de celdas.
    Devuelve una `malla.Malla` estanca de una sola pieza.
    """
    import manifold3d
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
    if not geo.solidos(forma):
        raise geo.ErrorGeometria("Voronoi orgánico necesita un sólido.")
    caja = np.array(geo.caja_envolvente(forma), float)
    tam = caja[1] - caja[0]
    if espesor * 2 >= tam.min():
        raise geo.ErrorGeometria(f"Espesor: menor que {tam.min() / 2:.3g} mm (mitad del lado menor).")
    rng = np.random.default_rng(int(semilla))
    base = ml.desde_brep(forma, refinamiento="alto")
    radio = suavidad / 100 * 0.45 * tam.min()          # 50 % de suavidad: radio del 22,5 % del lado menor
    redondeada = _redondear(forma, radio) if radio > espesor else None
    m = ml.desde_brep(redondeada, refinamiento="alto") if redondeada is not None else base

    # Paso de la grilla: resuelve la pared (≥ 4 puntos en el espesor) sin pasar el tope de puntos.
    margen = espesor
    h = max(espesor / 4, float(np.prod(tam + 2 * margen) / _TOPE_GRILLA) ** (1 / 3))
    if h > espesor / 1.6:
        raise geo.ErrorGeometria(f"Pared muy fina para este tamaño: mínimo {1.6 * h:.2g} mm.")
    puntos, normales = _muestras(m, h / 2, rng)
    bordes = _aristas(base, h / 3)     # aristas vivas del sólido original: ahí las celdas son más chicas
    cerca_borde = cKDTree(bordes).query(puntos, workers=-1)[0] if len(bordes) else np.full(len(puntos), np.inf)
    peso = 1 + 10 * np.exp(-cerca_borde / (0.1 * tam.min()))
    celdas = min(int(celdas), len(puntos) // 8)
    if celdas < 2:
        raise geo.ErrorGeometria("Muy pocas celdas para este sólido: subí la cantidad.")
    sitios = _sitios(puntos, peso, celdas, rng)
    k3 = max(suavidad / 100 * espesor, 1e-9)                      # unión suave nervio-cáscara (3D)

    # Grilla del campo.
    lo, hi = caja[0] - margen, caja[1] + margen
    n = np.ceil((hi - lo) / h).astype(int) + 1
    ejes = [lo[i] + h * np.arange(n[i]) for i in range(3)]
    P = np.stack(np.meshgrid(*ejes, indexing="ij"), -1).reshape(-1, 3)
    # Lejos de la piel solo importa el signo: la búsqueda se corta en `cota` (sin cota, el centro de un cubo
    # empata con miles de muestras y la búsqueda tarda 10 s) y lo lejano se marca adentro o afuera según toque o
    # no el borde de la grilla.
    cota = espesor + k3 + 8 * h
    d, cual = cKDTree(puntos).query(P, distance_upper_bound=cota, workers=-1)
    lejos = ~np.isfinite(d)
    cual = np.minimum(cual, len(puntos) - 1)
    q = puntos[cual]
    normal = ((P - q) * normales[cual]).sum(1)
    # Distancia con signo (+ afuera): sobre la piel, la proyección a lo largo de la normal (no tiene el
    # serrucho de las muestras); pasado un borde (muestra de costado), la distancia euclídea.
    de_costado = d**2 - normal**2 > (h / 2) ** 2
    sd = np.where(de_costado, np.where(normal > 0, d, -d), normal)
    q = np.where(de_costado[:, None], q, P - normal[:, None] * normales[cual])   # pie sobre la superficie
    if lejos.any():
        grupos_lejos = label(lejos.reshape(n))[0]
        cara_grilla = np.concatenate([grupos_lejos[[0, -1]].ravel(), grupos_lejos[:, [0, -1]].ravel(),
                                      grupos_lejos[:, :, [0, -1]].ravel()])
        afuera = np.isin(grupos_lejos, cara_grilla[cara_grilla > 0]).reshape(-1)
        sd[lejos] = np.where(afuera[lejos], cota, -cota)
    if suavidad > 0:      # alisa lo que queda del muestreo (sigma en puntos de grilla)
        sd = gaussian_filter(sd.reshape(n), 0.6, mode="nearest").reshape(-1)
    cascara = espesor / 2 - np.abs(sd + espesor / 2)
    campo = cascara.copy()
    banda = np.abs(sd + espesor / 2) < espesor / 2 + k3 + 2 * h
    # Nervios: distancia al borde de la celda (mínimo suave de las bisectrices con las vecinas más cercanas).
    # Con el redondeo proporcional a la celda, cada agujero sale ovalado y las paredes, en forma de hueso.
    kk = min(7, len(sitios))
    dist, idx = cKDTree(sitios).query(q[banda], k=kk, workers=-1)
    s1 = sitios[idx[:, 0]]
    sep = np.linalg.norm(sitios[idx[:, 1:]] - s1[:, None], axis=2)
    bis = (dist[:, 1:] ** 2 - dist[:, :1] ** 2) / np.maximum(2 * sep, 1e-12)
    # Radio de cada celda (media distancia a su vecina más cercana), mezclado entre las celdas vecinas con peso
    # 1/d⁴: si saltara de una celda a la otra, el nervio cambiaría de ancho justo en su centro (paredes con bultos).
    radio_celda = cKDTree(sitios).query(sitios, k=2)[0][:, 1] / 2
    peso_vecina = 1 / np.maximum(dist, 1e-9) ** 4
    escala = (radio_celda[idx] * peso_vecina).sum(1) / peso_vecina.sum(1)
    r = _min_suave(bis, max(suavidad, 1) / 100 * 0.75 * escala)
    t = np.maximum((1 - agujero / 100) * escala, 0.75 * h)       # medio ancho de nervio, según la celda
    nervio = t - r
    a, b = cascara[banda], nervio
    mezcla = np.maximum(k3 - np.abs(a - b), 0) / k3
    campo[banda] = np.minimum(a, b) - mezcla**2 * k3 / 4        # intersección suave
    rejilla = campo.reshape(n).tolist()
    nx, ny, nz = (int(x) - 1 for x in n)
    x0, y0, z0 = (float(x) for x in lo)
    inv = 1 / h

    def f(x, y, z):
        fx, fy, fz = (x - x0) * inv, (y - y0) * inv, (z - z0) * inv
        i, j, k = int(fx), int(fy), int(fz)
        if not (0 <= i < nx and 0 <= j < ny and 0 <= k < nz and fx >= 0 and fy >= 0 and fz >= 0):
            return -1.0
        u, v, w = fx - i, fy - j, fz - k
        a0, a1 = rejilla[i], rejilla[i + 1]
        c00 = a0[j][k] + (a1[j][k] - a0[j][k]) * u
        c01 = a0[j][k + 1] + (a1[j][k + 1] - a0[j][k + 1]) * u
        c10 = a0[j + 1][k] + (a1[j + 1][k] - a0[j + 1][k]) * u
        c11 = a0[j + 1][k + 1] + (a1[j + 1][k + 1] - a0[j + 1][k + 1]) * u
        c0, c1 = c00 + (c10 - c00) * v, c01 + (c11 - c01) * v
        return c0 + (c1 - c0) * w

    sol = manifold3d.Manifold.level_set(f, [*lo, *hi], h, 0.0, h / 20)
    piezas = sol.decompose()
    if not piezas:
        raise geo.ErrorGeometria("Sin material: bajá el agujero o subí el espesor.")
    sol = max(piezas, key=lambda p: p.volume())       # las astillas sueltas (si las hay) no se imprimen
    if suavidad > 0:      # superficie G1 sobre la malla del level set: sin facetas en los bordes redondeados
        sol = sol.smooth_out(90).refine(2)
    malla = sol.to_mesh()
    caras = np.asarray(malla.tri_verts, np.int64)
    return ml.Malla(np.asarray(malla.vert_properties, float)[:, :3], caras)
