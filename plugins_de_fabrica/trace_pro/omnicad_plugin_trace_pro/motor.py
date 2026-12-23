"""Motor de trazado de Trace PRO: imagen -> modelo vectorial en mm. Puro (numpy, PIL, scipy adentro
de las funciones); no importa omnicad.sdk. El boceto y el SVG salen siempre de este mismo modelo.

Piezas: `.base` (error, umbrales, puntos), `.contornos` (umbral y marching squares), `.ajuste`
(primitivas y muestreo), `.colores` y `.red` (imágenes de varios colores: una zona por color y cada
borde compartido una sola vez) y `.salida` (entidades de boceto y SVG). Acá queda la orquestación.
Una imagen de un solo color de tinta sigue el camino de siempre (umbral de Otsu)."""
import itertools
import math
import re
import time

import numpy as np

from . import matices
from .ajuste import (
    _segmentos,
    _segmentos_cadena,
    equilibrar,
    extremos,
    fijar_extremo,
    largo_segmento,
    muestrear_contorno,
    muestrear_modelo,
    muestrear_segmento,
)
from .base import ErrorTrazado, Umbrales, _pt, _una_linea
from .colores import mapa_de_colores
from .contornos import (
    _area,
    _contiene,
    _contornos_ms,
    _otsu,
    _rdp,
    _simplificar_cerrado,
)
from .cruces import analizar, area_de_region, reparar
from .red import (
    armar_regiones,
    cadenas_de_bordes,
    fundir_zonas,
    suavizar,
    zonas_conexas,
)
from .salida import entidades_boceto, guardar_svg, texto_svg

__all__ = [
    "CALIDADES",
    "TIPOS",
    "VERSION_MODELO",
    "ErrorTrazado",
    "Umbrales",
    "cargar_imagen",
    "entidades_boceto",
    "extremos",
    "fijar_extremo",
    "guardar_svg",
    "largo_segmento",
    "muestrear_contorno",
    "muestrear_modelo",
    "muestrear_segmento",
    "parsear_longitud_mm",
    "texto_svg",
    "vectorizar",
    "vectorizar_pil",
]

VERSION_MODELO = 1
CALIDADES = {"rapida": 0.30, "alta": 0.10, "ultra": 0.045}          # tolerancia base, en mm
TIPOS = {"automatico": {"sigma": 1.0, "area": 1.0},
         "logotipo": {"sigma": 1.2, "area": 3.0},
         "tecnico": {"sigma": 0.6, "area": 0.5}}
_SUAVIZADO = 2.0            # el suavizado de los bordes de color, por la `sigma` del tipo: ya trabaja sin escalones
_DESPLAZ_MAX_PX = 0.35      # lo más que ese suavizado mueve un punto, en píxeles (la imprecisión del borde de píxeles)
_ESCALA_POLIGONAL = 0.1     # tolerancia relativa debajo de la cual `reparar` traza el borde en rectas
_MANCHA_MM2 = 2.0           # una zona aislada y de poco contraste de menos que esto es textura: se funde con la que la rodea
_RONDAS_AREA = 4            # veces que se vuelve a trazar al fundir zonas que quedaron muy chicas
_LADO_MAX = 2560
_PIXELES_MAX = 40_000_000
FORMATOS = ["PNG", "JPEG", "BMP", "GIF", "WEBP", "TIFF"]     # Image.open no prueba los demás (un «.png» que por dentro es EPS pide Ghostscript)
_FORMATO_NO_ADMITIDO = "Formato no reconocido: usá PNG, JPG, BMP, GIF, WEBP o TIFF."     # 59 letras: la tarjeta corta a 60
_UNIDADES = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}
_SIN_MEMORIA = "La imagen tiene demasiado detalle: achicala."     # 44 letras: entra con «No disponible: » en 60
ANCHO_MAX_MM = 100_000.0     # 100 m: con 1e9 mm numpy pedía 48,9 GiB; el mensaje entra en la vista (60 letras con «No disponible: »)


