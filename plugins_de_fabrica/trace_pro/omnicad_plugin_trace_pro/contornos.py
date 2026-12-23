"""Contornos desde píxeles: umbral, marching squares y simplificación.
Espejo de clon/omnicad/io_archivos/vectorizar.py (_otsu/_rdp/_simplificar_cerrado/
_area/_dobles): el plugin no puede importar internos del núcleo (solo omnicad.sdk),
así que se mantiene una copia propia y deliberada."""
import math

import numpy as np

_TABLA_MS = {1: (("L", "B"),), 2: (("B", "R"),), 3: (("L", "R"),), 4: (("T", "R"),),
             6: (("T", "B"),), 7: (("T", "L"),), 8: (("T", "L"),), 9: (("T", "B"),),
             11: (("T", "R"),), 12: (("L", "R"),), 13: (("B", "R"),), 14: (("L", "B"),)}


def _otsu(tinta):
    """Umbral de Otsu (0-255) de una imagen de tinta."""
    hist = np.bincount(np.clip(tinta, 0, 255).astype(np.uint8).ravel(), minlength=256).astype(float)
    total = hist.sum()
    if total == 0:
        return 128.0
    suma = float(np.dot(np.arange(256), hist))
    wb = sb = 0.0
    mejor, umbral = -1.0, 128
    for t in range(256):
        wb += hist[t]
        if wb == 0:
            continue
        wf = total - wb
        if wf == 0:
            break
        sb += t * hist[t]
        entre = wb * wf * (sb / wb - (suma - sb) / wf) ** 2
        if entre > mejor:
            mejor, umbral = entre, t
    return float(umbral) + 0.5


def _contornos_ms(tinta, nivel):
    z = np.pad(tinta, 1, constant_values=0.0)
    fg = z >= nivel
    zl = z.tolist()          # floats de Python: indexar numpy celda por celda era lo más caro de la previa
    puntos = {}

    def cruce(eje, r, c):
        # Borde canónico: 'h' entre (r,c)-(r,c+1); 'v' entre (r,c)-(r+1,c). Así el borde de abajo
        # de una celda y el de arriba de la vecina son la misma clave.
        clave = (eje, r, c)
        if clave in puntos:
            return clave
        a, b = zl[r][c], (zl[r][c + 1] if eje == "h" else zl[r + 1][c])
        t = min(1.0, max(0.0, (nivel - a) / (b - a))) if b != a else 0.5
        puntos[clave] = (c + t, float(r)) if eje == "h" else (float(c), r + t)
        return clave

    segmentos = []
    patrones = ((fg[:-1, :-1].astype(int) << 3) | (fg[:-1, 1:].astype(int) << 2)
                | (fg[1:, 1:].astype(int) << 1) | fg[1:, :-1].astype(int))
    for r, c in np.argwhere((patrones > 0) & (patrones < 15)).tolist():
        patron = int(patrones[r, c])
        lados = {"T": ("h", r, c), "B": ("h", r + 1, c), "L": ("v", r, c), "R": ("v", r, c + 1)}
        pares = _TABLA_MS.get(patron)
        if pares is None:                       # 5 y 10: esquinas opuestas, decide el centro
            centro_fg = z[r:r + 2, c:c + 2].mean() >= nivel
            if patron == 5:
                pares = (("T", "L"), ("B", "R")) if centro_fg else (("T", "R"), ("L", "B"))
            else:
                pares = (("T", "R"), ("L", "B")) if centro_fg else (("T", "L"), ("B", "R"))
        for a, b in pares:
            segmentos.append((cruce(*lados[a]), cruce(*lados[b])))      # solo los dos lados que se usan

    por_clave = {}
    for i, (ka, kb) in enumerate(segmentos):
        por_clave.setdefault(ka, []).append(i)
        por_clave.setdefault(kb, []).append(i)
    usados = set()
    lazos = []
    for i, (ka, kb) in enumerate(segmentos):
        if i in usados:
            continue
        usados.add(i)
        lazo = [ka, kb]
        actual, previo = kb, i
        while actual != ka:
            siguientes = [j for j in por_clave.get(actual, ()) if j != previo and j not in usados]
            if not siguientes:
                break
            previo = siguientes[0]
            usados.add(previo)
            sa, sb = segmentos[previo]
            actual = sb if sa == actual else sa
            if actual != ka:
                lazo.append(actual)
        if len(lazo) >= 4 and actual == ka:
            pts = np.array([puntos[k] for k in lazo], dtype=float)
            lazos.append(pts)
    return lazos


