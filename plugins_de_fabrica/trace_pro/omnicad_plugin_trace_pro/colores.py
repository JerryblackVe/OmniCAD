"""Colores planos: imagen -> mapa de etiquetas (un color por píxel).

La idea viene de vtracer («color-cluster»: juntar los colores parecidos, MIT,
github.com/visioncortex/vtracer) y de imagetracerjs (paleta de pocos colores y cada píxel al
más cercano, Unlicense, github.com/jankovicsandras/imagetracerjs). Reescrita en numpy/scipy.

La paleta sale solo de los píxeles planos (los bordes con antialias y el ruido no cuentan: no
inventan colores). Los bordes se reparten entre los colores planos que tienen al lado, así una
mezcla de piel y remera nunca cae en un tercer color."""
import numpy as np
from scipy import ndimage

DIST_COLOR = 32.0      # dos colores a menos de esto (distancia RGB) son el mismo
DIF_PLANO = 16.0       # píxel plano: sus 4 vecinos difieren menos que esto en cada canal
MAX_COLORES = 16
CRESTA_MIN_PX = 12     # una cresta es una línea: menos píxeles juntos que esto son puntos sueltos de grano, no un trazo
DIST_TINTA = 96.0      # dos colores a tanto o más son «tinta contra fondo» (3 veces DIST_COLOR), no matices parecidos
_BLOQUE = 200_000


def _planos(rgb):
    c = rgb.astype(np.int16)
    dif = np.zeros(c.shape[:2], np.int16)
    dx = np.abs(c[:, 1:] - c[:, :-1]).max(axis=2)       # cada diferencia cuenta para los dos píxeles que separa
    dy = np.abs(c[1:] - c[:-1]).max(axis=2)
    np.maximum(dif[:, 1:], dx, out=dif[:, 1:])
    np.maximum(dif[:, :-1], dx, out=dif[:, :-1])
    np.maximum(dif[1:], dy, out=dif[1:])
    np.maximum(dif[:-1], dy, out=dif[:-1])
    return dif <= DIF_PLANO


def _paleta(pix, dist=DIST_COLOR):
    """Píxeles (N, 3) -> centros (K, 3): cubos de 8 niveles por canal, del más poblado al menos,
    cada uno al centro más cercano si está a menos de `dist` (DIST_COLOR); los grupos que quedan cerca se
    juntan y los de muy pocos píxeles se descartan (sus píxeles irán al color más cercano)."""
    n = len(pix)
    q = np.clip(pix, 0, 255).astype(np.int32) >> 3
    idx = (q[:, 0] << 10) | (q[:, 1] << 5) | q[:, 2]
    cuenta = np.bincount(idx, minlength=32768)
    suma = np.stack([np.bincount(idx, weights=pix[:, i], minlength=32768) for i in range(3)], axis=1)
    centros = np.zeros((96, 3))
    pesos = np.zeros(96)
    k = 0
    for b in np.argsort(-cuenta, kind="stable"):
        if cuenta[b] < max(2.0, 1e-4 * n):
            break
        media = suma[b] / cuenta[b]
        m = -1
        if k:
            d = np.linalg.norm(centros[:k] - media, axis=1)
            m = int(d.argmin())
            if d[m] > dist and k < len(centros):
                m = -1
        if m < 0:
            centros[k], pesos[k] = media, cuenta[b]
            k += 1
        else:
            centros[m] = (centros[m] * pesos[m] + suma[b]) / (pesos[m] + cuenta[b])
            pesos[m] += cuenta[b]
    centros, pesos = centros[:k], pesos[:k]
    while len(centros) > 1:
        d = np.linalg.norm(centros[:, None] - centros[None], axis=2) + 1e9 * np.eye(len(centros))
        i, j = np.unravel_index(d.argmin(), d.shape)
        if d[i, j] > dist:
            break
        centros[i] = (centros[i] * pesos[i] + centros[j] * pesos[j]) / (pesos[i] + pesos[j])
        pesos[i] += pesos[j]
        centros, pesos = np.delete(centros, j, axis=0), np.delete(pesos, j)
    grandes = np.flatnonzero(pesos >= max(6.0, 2e-4 * n))
    grandes = grandes[np.argsort(-pesos[grandes], kind="stable")][:MAX_COLORES]
    return centros[grandes]


