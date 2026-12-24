"""Sombras: matices de color DENTRO de cada zona de color, sin tocar los bordes que ya había.

La paleta junta colores a menos de `DIST_COLOR` (32): una franja o una sombra suave de la misma tinta
(a 15-30 de distancia) queda fundida con su color. Acá, con las zonas y sus bordes ya trazados, cada zona
grande se vuelve a agrupar por color con un umbral menor (sobre el RGB suavizado de su propio interior,
sin mezclar con la zona de al lado). El matiz dominante sigue siendo la zona; los otros que pasan los
filtros (área, ancho, contraste) pasan a ser zonas hijas. Las hijas se separan del borde de su zona
(`distancia`): el borde exterior no se parte ni se vuelve a ajustar y no queda hueco ni solapamiento.
Criterio propio; el agrupado reusa `colores._paleta`."""
import math

import numpy as np
from scipy import ndimage

from .colores import _paleta
from .cruces import LIBRE

SIGMA = 1.5            # px: suavizado del color dentro de la zona
BANDA_PLANA = 2        # px: la banda de antialias del borde de la zona no cuenta para el color
CONTRASTE_MIN = 0.6    # el matiz difiere del dominante, en crudo, en al menos esta fracción del umbral
MATIZ_MM2 = 2.0        # área mínima de un matiz (piso)


def umbral(sombras):
    """Distancia de color que separa dos matices: 100 -> 12, 50 -> ~21, 1 -> 30."""
    return 12.0 + 18.0 * (100.0 - sombras) / 99.0


def _perimetro(m):
    p = np.pad(m, 1)
    return int((p[:, 1:] != p[:, :-1]).sum() + (p[1:] != p[:-1]).sum())


def candidatos(Z, afuera, rgb, sombras, escala, ancho_fino):
    """Zonas (H x W, sin el marco) y su `rgb` -> matices posibles: [{zona, sl, mascara, area}] con `sl` el
    recorte (en coordenadas de `Z`) y `mascara` el matiz dentro de él. Una zona con un solo matiz no da nada."""
    u = umbral(sombras)
    piso = max(MATIZ_MM2 / escala ** 2, 12.0)
    distancia = math.ceil(LIBRE / escala) + 1      # lo que el ajuste de una spline puede apartarse del borde de la zona
    n_ap = max(3, ancho_fino + 1 - ancho_fino % 2)
    tam = np.bincount(Z.ravel())
    salida = []
    for i, caja in enumerate(ndimage.find_objects(Z)):
        z = i + 1
        if caja is None or z == afuera or tam[z] < 2 * piso:
            continue
        sl = tuple(slice(max(0, s.start - 3), min(n, s.stop + 3)) for s, n in zip(caja, Z.shape, strict=True))
        m = Z[sl] == z
        d = ndimage.distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1]
        plano = d > BANDA_PLANA
        if plano.sum() < 2 * piso:
            continue
        crudo = rgb[sl]
        w = plano.astype(np.float32)
        den = ndimage.gaussian_filter(w, SIGMA)
        suave = np.stack([ndimage.gaussian_filter(crudo[..., c] * w, SIGMA) for c in range(3)], axis=-1)
        suave = np.where((den > 0.02)[..., None], suave / np.maximum(den, 1e-3)[..., None], crudo)
        centros = _paleta(suave[plano], u)
        if len(centros) < 2:
            continue
        et = ((suave[m][:, None, :] - centros[None]) ** 2).sum(axis=2).argmin(axis=1)
        dom = int(np.bincount(et, minlength=len(centros)).argmax())
        L = np.full(m.shape, -1, np.int16)
        L[m] = et
        propio = plano & (L == dom)
        media = crudo[propio if propio.any() else plano].mean(axis=0)
        piezas = []
        for k in range(len(centros)):
            if k == dom:
                continue
            mk = ndimage.binary_opening((L == k) & (d > distancia), structure=np.ones((n_ap, n_ap), bool))
            comp, n = ndimage.label(mk)
            if not n:
                continue
            areas = np.bincount(comp.ravel())
            for j in np.flatnonzero(areas >= piso):
                if j == 0:
                    continue
                mj = comp == j
                if 2.0 * areas[j] / _perimetro(mj) < ancho_fino:
                    continue
                if np.linalg.norm(crudo[mj].mean(axis=0) - media) < CONTRASTE_MIN * u:
                    continue
                piezas.append(mj)
        if not piezas:
            continue
        dueno = np.zeros(m.shape, np.int32)
        for j, mj in enumerate(piezas, 1):
            dueno[mj] = j
        # lo que queda de la zona entre matices tampoco puede ser más angosto que la apertura (una cuña que se
        # afina entre dos franjas haría cruzar sus bordes): esos píxeles, si están pegados a un matiz, pasan a él
        libre = dueno == 0
        angosto = m & libre & ~ndimage.binary_opening(m & libre, structure=np.ones((n_ap, n_ap), bool))
        if angosto.any():
            lejos, idx = ndimage.distance_transform_edt(libre, return_indices=True)
            cerca = angosto & (lejos <= ancho_fino + 2)
            dueno[cerca] = dueno[tuple(idx)][cerca]
        for j in range(1, len(piezas) + 1):
            mj = dueno == j
            salida.append({"zona": z, "sl": sl, "mascara": mj, "area": int(mj.sum())})
    return salida


def acotar(cands, tope):
    """Se quedan los `tope` matices más grandes (los más chicos se descartan primero)."""
    return sorted(cands, key=lambda c: -c["area"])[:tope]


def aplicar(zonas, cands):
    """Zonas con marco -> las mismas con cada matiz como zona nueva (ids desde `zonas.max() + 1`, en orden).
    Un pedazo de la zona madre que quedó aislado por los matices pasa al matiz más cercano: la zona sigue
    siendo de una sola pieza."""
    z2 = zonas.copy()
    base = int(zonas.max())
    for j, c in enumerate(cands):
        v = z2[1 + c["sl"][0].start:1 + c["sl"][0].stop, 1 + c["sl"][1].start:1 + c["sl"][1].stop]
        v[c["mascara"]] = base + 1 + j
    for z in {c["zona"] for c in cands}:
        cajas = [c["sl"] for c in cands if c["zona"] == z]
        sl = (slice(min(s[0].start for s in cajas) + 1, max(s[0].stop for s in cajas) + 1),
              slice(min(s[1].start for s in cajas) + 1, max(s[1].stop for s in cajas) + 1))
        v = z2[sl]
        comp, n = ndimage.label(v == z)
        if n > 1:
            mayor = int(np.bincount(comp.ravel())[1:].argmax()) + 1
            suelto = (comp > 0) & (comp != mayor)
            hijos = np.isin(v, [base + 1 + j for j, c in enumerate(cands) if c["zona"] == z])
            idx = ndimage.distance_transform_edt(~hijos, return_distances=False, return_indices=True)
            v[suelto] = v[tuple(idx)][suelto]
    return z2