def _rdp(pts, tol):
    """Ramer-Douglas-Peucker de una polilínea abierta (Nx2)."""
    n = len(pts)
    if n < 3:
        return pts
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    pila = [(0, n - 1)]
    while pila:
        i, j = pila.pop()
        if j <= i + 1:
            continue
        a, b = pts[i], pts[j]
        d = b - a
        largo = float(np.hypot(d[0], d[1]))
        seg = pts[i + 1:j]
        if largo < 1e-12:
            dist = np.hypot(seg[:, 0] - a[0], seg[:, 1] - a[1])
        else:
            dist = np.abs(d[0] * (seg[:, 1] - a[1]) - d[1] * (seg[:, 0] - a[0])) / largo
        k = int(np.argmax(dist))
        if dist[k] > tol:
            m = i + 1 + k
            keep[m] = True
            pila.append((i, m))
            pila.append((m, j))
    return pts[keep]


def _simplificar_cerrado(pts, tol):
    if len(pts) < 4:
        return pts
    k = int(np.argmax(np.hypot(pts[:, 0] - pts[0, 0], pts[:, 1] - pts[0, 1])))
    a = _rdp(pts[:k + 1], tol)
    b = _rdp(np.vstack([pts[k:], pts[:1]]), tol)
    return np.vstack([a[:-1], b[:-1]])


def _area(pts):
    return 0.5 * float(np.dot(pts[:, 0], np.roll(pts[:, 1], -1)) - np.dot(pts[:, 1], np.roll(pts[:, 0], -1)))


def _dobles_cerrado(pts):
    """Ángulo doblado en cada vértice de un lazo (0 = derecho)."""
    d1 = pts - np.roll(pts, 1, axis=0)
    d2 = np.roll(pts, -1, axis=0) - pts
    l1 = np.hypot(d1[:, 0], d1[:, 1])
    l2 = np.hypot(d2[:, 0], d2[:, 1])
    cos = np.zeros(len(pts))
    ok = (l1 > 1e-12) & (l2 > 1e-12)
    cos[ok] = (d1[ok] * d2[ok]).sum(axis=1) / (l1[ok] * l2[ok])
    return np.degrees(np.arccos(np.clip(cos, -1.0, 1.0)))


def _a_ventana(pts, i, paso, ventana, cerrado):
    """Índice del primer punto, yendo de a `paso` desde `i`, que queda a `ventana` de distancia;
    None si la cadena abierta se acaba antes."""
    n = len(pts)
    j = i
    for _ in range(n):
        j += paso
        if cerrado:
            j %= n
        elif not 0 <= j < n:
            return None
        if float(np.hypot(*(pts[j] - pts[i]))) >= ventana:
            break
    return j


def _esquinas(pts, umb, cerrado=True):
    """Vértices que doblan fuerte mirando con una ventana de ~3 tolerancias (las esquinas suavizadas
    por el filtro gaussiano doblan de a poco en cada punto, pero mucho en la ventana). Con
    `cerrado=False` (cadena abierta) los extremos no cuentan y no hay vuelta al principio."""
    n = len(pts)
    ventana = umb.ventana
    salida = []
    for i in (range(n) if cerrado else range(1, n - 1)):
        j = _a_ventana(pts, i, 1, ventana, cerrado)
        k = _a_ventana(pts, i, -1, ventana, cerrado)
        if j is None or k is None:
            continue
        v1 = pts[i] - pts[k]
        v2 = pts[j] - pts[i]
        l1, l2 = float(np.hypot(*v1)), float(np.hypot(*v2))
        if l1 < 1e-12 or l2 < 1e-12:
            continue
        cos = float(np.clip(np.dot(v1, v2) / (l1 * l2), -1.0, 1.0))
        if math.degrees(math.acos(cos)) > umb.angulo_esquina:
            salida.append(i)
    # Agrupar esquinas vecinas en el espacio (misma esquina redondeada): la de doblez mayor.
    if len(salida) >= 2:
        dobles = _dobles_cerrado(pts)
        grupos, grupo = [], [salida[0]]
        for i in salida[1:]:
            if float(np.hypot(*(pts[i] - pts[grupo[-1]]))) < umb.grupo_esquina * ventana:
                grupo.append(i)
            else:
                grupos.append(grupo)
                grupo = [i]
        grupos.append(grupo)
        if cerrado and len(grupos) > 1 and float(np.hypot(*(pts[grupos[0][0]] - pts[grupos[-1][-1]]))) \
                < umb.grupo_esquina * ventana:
            grupos[-1] = grupos[-1] + grupos[0]
            grupos.pop(0)
        salida = [max(g, key=lambda i: dobles[i]) for g in grupos]
    return salida


def _contiene(anillo, punto):
    """Ray-casting: ¿el punto (x, y) cae dentro del anillo?"""
    x, y = punto
    dentro = False
    n = len(anillo)
    for i in range(n):
        x1, y1 = anillo[i]
        x2, y2 = anillo[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            dentro = not dentro
    return dentro