_VECINOS = tuple((dr, dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if (dr, dc) != (0, 0))


def _asignar_anillos(rgb, plano, centros):
    """Etiqueta de cada píxel. Los planos van al centro más cercano. Los demás (bordes con antialias,
    ruido) se reparten desde los planos hacia adentro, de a un anillo de píxeles: cada uno toma el
    más cercano de los colores que ya tiene al lado, así una mezcla de dos colores nunca cae en un tercero."""
    h, w = plano.shape
    pix = rgb.reshape(-1, 3)
    centros = centros.astype(np.float32)
    mejor = np.full(h * w, np.inf, np.float32)
    et = np.zeros(h * w, np.int16)
    for k, c in enumerate(centros):
        d = ((pix - c) ** 2).sum(axis=1)
        mas_cerca = d < mejor
        mejor[mas_cerca] = d[mas_cerca]
        et[mas_cerca] = k
    crudo = et.reshape(h, w).copy()
    if plano.all():
        return crudo, crudo
    et = np.where(plano.ravel(), et, -1).reshape(h, w).astype(np.int16)
    while True:
        puesto = et >= 0
        frontera = np.flatnonzero((ndimage.maximum_filter(puesto, size=3) & ~puesto).ravel())
        if not len(frontera):
            return et, crudo
        f, c = np.divmod(frontera, w)
        vecino = np.stack([et[np.clip(f + dr, 0, h - 1), np.clip(c + dc, 0, w - 1)] for dr, dc in _VECINOS])
        for i in range(0, len(frontera), _BLOQUE):
            sl = slice(i, i + _BLOQUE)
            d = ((pix[frontera[sl], None, :] - centros[None]) ** 2).sum(axis=2)
            for k in range(len(centros)):
                d[(vecino[:, sl] != k).all(axis=0), k] = np.inf
            et.ravel()[frontera[sl]] = d.argmin(axis=1)


DIST_TINTA_CERCA = 60.0   # un píxel de un cruce de trazos de 2 px nunca llega a ser casi puro: se acepta hasta esta distancia
RADIO_CERCA = 2           # y el color tiene que estar a 2 píxeles o menos (del lado de la tinta, no al otro lado del fondo)
PROPORCION_CERCA = 0.5    # y estar a menos de la mitad de la distancia que al color que le tocó


def _cercanos(et, crudo, rgb, centros):
    """Un píxel que el reparto por anillos dejó en el color de al lado pero que está mucho más cerca de otro
    color MÁS OSCURO de la paleta, y que tiene ese color a `RADIO_CERCA` píxeles o menos, es de ese color.
    «Mucho más cerca»: a menos de la mitad de distancia que al que le tocó y a `DIST_TINTA_CERCA` o menos; y
    «otro color» de verdad (`DIST_TINTA` o más: no un matiz de la misma tinta). Un trazo de 2 px no tiene
    píxeles planos de su tinta, y donde dos trazos se cruzan o un trazo se afina, el reparto por anillos dejaba
    el hueco en el color del fondo: el contorno negro de una estrella chica quedaba en 4 pedazos y la punta,
    sola, bajo el área mínima. Solo hacia lo más oscuro (aclarar adelgazaría los trazos finos). Mira solo los
    candidatos (unos pocos miles) y no mueve nada que no tenga ya ese color cerca."""
    cand = crudo != et
    if not cand.any():
        return et
    r, c = np.nonzero(cand)
    d_et = np.linalg.norm(rgb[r, c] - centros[et[r, c]], axis=1)
    d_cr = np.linalg.norm(rgb[r, c] - centros[crudo[r, c]], axis=1)
    luz = centros @ (0.299, 0.587, 0.114)
    otro = np.linalg.norm(centros[crudo[r, c]] - centros[et[r, c]], axis=1) >= DIST_TINTA
    ok = (d_cr < PROPORCION_CERCA * d_et) & (d_cr < DIST_TINTA_CERCA) & (luz[crudo[r, c]] < luz[et[r, c]]) & otro
    r, c = r[ok], c[ok]
    if not len(r):
        return et
    h, w = et.shape
    quiero = crudo[r, c]
    cerca = np.zeros(len(r), bool)
    for dr in range(-RADIO_CERCA, RADIO_CERCA + 1):
        for dc in range(-RADIO_CERCA, RADIO_CERCA + 1):
            cerca |= et[np.clip(r + dr, 0, h - 1), np.clip(c + dc, 0, w - 1)] == quiero
    sal = et.copy()
    sal[r[cerca], c[cerca]] = quiero[cerca]
    return sal


def _cresta(et, crudo, centros):
    """Partes finas de tinta: un píxel que el reparto por anillos dejó en el color de al lado, pero que
    en crudo está más cerca de OTRO color de tinta (a `DIST_TINTA` o más del que tiene), y que tiene a los
    dos lados, a 2 píxeles y sobre una misma dirección, el color en que quedó: es una cresta (un hilo, un
    puntito, el palo de una letra), no el degradé de un borde, que tiene un color distinto a cada lado.
    Los píxeles planos de un hilo de 2 o 3 px no existen, por eso el reparto por anillos lo perdía.
    Solo vale una cresta de `CRESTA_MIN_PX` píxeles o más conectados (8 vecinos): los píxeles sueltos son
    grano y, pintados, rompen la apertura de la zona que los rodea (una hoja blanca de 13 px se perdía
    entera). Criterio propio: no viene de vtracer ni de imagetracerjs."""
    p = np.pad(et, 2, mode="edge")
    h, w = et.shape
    hay = np.zeros(et.shape, bool)
    for dr, dc in ((0, 2), (2, 0), (2, 2), (2, -2)):
        a = p[2 - dr:2 - dr + h, 2 - dc:2 - dc + w]
        b = p[2 + dr:2 + dr + h, 2 + dc:2 + dc + w]
        hay |= (a == et) & (b == et)
    r, c = np.nonzero(hay & (crudo != et))
    lejos = np.linalg.norm(centros[crudo[r, c]] - centros[et[r, c]], axis=1) >= DIST_TINTA
    cand = np.zeros(et.shape, bool)
    cand[r[lejos], c[lejos]] = True
    comp, n = ndimage.label(cand, structure=np.ones((3, 3)))
    larga = np.bincount(comp.ravel(), minlength=n + 1) >= CRESTA_MIN_PX
    larga[0] = False
    sal = et.copy()
    sal[larga[comp]] = crudo[larga[comp]]
    return sal


def mapa_de_colores(rgba):
    """Imagen RGBA (float, H x W x 4) -> (etiquetas, rgb, fondo, fondo_claro, centros) o None si tiene uno o
    dos colores (ahí manda el trazado de tinta de siempre).

    `etiquetas`: color de cada píxel (0..K-1); `rgb`: la imagen sobre blanco (lo transparente es
    blanco); `fondo`: el color que más toca el borde de la imagen; `fondo_claro`: ese color es
    claro (blanco, crema, transparente) y por eso no es una región: es el afuera."""
    if rgba[..., 3].min() >= 255.0:
        rgb = rgba[..., :3].astype(np.float32)
    else:
        alfa = rgba[..., 3:4] / 255.0
        rgb = (rgba[..., :3] * alfa + 255.0 * (1.0 - alfa)).astype(np.float32)
    plano = _planos(rgb)
    if plano.mean() < 0.02:        # foto o grano: casi nada es plano, se usan todos los píxeles
        plano = np.ones_like(plano)
    centros = _paleta(rgb[plano])
    if len(centros) < 3:
        return None
    etiquetas, crudo = _asignar_anillos(rgb, plano, centros)
    etiquetas = _cercanos(etiquetas, crudo, rgb, centros)
    etiquetas = _cresta(etiquetas, crudo, centros)
    en_uso = np.flatnonzero(np.bincount(etiquetas.ravel(), minlength=len(centros)) > 0)
    if len(en_uso) < 3:
        return None
    nuevo = np.zeros(len(centros), np.int16)
    nuevo[en_uso] = np.arange(len(en_uso))
    etiquetas, centros = nuevo[etiquetas], centros[en_uso]
    borde = np.concatenate([etiquetas[0], etiquetas[-1], etiquetas[:, 0], etiquetas[:, -1]])
    fondo = int(np.bincount(borde, minlength=len(centros)).argmax())
    claro = float(centros[fondo] @ (0.299, 0.587, 0.114)) >= 200.0
    return etiquetas, rgb, fondo, claro, centros
