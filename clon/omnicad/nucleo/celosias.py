"""Relleno de sólidos por campos, como en nTopology o Grasshopper (Dendro, Axolotl).

No equivale a un único comando de Fusion: su extensión de retícula ofrece parte de los patrones, pero usa
solidez en vez de paredes en mm. Acá, las distancias negativas indican material. Sin Qt ni timeline.
"""
import math
from functools import wraps

import numpy as np

from . import geometria as geo
from . import voronoi_organico as organico

TPMS = ("gyroid", "schwarz_p", "diamond")
PATRONES = {"voronoi": "Voronoi (barras)", "voronoi_organico": "Voronoi orgánico", "gyroid": "Gyroid",
            "schwarz_p": "Schwarz P", "diamond": "Diamond", "spinodoid": "Spinodoid",
            "delaunay": "Delaunay", "honeycomb": "Honeycomb deformado"}
PUNTOS_DELAUNAY = 150


def campo_tpms(patron, puntos, L):
    """Campo trigonométrico de Gyroid, Schwarz P o Diamond, sin umbral ni normalización."""
    from .reticula import campo

    if patron not in TPMS:
        raise geo.ErrorGeometria("Elegí Gyroid, Schwarz P o Diamond.")
    return campo("schwarz_d" if patron == "diamond" else patron, *np.asarray(puntos).T, L, L, L)


def _distancia_tpms(patron, puntos, celda, espesor, tipo):
    k = math.tau / celda
    x, y, z = (puntos * k).T
    sx, sy, sz = np.sin(x), np.sin(y), np.sin(z)
    cx, cy, cz = np.cos(x), np.cos(y), np.cos(z)
    if patron == "gyroid":
        dx, dy, dz = cx * cy - sz * sx, cy * cz - sx * sy, cz * cx - sy * sz
    elif patron == "schwarz_p":
        dx, dy, dz = -sx, -sy, -sz
    else:
        dx = cx * sy * sz + cx * cy * cz - sx * sy * cz - sx * cy * sz
        dy = sx * cy * sz - sx * sy * cz + cx * cy * cz - cx * sy * sz
        dz = sx * sy * cz - sx * cy * sz - cx * sy * sz + cx * cy * cz
    f = campo_tpms(patron, puntos, celda)
    gradiente = np.sqrt(dx**2 + dy**2 + dz**2) * k
    return (np.abs(f) if tipo == "lamina" else f) / np.maximum(gradiente, 1e-9) - espesor / 2


def aristas_delaunay(sitios):
    """Pares únicos de índices en la tetraedrización de los sitios."""
    from itertools import combinations

    from scipy.spatial import Delaunay, QhullError

    try:
        t = Delaunay(sitios).simplices
    except (QhullError, ValueError) as err:
        raise geo.ErrorGeometria("Delaunay necesita puntos repartidos en volumen.") from err
    pares = np.concatenate([t[:, [i, j]] for i, j in combinations(range(4), 2)])
    return np.unique(np.sort(pares, axis=1), axis=0)


