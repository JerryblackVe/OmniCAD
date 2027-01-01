"""Organizador de Impresión 3D.

Organiza y repite piezas en placas de impresión 3D.
No usa red ni modifica el núcleo de OmniCAD.

Licencia GPL-3.0-or-later (texto en el archivo LICENSE de esta carpeta). Código propio de este plugin; usa numpy y
scipy como bibliotecas (no se copió código de ellas ni de otros proyectos).
"""
from collections import Counter
from math import ceil, cos, isfinite, radians, sin, sqrt
from time import monotonic
from pathlib import Path
from xml.sax.saxutils import quoteattr, unescape
from zipfile import ZIP_DEFLATED, ZipFile
import base64
import json
import re

import numpy as np

from omnicad.sdk import EnVista, Plugin, Polilinea, Rotulo, llamar, error, fantasma, preguntar, geo

plugin = Plugin(2, sdk_minimo="1.62", descripcion="Organiza y repite piezas en placas de impresión 3D.")

# Ícono elegido por el usuario: opción 2 «placa ordenada».
# El SDK acepta el ícono como bytes PNG cuadrados (README del SDK).
ICONO_ORGANIZADOR = base64.b64decode(
    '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'
)

# Volumen nominal y zona común de impresión, en mm. Perfiles Bambu Studio 0,4 mm.
# Cada perfil: nombre, ancho, fondo, alto seguro, zona común X mínima/máxima, exclusiones.
ESQUINA = ((0, 0, 18, 28),)
PERFILES = {
    "a1_mini": ("Bambu Lab A1 mini", 180, 180, 180, 0, 180, ()),
    "a1": ("Bambu Lab A1", 256, 256, 256, 0, 256, ()),
    "a2l": ("Bambu Lab A2L", 330, 320, 325, 0, 330, ()),
    "p1p": ("Bambu Lab P1P", 256, 256, 250, 0, 256, ESQUINA),
    "p1s": ("Bambu Lab P1S", 256, 256, 250, 0, 256, ESQUINA),
    "p2s": ("Bambu Lab P2S", 256, 256, 256, 0, 256, ()),
    "p3c": ("Bambu Lab P3C", 256, 256, 260, 0, 256, ()),
    "x1": ("Bambu Lab X1", 256, 256, 250, 0, 256, ESQUINA),
    "x1c": ("Bambu Lab X1 Carbon", 256, 256, 250, 0, 256, ESQUINA),
    "x1e": ("Bambu Lab X1E", 256, 256, 250, 0, 256, ESQUINA),
    "x2d": ("Bambu Lab X2D", 256, 256, 256, 20.5, 256, ()),
    "h2s": ("Bambu Lab H2S", 340, 320, 340, 0, 340, ()),
    "h2d": ("Bambu Lab H2D", 350, 320, 320, 25, 325, ()),
    "h2d_pro": ("Bambu Lab H2D Pro", 350, 320, 320, 25, 325, ()),
    "h2c": ("Bambu Lab H2C", 330, 320, 320, 25, 325, ()),
    "h3c": ("Bambu Lab H3C", 330, 320, 325, 0, 330, ()),
}
LIMITE = 150
EPS = 1e-7
# mm: desvío de la malla con la que se mide un sólido, y holgura con la que se comprueba dónde quedó.
PRECISION = 0.05
TOLERANCIA = 0.12
CELDA = 1.0                        # mm de la grilla de siluetas (en placas de más de 400 mm crece)
ESPERA = 3.0                       # s: pasado esto no se prueban más formas de acomodar
TOPE_ESPECTROS = 256 * 2**20       # bytes de siluetas transformadas que se guardan: el resto se recalcula (B-2569)
NOMBRE_PLACAS = "Placa de impresión"
# OrcaSlicer pone las placas en grilla, separadas un quinto del tamaño de la placa.
PASO_PLACA = 1.2
# Con esta firma OrcaSlicer lee las placas del 3MF; sin ella solo importa la geometría.
APLICACION_3MF = "BambuStudio-02.08.01.55"
VERSION_ORCA = "2.5.2"


def perfil(valores):
    """Devuelve la placa nominal y la región segura para el modo elegido."""
    clave = valores["impresora"]
    if clave == "personalizada":
        ancho, fondo, alto = (float(valores[nombre]) for nombre in ("ancho", "fondo", "alto"))
        if not all(isfinite(x) and 10 <= x <= 2000 for x in (ancho, fondo, alto)):
            raise ValueError("Las medidas de la placa deben ser de 10 a 2000 mm.")
        return ancho, fondo, alto, 0, ancho, ()
    _, ancho, fondo, alto, xmin, xmax, exclusiones = PERFILES[clave]
    modo = valores.get("boquilla", "ambas")
    if clave in ("h2d", "h2d_pro", "h2c", "x2d"):
        if modo == "primera":
            xmin, xmax, alto = (0, 256, 260) if clave == "x2d" else (0, 325, 320)
        elif modo == "segunda":
            xmin, xmax, alto = (20.5, 256, 256) if clave == "x2d" else (25, ancho, 325)
    return ancho, fondo, alto, xmin, xmax, exclusiones


def _corto(pieza):
    """El nombre de la pieza, cortado para que el aviso entre en el renglón de la tarjeta."""
    nombre = pieza.get("nombre") or "Una pieza"
    return nombre if len(nombre) <= 16 else nombre[:15] + "…"


def cantidades(valores, ids):
    """Cantidad de cada pieza de `ids`: «cantidad», salvo las elegidas en «repetir», que van «veces»."""
    cantidad, veces = valores.get("cantidad", 1), valores.get("veces", 1)
    if not all(type(n) is int and 1 <= n <= LIMITE for n in (cantidad, veces)):
        raise ValueError("La cantidad debe estar entre 1 y 150.")
    repetir = set(valores.get("repetir") or ())
    salida = [veces if i in repetir else cantidad for i in ids]
    if sum(salida) > LIMITE:
        raise ValueError("Máximo 150 piezas por vez.")
    hechas = valores.get("_hechas") or {}           # copias cambiadas que se quedan: ya cuentan (B-2568)
    return [max(1, n - hechas.get(i, 0)) for i, n in zip(ids, salida, strict=True)]


def origen_placa(k, total, ancho, fondo):
    """Esquina de la placa `k` (desde 0) en la grilla de OrcaSlicer."""
    columnas = ceil(sqrt(total))
    return k % columnas * ancho * PASO_PLACA, -(k // columnas) * fondo * PASO_PLACA


def _giro_z(angulo):
    """Matriz para girar puntos en fila alrededor de Z."""
    c, s = cos(radians(angulo)), sin(radians(angulo))
    return np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])


