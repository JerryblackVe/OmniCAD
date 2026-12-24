"""Red de bordes entre zonas de color: cada borde que comparten dos zonas se traza UNA sola vez.

Zonas = partes conexas de cada color (4 vecinos), con un marco de 1 px que es «el afuera». Los
bordes son los lados de píxel entre zonas distintas; se cortan en los vértices donde se juntan 3 o
más lados (ahí se juntan 3 o más zonas) y cada tramo es una cadena. La idea de capas por color y
bordes compartidos es la de vtracer (MIT) e imagetracerjs (Unlicense); acá es numpy/scipy."""
import itertools
import math

import numpy as np
from scipy import ndimage
from scipy.ndimage import gaussian_filter1d
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .colores import DIST_COLOR, DIST_TINTA


def _componentes(lab):
    zonas = np.zeros(lab.shape, np.int32)
    n = 0
    for k in np.unique(lab):
        comp, m = ndimage.label(lab == k)
        marca = comp > 0
        zonas[marca] = comp[marca] + n
        n += m
    return zonas


def _abrir(lab, n):
    """Apertura por color con un cuadrado de n píxeles: lo más angosto que n (hilos, púas, grano) se
    funde con lo que tiene al lado. Un píxel queda si algún cuadrado n×n uniforme lo cubre; los que
    quedan sin cubrir toman el color de un vecino ya cubierto."""
    uniforme = ndimage.minimum_filter(lab, size=n) == ndimage.maximum_filter(lab, size=n)
    cubierto = ndimage.maximum_filter(uniforme.view(np.uint8), size=n).astype(bool)
    for _ in range(n):
        if cubierto.all():
            break
        vecino = ndimage.maximum_filter(np.where(cubierto, lab + 1, 0).astype(np.uint8), size=3)
        nuevo = ~cubierto & (vecino > 0)
        lab = np.where(nuevo, vecino - 1, lab)
        cubierto |= nuevo
    return lab


AREA_FINA_PX = 8       # una parte fina real tiene al menos esta cantidad de píxeles
ANCHO_FINO = 1.0       # y un ancho medio (2 * área / perímetro) de al menos 1 px: ~2 px de ancho
LARGO_TRAZO = 6        # un trazo (tallo, bigote, palo de letra, hendija entre letras): largo de 6 px o más y 2 veces su ancho
ALARGADO = 2.0
FONDO_LIMPIO = 0.75    # fracción mínima del fondo que rodea a una parte fina que es del color de su paleta
FONDO_LIMPIO_DIST = 24.0
LARGO_SEGURO = 50      # un trazo así de largo no es grano: no hace falta que el fondo sea liso (papel, foto)
_ANILLO = [(dr, dc) for dr in range(-5, 6) for dc in range(-5, 6) if max(abs(dr), abs(dc)) >= 3]
_ANILLO_R, _ANILLO_C = (np.array(v)[:, None] for v in zip(*_ANILLO, strict=True))
DIST_PURA = 2 * DIST_COLOR   # una línea de 2-3 px nunca llega a su color puro (el borde la mezcla): se pide este margen
PRESUPUESTO_FINAS_PX = 8000   # área total (px) de partes finas por imagen: cada una suma bordes que ajustar, y en una
#                              lámina con cientos de trazos el trazado se duplicaba. Entran primero las más grandes.
MAX_RADIO = 3          # lo más que se engrosa una parte fina (px por lado)
HUECO_MIN_PX = 6        # un claro rodeado por otra zona (el centro de una «a», el punto rosa dentro de un aro negro) de menos área que esto es grano
MARGEN_HUECO = 1.2     # la zona que rodea a un agujero (ya sin él) tiene que superar 1,2 veces el área mínima más lo que el agujero ocupa
_LUZ = np.array([0.299, 0.587, 0.114])
DIST_MANCHA = DIST_TINTA   # una mancha aislada de menos contraste que esto con lo que la rodea es textura


def _por_pieza(inv, m, valores, op):
    """`op` (np.minimum o np.maximum) de `valores` por pieza (inv = pieza de cada valor, 0..m-1)."""
    orden = np.argsort(inv, kind="stable")
    inicio = np.searchsorted(inv[orden], np.arange(m))
    return op.reduceat(valores[orden], inicio)