def parsear_longitud_mm(valor):
    """«60 mm» / «6 cm» / número pelado (mm) -> mm. Solo las unidades del documento de OmniCAD."""
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return float(valor)
    m = re.fullmatch(r"\s*([0-9]+(?:[.,][0-9]*)?)\s*([a-z]*)\s*", str(valor).strip().lower())
    if not m:
        raise ErrorTrazado(f"Ancho final no válido: {valor!r}")
    numero = float(m.group(1).replace(",", "."))
    unidad = m.group(2) or "mm"
    if unidad not in _UNIDADES:
        raise ErrorTrazado(f"Unidad no soportada: {unidad} (usá mm, cm, m, in o ft).")
    return numero * _UNIDADES[unidad]


def cargar_imagen(ruta):
    """Imagen -> (RGBA float, ancho_px, alto_px ya reducidos si eran enormes)."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    ruta = str(ruta or "")
    if not ruta:
        raise ErrorTrazado("Falta elegir una imagen.")
    try:
        with Image.open(ruta, formats=FORMATOS) as original:
            ancho, alto = original.size       # del encabezado: se chequea antes de decodificar
            if ancho * alto > _PIXELES_MAX:
                raise ErrorTrazado("La imagen es enorme (más de 40 millones de píxeles): reducila antes de trazar.")
            original.load()
            img = ImageOps.exif_transpose(original)      # una foto de celular viene girada y lo dice el EXIF
            ancho, alto = img.size
    except ErrorTrazado:
        raise
    except FileNotFoundError:
        raise ErrorTrazado(f"No se encontró la imagen: {ruta}") from None
    except UnidentifiedImageError:
        raise ErrorTrazado(_FORMATO_NO_ADMITIDO) from None
    except MemoryError:
        raise ErrorTrazado(_SIN_MEMORIA) from None
    except Exception as exc:  # noqa: BLE001 — Pillow lanza de todo según el formato
        raise ErrorTrazado(f"No se pudo leer la imagen: {_una_linea(exc)}") from None
    if ancho < 2 or alto < 2:
        raise ErrorTrazado("La imagen es demasiado chica para trazar.")
    if max(ancho, alto) > _LADO_MAX:
        f = _LADO_MAX / max(ancho, alto)
        img = img.resize((max(2, round(ancho * f)), max(2, round(alto * f))), Image.LANCZOS)
        ancho, alto = img.size
    return np.asarray(img.convert("RGBA"), dtype=np.float64), ancho, alto


def _tinta_desde_rgba(rgba):
    """Tinta de cada píxel (0..255) para el camino de uno o dos colores. Es el oscurecimiento sobre blanco;
    si la luminancia es plana, la tinta es lo que sí cambia: la opacidad (un logo blanco sobre transparente)
    o, con el alfa parejo, la distancia al color del borde (rojo sobre verde de igual luminancia)."""
    alfa = rgba[:, :, 3]
    lum = 0.299 * rgba[:, :, 0] + 0.587 * rgba[:, :, 1] + 0.114 * rgba[:, :, 2]
    lum = lum * (alfa / 255.0) + 255.0 * (1.0 - alfa / 255.0)       # lo transparente cuenta como blanco
    tinta = 255.0 - lum
    if float(tinta.max() - tinta.min()) >= 8.0:
        return tinta
    if float(alfa.max() - alfa.min()) >= 8.0:
        return alfa.copy()
    rgb = rgba[:, :, :3] * (alfa[:, :, None] / 255.0) + 255.0 * (1.0 - alfa[:, :, None] / 255.0)
    borde = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    dist = np.linalg.norm(rgb - np.median(borde, axis=0), axis=2)
    if float(dist.max()) < 8.0:
        raise ErrorTrazado("La imagen no tiene nada visible para trazar (todo de un solo color).")
    return dist * (255.0 / float(dist.max()))


def _jerarquia(crudos):
    """[(crudo, simplificado)] -> contornos con profundidad, padre y área (por contención)."""
    contornos = [{"pts": pts, "simp": simp} for pts, simp in crudos]
    cajas = [(float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max()))
             for _crudo, p in crudos]
    for i, c in enumerate(contornos):
        profundidad = 0
        padres = []
        px, py = float(c["simp"][0][0]), float(c["simp"][0][1])
        for j, otro in enumerate(contornos):
            x0, y0, x1, y1 = cajas[j]
            if i != j and x0 <= px <= x1 and y0 <= py <= y1 and _contiene(otro["simp"], (px, py)):
                profundidad += 1
                padres.append((abs(_area(otro["simp"])), j))
        c["profundidad"] = profundidad
        c["area"] = _area(c["pts"])
        c["padre"] = min(padres)[1] if (profundidad % 2 == 1 and padres) else None
    return contornos


def vectorizar(ruta, ancho_mm, tipo="automatico", calidad="alta", detalle=50, progreso=None, sombras=0,
               solo_trazo=False):
    """Archivo de imagen -> modelo vectorial versionado (dict JSON-serializable). `sombras` (0-100, 0 = como
    siempre) separa matices dentro de cada color en las imágenes de varios colores (ver `matices`).
    `solo_trazo`: una línea central por cada trazo grueso (ver `lineas`), solo con la tinta negra sobre blanco."""
    rgba, ancho_px, alto_px = cargar_imagen(ruta)
    return _vectorizar_validado(rgba, ancho_px, alto_px, ancho_mm, tipo, calidad, detalle, progreso,
                                sombras=sombras, solo_trazo=solo_trazo)


def vectorizar_pil(imagen, ancho_mm, tipo="automatico", calidad="alta", detalle=50, suavizar=True,
                   solo_contornos=False, sombras=0, solo_trazo=False):
    """Imagen PIL ya en memoria -> modelo; con `solo_contornos`, solo las polilíneas simplificadas
    (en mm), sin ajustar arcos: la vista previa tiene que contestar en menos de 0,25 s (ahí ni `sombras` ni
    `solo_trazo` cuentan)."""
    ancho_px, alto_px = imagen.size
    if ancho_px < 2 or alto_px < 2:
        raise ErrorTrazado("La imagen es demasiado chica para trazar.")
    rgba = np.asarray(imagen.convert("RGBA"), dtype=np.float64)
    return _vectorizar_validado(rgba, ancho_px, alto_px, ancho_mm, tipo, calidad, detalle, None, suavizar,
                                solo_contornos, sombras, solo_trazo)


def _vectorizar_validado(rgba, ancho_px, alto_px, ancho_mm, *args, **kwargs):
    """`_trazar_validado` con dos cambios: sin memoria (una imagen de ruido) dice qué hacer en vez de «Unable to
    allocate…», y «ancho final» es el ancho del DIBUJO (lo trazado), no el de la imagen entera. Se traza como si la
    imagen midiera ese ancho, igual que siempre, y después todo se escala hacia el origen para que lo trazado mida
    justo lo pedido: la geometría es la misma, solo cambia la escala."""
    try:
        resultado = _trazar_validado(rgba, ancho_px, alto_px, ancho_mm, *args, **kwargs)
    except MemoryError:
        raise ErrorTrazado(_SIN_MEMORIA) from None
    pedido = parsear_longitud_mm(ancho_mm)          # ya validado arriba
    es_modelo = isinstance(resultado, dict)
    ancho_dibujo = _ancho_del_dibujo(resultado) if es_modelo else _ancho_de_lazos(resultado)
    if ancho_dibujo < 1e-6 * pedido:
        raise ErrorTrazado("El dibujo no tiene ancho: no se puede medir.")
    k = pedido / ancho_dibujo
    if es_modelo:
        resultado = _escalar_modelo(resultado, k)
        resultado["ancho_dibujo_mm"] = round(pedido, 5)
        return resultado
    return [lazo * k for lazo in resultado]


def _ancho_de_lazos(lazos):
    """Ancho (x) de la caja de las polilíneas de la vista previa."""
    return max(float(z[:, 0].max()) for z in lazos) - min(float(z[:, 0].min()) for z in lazos)


def _ancho_del_dibujo(modelo):
    """Ancho (x) de la caja de todo lo trazado: las rectas por sus extremos; arcos, círculos y splines muestreados
    (un arco o una spline se pasan de sus extremos)."""
    paso = max(0.005, modelo["ancho_mm"] / 2000)
    xs = []
    for contorno in modelo["contornos"]:
        for seg in contorno["segmentos"]:
            puntos = (seg["p1"], seg["p2"]) if seg["tipo"] == "linea" else muestrear_segmento(seg, paso)
            xs.extend(p[0] for p in puntos)
    return max(xs) - min(xs)


def _escalar_modelo(modelo, k):
    """Copia del modelo con toda medida en mm multiplicada por `k` (el origen no se mueve)."""
    def pt(q):
        return [round(q[0] * k, 5), round(q[1] * k, 5)]

    def seg(s):
        n = dict(s)
        for clave in ("p1", "p2", "centro"):
            if clave in n:
                n[clave] = pt(n[clave])
        if "radio" in n:
            n["radio"] = round(n["radio"] * k, 5)
        if "puntos" in n:
            n["puntos"] = [pt(q) for q in n["puntos"]]
        return n

    def area(d):
        return {**d, "area_mm2": round(d["area_mm2"] * k * k, 5)} if "area_mm2" in d else d

    nuevo = {**modelo, "contornos": [{**area(c), "segmentos": [seg(s) for s in c["segmentos"]]} for c in modelo["contornos"]],
             "diagnostico": {**modelo["diagnostico"], "tolerancia_mm": round(modelo["diagnostico"]["tolerancia_mm"] * k, 5)}}
    for clave in ("ancho_mm", "alto_mm", "grosor_mm"):
        if clave in nuevo:
            nuevo[clave] = round(nuevo[clave] * k, 5)
    if "regiones" in nuevo:
        nuevo["regiones"] = [area(r) for r in nuevo["regiones"]]
    return nuevo


def _trazar_validado(rgba, ancho_px, alto_px, ancho_mm, tipo, calidad, detalle, progreso, suavizar=True,
                     solo_contornos=False, sombras=0, solo_trazo=False):
    if not isinstance(solo_trazo, bool):
        raise ErrorTrazado("«Solo trazo» tiene que ser sí o no.")
    if tipo not in TIPOS:
        raise ErrorTrazado(f"Tipo no válido: {tipo} (usá automático, logotipo o técnico).")
    if calidad not in CALIDADES:
        raise ErrorTrazado(f"Calidad no válida: {calidad} (usá rápida, alta o ultra).")
    ancho_mm = parsear_longitud_mm(ancho_mm)
    if not ancho_mm > 0:
        raise ErrorTrazado("El ancho final tiene que ser mayor que cero.")
    if ancho_mm > ANCHO_MAX_MM:      # también el infinito
        raise ErrorTrazado("El ancho máximo es 100 m (100000 mm).")
    detalle = max(0.0, min(100.0, float(detalle)))
    try:
        sombras = round(max(0.0, min(100.0, float(sombras))))
    except (TypeError, ValueError, OverflowError):
        raise ErrorTrazado("Las sombras tienen que ser un número entre 0 y 100.") from None
    tol = CALIDADES[calidad] * (10.0 ** ((50.0 - detalle) * 0.01))
    inicio = time.monotonic()

    def avisar(frac, texto):
        if progreso is not None:
            progreso(frac, texto)

    avisar(0.05, "Leyendo la imagen…")
    escala = ancho_mm / ancho_px
    tol_rdp = max(0.7 * tol, 0.5 * escala)
    area_minima = max((1.5 * tol) ** 2, (2.0 * escala) ** 2) * TIPOS[tipo]["area"]
    if solo_trazo and not solo_contornos:
        return _vectorizar_trazo(rgba, ancho_px, alto_px, ancho_mm, tipo, calidad, detalle, tol, tol_rdp,
                                 escala, avisar, inicio)
    avisar(0.15, "Buscando los colores…")
    mapa = mapa_de_colores(rgba)         # None con uno o dos colores: ahí manda la tinta de siempre
    if mapa is not None:
        return _vectorizar_color(mapa, ancho_px, alto_px, ancho_mm, tipo, calidad, detalle, tol, tol_rdp,
                                 area_minima, avisar, solo_contornos, inicio, suavizar, sombras)
    tinta = _tinta_desde_rgba(rgba)       # solo acá: con 3 o más colores no hace falta que algo oscurezca
    sigma = TIPOS[tipo]["sigma"] if suavizar else 0.0
    if sigma > 0:
        from scipy.ndimage import gaussian_filter
        tinta = gaussian_filter(tinta, sigma)
    avisar(0.2, "Buscando el umbral…")
    nivel = _otsu(tinta)
    if not 0.0 < nivel < 255.0:
        raise ErrorTrazado("No se pudo calcular el umbral: la imagen no tiene contraste.")
    avisar(0.3, "Siguiendo los contornos…")
    crudos = []       # [(crudo, simplificado)]: se ajusta en crudo, la jerarquía usa el simplificado
    for lazo in _contornos_ms(tinta, nivel):
        pts = np.column_stack([(lazo[:, 0] - 0.5) * escala, (alto_px - (lazo[:, 1] - 0.5)) * escala])
        if abs(_area(pts)) < area_minima:
            continue
        simp = pts if solo_contornos else _simplificar_cerrado(pts, tol_rdp)      # la previa no usa la jerarquía
        if len(simp) < 3:
            continue
        crudos.append((pts, simp))
    if not crudos:
        raise ErrorTrazado("No se encontró nada para trazar: probá con otra imagen o más detalle.")
    if solo_contornos:
        # casi el crudo: la previa se ve suave (cada lazo cerrado: el primer punto al final)
        return [_cerrar(_simplificar_cerrado(pts, 0.1 * escala)) for pts, _simp in crudos]
    contornos = _jerarquia(crudos)
    umb = Umbrales.desde_tol(tol_rdp)
    salida = []
    for i, c in enumerate(contornos):
        avisar(0.3 + 0.6 * (i + 1) / len(contornos), f"Trazando contorno {i + 1} de {len(contornos)}…")
        salida.append({"id": i, "padre": c["padre"], "agujero": c["profundidad"] % 2 == 1,
                       "area_mm2": round(abs(c["area"]), 5), "segmentos": _segmentos(c["pts"], umb)})
    cruzados = reparar(salida, lambda i, escala: _segmentos(contornos[i]["pts"], umb.mas_fino(escala)), margen=False)
    por_tipo = _por_tipo(salida)
    avisar(1.0, "Listo.")
    return {"version": VERSION_MODELO, "ancho_mm": round(ancho_mm, 5),
            "alto_mm": round(alto_px * escala, 5), "imagen_px": [ancho_px, alto_px],
            "contornos": salida,
            "diagnostico": {"contornos": len(salida), "agujeros": sum(1 for c in salida if c["agujero"]),
                            "regiones": sum(1 for c in salida if c["padre"] is None),
                            "entidades_por_tipo": por_tipo, "tolerancia_mm": round(tol, 5),
                            "umbral": round(nivel, 2), "cruces": cruzados, "tiempo_s": round(time.monotonic() - inicio, 3),
                            "tipo": tipo, "calidad": calidad, "detalle": detalle}}


def _vectorizar_trazo(rgba, ancho_px, alto_px, ancho_mm, tipo, calidad, detalle, tol, tol_rdp, escala, avisar,
                      inicio):
    """Modo «Solo trazo»: solo la tinta (Otsu), sin colores ni sombras; un contorno ABIERTO o cerrado por trazo,
    sobre su línea central (ver `lineas`)."""
    from . import lineas
    tinta = _tinta_desde_rgba(rgba)
    nivel = _otsu(tinta)
    if not 0.0 < nivel < 255.0:
        raise ErrorTrazado("No se pudo calcular el umbral: la imagen no tiene contraste.")
    contornos, info = lineas.trazar(tinta, nivel, escala, alto_px, max(tol_rdp, 0.9 * escala), avisar)
    avisar(1.0, "Listo.")
    return {"version": VERSION_MODELO, "modo": "trazo", "ancho_mm": round(ancho_mm, 5),
            "alto_mm": round(alto_px * escala, 5), "imagen_px": [ancho_px, alto_px],
            "grosor_mm": round(info["grosor_px"] * escala, 5), "contornos": contornos,
            "diagnostico": {"contornos": len(contornos), "agujeros": 0, "regiones": 0,
                            "entidades_por_tipo": _por_tipo(contornos), "tolerancia_mm": round(tol, 5),
                            "umbral": round(nivel, 2), "nodos": info["nodos"], "circulos": info["circulos"],
                            "tiempo_s": round(time.monotonic() - inicio, 3), "tipo": tipo, "calidad": calidad,
                            "detalle": detalle, "solo_trazo": True,
                            **({"avisos": info["avisos"]} if info["avisos"] else {})}}


def _por_tipo(bordes):
    cuenta = {}
    for b in bordes:
        for s in b["segmentos"]:
            cuenta[s["tipo"]] = cuenta.get(s["tipo"], 0) + 1
    return cuenta


def _equilibradas(segmentos, crudo):
    """Las splines del borde, sin cuerdas cortas pegadas a una larga (ver `equilibrar`)."""
    return [{**s, "puntos": equilibrar(s["puntos"], crudo, s["tipo"] == "spline_cerrada")}
            if s["tipo"] in ("spline", "spline_cerrada") else s for s in segmentos]


def _poligonal(pts, cerrada, tol):
    """Cadena -> rectas que pasan por sus puntos (Douglas-Peucker con `tol`): sin esquinas movidas ni curvas."""
    vertices = _cerrar(_simplificar_cerrado(pts, tol)) if cerrada else _rdp(pts, tol)
    return [{"tipo": "linea", "p1": _pt(a), "p2": _pt(b)} for a, b in itertools.pairwise(vertices)]


def _cerrar(pts):
    return np.vstack([pts, pts[:1]])


def _zonas_cruzadas(bordes, regiones):
    """Un borde que sigue cortándose (consigo o con otro) tras `reparar` deja un perfil de más en el boceto:
    la zona más chica que lo usa se funde con lo que la rodea y se vuelve a trazar."""
    cruces = analizar([b["segmentos"] for b in bordes], False)[1]
    malos = {i for par in cruces for i in par}
    zonas = {}
    for r in regiones:
        if any(k in malos for lazo in r["lazos"] for k, _a in lazo):
            zonas[r["zona"]] = area_de_region(bordes, r["lazos"])
    return [min(zonas, key=zonas.get)] if zonas else []


def _agregar_matices(zonas, afuera, rgb, etiquetas, cadenas, bordes, ajustar, sombras, escala, alto_px, sigma,
                     ancho_fino, minimo, tope):
    """Segunda pasada de `sombras`: separa matices dentro de las zonas ya trazadas (ver `matices`). Los bordes
    de siempre (`bordes`, `cadenas`) no se tocan: los matices solo suman bordes propios, que se ajustan y se
    reparan entre ellos. Un matiz cuyo borde se cruza con otro, o que ajustado queda bajo su piso, se descarta
    y se vuelve a armar. `cadenas` se extiende en el lugar (lo lee `ajustar`). Devuelve (bordes, regiones)
    o None si no quedó ningún matiz."""
    cands = matices.acotar(matices.candidatos(zonas[1:-1, 1:-1], afuera, rgb, sombras, escala, ancho_fino), tope)
    n0, base = len(cadenas), int(zonas.max())
    piso = max(matices.MATIZ_MM2, minimo)
    for _ in range(3):
        if not cands:
            break
        z2 = matices.aplicar(zonas, cands)
        hijos = np.zeros(int(z2.max()) + 1, bool)
        hijos[base + 1:] = True
        nuevas = cadenas_de_bordes(z2, escala, alto_px, hijos)
        for c in nuevas:
            c["pts"] = suavizar(c["pts"], sigma, c["cerrada"], c["fijos"], _DESPLAZ_MAX_PX * escala)
        del cadenas[n0:]
        cadenas.extend(nuevas)
        propios = [{"id": n0 + i, "segmentos": ajustar(n0 + i, 1.0)} for i in range(len(nuevas))]
        reparar(propios, lambda i, esc: ajustar(n0 + i, esc))
        todos = bordes + propios
        cruces = analizar([b["segmentos"] for b in todos], False)[1]
        padre = {base + 1 + j: c["zona"] for j, c in enumerate(cands)}
        malas = {z for par in cruces for i in par if i >= n0 for z in (cadenas[i]["izq"], cadenas[i]["der"])}
        try:
            regiones = armar_regiones(cadenas, z2, rgb, afuera, etiquetas)
        except KeyError:
            break
        for r in regiones:
            area = area_de_region(todos, r["lazos"])
            if r["zona"] in padre and area < piso:
                malas.add(r["zona"])
            elif r["zona"] not in padre and area < minimo:
                malas |= {h for h, z in padre.items() if z == r["zona"]}
        malas &= set(padre)
        if not malas:
            return todos, regiones
        cands = [c for j, c in enumerate(cands) if base + 1 + j not in malas]
    del cadenas[n0:]
    return None


def _vectorizar_color(mapa, ancho_px, alto_px, ancho_mm, tipo, calidad, detalle, tol, tol_rdp, area_minima,
                      avisar, solo_contornos, inicio, con_suavizado=True, sombras=0):
    """Imagen de 3 o más colores: una región cerrada por cada zona de color. Los bordes entre zonas
    van una sola vez (`modelo["contornos"]`, cada uno con sus segmentos) y cada región dice qué
    bordes la rodean (`modelo["regiones"]`, con su color medio): los extremos coinciden exactos."""
    etiquetas, rgb, fondo, claro, centros = mapa
    escala = ancho_mm / ancho_px
    avisar(0.3, "Siguiendo los bordes…")
    # el mismo corte de área que usa la tinta, pero nunca menos de 0,5 mm² (un perfil más chico no sirve
    # en CAD) ni de 12 píxeles (grano y restos de compresión): así el polvo no se vuelve regiones.
    # Y nada más angosto que 2 tolerancias: sus dos lados se ajustarían a la misma curva y se cruzarían
    # (sin un píxel de margen: con él, las letras de 5 px con huecos de 3 px se fundían en un bloque).
    minimo = max(area_minima, 0.5 * TIPOS[tipo]["area"])
    ancho_fino = min(9, math.ceil(2.0 * tol / escala))      # 2 tolerancias, sin forzar impar: lo que se engrosa lo alcanza
    ancho_min = ancho_fino + 1 - ancho_fino % 2             # impar (la apertura)
    zonas, afuera = zonas_conexas(etiquetas, fondo, claro, max(minimo / escala ** 2, 12.0),
                                  max(1, ancho_min), centros, rgb, _MANCHA_MM2 / escala ** 2, ancho_fino)
    sigma = _SUAVIZADO * TIPOS[tipo]["sigma"] if con_suavizado else 0.0

    def seguir_bordes(zonas):
        cadenas = cadenas_de_bordes(zonas, escala, alto_px)
        if not cadenas:
            raise ErrorTrazado("No se encontró nada para trazar: probá con un ancho final más grande o más detalle.")
        for c in cadenas:
            c["pts"] = suavizar(c["pts"], sigma, c["cerrada"], c["fijos"], _DESPLAZ_MAX_PX * escala)
        return cadenas

    cadenas = seguir_bordes(zonas)
    if solo_contornos:
        return [_cerrar(_simplificar_cerrado(c["pts"], 0.35 * escala)) if c["cerrada"]
                else _rdp(c["pts"], 0.35 * escala) for c in cadenas]
    umb = Umbrales.desde_tol(tol_rdp)
    ajustados = {}                # lo ya ajustado, por cadena y tolerancia: las rondas siguientes solo ajustan lo que cambió

    def ajustar(i, esc):
        c = cadenas[i]
        clave = (c["cerrada"], c["pts"].tobytes(), esc)
        if clave not in ajustados:
            if esc < _ESCALA_POLIGONAL:      # último recurso: el borde que no deja de cruzarse va en rectas sobre su cadena
                ajustados[clave] = _poligonal(c["pts"], c["cerrada"], 0.35 * escala)
            else:
                u = umb.mas_fino(esc)
                segs = _segmentos(c["pts"], u) if c["cerrada"] else _segmentos_cadena(c["pts"], u)
                ajustados[clave] = _equilibradas(segs, c["pts"])
        return ajustados[clave]

    # Una zona justa de área puede quedar, ya suavizada y ajustada, por debajo del mínimo (un perfil
    # de menos de 0,5 mm² en el boceto): esas zonas se funden con lo que las rodea y se vuelve a trazar.
    for ronda in range(_RONDAS_AREA):
        bordes = []
        for i, c in enumerate(cadenas):
            avisar(0.3 + 0.6 * (i + 1) / len(cadenas), f"Trazando borde {i + 1} de {len(cadenas)}…")
            bordes.append({"id": i, "segmentos": ajustar(i, 1.0)})
        cruzados = reparar(bordes, ajustar)
        try:
            regiones = armar_regiones(cadenas, zonas, rgb, afuera, etiquetas)
        except KeyError:         # bordes que no cierran: error de un renglón, no una excepción en la tarjeta
            raise ErrorTrazado("No se pudieron cerrar las regiones de esta imagen: probá con menos detalle.") from None
        chicas = [r["zona"] for r in regiones if area_de_region(bordes, r["lazos"]) < minimo]
        bajo_minimo = len(chicas)         # lo que la última ronda deja pasar: sale en el diagnóstico
        if cruzados and not chicas:
            chicas = _zonas_cruzadas(bordes, regiones)
        if not chicas or ronda == _RONDAS_AREA - 1:
            break
        zonas = fundir_zonas(zonas, chicas)
        cadenas = seguir_bordes(zonas)
    n_base = len(regiones)
    if sombras > 0 and not solo_contornos:
        avisar(0.95, "Separando matices…")
        extra = _agregar_matices(zonas, afuera, rgb, etiquetas, cadenas, bordes, ajustar, sombras, escala,
                                 alto_px, sigma, ancho_fino, minimo, n_base)
        if extra:
            bordes, regiones = extra
    por_tipo = _por_tipo(bordes)
    for i, r in enumerate(regiones):
        r["id"] = i
        r["area_mm2"] = round(r.pop("area_px") * escala ** 2, 5)
        del r["zona"]
    avisar(1.0, "Listo.")
    diagnostico = {"contornos": len(bordes),
                   "agujeros": sum(len(r["lazos"]) - 1 for r in regiones),
                   "regiones": len(regiones), "colores": len({r["relleno"] for r in regiones}),
                   "regiones_bajo_minimo": bajo_minimo,
                   "entidades_por_tipo": por_tipo, "tolerancia_mm": round(tol, 5),
                   "cruces": cruzados, "tiempo_s": round(time.monotonic() - inicio, 3),
                   "tipo": tipo, "calidad": calidad, "detalle": detalle}
    if sombras > 0:          # con 0 el diagnóstico queda idéntico al de siempre
        diagnostico.update({"sombras": sombras, "matices": len(regiones) - n_base})
    return {"version": VERSION_MODELO, "ancho_mm": round(ancho_mm, 5),
            "alto_mm": round(alto_px * escala, 5), "imagen_px": [ancho_px, alto_px],
            "contornos": bordes, "regiones": regiones, "diagnostico": diagnostico}