def enderezar(puntos, util_x, util_y):
    """Ángulo sobre Z que deja la huella en el rectángulo más chico que entre en la placa."""
    from scipy.spatial import ConvexHull
    casco = puntos[ConvexHull(puntos).vertices]
    bordes = np.roll(casco, -1, axis=0) - casco
    alineados = np.round(-np.degrees(np.arctan2(bordes[:, 1], bordes[:, 0])) % 90, 6) % 90

    def medir(angulo):
        ancho, fondo = np.ptp(casco @ _giro_z(angulo)[:2, :2], axis=0)
        entra = (ancho <= util_x + EPS and fondo <= util_y + EPS) or (fondo <= util_x + EPS and ancho <= util_y + EPS)
        return not entra, round(float(ancho * fondo), 1), angulo != 0, angulo

    mejor = min(map(medir, {0.0, *alineados.tolist()}))
    if mejor[0]:  # más larga que la placa: probar en diagonal
        mejor = min(map(medir, range(90)))
    return float(mejor[3])


def _celdas(t, res):
    """Celdas (fila, columna) que toca algún triángulo 2D de `t` (N, 3, 2), ya corrido a coordenadas >= 0."""
    y0 = np.floor(t[:, :, 1].min(1) / res).astype(int)
    filas = np.floor(t[:, :, 1].max(1) / res).astype(int) - y0 + 1
    i = np.repeat(np.arange(len(t)), filas)                       # un renglón por (triángulo, fila)
    fila = y0[i] + np.arange(filas.sum()) - np.repeat(np.cumsum(filas) - filas, filas)
    a = t[i]
    d = t[i][:, [1, 2, 0]] - a                                    # las tres aristas
    with np.errstate(divide="ignore", invalid="ignore"):
        p0 = (fila[:, None] * res - a[..., 1]) / d[..., 1]
        p1 = ((fila[:, None] + 1) * res - a[..., 1]) / d[..., 1]
    plana = d[..., 1] == 0
    entra, sale = np.minimum(p0, p1), np.maximum(p0, p1)
    dentro = np.where(plana, (a[..., 1] >= fila[:, None] * res) & (a[..., 1] <= (fila[:, None] + 1) * res),
                      (sale >= 0) & (entra <= 1))
    xa = a[..., 0] + np.where(plana, 0.0, np.clip(entra, 0, 1)) * d[..., 0]
    xb = a[..., 0] + np.where(plana, 1.0, np.clip(sale, 0, 1)) * d[..., 0]
    izq = np.where(dentro, np.minimum(xa, xb), np.inf).min(1)
    der = np.where(dentro, np.maximum(xa, xb), -np.inf).max(1)
    hay = der >= izq
    fila, izq, der = fila[hay], (izq[hay] // res).astype(int), (der[hay] // res).astype(int)
    saltos = np.zeros((fila.max() + 1, der.max() + 2), np.int32)
    np.add.at(saltos, (fila, izq), 1)
    np.add.at(saltos, (fila, der + 1), -1)
    return saltos.cumsum(1)[:, :-1] > 0


def _siluetas(tri, res):
    """Función ángulo -> (celdas, ancho, fondo) de la planta girada. Se rasteriza fina una vez y después se giran
    sus celdas, así una malla de miles de triángulos cuesta lo mismo en cada ángulo."""
    fino = res / 2
    base = tri[..., :2] - tri[..., :2].reshape(-1, 2).min(0)
    filas, columnas = np.nonzero(_celdas(base, fino))
    esquinas = (np.array([[0, 0], [1, 0], [0, 1], [1, 1], [.5, .5]]) + np.stack([columnas, filas], 1)[:, None])
    esquinas = esquinas.reshape(-1, 2) * fino
    vertices = base.reshape(-1, 2)
    hechas = {}

    def en(angulo):
        if angulo not in hechas:
            giro = _giro_z(angulo)[:2, :2]
            v = vertices @ giro
            minimo, (ancho, fondo) = v.min(0), np.ptp(v, axis=0)
            ij = (np.clip(esquinas @ giro - minimo, 0, [ancho - 1e-6, fondo - 1e-6]) / res).astype(int)
            celdas = np.zeros((ij[:, 1].max() + 1, ij[:, 0].max() + 1), bool)
            celdas[ij[:, 1], ij[:, 0]] = True
            hechas[angulo] = celdas, float(ancho), float(fondo)
        return hechas[angulo]

    return en


def _ensanchar(celdas, r, hueco):
    """`celdas` con `r` de borde y ocupada toda celda a menos de `hueco` celdas, medido entre bordes: un cuadrado de
    3 × 3 y después la distancia al borde de eso. Dilatar con un disco de ese radio agotaba la memoria (B-2569)."""
    from scipy import ndimage
    tocan = ndimage.binary_dilation(np.pad(celdas, r), np.ones((3, 3), bool))
    return np.rint(ndimage.distance_transform_edt(~tocan) ** 2) < hueco ** 2 - 1e-9


def _colocar(siluetas, angulos, orden, regla, util, hueco, reservado, llenar, espectros, res, tapadas=0):
    """Una pasada: cada pieza de `orden` va a la primera placa donde entre, en el lugar y el giro que elige `regla`
    (0 abajo, 1 izquierda, 2 y 3 lo mismo por centro de peso). -> [(pieza, placa, fila, columna, ángulo)] o la pieza
    que no entra en ninguna placa."""
    from scipy import fft
    ancho, fondo = util
    W, H = int(ancho / res) + 1, int(fondo / res) + 1
    # Sin relleno para el desborde: solo se miran posiciones donde la pieza cabe entera.
    forma = fft.next_fast_len(H, True), fft.next_fast_len(W, True)
    r = int(ceil(hueco / res))
    placas, puestos, lleno = [], [], set()
    for i in orden:
        clave = i, angulos[i]
        if clave not in espectros:
            sirven = [a for a in angulos[i] if siluetas[i](a)[1] <= ancho + EPS and siluetas[i](a)[2] <= fondo + EPS]
            pila = np.zeros((len(sirven), *forma), np.float32)
            for k, a in enumerate(sirven):
                celdas = siluetas[i](a)[0]
                pila[k, :celdas.shape[0], :celdas.shape[1]] = celdas
            if sum(e.nbytes for _, e in espectros.values() if e is not None) > TOPE_ESPECTROS:
                espectros.clear()
            espectros[clave] = sirven, np.conj(fft.rfft2(pila)) if sirven else None
        sirven, espectro = espectros[clave]
        for p in range(len(placas) + 1 + tapadas) if sirven else ():     # `tapadas`: placas con algo encima que pueden no recibirla
            if p == len(placas):
                if llenar and p:
                    return puestos
                placas.append(reservado(W, H, p))
            if (i, p) in lleno:
                continue
            choque = fft.irfft2(fft.rfft2(placas[p].astype(np.float32), forma) * espectro, forma)
            mejor = None
            for k, a in enumerate(sirven):
                celdas, w, d = siluetas[i](a)
                libre = choque[k, :int((fondo - d) / res + EPS) + 1, :int((ancho - w) / res + EPS) + 1] < 0.5
                f, c = np.nonzero(libre)
                if not len(f):
                    continue
                if regla > 1:
                    cy, cx = (e.mean() for e in np.nonzero(celdas))
                else:
                    cy, cx = d / res, w / res
                nota = (c + cx) * 1e4 + f if regla % 2 else (f + cy) * 1e4 + c
                j = np.argmin(nota)
                if mejor is None or nota[j] < mejor[0]:
                    mejor = nota[j], a, int(f[j]), int(c[j])
            if mejor:
                _, a, f, c = mejor
                grande = _ensanchar(siluetas[i](a)[0], r, hueco / res) if r else siluetas[i](a)[0]
                alto_g, ancho_g = grande.shape
                placas[p][max(f - r, 0):f - r + alto_g, max(c - r, 0):c - r + ancho_g] |= \
                    grande[max(r - f, 0):H - f + r, max(r - c, 0):W - c + r]
                puestos.append((i, p, f, c, a))
                break
            lleno.add((i, p))                   # una placa donde no entró tampoco recibe otra igual
        else:
            if llenar:
                return puestos
            return i
    return puestos


def _cuadricula(silueta, angulo, util, hueco, placa, res):
    """Filas y columnas parejas en la primera placa, salteando los lugares ocupados. Como `_colocar`."""
    _, w, d = silueta
    puestos = []
    for f in range(int((util[1] + hueco + EPS) // (d + hueco))):
        for c in range(int((util[0] + hueco + EPS) // (w + hueco))):
            x, y = c * (w + hueco), f * (d + hueco)
            if not placa[int(y / res):ceil((y + d) / res), int(x / res):ceil((x + w) / res)].any():
                puestos.append((0, 0, y / res, x / res, angulo))
                if len(puestos) == LIMITE:
                    return puestos
    return puestos


def _tri_caja(caja):
    """Los dos triángulos de la planta de una caja (una pieza de la que solo se sabe la caja)."""
    (x, y, z), (xx, yy, zz) = caja.get("min", ()), caja.get("max", ())
    return np.array([[[x, y, z], [xx, y, z], [xx, yy, zz]], [[x, y, z], [xx, yy, zz], [x, yy, zz]]], float)


def _limites(tri, angulo):
    """(mínimo, máximo) de la pieza girada sobre Z."""
    girados = tri.reshape(-1, 3) @ _giro_z(angulo)
    return girados.min(axis=0), girados.max(axis=0)


def organizar(piezas, valores, ocupadas=None):
    """Motor determinista: compara las siluetas reales (no las cajas), prueba varias formas de acomodar con las
    piezas enderezadas, giradas de a 90° y con giro libre, y se queda con la que usa menos placas.
    `ocupadas`: {placa: [(x, y, ancho, fondo)]} lo que ya hay sobre esa placa y no se puede pisar."""
    ancho, fondo, alto, xmin, xmax, exclusiones = perfil(valores)
    separacion = float(valores.get("separacion", 2))
    margen = float(valores.get("margen", 2))
    if not all(isfinite(x) and 0 <= x <= 50 for x in (separacion, margen)) or xmax - xmin <= 2 * margen or fondo <= 2 * margen:
        raise ValueError("Revisá la separación y el margen de la placa.")
    if not piezas:
        raise ValueError("Elegí al menos una pieza sólida o malla.")
    llenar = valores.get("modo") == "llenar"
    if llenar and len(piezas) != 1:
        raise ValueError("Para llenar, tocá 1 pieza en el dibujo.")

    x0, y0 = xmin + margen, margen
    util = xmax - xmin - 2 * margen, fondo - 2 * margen
    girar = valores.get("girar", True)
    res = max(CELDA, max(util) / 400)      # en placas enormes, celdas más grandes: la memoria no crece
    triangulos, siluetas, rectos, altos = [], [], [], []
    for pieza in piezas:
        tri = pieza["tri"] if "tri" in pieza else _tri_caja(pieza.get("bounding_box") or {})
        if tri.size < 18 or not np.isfinite(tri).all():
            raise ValueError("Hay una pieza sin medidas válidas.")
        minimo, maximo = _limites(tri, 0)
        medida = maximo - minimo
        if min(medida) <= 0:
            raise ValueError(f"«{_corto(pieza)}» es plana: no se puede imprimir.")
        if medida[2] > alto + EPS:
            raise ValueError(f"«{_corto(pieza)}» es muy alta: el tope es {alto:g} mm.")
        triangulos.append(tri)
        altos.append(float(medida[2]))
        rectos.append(enderezar(tri[..., :2].reshape(-1, 2), *util) if girar else 0.0)
        siluetas.append(_siluetas(tri, res))

    pedidas = [LIMITE] if llenar else cantidades(valores, [p.get("id", n) for n, p in enumerate(piezas)])
    indices = [i for i, cantidad in enumerate(pedidas) for _ in range(cantidad)]
    areas = [float(siluetas[i](0.0)[0].sum()) for i in range(len(piezas))]
    minimo_placas = ceil(sum(areas[i] for i in indices) * res ** 2 / (util[0] * util[1]))

    def reservado(W, H, p):
        placa = np.zeros((H, W), bool)
        for x, y, w, d in (*exclusiones, *(ocupadas or {}).get(p, ())):
            a = [int((v - o) / res) for v, o in ((x - separacion, x0), (y - separacion, y0))]
            b = [ceil((v - o) / res) for v, o in ((x + w + separacion, x0), (y + d + separacion, y0))]
            placa[max(a[1], 0):max(b[1], 0), max(a[0], 0):max(b[0], 0)] = True
        return placa

    def giros(pasos):
        return [tuple(dict.fromkeys(round((r + g) % 360, 3) for g in pasos)) if girar else (0.0,) for r in rectos]

    cuartos = giros((0, 90, 180, 270))
    formas = [(cuartos, r) for r in range(4)]
    if girar:
        formas += [(giros((90, 270)), 0), (giros((90, 270)), 2), (giros((0, 180)), 1)]
        if not llenar and len(indices) <= 40:          # con muchas piezas el giro libre tarda demasiado
            formas += [(giros(range(0, 360, 10)), 2), (giros(range(0, 360, 10)), 0)]
    por_area = sorted(indices, key=lambda i: -areas[i])
    mejor, mejor_nota, sin_lugar, empezo = None, None, None, monotonic()
    espectros = {}
    for angulos, regla in formas:
        puestos = _colocar(siluetas, angulos, por_area, regla, util, separacion, reservado, llenar, espectros, res, len(ocupadas or ()))
        if isinstance(puestos, int):
            sin_lugar = puestos
            continue
        total = max((p[1] for p in puestos), default=0) + 1
        nota = (-len(puestos), 0) if llenar else (total, sum(p[1] == total - 1 for p in puestos))
        if mejor_nota is None or nota < mejor_nota:
            mejor, mejor_nota = puestos, nota
        if (not llenar and total <= minimo_placas) or (mejor and monotonic() - empezo > ESPERA):
            break

    if llenar:      # P-692: encastrando de abajo hacia arriba las piezas redondas dejan lugar; en cuadrícula a veces entran más
        for a in cuartos[0][:2]:
            cuadricula = _cuadricula(siluetas[0](a), a, util, separacion, reservado(int(util[0] / res) + 1, int(util[1] / res) + 1, 0), res)
            if len(cuadricula) > len(mejor or ()):
                mejor = cuadricula

    if mejor is None:
        raise ValueError(f"«{_corto(piezas[sin_lugar])}» no entra: placa de {ancho:g} × {fondo:g}.")
    if not mejor:
        raise ValueError("No entra ninguna pieza en la placa.")
    plan = []
    for i, p, f, c, a in mejor:
        _, w, d = siluetas[i](a)
        plan.append({"i": i, "placa": p, "x": x0 + c * res, "y": y0 + f * res, "w": w, "d": d, "h": altos[i], "ang": a})
    validar(plan, valores)
    return plan


def organizar_libre(piezas, valores, fijas):
    """`organizar` contando como ocupado lo que no se eligió y está sobre las placas. `fijas`: [(x0, y0, x1, y1)] de
    esos cuerpos en el mundo. Las placas se reparten en una grilla que depende de cuántas sean: si al esquivar cambia
    el total, se repite con el nuevo (hasta 4 veces)."""
    plan = organizar(piezas, valores)
    if not fijas:
        return plan
    ancho, fondo = perfil(valores)[:2]
    total = max(p["placa"] for p in plan) + 1
    for _ in range(4):
        ocupadas = {}
        for k in range(total):
            ox, oy = origen_placa(k, total, ancho, fondo)
            for x0, y0, x1, y1 in fijas:
                if x1 > ox and x0 < ox + ancho and y1 > oy and y0 < oy + fondo:
                    ocupadas.setdefault(k, []).append((x0 - ox, y0 - oy, x1 - x0, y1 - y0))
        if not ocupadas:
            return plan
        plan = organizar(piezas, valores, ocupadas)
        nuevo = max(p["placa"] for p in plan) + 1
        if nuevo == total:
            return plan
        total = nuevo
    raise ValueError("Hay piezas sin elegir sobre las placas y no queda lugar. Movelas o elegí todas.")


def validar(puestos, valores, tol=1e-5):
    """Verifica que cada pieza quede dentro de la zona de impresión. Que no se pisen lo garantizan las siluetas."""
    ancho, fondo, alto, xmin, xmax, _ = perfil(valores)
    margen = float(valores.get("margen", 2))
    for puesto in puestos:
        x, y, w, d, h = (puesto[k] for k in ("x", "y", "w", "d", "h"))
        if not all(isfinite(z) for z in (x, y, w, d, h)) or min(w, d, h) <= 0:
            raise ValueError("La geometría colocada tiene medidas inválidas.")
        if x < xmin + margen - tol or y < margen - tol or x + w > xmax - margen + tol or y + d > fondo - margen + tol \
                or h > alto + tol:
            raise ValueError("Una pieza quedó fuera de la zona de impresión.")


def _pieza(sesion, datos):
    """Los triángulos de un cuerpo. `datos`: su ficha de la escena."""
    forma = None
    if datos["type"] == "mesh":
        try:
            forma = sesion.cuerpo(datos["id"]).forma
            tri = _medidas_malla(forma)[1]
        except Exception:  # noqa: BLE001 - un OmniCAD anterior no manda las mallas al plugin: va su caja
            tri = _tri_caja(datos["bounding_box"])
        return {"id": datos["id"], "nombre": datos["name"], "tri": tri}
    return _solido(datos["id"], datos["name"], sesion.cuerpo(datos["id"]).forma)


def _medidas_malla(forma):
    """(volumen con signo, como el de la escena; triángulos) de una malla. Cada lectura cruza de proceso: una sola."""
    vertices, caras = forma.vertices, forma.caras
    t = vertices[caras] - vertices.mean(axis=0)
    volumen = float(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() / 6.0)
    return volumen, np.asarray(vertices[caras], float)


def _solido(cuerpo_id, nombre, forma):
    tri = np.asarray(fantasma(forma, PRECISION).triangulos, float).reshape(-1, 3, 3)
    if not len(tri):
        raise ValueError("Hay una pieza sin medidas válidas.")
    return {"id": cuerpo_id, "nombre": nombre, "tri": tri}


def proyecto_orca(valores):
    """El `project_settings.config`: sin el tamaño de la cama, OrcaSlicer asume 200 × 200 y desarma las placas."""
    ancho, fondo = perfil(valores)[:2]
    clave = valores["impresora"]
    ajustes = {"from": "project", "name": "project_settings", "version": f"{VERSION_ORCA}.0",
               "printable_area": ["0x0", f"{ancho:g}x0", f"{ancho:g}x{fondo:g}", f"0x{fondo:g}"],
               "printable_height": f"{perfil(valores)[2]:g}"}      # el mismo tope con el que se acomodó (la boquilla lo cambia)
    if clave != "personalizada":
        ajustes["printer_model"] = PERFILES[clave][0]
        ajustes["printer_settings_id"] = f"{PERFILES[clave][0]} 0.4 nozzle"
    return json.dumps(ajustes, indent=4).encode("utf-8")


def marcar_placas(ruta, placas, ajustes):
    """Agrega al 3MF de OmniCAD las placas de OrcaSlicer. `placas`: la placa (desde 0) de cada objeto, en orden."""
    with ZipFile(ruta) as z:
        partes = {nombre: z.read(nombre) for nombre in z.namelist()}
    modelo = partes["3D/3dmodel.model"].decode("utf-8")
    objetos = re.findall(r'<object id="(\d+)" type="model"(?: name=("[^"]*"|\x27[^\x27]*\x27))?', modelo)
    firma = '<metadata name="Application">OmniCAD</metadata>'
    if len(objetos) != len(placas) or firma not in modelo:
        raise ValueError("No se pudieron marcar las placas en el 3MF.")
    partes["3D/3dmodel.model"] = modelo.replace(firma, f'<metadata name="Application">{APLICACION_3MF}</metadata>\n'
                                                f'<metadata name="OrcaSlicer">{VERSION_ORCA}</metadata>\n'
                                                '<metadata name="BambuStudio:3mfVersion">1</metadata>').encode("utf-8")
    config = ['<?xml version="1.0" encoding="UTF-8"?>', "<config>"]
    for oid, nombre in objetos:
        texto = unescape(nombre[1:-1], {"&quot;": '"', "&apos;": "'"}) if nombre else f"Pieza {oid}"
        config.append(f'<object id="{oid}"><metadata key="name" value={quoteattr(texto)}/>'
                      '<metadata key="extruder" value="1"/></object>')
    for k in range(max(placas) + 1):
        config.append(f'<plate><metadata key="plater_id" value="{k + 1}"/><metadata key="locked" value="false"/>')
        config += [f'<model_instance><metadata key="object_id" value="{oid}"/><metadata key="instance_id" value="0"/>'
                   f'<metadata key="identify_id" value="{100 + int(oid)}"/></model_instance>'
                   for (oid, _), placa in zip(objetos, placas, strict=True) if placa == k]
        config.append("</plate>")
    partes["Metadata/project_settings.config"] = ajustes
    partes["Metadata/model_settings.config"] = "\n".join([*config, "</config>"]).encode("utf-8")
    with ZipFile(ruta, "w", ZIP_DEFLATED) as z:
        for nombre, datos in partes.items():
            z.writestr(nombre, datos)


OPCIONES_IMPRESORA = {clave: f"{perfil[0]} · {perfil[1]} × {perfil[2]}" for clave, perfil in PERFILES.items()}
OPCIONES_IMPRESORA["personalizada"] = "Otra (medida propia)"
MARCA_COPIA = re.compile(r"(.+) · copia \d+")


def _mismo_volumen(a, b):
    return abs(a - b) <= max(1e-3, 1e-4 * abs(b))


def _intacta(ficha, entrada, original):
    """True si la copia se puede rehacer sin perder trabajo: sigue como la dejó este plugin (misma caja y volumen), o
    cambió de volumen y quedó igual que su original (cambió con él: B-2568). Si la persona la movió, la deformó o le
    hizo algo encima, ya es suya. Una entrada de 0.5.1 a 0.5.4 (solo el id del original) no guardó medidas: vale."""
    if not isinstance(entrada, dict):
        return True
    volumen, antes = ficha.get("volume"), entrada.get("v")
    if volumen is not None and antes is not None and not _mismo_volumen(volumen, antes):
        return original.get("volume") is not None and _mismo_volumen(volumen, original["volume"])
    caja = ficha.get("bounding_box") or {}
    actual = [*caja.get("min", ()), *caja.get("max", ())]
    return not entrada.get("b") or (len(actual) == 6 and all(abs(a - b) <= 0.05 for a, b in zip(actual, entrada["b"], strict=True)))


def _original(entrada):
    return entrada["o"] if isinstance(entrada, dict) else entrada


def _anotadas(cuerpos, registro):
    """{id: lo anotado} de las copias que todavía existen junto a su original y siguen llamándose «X · copia N»."""
    por_id = {c["id"]: c for c in cuerpos}
    return {c: e for c, e in (registro or {}).items()
            if c in por_id and _original(e) in por_id and MARCA_COPIA.fullmatch(por_id[c]["name"])}


def copias_vigentes(cuerpos, registro):
    """{id de copia: lo anotado de ella} de las que se pueden rehacer."""
    por_id = {c["id"]: c for c in cuerpos}
    return {c: e for c, e in _anotadas(cuerpos, registro).items() if _intacta(por_id[c], e, por_id[_original(e)])}


def copias_cambiadas(cuerpos, registro):
    """{id de copia: id de su original} de las copias de este plugin que la persona cambió: no se mueven, no se borran
    ni se copian, y cuentan como una de las pedidas."""
    vigentes = copias_vigentes(cuerpos, registro)
    return {c: _original(e) for c, e in _anotadas(cuerpos, registro).items() if c not in vigentes}


def copias_anteriores(cuerpos, registro=None):
    """{id de copia: id de su original} entre las fichas `cuerpos` (id, name, type y, si vino, volume y bounding_box).
    Con `registro` (lo que este plugin anotó en el archivo: {id de copia: id de su original, o su ficha con medidas}) es
    copia de este plugin solo lo que está anotado, todavía existe junto a su original, sigue llamándose «X · copia N» y
    sigue como se dejó: así, correrlo de nuevo reacomoda en vez de duplicar, y una pieza que la persona copió, renombró,
    movió o modificó a mano nunca se borra.
    Sin `registro` (un archivo donde el plugin nunca anotó nada, o uno acomodado con 0.5.0 o antes) no se reconoce
    ninguna: no se borra NADA que la persona pueda haber hecho. Quedan las copias viejas, que se sacan a mano."""
    if registro is None:
        return {}
    return {c: _original(e) for c, e in copias_vigentes(cuerpos, registro).items()}


def copias_anotadas(sesion):
    """Lo que este plugin anotó en el archivo como sus copias ({id de copia: id de su original}); None si nunca anotó
    nada."""
    anotado = plugin.datos(sesion).get("copias")
    return dict(anotado) if isinstance(anotado, dict) else None


def al_original(cuerpos, valores, registro=None):
    """Los valores con cada copia de «Piezas que van más veces» cambiada por su original, y cuántas copias cambiadas
    tiene cada original (`_hechas`: se descuentan de lo pedido)."""
    cambiadas = copias_cambiadas(cuerpos, registro)
    duenos = {**cambiadas, **copias_anteriores(cuerpos, registro)}
    return {**valores, "repetir": [duenos.get(i, i) for i in valores.get("repetir") or ()],
            "_hechas": dict(Counter(cambiadas.values()))}


def piezas_elegidas(cuerpos, elegidas, registro=None):
    """(ids a acomodar, ids de copias viejas a rehacer). Sin elección van todos los sólidos y mallas originales."""
    viejas = copias_anteriores(cuerpos, registro)
    duenos = {**copias_cambiadas(cuerpos, registro), **viejas}
    pedidas = elegidas or [c["id"] for c in cuerpos if c["type"] in ("solid", "mesh")]
    ids = list(dict.fromkeys(duenos.get(i, i) for i in pedidas))
    rehacer = [c for c, original in viejas.items() if original in ids]
    return [i for i in ids if i not in rehacer], rehacer


_HUELLAS = {}              # (id, caja) → pieza ya medida: la tarjeta recalcula el resumen con cada cambio
_PLANES = {}               # lo elegido → plan: aceptar usa el mismo que ya mostró la tarjeta
_PLACAS = [1]              # cuántas placas dibuja la vista (tiene 0,25 s: no puede acomodar)
_PUESTOS = [[]]            # dónde va cada pieza, para dibujarlo en la vista
_ANOTADO = [None]          # lo anotado en el archivo (copias_anotadas): lo mantienen los eventos, porque la tarjeta no puede leerlo


def _plan(piezas, valores, fijas=()):
    claves = ("impresora", "ancho", "fondo", "alto", "boquilla", "separacion", "margen", "girar", "modo", "cantidad",
              "repetir", "veces", "_hechas")
    clave = repr(([valores.get(k) for k in claves],
                  [(p["id"], hash(p["tri"].round(3).tobytes())) for p in piezas], [tuple(round(v, 3) for v in f) for f in fijas]))
    if clave not in _PLANES:
        if len(_PLANES) > 8:
            _PLANES.clear()
        _PLANES[clave] = organizar_libre(piezas, valores, fijas)
    _PLACAS[0] = max(p["placa"] for p in _PLANES[clave]) + 1
    _PUESTOS[0] = _PLANES[clave]
    return _PLANES[clave]


def vista(valores, estado):
    """El contorno de cada placa, en línea cortada, y adentro el lugar de cada pieza (P-701)."""
    ancho, fondo = perfil(valores)[:2]
    _PLACAS[0] = 1                   # sin plan (aviso, sin piezas) se dibuja una sola placa, no las de la vez anterior
    _PUESTOS[0] = []
    try:
        _contar(valores, estado)     # con plan deja `_PLACAS` al día (queda en caché: el Resultado ya no recalcula)
    except Exception:  # noqa: BLE001 - p. ej. un OmniCAD anterior que no manda las mallas
        pass
    dibujos = []
    for k in range(_PLACAS[0]):
        x, y = origen_placa(k, _PLACAS[0], ancho, fondo)
        esquinas = [(x, y, 0), (x + ancho, y, 0), (x + ancho, y + fondo, 0), (x, y + fondo, 0)]
        dibujos += [Polilinea(esquinas, cerrada=True, discontinua=True), Rotulo((x, y + fondo, 0), f"Placa {k + 1}")]
    for puesto in _PUESTOS[0]:
        ox, oy = origen_placa(puesto["placa"], _PLACAS[0], ancho, fondo)
        x, y, w, d = ox + puesto["x"], oy + puesto["y"], puesto["w"], puesto["d"]
        dibujos.append(Polilinea([(x, y, 0), (x + w, y, 0), (x + w, y + d, 0), (x, y + d, 0)], cerrada=True))
    return dibujos


def _huella(cuerpo_id, cuerpo):
    """La pieza de un sólido de la tarjeta, medida igual que al aceptar (así el resumen no promete otra cosa)."""
    minimo, maximo = geo.caja_envolvente(cuerpo.forma)
    clave = (cuerpo_id, *(round(x, 4) for x in (*minimo, *maximo)))
    if clave not in _HUELLAS:
        _HUELLAS[clave] = _solido(cuerpo_id, cuerpo.nombre, cuerpo.forma)
    return _HUELLAS[clave]


def resumen(valores, estado):
    """El renglón «Resultado» de la tarjeta, siempre en palabras simples."""
    try:
        return _contar(valores, estado)
    except Exception:  # noqa: BLE001 - p. ej. un OmniCAD anterior, que no manda las mallas al plugin
        return "Se ve al aceptar."


def _contar(valores, estado):
    """El renglón «Resultado»: cuántas piezas y placas salen con lo elegido. No cambia nada."""
    cuerpos = estado.cuerpos                # una sola lectura: cada una trae todos los cuerpos al proceso del plugin
    fichas = [{"id": i, "name": c.nombre, "type": {"solido": "solid", "malla": "mesh"}.get(c.tipo, c.tipo)}
              for i, c in cuerpos.items()]
    mallas = {}
    for ficha in fichas:
        if ficha["type"] == "solid":
            ficha["volume"] = geo.volumen(cuerpos[ficha["id"]].forma)
        elif ficha["type"] == "mesh":
            ficha["volume"], mallas[ficha["id"]] = _medidas_malla(cuerpos[ficha["id"]].forma)
    registro = _ANOTADO[0]
    for ficha in fichas:                    # las copias anotadas se reconocen por su caja y volumen, como al aceptar
        if registro and ficha["id"] in registro:
            if ficha["id"] in mallas:
                puntos = mallas[ficha["id"]].reshape(-1, 3)
                minimo, maximo = puntos.min(axis=0), puntos.max(axis=0)
            else:
                minimo, maximo = geo.caja_envolvente(cuerpos[ficha["id"]].forma)
            ficha["bounding_box"] = {"min": [float(v) for v in minimo], "max": [float(v) for v in maximo]}
    ids, viejas = piezas_elegidas(fichas, valores.get("cuerpos"), registro)
    if not ids:
        return "No hay piezas: dibujá o importá una."
    try:
        piezas = [{"id": i, "nombre": cuerpos[i].nombre, "tri": mallas[i]} if i in mallas else _huella(i, cuerpos[i])
                  for i in ids]
        fijas = []
        for i in cuerpos:                   # lo que no se eligió ocupa su lugar sobre las placas
            if i not in ids and i not in viejas:
                try:
                    minimo, maximo = geo.caja_envolvente(cuerpos[i].forma)
                    fijas.append((minimo[0], minimo[1], maximo[0], maximo[1]))
                except Exception:  # noqa: BLE001 - algo sin caja (no es una pieza): no estorba
                    pass
        plan = _plan(piezas, al_original(fichas, valores, registro), fijas)
    except (ValueError, KeyError) as e:
        return f"⚠ {str(e).splitlines()[0]}"
    placas = max(puesto["placa"] for puesto in plan) + 1
    total = len(plan) + sum(o in ids for o in copias_cambiadas(fichas, registro).values())
    return (f"{total} {'pieza' if total == 1 else 'piezas'} en {placas} {'placa' if placas == 1 else 'placas'}")


@plugin.evento("documento_abierto")
@plugin.evento("tarjeta_abierta")
@plugin.evento("cambio_deshecho")
@plugin.evento("cambio_rehecho")
def al_cambiar_lo_anotado(doc, detalle):
    """Ctrl+Z, abrir un archivo o la tarjeta: se relee lo anotado, que el «Resultado» no puede leer solo."""
    _ANOTADO[0] = copias_anotadas(doc)


def dibujar_placas(sesion, total, ancho, fondo):
    """Un boceto con el área de cada placa en líneas de construcción; reemplaza al de la vez anterior."""
    viejos = [b["id"] for b in llamar(sesion, "get_scene_info", {})["sketches"] if b["name"] == NOMBRE_PLACAS]
    if viejos:
        llamar(sesion, "delete_feature", {"feature": viejos})
    boceto = llamar(sesion, "create_sketch", {"plane": "XY", "name": NOMBRE_PLACAS})["sketch"]["id"]
    for k in range(total):
        x, y = origen_placa(k, total, ancho, fondo)
        llamar(sesion, "draw_rectangle", {"sketch": boceto, "x1": x, "y1": y, "x2": x + ancho, "y2": y + fondo,
                                          "construction": True})


CAMPOS = [
    ("impresora", "Mi impresora", "opciones", {"opciones": OPCIONES_IMPRESORA, "ayuda": "Elegí el modelo de tu impresora 3D."}),
    ("modo", "¿Qué hago?", "opciones", {"opciones": {"cantidad": "Acomodar mis piezas", "llenar": "Llenar la placa con una pieza"}}),
    ("cantidad", "Copias de cada una", "entero", {"minimo": 1, "maximo": LIMITE, "visible_si": {"modo": "cantidad"}, "ayuda": "Cuántas querés imprimir de cada pieza. 1 es solo la que ya tenés."}),
    ("cuerpos", "Piezas", "cuerpos", {"opcional": True, "ayuda": "Tocá las piezas en el dibujo. Acomodar: si no tocás ninguna, van todas. Llenar: la pieza con la que se llena."}),
    ("archivo", "Guardar para imprimir", "archivo", {"modo": "guardar", "filtro": "Impresión 3D (*.3mf)", "opcional": True, "ayuda": "El archivo 3MF se abre en OrcaSlicer. Sin archivo, solo acomoda las piezas."}),
    ("resumen", "Resultado", "calculado", {"calcular": resumen, "ayuda": "Lo que va a salir al aceptar."}),
    ("repetir", "Piezas que van más veces", "cuerpos", {"grupo": "Algunas, más veces", "opcional": True, "visible_si": {"modo": "cantidad"}, "ayuda": "Tocá en el dibujo las piezas que necesitás repetir."}),
    ("veces", "Cuántas de cada una de esas", "entero", {"grupo": "Algunas, más veces", "minimo": 1, "maximo": LIMITE, "visible_si": {"modo": "cantidad"}, "visor": (EnVista("repetir"),), "ayuda": "Las demás usan «Copias de cada una»."}),
    ("girar", "Girar para que entren", "casilla", {"grupo": "Espacio", "ayuda": "Gira cada pieza sobre la placa para meter más; no cambia la cara de apoyo."}),
    ("separacion", "Entre piezas (mm)", "deslizador", {"grupo": "Espacio", "minimo": 0, "maximo": 50, "decimales": 1, "ayuda": "Hueco entre piezas. Subilo si imprimís con borde de adhesión."}),
    ("margen", "Desde el borde (mm)", "deslizador", {"grupo": "Espacio", "minimo": 0, "maximo": 50, "decimales": 1, "ayuda": "Zona libre alrededor de la placa."}),
    ("boquilla", "Boquilla", "opciones", {"grupo": "Impresora", "opciones": {"ambas": "Las dos (zona común)", "primera": "Solo la primera", "segunda": "Solo la segunda"}, "visible_si": {"impresora": ["h2d", "h2d_pro", "h2c", "x2d"]}}),
    ("ancho", "Ancho de placa (mm)", "entero", {"grupo": "Impresora", "minimo": 10, "maximo": 2000, "visible_si": {"impresora": "personalizada"}}),
    ("fondo", "Fondo de placa (mm)", "entero", {"grupo": "Impresora", "minimo": 10, "maximo": 2000, "visible_si": {"impresora": "personalizada"}}),
    ("alto", "Altura máxima (mm)", "entero", {"grupo": "Impresora", "minimo": 10, "maximo": 2000, "visible_si": {"impresora": "personalizada"}}),
]
VALORES = {
    "impresora": "a1",
    "cuerpos": [],
    "modo": "cantidad",
    "cantidad": 1,
    "archivo": "",
    "separacion": 2.0,
    "margen": 2.0,
    "girar": True,
    "repetir": [],
    "veces": 2,
    "boquilla": "ambas",
    "ancho": 256,
    "fondo": 256,
    "alto": 256,
}


@plugin.accion(
    "organizar",
    "Acomodar para imprimir",
    CAMPOS,
    icono=ICONO_ORGANIZADOR,
    ayuda="Elegí tu impresora y aceptá: las piezas se acomodan en las placas que hagan falta.",
    valores=VALORES,
    vista=vista,
    contexto=(),
)
def aplicar(sesion, valores):
    """Organiza en un paso de deshacer y usa el exportador 3MF de OmniCAD."""
    escena = llamar(sesion, "get_scene_info", {})
    por_id = {pieza["id"]: pieza for pieza in escena["bodies"]}
    registro = copias_anotadas(sesion)
    ids, viejas = piezas_elegidas(escena["bodies"], valores.get("cuerpos"), registro)
    try:
        if any(por_id[i]["type"] not in ("solid", "mesh") for i in ids):
            raise ValueError("Elegí solo sólidos o mallas.")
        piezas = [_pieza(sesion, por_id[i]) for i in ids]
        fijas = [(b["bounding_box"]["min"][0], b["bounding_box"]["min"][1], b["bounding_box"]["max"][0], b["bounding_box"]["max"][1])
                 for b in escena["bodies"] if b["id"] not in ids and b["id"] not in viejas and b.get("bounding_box")]
        plan = _plan(piezas, al_original(escena["bodies"], valores, registro), fijas)
        ruta = valores.get("archivo", "")
        if ruta and Path(ruta).suffix.lower() != ".3mf":
            raise ValueError("El archivo debe terminar en .3mf.")
        ajustes = proyecto_orca(valores) if ruta else None
    except (ValueError, KeyError) as e:
        raise error("INVALID_ARGUMENTS", str(e).splitlines()[0]) from None
    except MemoryError:
        raise error("INVALID_ARGUMENTS", "No alcanza la memoria: probá con menos piezas a la vez.") from None

    sobrescribir = False
    if ruta:
        try:
            destino = Path(ruta)
            if destino.is_file():
                if destino.stat().st_size > 0 and preguntar(sesion, "El archivo ya existe. ¿Reemplazarlo?", ["Sí", "No"], defecto="No") != "Sí":
                    raise error("INVALID_ARGUMENTS", "Se canceló el reemplazo del archivo.")
                sobrescribir = True
        except OSError:
            pass

    if viejas:                      # las copias de la vez anterior se rehacen
        llamar(sesion, "remove_bodies", {"bodies": viejas})
    ancho_placa, fondo_placa = perfil(valores)[:2]
    total = max(puesto["placa"] for puesto in plan) + 1
    salidas = []
    nuevas = {}                     # las copias de esta vez → su original: lo único que la próxima vez se rehace
    usados = {b["name"] for b in escena["bodies"] if b["id"] not in viejas}
    for indice, pieza in enumerate(piezas):
        base = pieza["nombre"]
        while marca := MARCA_COPIA.fullmatch(base):       # nunca «copia de copia»
            base = marca[1]
        numero = 0
        ubicaciones = [puesto for puesto in plan if puesto["i"] == indice]
        for j, puesto in enumerate(ubicaciones[1:] + ubicaciones[:1]):
            copiar = j < len(ubicaciones) - 1
            minimo, maximo = _limites(pieza["tri"], puesto["ang"])
            ox, oy = origen_placa(puesto["placa"], total, ancho_placa, fondo_placa)
            rotacion = puesto["ang"]
            traslado = [float(ox + puesto["x"] - minimo[0]), float(oy + puesto["y"] - minimo[1]), float(-minimo[2])]
            if not copiar and not rotacion and max(map(abs, traslado)) < EPS:
                cuerpo_id = pieza["id"]
            else:
                resultado = llamar(sesion, "move_body", {"body": [pieza["id"]], "translate": traslado, "rotate": [0, 0, rotacion], "pivot": "origin", "copy": copiar})
                if copiar:
                    creados = resultado["bodies_created"]
                    if len(creados) != 1:
                        raise error("INVALID_ARGUMENTS", "No se pudo crear una copia individual.")
                    cuerpo_id = creados[0]["id"]
                    numero += 1
                    while f"{base} · copia {numero}" in usados:
                        numero += 1
                    llamar(sesion, "rename", {"target": cuerpo_id, "new_name": f"{base} · copia {numero}"})
                    nuevas[cuerpo_id] = pieza["id"]
                else:
                    cuerpo_id = pieza["id"]
            salidas.append((cuerpo_id, puesto))

    reales = {pieza["id"]: pieza for pieza in llamar(sesion, "get_scene_info", {})["bodies"]}
    try:
        comprobadas = []
        for cuerpo_id, puesto in salidas:
            caja = reales[cuerpo_id]["bounding_box"]
            minimo, maximo = caja["min"], caja["max"]
            ox, oy = origen_placa(puesto["placa"], total, ancho_placa, fondo_placa)
            x, y = minimo[0] - ox, minimo[1] - oy
            if abs(minimo[2]) > TOLERANCIA or abs(x - puesto["x"]) > TOLERANCIA or abs(y - puesto["y"]) > TOLERANCIA:
                raise ValueError("La pieza no quedó donde se esperaba.")
            ancho, fondo, alto = [maximo[k] - minimo[k] for k in range(3)]
            if max(abs(ancho - puesto["w"]), abs(fondo - puesto["d"]), abs(alto - puesto["h"])) > TOLERANCIA:
                raise ValueError("La copia cambió de tamaño inesperadamente.")
            comprobadas.append({"placa": puesto["placa"], "x": x, "y": y, "w": ancho, "d": fondo, "h": alto})
        validar(comprobadas, valores, tol=TOLERANCIA)
    except (ValueError, KeyError, TypeError) as e:
        raise error("INVALID_ARGUMENTS", str(e).splitlines()[0]) from None

    # lo anotado lleva la caja y el volumen con que quedó cada copia: si la persona la toca, ya no es de este plugin
    nuevas = {c: {"o": o, "b": [round(v, 4) for v in (*reales[c]["bounding_box"]["min"], *reales[c]["bounding_box"]["max"])],
                  "v": reales[c].get("volume")} for c, o in nuevas.items()}
    otras = {c: e for c, e in _anotadas(escena["bodies"], registro).items() if c not in viejas}
    cambiadas = [por_id[c]["name"] for c, o in copias_cambiadas(escena["bodies"], registro).items() if o in ids]
    plugin.guardar_datos(sesion, {"v": 1, "copias": {**otras, **nuevas}})
    _ANOTADO[0] = {**otras, **nuevas}
    dibujar_placas(sesion, total, ancho_placa, fondo_placa)
    ordenados = [cuerpo_id for cuerpo_id, _ in salidas]
    resultado = {"pieces": len(ordenados) + len(cambiadas), "plates": total, "bodies": ordenados, "fill_limit_reached": valores.get("modo") == "llenar" and len(plan) == LIMITE}
    if ruta:
        exportado = llamar(sesion, "export_mesh", {"path": ruta, "bodies": ordenados, "format": "3mf", "units": "mm", "structure": "un_archivo", "overwrite": sobrescribir, "create_folders": False})
        resultado["file"] = exportado["paths"][0]
        try:
            marcar_placas(resultado["file"], [puesto["placa"] for _, puesto in salidas], ajustes)
        except (OSError, ValueError, KeyError) as e:
            raise error("INVALID_ARGUMENTS", f"No se pudieron guardar las placas en el 3MF: {e}") from None
    # Los avisos van al final: en la tarjeta, cada `llamar` empieza la lista de nuevo y lo dicho antes se pierde.
    if cambiadas:
        cuales = f"«{cambiadas[0]}»" + (f" y {len(cambiadas) - 1} más" if len(cambiadas) > 1 else "")
        sesion.avisar(f"No toqué {cuales} porque cambió: queda donde está" + (" y no va en el 3MF." if ruta else "."))
    if valores.get("modo") == "llenar":      # P-692: por qué no entran más
        if len(plan) == LIMITE:
            sesion.avisar(f"Llegué al tope de {LIMITE} piezas.")
        elif fijas:
            sesion.avisar("Las otras piezas le sacan lugar en la placa.")
    if ruta:
        sesion.avisar(f"Guardado: {Path(ruta).name}")
    return resultado