def _puentes(lab, queda, r, c, inv, m, candidata):
    """Piezas quitadas por la apertura que tocan DOS o más zonas sobrevivientes de su mismo color (vecinos de
    8): son el tramo fino que une esas zonas (el hilo de 2 px de un contorno que la apertura corta donde se
    afina). Una pieza así no es grano ni el borde de una mancha: quitarla parte un trazo continuo en dos.
    Solo mira las piezas `candidata` (las que después tienen que pasar contraste y tinta de verdad): numerar las
    zonas de cada color cuesta una pasada por la imagen."""
    sel = candidata[inv]
    r, c, inv = r[sel], c[sel], inv[sel].astype(np.int64)      # int32 * (n + 1) desbordaba con miles de piezas y de zonas
    if not len(r):
        return np.zeros(m, bool)
    zona = np.zeros(lab.shape, np.int32)
    n = 0
    for k in np.unique(lab[r, c]):
        cc, nn = ndimage.label(queda & (lab == k), structure=np.ones((3, 3)))
        zona[cc > 0] = cc[cc > 0] + n
        n += nn
    h, w = lab.shape
    pares = []
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr or dc:
                rr, cc_ = np.clip(r + dr, 0, h - 1), np.clip(c + dc, 0, w - 1)
                s = queda[rr, cc_] & (lab[rr, cc_] == lab[r, c])
                pares.append(inv[s] * (n + 1) + zona[rr, cc_][s])
    cuenta = np.bincount(np.unique(np.concatenate(pares)) // (n + 1), minlength=m)
    return cuenta >= 2


def partes_finas(lab, abierta, centros, rgb, ancho_min_px=1, area_min_px=0, ancho_fino=None):
    """Máscara de lo que la apertura quitó (`lab != abierta`) y es una parte fina real. Se mide por
    pieza (cada trozo conexo de píxeles quitados, de un mismo color) y tiene que cumplir todo:
    - contraste: el color que perdió contra el que lo tapó, a `DIST_TINTA` o más (tinta contra fondo; el
      grano y la textura son matices parecidos, a menos de eso);
    - tinta de verdad: algún píxel de la pieza es casi del color de su tinta (a `DIST_PURA` o menos);
      una mancha que nunca llega a ser del color que se le asignó es un reflejo o un borde, no una parte;
    - tamaño y ancho: `AREA_FINA_PX` píxeles o más y 2 * área / perímetro de al menos `ANCHO_FINO` (un
      hilo de 1 px no llega, uno de 2 sí);
    - forma: un trazo (largo de `LARGO_TRAZO` px o más y `ALARGADO` veces su ancho) o un punto aislado
      (ningún píxel de su color queda al lado: no es el borde irregular de una mancha grande);
    - área: una pieza suelta tiene que llegar, ya engrosada, al mínimo (sería un perfil nuevo); una pegada a una
      zona de su color (`junta`) no se mide: se suma a esa zona y no crea ningún perfil chico.
    Devuelve (máscara, radio, tapo): `radio` dice cuántos píxeles hay que engrosar cada pieza para que
    llegue a `ancho_fino` de ancho (por defecto `ancho_min_px - 1`; 2 tolerancias: más angosto, el boceto no lo ve como perfil) y
    `tapo` el color que la tapaba (el único sobre el que puede crecer)."""
    perdido = lab != abierta
    if not perdido.any():
        return perdido, np.zeros(lab.shape, np.int8), np.zeros(lab.shape, np.int16)
    k = len(centros)
    r, c = np.nonzero(perdido)
    pos = np.full(lab.shape, -1, np.int64)
    pos[r, c] = np.arange(len(r))
    pares = []                    # píxeles quitados que se tocan (4 vecinos) y son del mismo color: una pieza
    for a, b, la, lb in ((pos[:, :-1], pos[:, 1:], lab[:, :-1], lab[:, 1:]),
                         (pos[:-1], pos[1:], lab[:-1], lab[1:])):
        s = (a >= 0) & (b >= 0) & (la == lb)
        pares.append((a[s], b[s]))
    ia, ib = (np.concatenate(x) for x in zip(*pares, strict=True))
    m, inv = connected_components(coo_matrix((np.ones(len(ia), bool), (ia, ib)), shape=(len(r),) * 2),
                                  directed=False)
    ids = np.zeros(lab.shape, np.int64)
    ids[r, c] = inv + 1
    area = np.bincount(inv, minlength=m)
    perim = np.zeros(m + 1)
    for a, b in ((ids[:, :-1], ids[:, 1:]), (ids[:-1], ids[1:])):
        d = a != b
        perim += np.bincount(a[d], minlength=m + 1) + np.bincount(b[d], minlength=m + 1)
    perdio = np.zeros(m, np.int64)
    perdio[inv] = lab[r, c]
    tapo = np.bincount(inv * k + abierta[r, c], minlength=m * k).reshape(m, k).argmax(axis=1)
    contraste = np.linalg.norm(centros[perdio] - centros[tapo], axis=1)
    cercania = np.linalg.norm(rgb[r, c] - centros[lab[r, c]], axis=1)
    pura = _por_pieza(inv, m, cercania, np.minimum) <= DIST_PURA
    ancho = 2.0 * area / np.maximum(perim[1:], 1.0)
    largo = np.maximum(_por_pieza(inv, m, r, np.maximum) - _por_pieza(inv, m, r, np.minimum),
                       _por_pieza(inv, m, c, np.maximum) - _por_pieza(inv, m, c, np.minimum)) + 1
    queda = lab == abierta              # píxeles que sobreviven: ¿la pieza toca alguno de su color?
    junta = np.zeros(m + 1, bool)
    for a, b, sa, sb, la, lb in ((ids[:, :-1], ids[:, 1:], queda[:, :-1], queda[:, 1:], lab[:, :-1], lab[:, 1:]),
                                 (ids[:-1], ids[1:], queda[:-1], queda[1:], lab[:-1], lab[1:])):
        igual = la == lb
        junta[a[sb & igual]] = True
        junta[b[sa & igual]] = True
    trazo = (largo >= LARGO_TRAZO) & (largo >= ALARGADO * ancho)
    hueco = _encerradas(lab, ids, r, c, inv, m) & (_luz(centros)[perdio] > _luz(centros)[tapo])
    puente = _puentes(lab, queda, r, c, inv, m, (contraste >= DIST_TINTA) & pura)   # el tramo que une dos zonas del mismo color no se mide por tamaño
    bueno = np.zeros(m + 1, bool)
    bueno[1:] = (((area >= AREA_FINA_PX) & (ancho >= ANCHO_FINO) & (trazo | ~junta[1:]) | puente)
                 & (contraste >= DIST_TINTA) & pura)
    # fondo limpio: el color que rodea a la pieza (a 3-5 px, donde ya no llega su borde) es casi todo del
    # color de su paleta. Un punto sobre crema lo cumple; una mota en el gris moteado de una textura, no.
    sel = bueno[inv + 1]
    if sel.any():
        pr, pc, pp = r[sel], c[sel], inv[sel]
        h, w = lab.shape
        total = np.zeros(m)
        limpio = np.zeros(m)
        for i in range(0, len(pp), 20_000):           # por bloques: el anillo son 48 puntos por píxel
            br, bc, bp = pr[i:i + 20_000], pc[i:i + 20_000], pp[i:i + 20_000]
            y, x = np.clip(br + _ANILLO_R, 0, h - 1), np.clip(bc + _ANILLO_C, 0, w - 1)
            ok = (abierta[y, x] == tapo[bp]) & ~perdido[y, x]
            igual = np.linalg.norm(rgb[y, x] - centros[tapo[bp]], axis=2) <= FONDO_LIMPIO_DIST
            pieza = np.broadcast_to(bp, ok.shape)
            total += np.bincount(pieza[ok], minlength=m)
            limpio += np.bincount(pieza[ok & igual], minlength=m)
        recorrido = np.maximum(largo, area / ancho)      # un aro de 3 px mide 120 px de recorrido y 40 de caja
        bueno[1:] &= (limpio >= FONDO_LIMPIO * np.maximum(total, 1)) | (trazo & (recorrido >= LARGO_SEGURO)) | puente
    objetivo = ancho_min_px - 1 if ancho_fino is None else ancho_fino
    diametro = np.sqrt(4.0 * area / np.pi)
    grosor = np.where(trazo, ancho, diametro)
    radio = np.zeros(m + 1, np.int8)
    radio[1:] = np.clip(np.floor((objetivo - grosor) / 2.0 + 0.25), 0, MAX_RADIO)
    final = area + perim[1:] * radio[1:] + math.pi * radio[1:].astype(float) ** 2     # área ya engrosada
    bueno[1:] &= (final >= area_min_px) | junta[1:] | hueco         # lo suelto que engrosado no llega al mínimo no vale el trabajo, salvo un claro encerrado (queda como hueco)
    cand = np.flatnonzero(bueno[1:])
    if final[cand].sum() > PRESUPUESTO_FINAS_PX:
        cand = cand[np.argsort(-final[cand], kind="stable")]
        bueno[1:][cand[np.cumsum(final[cand]) > PRESUPUESTO_FINAS_PX]] = False
    return bueno[ids], np.where(bueno[ids], radio[ids], 0).astype(np.int8), np.where(bueno[ids], tapo[ids - 1], 0).astype(np.int16)


def _disco(r):
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= (r + 0.5) ** 2


def _engrosar(lab, fina, radio, tapo):
    """Cada parte fina crece `radio` píxeles con su color, pero solo sobre el color que la tapaba (`tapo`):
    nunca sobre otra región ni sobre otra parte fina. Lo que ocupa pasa a ser fina."""
    propias = fina.copy()
    for r in range(1, MAX_RADIO + 1):
        sel = fina & (radio == r)
        if not sel.any():
            continue
        pie = _disco(r)
        grande = ndimage.maximum_filter(np.where(sel, lab.astype(np.int16) + 1, 0), footprint=pie)
        base = ndimage.maximum_filter(np.where(sel, tapo + 1, 0).astype(np.int16), footprint=pie)
        nuevo = (grande > 0) & ~propias & (lab == base - 1)
        lab = np.where(nuevo, grande - 1, lab).astype(lab.dtype)
        fina = fina | nuevo
    return lab, fina


def _manchas(zonas, lab, centros, mancha_px):
    """Zonas que son textura: de menos de `mancha_px` píxeles y de un color a menos de `DIST_MANCHA` del de
    la zona con la que más borde comparten (grano, manchas de acuarela, restos de compresión). El marco
    (un color fuera de la paleta) cuenta como lejano."""
    zonas = zonas.astype(np.int64)            # `a * n + b` pasa de 2**31 con más de 46 340 zonas
    n = int(zonas.max()) + 1
    h, v = zonas[:, :-1] != zonas[:, 1:], zonas[:-1] != zonas[1:]
    a = np.concatenate([zonas[:, :-1][h], zonas[:-1][v]])
    b = np.concatenate([zonas[:, 1:][h], zonas[1:][v]])
    par, cuenta = np.unique(np.concatenate([a * n + b, b * n + a]), return_counts=True)
    za, zb = par // n, par % n
    orden = np.lexsort((cuenta, za))                  # por zona, el vecino de más borde queda último
    za, zb = za[orden], zb[orden]
    ultimo = np.flatnonzero(np.append(za[1:] != za[:-1], True))
    mayor = np.full(n, -1, np.int64)
    mayor[za[ultimo]] = zb[ultimo]
    color = np.zeros(n, np.int64)
    color[zonas.ravel()] = lab.ravel()
    lejos = np.vstack([centros, np.full((1, 3), 1e6)])        # el color del marco
    ok = mayor >= 0
    cerca = np.zeros(n, bool)
    cerca[ok] = np.linalg.norm(lejos[np.minimum(color[ok], len(centros))]
                               - lejos[np.minimum(color[mayor[ok]], len(centros))], axis=1) < DIST_MANCHA
    return cerca & (np.bincount(zonas.ravel(), minlength=n) < mancha_px)


def _luz(centros):
    return centros @ _LUZ


def _encerradas(lab, ids, r, c, inv, m):
    """Piezas quitadas cuyos vecinos de 4 son todos de UN solo color: están encerradas en él (el centro de una
    «a», un punto dentro de un aro). Con `_huecos` quedan como agujero de la zona que las rodea."""
    h, w = lab.shape
    pares = []
    for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        rr, cc = np.clip(r + dr, 0, h - 1), np.clip(c + dc, 0, w - 1)
        fuera = ids[rr, cc] != ids[r, c]
        pares.append(inv[fuera].astype(np.int64) * 256 + lab[rr, cc][fuera])
    colores = np.bincount(np.unique(np.concatenate(pares)) // 256, minlength=m)
    return colores == 1


def _huecos(zonas, lab, centros, area_min_px, tam):
    """Zonas de `HUECO_MIN_PX` a `area_min_px` píxeles rodeadas por UNA sola zona (no el afuera) más oscura y de
    otro color en serio (`DIST_MANCHA`): el punto rosa de un aro negro, el centro de una «a». Antes se fundían
    con la zona que las rodea y el aro o la letra salían como una mancha llena; ahora quedan como agujero
    (la zona se junta con el afuera). `tam` es el tamaño de cada zona. Devuelve un bool por zona."""
    n = len(tam)
    cand = (tam < area_min_px) & (tam >= HUECO_MIN_PX)
    if not cand.any():
        return cand
    r, c = np.nonzero(cand[zonas])
    h, w = zonas.shape
    propia = zonas[r, c].astype(np.int64)
    claves, propios, ajenos = [], [], []
    for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        rr, cc = np.clip(r + dr, 0, h - 1), np.clip(c + dc, 0, w - 1)
        vecina = zonas[rr, cc].astype(np.int64)
        d = vecina != propia
        claves.append(propia[d] * n + vecina[d])
        propios.append(lab[r, c][d])
        ajenos.append(lab[rr, cc][d])
    claves = np.concatenate(claves)
    claves, idx = np.unique(claves, return_index=True)
    za, zb = claves // n, claves % n
    cp, cv = np.concatenate(propios)[idx], np.concatenate(ajenos)[idx]
    luz = _luz(centros)
    k = len(centros)
    ok = (cp < k) & (cv < k) & (zb != zonas[0, 0])
    ok[ok] = ((luz[cp[ok]] > luz[cv[ok]])
              & (np.linalg.norm(centros[cp[ok]] - centros[cv[ok]], axis=1) >= DIST_MANCHA))
    sel = ok & (np.bincount(za, minlength=n)[za] == 1)
    za, zb = za[sel], zb[sel]
    # la zona que rodea (que ya no cuenta sus agujeros) tiene que llegar al área mínima con margen, más lo que ellos
    # ocupan: si no, la letra o el aro entero se funde con el fondo y se pierde más de lo que el agujero gana
    quitado = np.bincount(zb, weights=tam[za], minlength=n)
    sal = np.zeros(n, bool)
    sal[za[tam[zb] - quitado[zb] >= MARGEN_HUECO * area_min_px]] = True
    return sal


def zonas_conexas(etiquetas, fondo, claro, area_min_px, ancho_min_px=1, centros=None, rgb=None, mancha_px=0,
                  ancho_fino=None):
    """Etiquetas de color -> (zonas, afuera). Lo más angosto que `ancho_min_px` se funde con lo
    de al lado y las zonas de menos de `area_min_px` píxeles con lo que tienen alrededor, salvo las
    partes finas reales (`partes_finas`, si se dan los `centros` de la paleta y `rgb`): esas quedan como
    zona propia, engrosadas hasta el ancho mínimo, pero solo si ya engrosadas llegan a `area_min_px` (un
    punto o una letra de menos de 0,5 mm² no es un perfil que sirva). Con `mancha_px`, las manchas de
    textura (`_manchas`) se funden también. Con fondo claro el marco es del color
    del fondo (el afuera lo incluye); con otro fondo el marco es aparte y el fondo es una región más."""
    marco = fondo if claro else int(etiquetas.max()) + 1
    lab = etiquetas.astype(np.uint8)
    fina = np.zeros(lab.shape, bool)
    if ancho_min_px > 1:
        abierta = _abrir(lab, ancho_min_px)         # antes del marco: el marco no se toca
        if centros is not None and rgb is not None:
            fina, radio, tapo = partes_finas(lab, abierta, centros, rgb, ancho_min_px, area_min_px, ancho_fino)
            abierta = np.where(fina, lab, abierta)
            if fina.any():
                abierta, fina = _engrosar(abierta, fina, radio, tapo)
        lab = abierta
    lab = np.pad(lab.astype(np.int32), 1, constant_values=marco)
    fina = np.pad(fina, 1)
    borde = np.zeros(lab.shape, bool)
    borde[0] = borde[-1] = True
    borde[:, 0] = borde[:, -1] = True
    huecos = np.zeros(lab.shape, bool)         # claros encerrados de menos de `area_min_px`: no se funden, quedan como agujero
    for _ in range(3):
        zonas = _componentes(lab)
        tam = np.bincount(zonas.ravel())
        # protegida: una parte fina que, ya engrosada, llega al área mínima (un perfil más chico no sirve)
        protegida = (np.bincount(zonas.ravel(), weights=fina.ravel(), minlength=len(tam)) > 0) & (tam >= area_min_px)
        chica = tam < area_min_px
        if mancha_px and centros is not None:
            chica |= _manchas(zonas, lab, centros, mancha_px)
        if centros is not None:
            hueco = _huecos(zonas, lab, centros, area_min_px, tam)
            if hueco.any():
                chica &= ~hueco
                huecos |= hueco[zonas]
        chica &= ~protegida
        chica[zonas[0, 0]] = False
        chica[0] = False
        if not chica.any():
            break
        fundir = chica[zonas] | borde | huecos
        if fundir.all():                  # todo es chico: no hay a qué fundirlo y el EDT no define índices; queda el marco
            lab = np.full_like(lab, marco)
            break
        idx = ndimage.distance_transform_edt(fundir, return_distances=False, return_indices=True)
        lab = np.where(chica[zonas], lab[tuple(idx)], lab)
    zonas = _componentes(lab)
    afuera = int(zonas[0, 0])
    zonas[huecos] = afuera
    return zonas, afuera


def fundir_zonas(zonas, chicas):
    """Funde las zonas de la lista `chicas` con la zona que tienen más cerca (la misma regla que
    `zonas_conexas` para lo que es muy chico) y devuelve las zonas nuevas."""
    chica = np.zeros(int(zonas.max()) + 1, bool)
    chica[list(chicas)] = True
    borde = np.zeros(zonas.shape, bool)
    borde[0] = borde[-1] = True
    borde[:, 0] = borde[:, -1] = True
    idx = ndimage.distance_transform_edt(chica[zonas] | borde, return_distances=False, return_indices=True)
    return np.where(chica[zonas], zonas[tuple(idx)], zonas)


def _red(zonas):
    """Lados de píxel entre zonas distintas: (v0, v1, izq, der) con vértices (fila, columna) del
    reticulado. Cada lado va con la zona a su izquierda (mirando hacia donde va) y a su derecha."""
    ancho = zonas.shape[1] + 1
    r, c = np.nonzero(zonas[:, :-1] != zonas[:, 1:])           # lados verticales, de arriba abajo
    r2, c2 = np.nonzero(zonas[:-1] != zonas[1:])               # lados horizontales, de izquierda a derecha
    v0 = np.concatenate([r * ancho + c + 1, (r2 + 1) * ancho + c2])
    v1 = np.concatenate([(r + 1) * ancho + c + 1, (r2 + 1) * ancho + c2 + 1])
    izq = np.concatenate([zonas[r, c + 1], zonas[r2, c2]])
    der = np.concatenate([zonas[r, c], zonas[r2 + 1, c2]])
    return v0, v1, izq, der, ancho


_CORRIDA_REAL = 4     # una esquina entre dos corridas de píxeles tan largas es real; con una más corta, es un escalón


def _remuestrear(q, cortes):
    """Polilínea `q` -> puntos a ~1 unidad uno del otro; los índices `cortes` de `q` quedan exactos.
    Devuelve (puntos, índice de cada corte en los puntos)."""
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
    sc = s[cortes]
    largo = np.diff(sc)
    n = np.maximum(1, np.rint(largo)).astype(np.int64)
    inicio = np.concatenate([[0], np.cumsum(n)])
    pieza = np.repeat(np.arange(len(n)), n)
    t = sc[pieza] + largo[pieza] * (np.arange(inicio[-1]) - inicio[:-1][pieza]) / n[pieza]
    t = np.append(t, sc[-1])
    return np.column_stack([np.interp(t, s, q[:, 0]), np.interp(t, s, q[:, 1])]), inicio


def sin_escalera(p, cerrada):
    """Cadena de lados de píxel (enteros del reticulado, un paso por fila) -> (puntos a ~1 unidad,
    índices de las esquinas reales). Cada corrida recta de lados se reemplaza por su punto medio: una
    pendiente de 1/10 queda sobre la recta verdadera (±0,5 px) en vez de en escalones (la técnica de
    Potrace y vtracer). Las esquinas entre dos corridas largas (rectángulos, pixel art) se conservan, y
    en las abiertas los dos extremos (vértices donde se juntan 3 o más zonas) quedan exactos."""
    n = len(p)
    d = np.diff(p, axis=0) if not cerrada else np.roll(p, -1, axis=0) - p
    previo = d[:-1] if not cerrada else np.roll(d, 1, axis=0)
    cambia = np.flatnonzero((d[1:] != previo).any(axis=1)) + 1 if not cerrada else \
        np.flatnonzero((d != previo).any(axis=1))
    if cerrada:
        b = cambia
        fin = np.roll(b, -1)
        largo = np.diff(np.append(b, b[0] + n))
    else:
        b = np.concatenate([[0], cambia])
        fin = np.append(b[1:], n - 1)
        largo = fin - b
    medio = (p[b] + p[fin]) / 2.0
    real = (np.roll(largo, 1) >= _CORRIDA_REAL) & (largo >= _CORRIDA_REAL)      # esquina al comienzo de cada corrida
    if not cerrada:
        real[0] = False
    m = len(b)
    seq = np.empty((2 * m + 1, 2))
    seq[0::2][:m] = p[b]
    seq[1::2] = medio
    seq[-1] = p[-1] if not cerrada else p[b[0]]
    esq = np.zeros(2 * m + 1, bool)
    esq[0:2 * m:2] = real
    keep = np.ones(2 * m + 1, bool)
    keep[0:2 * m:2] = real
    if not cerrada:
        keep[0] = esq[0] = keep[-1] = esq[-1] = True
        q, esq = seq[keep], esq[keep]
        pts, idx = _remuestrear(q, np.flatnonzero(esq))
        return pts, idx[1:-1].tolist()
    keep[-1] = False
    q, esq = seq[keep], esq[keep]
    if esq.any():
        k = int(np.argmax(esq))
        q, esq = np.roll(q, -k, axis=0), np.roll(esq, -k)
        cortes = np.append(np.flatnonzero(esq), len(q))
        pts, idx = _remuestrear(np.vstack([q, q[:1]]), cortes)
        return pts[:-1], idx[:-1].tolist()
    pts, _ = _remuestrear(np.vstack([q, q[:1]]), np.array([0, len(q)]))
    return pts[:-1], []


def cadenas_de_bordes(zonas, escala, alto_px, solo=None):
    """Zonas -> cadenas [{pts (N,2) en mm, cerrada, izq, der}]: cada borde compartido, una vez.
    Los extremos de las cadenas abiertas son vértices donde se juntan 3 o más lados. Con `solo` (un bool
    por zona), únicamente los bordes de esas zonas (los matices de `matices`: su borde exterior no se toca)."""
    v0, v1, izq, der, ancho = _red(zonas)
    if solo is not None:
        k = solo[izq] | solo[der]
        v0, v1, izq, der = v0[k], v1[k], izq[k], der[k]
    n_lados = len(v0)
    if n_lados == 0:
        return []
    vs, inverso = np.unique(np.concatenate([v0, v1]), return_inverse=True)
    v0, v1 = inverso[:n_lados], inverso[n_lados:]
    grado = np.bincount(inverso, minlength=len(vs))
    orden = np.argsort(inverso, kind="stable")
    primero = np.searchsorted(inverso[orden], np.arange(len(vs)))
    rango = np.arange(len(orden)) - primero[inverso[orden]]
    inc = -np.ones((len(vs), 4), np.int64)
    inc[inverso[orden], rango] = orden % n_lados
    x = ((vs % ancho) - 1) * escala
    y = (alto_px - ((vs // ancho) - 1)) * escala
    inc, grado, v0l, v1l = inc.tolist(), grado.tolist(), v0.tolist(), v1.tolist()
    usado = bytearray(n_lados)
    cadenas = []

    def seguir(e, v):
        vertices = [v]
        primer = e
        while True:
            usado[e] = 1
            w = v1l[e] if v0l[e] == v else v0l[e]
            vertices.append(w)
            if grado[w] != 2:
                break
            a, b = inc[w][0], inc[w][1]
            sig = b if a == e else a
            if usado[sig]:
                break
            e, v = sig, w
        adelante = v0l[primer] == vertices[0]
        cerrada = vertices[-1] == vertices[0] and grado[vertices[0]] == 2
        if cerrada:
            vertices = vertices[:-1]
        cadenas.append({"v": vertices, "cerrada": cerrada,
                        "izq": int(izq[primer] if adelante else der[primer]),
                        "der": int(der[primer] if adelante else izq[primer])})

    for v in np.flatnonzero(np.array(grado) >= 3).tolist():
        for e in inc[v][:grado[v]]:
            if not usado[e]:
                seguir(e, v)
    for e in range(n_lados):
        if not usado[e]:
            seguir(e, v0l[e])
    gx, gy = (vs % ancho) - 1, alto_px - ((vs // ancho) - 1)
    for c in cadenas:
        ids = np.array(c["v"])
        c["crudo"] = np.column_stack([x[ids], y[ids]])        # los lados de píxel: lo que sigue `armar_regiones`
        pts, c["fijos"] = sin_escalera(np.column_stack([gx[ids], gy[ids]]), c["cerrada"])
        c["pts"] = pts * escala
    return cadenas


def _suavizar_abierta(pts, sigma, limite):
    """Gaussiana de una polilínea con los dos extremos exactos (reflejo puntual: una recta sigue siendo
    recta). Ningún punto se mueve más de `limite`: el temblor de unos décimos de píxel se va, y lo que
    es de verdad (una esquina, un detalle chico) queda donde estaba."""
    if len(pts) < 4:
        return pts
    r = min(int(3 * sigma) + 1, len(pts) - 1)
    ext = np.vstack([2 * pts[0] - pts[r:0:-1], pts, 2 * pts[-1] - pts[-2:-r - 2:-1]])
    sal = gaussian_filter1d(ext, sigma, axis=0, mode="nearest")[r:r + len(pts)]
    sal[0], sal[-1] = pts[0], pts[-1]
    return _acotar(pts, sal, limite)


def _acotar(pts, sal, limite):
    paso = sal - pts
    largo = np.hypot(paso[:, 0], paso[:, 1])
    return pts + paso * np.minimum(1.0, limite / np.maximum(largo, 1e-12))[:, None]


def suavizar(pts, sigma, cerrada, fijos=(), limite=np.inf):
    """Suaviza el temblor de una cadena (índice = paso de ~1 píxel) moviendo cada punto `limite` como
    mucho; en las abiertas los dos extremos quedan exactos, y también las esquinas reales `fijos`
    (índices): cada tramo entre ellos se suaviza aparte."""
    if sigma <= 0 or len(pts) < 4:
        return pts
    if not fijos:
        if cerrada:
            return _acotar(pts, gaussian_filter1d(pts, sigma, axis=0, mode="wrap"), limite)
        return _suavizar_abierta(pts, sigma, limite)
    if cerrada:                      # `sin_escalera` la deja empezando en una esquina real
        pts = np.vstack([pts, pts[:1]])
        cortes = [*fijos, len(pts) - 1]
    else:
        cortes = [0, *fijos, len(pts) - 1]
    sal = pts.copy()
    for a, b in itertools.pairwise(cortes):
        sal[a:b + 1] = _suavizar_abierta(pts[a:b + 1], sigma, limite)
    return sal[:-1] if cerrada else sal


def _giro(entrada, salida):
    """Giro (radianes, + = a la izquierda) de ir en dirección `entrada` y seguir hacia `salida`."""
    return math.atan2(entrada[0] * salida[1] - entrada[1] * salida[0],
                      entrada[0] * salida[0] + entrada[1] * salida[1])


def armar_regiones(cadenas, zonas, rgb, afuera, etiquetas=None):
    """Cadenas + zonas -> [{id, area_px, relleno '#rrggbb', lazos}]: por cada zona (menos el afuera),
    sus lazos (el de afuera y los agujeros) como listas de (cadena, adelante). Con la zona a la
    izquierda, el lazo sigue al llegar a un vértice por el lado que más gira a la izquierda."""
    inicios = {}                  # (zona, vértice) -> lados que salen de ahí con la zona a la izquierda
    lados = {}                    # zona -> todos sus lados
    lazos = {}

    def dirs(c, adelante):
        p = c["crudo"]
        return (p[1] - p[0], p[-1] - p[-2]) if adelante else (p[-2] - p[-1], p[0] - p[1])

    for k, c in enumerate(cadenas):
        for zona, adelante in ((c["izq"], True), (c["der"], False)):
            if zona == afuera:
                continue
            if c["cerrada"]:
                lazos.setdefault(zona, []).append([(k, adelante)])
                continue
            lado = (k, adelante)
            lados.setdefault(zona, []).append(lado)
            salida = c["v"][0] if adelante else c["v"][-1]
            inicios.setdefault((zona, salida), []).append(lado)
    for zona, mis_lados in lados.items():
        usados = set()
        for lado in mis_lados:
            if lado in usados:
                continue
            lazo, actual = [lado], lado
            usados.add(lado)
            while True:
                k, adelante = actual
                llegada = cadenas[k]["v"][-1] if adelante else cadenas[k]["v"][0]
                candidatos = inicios[(zona, llegada)]
                entrada = dirs(cadenas[k], adelante)[1]
                sig = max(candidatos, key=lambda s: _giro(entrada, dirs(cadenas[s[0]], s[1])[0]))
                if sig == lazo[0] or sig in usados:
                    break
                lazo.append(sig)
                usados.add(sig)
                actual = sig
            lazos.setdefault(zona, []).append(lazo)
    z = zonas[1:-1, 1:-1].ravel()
    n = int(zonas.max()) + 1
    area = np.bincount(z, minlength=n)
    peso = np.ones(len(z))
    if etiquetas is not None:       # el relleno es el de los píxeles que de origen son del color de la zona (no el crema que la apertura le fundió)
        e = etiquetas.ravel().astype(np.int64)
        k = int(e.max()) + 1
        peso = (e == np.bincount(z * k + e, minlength=n * k).reshape(n, k).argmax(axis=1)[z]).astype(float)
    cuenta = np.bincount(z, weights=peso, minlength=n)
    medias = [np.bincount(z, weights=rgb[..., i].ravel() * peso, minlength=n) / np.maximum(cuenta, 1) for i in range(3)]
    regiones = []
    for zona in sorted(lazos):
        color = "#" + "".join(f"{min(255, max(0, round(m[zona]))):02x}" for m in medias)
        regiones.append({"zona": zona, "area_px": int(area[zona]), "relleno": color,
                         "lazos": [[[k, int(a)] for k, a in lazo] for lazo in lazos[zona]]})
    return regiones