def campo_delaunay(puntos, barras, espesor, *, alcance=None):
    """Distancia a la cápsula más cercana, truncada lejos de la red si se da un alcance."""
    from scipy.spatial import cKDTree

    a, b = np.asarray(barras, float).transpose(1, 0, 2)
    d = b - a
    if alcance is not None:
        # Tramos colineales cortos: limitan el radio de búsqueda sin cambiar ninguna cápsula.
        n = np.maximum(1, np.ceil(np.linalg.norm(d, axis=1) / (2 * alcance))).astype(int)
        if n.sum() > 100_000:
            raise geo.ErrorGeometria("Barras demasiado largas para ese espesor.")
        j = np.repeat(np.arange(len(n)), n)
        d = d[j] / n[j, None]
        a = a[j] + (np.arange(len(j)) - np.repeat(np.cumsum(n) - n, n))[:, None] * d
    long2 = np.einsum("ij,ij->i", d, d)
    medios = cKDTree(a + d / 2)
    radio = np.sqrt(long2.max()) / 2
    salida = np.empty(len(puntos))
    bloque = max(1, min(16384, 1_000_000 // len(a)))
    for i in range(0, len(puntos), bloque):
        p = puntos[i:i + bloque]
        r = alcance if alcance is not None else medios.query(p)[0].max()
        pares = cKDTree(p).sparse_distance_matrix(medios, r + radio, output_type="ndarray")
        q, j = pares["i"], pares["j"]
        v = p[q] - a[j]
        t = np.einsum("ij,ij->i", v, d[j]) / np.maximum(long2[j], 1e-300)
        v -= np.clip(t, 0, 1)[:, None] * d[j]
        minimo = np.full(len(p), r**2)
        np.minimum.at(minimo, q, np.einsum("ij,ij->i", v, v))
        salida[i:i + len(p)] = np.sqrt(minimo) - espesor / 2
    return salida


def campo_honeycomb(puntos, celda, espesor, amplitud=1.5, onda=20.):
    """Panal hexagonal, con `celda` entre centros vecinos y deformación en XY."""
    x, y = np.asarray(puntos)[:, :2].T
    xy = np.column_stack((x + amplitud * np.sin(math.tau * y / onda),
                          y + amplitud * np.sin(math.tau * x / onda)))
    periodo = celda * np.array([1, math.sqrt(3)])
    a = (xy + periodo / 2) % periodo - periodo / 2
    b = xy % periodo - periodo / 2
    x, y = np.abs(np.where((np.sum(a*a, axis=1) < np.sum(b*b, axis=1))[:, None], a, b)).T
    return celda / 2 - np.maximum(x, (x + math.sqrt(3) * y) / 2) - espesor / 2


def campo_spinodoid(puntos, celda, semilla=42, angulos=(90., 90., 90.)):
    """Campo gaussiano de mil ondas con direcciones uniformes dentro de los conos activos."""
    from ..hilos_blas import un_hilo

    angulos = np.asarray(angulos, float)
    if angulos.shape != (3,) or not ((0 <= angulos) & (angulos <= 90)).all() or not angulos.any():
        raise geo.ErrorGeometria("Usá ángulos de 0 a 90° y al menos un cono activo.")
    n = 1000
    rng = np.random.default_rng(semilla)
    eje = rng.choice(np.flatnonzero(angulos), n)
    u = rng.uniform(np.cos(np.deg2rad(angulos[eje])), 1.)
    azimut, fase = rng.uniform(0, math.tau, (2, n))
    radio = np.sqrt(1 - u*u)
    ondas = np.empty((n, 3), np.float32)
    i = np.arange(n)
    ondas[i, eje] = u
    ondas[i, (eje + 1) % 3] = radio * np.cos(azimut)
    ondas[i, (eje + 2) % 3] = radio * np.sin(azimut)
    ondas *= math.tau / celda
    fase = fase.astype(np.float32)
    salida = np.empty(len(puntos), np.float32)
    with un_hilo():
        for i in range(0, len(puntos), 4096):
            tramo = slice(i, i + 4096)
            p = np.asarray(puntos[tramo], np.float32)
            # La matriz puntos×ondas vive en bloques de 16 MB, incluso si la grilla es grande.
            f = p @ ondas.T
            f += fase
            np.cos(f, out=f)
            salida[tramo] = f.sum(axis=1) * math.sqrt(2 / n)
    return salida


def _paso(caja, h, resolucion, avisar):
    # El Voronoi orgánico solo refina la piel; para llenar se aplica el mismo tope a toda la grilla.
    original = h
    tam = caja[1] - caja[0]
    tope = organico._TOPE_GRILLA
    h = max(h, tam.max() / tope, math.cbrt(np.prod(tam) / tope))
    while True:
        if not 0 < h <= resolucion:
            raise geo.ErrorGeometria("Pieza grande para este espesor o tamaño de celda.")
        lo, n = organico._grilla(caja, h, 1.35 * h)
        if math.prod(map(int, n)) <= tope:
            if h > original:
                avisar("Se redujo el detalle para llenar una pieza grande.")
            return lo, n, h
        h *= 1.05


def _nivel_manifold(campo, lo, n, h, arista):
    """Interpolación trilineal del Voronoi orgánico original (P-262), extraída a nivel cero."""
    from manifold3d import Manifold

    rejilla = (-campo).reshape(n).tolist()  # Manifold usa positivo para material
    nx, ny, nz = (int(i) - 1 for i in n)
    x0, y0, z0 = map(float, lo)
    inv = 1 / h

    def f(x, y, z):
        fx, fy, fz = (x - x0) * inv, (y - y0) * inv, (z - z0) * inv
        i, j, k = int(fx), int(fy), int(fz)
        if not (0 <= i < nx and 0 <= j < ny and 0 <= k < nz and fx >= 0 and fy >= 0 and fz >= 0):
            return -h
        u, v, w = fx - i, fy - j, fz - k
        a0, a1 = rejilla[i], rejilla[i + 1]
        c00 = a0[j][k] + (a1[j][k] - a0[j][k]) * u
        c01 = a0[j][k + 1] + (a1[j][k + 1] - a0[j][k + 1]) * u
        c10 = a0[j + 1][k] + (a1[j + 1][k] - a0[j + 1][k]) * u
        c11 = a0[j + 1][k + 1] + (a1[j + 1][k + 1] - a0[j + 1][k + 1]) * u
        c0, c1 = c00 + (c10 - c00) * v, c01 + (c11 - c01) * v
        return c0 + (c1 - c0) * w

    sol = Manifold.level_set(f, [*lo, *(lo + (n - 1) * h)], arista)
    # Menos triángulos para enviar y dibujar: una sexta parte del paso queda por debajo de su resolución.
    return sol.simplify(h / 6)


def _una_pieza(sol, suavidad, avisar):
    from manifold3d import Error, Manifold, Mesh64

    from .malla import Malla

    if sol.status() != Error.NoError or sol.is_empty():
        raise geo.ErrorGeometria("La celosía no forma una malla cerrada.")
    if suavidad:
        sol = sol.smooth_out(52.5).refine(2)
    # Al reimportar triángulos pueden separarse uniones de ancho cero. Verificar la malla que se va a entregar.
    datos = sol.to_mesh64()
    sol = Manifold(Mesh64(datos.vert_properties.copy(), datos.tri_verts.copy()))
    if sol.status() != Error.NoError:
        raise geo.ErrorGeometria("La celosía no forma una malla cerrada.")
    piezas = [(p.volume(), p) for p in sol.decompose()]
    volumenes = [v for v, _ in piezas if v > 0]
    if not volumenes:
        raise geo.ErrorGeometria("La celosía no deja material en el cuerpo.")
    if len(volumenes) > 1:
        mayor = max(piezas, key=lambda vp: vp[0])[1]
        # Las superficies de volumen negativo son cavidades, no trozos para descartar.
        fuera = tuple(np.array(sol.bounding_box()[:3]) - (1.17, 2.03, 1.61))
        interiores = [p for v, p in piezas if v < 0 and
                      len(mayor.ray_cast(fuera, tuple(p.to_mesh64().vert_properties[0, :3]))) % 2]
        con_huecos = [p.to_mesh64() for p in [mayor, *interiores]]
        vertices = [p.vert_properties[:, :3] for p in con_huecos]
        desplazamientos = np.cumsum([0, *map(len, vertices[:-1])], dtype=np.uint64)
        caras = [p.tri_verts + d for p, d in zip(con_huecos, desplazamientos, strict=True)]
        salida = Malla(np.concatenate(vertices), np.concatenate(caras))
        descarte = 100 * (1 - max(volumenes) / sum(volumenes))
        if descarte >= 1:
            avisar(f"Material suelto retirado: {descarte:.0f} %.")
        return salida
    salida = sol.to_mesh64()
    return Malla(salida.vert_properties[:, :3], salida.tri_verts)


def _desde_el_origen(relleno):
    """Calcula con la pieza en el origen y devuelve la malla a su lugar. El teselador de OpenCascade desempata según las
    coordenadas absolutas: la misma pieza movida daba otros triángulos y, sorteadas sobre ellos, otras celdas (B-1803)."""
    @wraps(relleno)
    def en_el_origen(forma, *args, puntos=None, **kwargs):
        if not geo.solidos(forma):
            return relleno(forma, *args, puntos=puntos, **kwargs)       # la función misma lo rechaza con su mensaje
        from .malla import Malla

        origen = np.array(geo.caja_envolvente(forma)[0])
        if puntos is not None and np.shape(puntos)[1:] == (3,):      # mal formados: los rechaza la función
            puntos = np.asarray(puntos, float) - origen
        m = relleno(geo.trasladar(forma, -origen), *args, puntos=puntos, **kwargs)
        return Malla(m.vertices + origen, m.caras, m.grupos)
    return en_el_origen


@_desde_el_origen
def relleno_celosia(forma, patron="gyroid", celda=10., espesor=1.2, piel=0., *, tipo="lamina", suavidad=0.,
                    espesor_min=0.8, semilla=42, puntos_delaunay=PUNTOS_DELAUNAY, amplitud=1.5, onda=20.,
                    densidad=30., angulos=(90., 90., 90.), cantidad=5, puntos=None, regularidad=65.,
                    celdas=120, agujero=85., avisar=None):
    """Una pieza de malla estanca, recortada a `forma`, con piel opcional hacia adentro."""
    if patron not in PATRONES:
        raise geo.ErrorGeometria("Patrón de celosía no válido.")
    if not (math.isfinite(celda) and celda > 0):
        raise geo.ErrorGeometria("El tamaño de celda debe ser mayor que cero.")
    if not (math.isfinite(espesor) and espesor > 0):
        raise geo.ErrorGeometria("El espesor debe ser mayor que cero.")
    if not 0 <= suavidad <= 100:
        raise geo.ErrorGeometria("Suavidad: entre 0 % y 100 %.")
    if not (math.isfinite(espesor_min) and espesor_min >= 0):
        raise geo.ErrorGeometria("El espesor mínimo no puede ser negativo.")
    solidos = geo.solidos(forma)
    if not solidos:
        raise geo.ErrorGeometria("Seleccioná un cuerpo sólido.")
    caja = np.array(geo.caja_envolvente(forma))
    if not 0 <= piel < (caja[1] - caja[0]).min() / 2:
        raise geo.ErrorGeometria("Piel exterior: de cero a menos de medio cuerpo.")
    if tipo not in ("lamina", "red"):
        raise geo.ErrorGeometria("Elegí Lámina o Red.")
    if type(semilla) is not int or not 0 <= semilla < 2**31:
        raise geo.ErrorGeometria("Semilla fuera de rango.")
    if patron == "honeycomb" and not (math.isfinite(amplitud) and amplitud >= 0 and math.isfinite(onda) and onda > 0):
        raise geo.ErrorGeometria("Usá amplitud no negativa y onda mayor que cero.")
    if patron == "spinodoid" and not 0 < densidad < 100:
        raise geo.ErrorGeometria("La densidad debe estar entre 0 y 100 %.")
    avisar = avisar or (lambda texto: None)
    if patron == "voronoi_organico":
        return organico.cascara_organica(forma, celdas, espesor, agujero, suavidad, semilla, espesor_min, avisar, piel=piel)
    spin = patron == "spinodoid"
    if (not spin and espesor < espesor_min) or 0 < piel < espesor_min:
        avisar(f"Pared por debajo del mínimo imprimible ({espesor_min:g} mm).")
    if patron == "voronoi":
        from .voronoi import generar_puntos, red_manifold

        if puntos is None:
            puntos = generar_puntos(forma, cantidad, semilla, regularidad / 100)
        if not piel and not suavidad:
            return _una_pieza(red_manifold(forma, puntos, espesor), suavidad, avisar)

    ancho = celda / 8 if spin else espesor
    pared = min(ancho, piel) if piel else ancho
    periodo = min(celda, onda) if patron == "honeycomb" and amplitud else celda
    h0 = min(periodo / 12, pared / (1.8 if spin else 2.5 if patron == "delaunay" else 3))
    hmax = min(periodo / 8, pared / 1.6)
    lo, n, h = _paso(caja, h0, hmax, avisar)
    k = suavidad / 100 * ancho / 2
    sd = organico._distancia_cuerpo(forma, solidos, lo, n, h, piel, k)
    # No se necesita el patrón lejos del cuerpo. Se conserva una banda para interpolar en su borde.
    indices = np.flatnonzero(sd <= 2 * h + k - (0 if spin else piel))
    if not len(indices) or not (sd < 0).any():
        raise geo.ErrorGeometria("El espesor no se resuelve dentro de este cuerpo.")
    p = lo - caja[0] + h * np.stack(np.unravel_index(indices, n), -1)
    if patron in ("delaunay", "voronoi"):
        from .voronoi import generar_puntos, segmentos_estructura

        if patron == "delaunay":
            if type(puntos_delaunay) is not int or not 4 <= puntos_delaunay <= 200:
                raise geo.ErrorGeometria("Delaunay: elegí entre 4 y 200 puntos.")
            sitios = generar_puntos(forma, puntos_delaunay, semilla) - caja[0]
            barras = sitios[aristas_delaunay(sitios)]
        else:
            barras = segmentos_estructura(forma, puntos, espesor) - caja[0]
        g = campo_delaunay(p, barras, espesor, alcance=espesor / 2 + h + k)
    elif patron == "honeycomb":
        g = campo_honeycomb(p, celda, espesor, amplitud, onda)
    elif spin:
        f = campo_spinodoid(p, celda, semilla, angulos)
        corte = np.quantile(f[sd[indices] < 0], densidad / 100)
        g = (f - corte) * (celda / math.tau)
    else:
        g = _distancia_tpms(patron, p, celda, espesor, tipo)
    campo = sd.copy()
    campo[indices] = g
    campo = -organico._unir_suave(-campo, -sd, k)
    if piel:
        campo = np.maximum(sd, organico._unir_suave(campo, organico._cascara(sd, piel), k))
    # LevelSet usa dos grillas intercaladas: la arista puede ser mayor que el paso del campo.
    malla = _una_pieza(_nivel_manifold(campo, lo, n, h, min(1.8 * h, hmax)), suavidad, avisar)
    if spin and espesor_min:
        # El espesor de Spinodoid sale de las ondas; no hay un valor nominal para comparar.
        from .revision import espesores

        medidas = espesores(malla, muestras=400)[1]
        medidas = medidas[np.isfinite(medidas)]
        if medidas.size and np.quantile(medidas, .01) < espesor_min:
            avisar("Hay paredes más finas que el mínimo imprimible.")
    return malla
