"""Salidas del modelo: entidades de boceto, SVG válido y guardado verificado."""
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from .ajuste import extremos, invertir, muestrear_segmento
from .base import ErrorTrazado, _una_linea


def _distintos(a, b):
    return math.dist(a, b) > 1e-4


def _sin_repetidos(puntos):
    salida = [puntos[0]]
    for p in puntos[1:]:
        if _distintos(p, salida[-1]):
            salida.append(p)
    return salida


def entidades_boceto(modelo):
    """Modelo -> entidades de `sketch_from_spec` (líneas, círculos, arcos por 3 puntos, splines de ajuste).
    El boceto rechaza lo degenerado (línea de largo cero, arco con tres puntos alineados, spline de un
    punto): eso no aporta nada al dibujo, así que una línea mínima se omite y un arco casi recto va como línea."""
    entidades = []
    for contorno in modelo["contornos"]:
        for s in contorno["segmentos"]:
            if s["tipo"] == "circulo":
                entidades.append({"type": "circle", "center": s["centro"], "radius": s["radio"]})
            elif s["tipo"] == "linea":
                if _distintos(s["p1"], s["p2"]):
                    entidades.append({"type": "line", "start": s["p1"], "end": s["p2"]})
            elif s["tipo"] == "arco":
                cx, cy = s["centro"]
                a0 = math.atan2(s["p1"][1] - cy, s["p1"][0] - cx)
                am = a0 + math.radians(s["barrido"]) / 2.0
                mid = [round(cx + s["radio"] * math.cos(am), 5), round(cy + s["radio"] * math.sin(am), 5)]
                (x0, y0), (x1, y1) = s["p1"], s["p2"]
                cuerda = math.dist(s["p1"], s["p2"])
                if cuerda <= 1e-4:
                    continue
                if abs((mid[0] - x0) * (y1 - y0) - (mid[1] - y0) * (x1 - x0)) / cuerda < 1e-3:
                    entidades.append({"type": "line", "start": s["p1"], "end": s["p2"]})
                else:
                    entidades.append({"type": "arc", "start": s["p1"], "mid": mid, "end": s["p2"]})
            elif s["tipo"] in ("spline", "spline_cerrada"):
                puntos = _sin_repetidos(s["puntos"])
                cerrada = s["tipo"] == "spline_cerrada"
                if len(puntos) >= 3:
                    entidades.append({"type": "spline", "points": puntos, "closed": cerrada})
                elif len(puntos) == 2 and not cerrada:
                    entidades.append({"type": "line", "start": puntos[0], "end": puntos[1]})
    return entidades


def desplazar_entidades(entidades, dx, dy):
    """Copia de las entidades del boceto con todo punto movido (dx, dy); el radio no cambia."""
    return _transformar(entidades, lambda q: [round(q[0] + dx, 5), round(q[1] + dy, 5)])


def _transformar(entidades, mover, k=1.0):
    salida = []
    for e in entidades:
        n = dict(e)
        for clave in ("center", "start", "mid", "end"):
            if clave in n:
                n[clave] = mover(n[clave])
        if "radius" in n:
            n["radius"] = round(n["radius"] * k, 5)
        if "points" in n:
            n["points"] = [mover(q) for q in n["points"]]
        salida.append(n)
    return salida


def _curva_spline(puntos, cerrada):
    """Puntos de la curva que dibuja el boceto al PASAR por `puntos`, que se sale un poco de la poligonal: la
    interpola la misma función de OmniCAD (quíntica de ajuste)."""
    from omnicad.restricciones.boceto_geometria import interpolar_spline
    from scipy.interpolate import BSpline
    polos, nudos, grado = interpolar_spline(puntos, 5, cerrada)
    return BSpline(nudos, np.asarray(polos), grado)(np.linspace(nudos[0], nudos[-1], 64 * len(puntos)))


def _puntos_del_arco(a, m, b):
    """Extremos y puntos más salientes (0°, 90°, 180°, 270°) del arco que va de `a` a `b` pasando por `m`."""
    (ax, ay), (bx, by), (cx, cy) = a, m, b
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    na, nb, nc = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ox = (na * (by - cy) + nb * (cy - ay) + nc * (ay - by)) / d
    oy = (na * (cx - bx) + nb * (ax - cx) + nc * (bx - ax)) / d
    r, giro = math.hypot(ax - ox, ay - oy), 1.0 if d > 0 else -1.0

    def avance(x, y):       # ángulo recorrido desde `a` en el sentido del arco
        return (giro * (math.atan2(y - oy, x - ox) - math.atan2(ay - oy, ax - ox))) % (2 * math.pi)

    fin = avance(cx, cy)
    cardinales = [(ox + r, oy), (ox, oy + r), (ox - r, oy), (ox, oy - r)]
    return [a, b] + [q for q in cardinales if avance(*q) <= fin]


def caja_de_entidades(entidades):
    """(x0, y0, x1, y1) de lo que el boceto dibuja de verdad con estas entidades."""
    puntos = []
    for e in entidades:
        if e["type"] == "circle":
            (x, y), r = e["center"], e["radius"]
            puntos += [(x - r, y - r), (x + r, y + r)]
        elif e["type"] == "line":
            puntos += [e["start"], e["end"]]
        elif e["type"] == "arc":
            puntos += _puntos_del_arco(e["start"], e["mid"], e["end"])
        else:
            puntos += _curva_spline(e["points"], e["closed"]).tolist()
    xs, ys = [q[0] for q in puntos], [q[1] for q in puntos]
    return min(xs), min(ys), max(xs), max(ys)


def ajustar_entidades_al_ancho(entidades, ancho_mm):
    """Entidades escaladas desde el origen para que lo dibujado mida `ancho_mm` de punta a punta: las curvas del boceto
    se salen un poco de los puntos con que se midió el trazado."""
    x0, _y0, x1, _y1 = caja_de_entidades(entidades)
    k = ancho_mm / (x1 - x0)
    return _transformar(entidades, lambda q: [round(q[0] * k, 5), round(q[1] * k, 5)], k)


def _fmt(x):
    return f"{x:.4f}"


def caja_del_dibujo(modelo):
    """(x0, y0, x1, y1) de todo lo trazado: las rectas por sus extremos; arcos, círculos y splines muestreados
    (un arco o una spline se pasan de sus extremos). Es lo que mide «Ancho final» y la hoja del SVG."""
    paso = max(0.005, modelo["ancho_mm"] / 2000)
    puntos = []
    for contorno in modelo["contornos"]:
        for seg in contorno["segmentos"]:
            puntos.extend((seg["p1"], seg["p2"]) if seg["tipo"] == "linea" else muestrear_segmento(seg, paso))
    xs, ys = [q[0] for q in puntos], [q[1] for q in puntos]
    return min(xs), min(ys), max(xs), max(ys)


def _subruta_svg(contorno, alto_mm, x0=0.0):
    """Subpath SVG del contorno (Y hacia abajo: y_svg = alto - y; x0 y alto_mm llevan la esquina del dibujo al origen)."""
    def p(x, y):
        return f"{_fmt(x - x0)} {_fmt(alto_mm - y)}"

    def circulo_svg(s):
        cx, cy = s["centro"]
        r = s["radio"]
        return (f"M {p(cx + r, cy)} A {_fmt(r)} {_fmt(r)} 0 1 1 {p(cx - r, cy)} "
                f"A {_fmt(r)} {_fmt(r)} 0 1 1 {p(cx + r, cy)} Z")

    segmentos = contorno["segmentos"]
    if len(segmentos) == 1 and segmentos[0]["tipo"] == "circulo":
        return circulo_svg(segmentos[0])
    partes = []
    actual = None
    for i, s in enumerate(segmentos):
        if s["tipo"] == "circulo":            # no debería pasar mezclado; se dibuja como dos arcos
            partes.append(circulo_svg(s))
            continue
        inicio, _fin_seg = extremos(s)
        if i == 0 or actual is None:
            partes.append(f"M {p(*inicio)}")
        if s["tipo"] == "linea":
            partes.append(f"L {p(*s['p2'])}")
            actual = s["p2"]
        elif s["tipo"] == "arco":
            barrido = abs(s["barrido"])
            # Como el escritor de SVG del núcleo: el arco antihorario (Y hacia arriba) sigue
            # antihorario en pantalla con la Y dada vuelta → sweep 0; el horario lleva sweep 1.
            flag_barrido = 0 if s["barrido"] > 0 else 1
            partes.append(f"A {_fmt(s['radio'])} {_fmt(s['radio'])} 0 "
                          f"{1 if barrido > 180 else 0} {flag_barrido} {p(*s['p2'])}")
            actual = s["p2"]
        else:
            for q in s["puntos"][1:]:
                partes.append(f"L {p(*q)}")
            actual = s["puntos"][-1]
    return " ".join(partes) + ("" if contorno.get("abierto") else " Z")


def _regiones_svg(modelo):
    """[(camino SVG, relleno, subrutas)] de cada región del modelo, con el dibujo pegado a la esquina de la hoja. Con
    varios colores cada región arma sus lazos con los bordes que la rodean (el borde compartido se recorre al revés del
    otro lado)."""
    x0, _y0, _x1, alto = caja_del_dibujo(modelo)
    regiones = []
    if modelo.get("modo") == "trazo":          # «Solo trazo»: un camino por trazo, sin relleno
        return [(_subruta_svg(c, alto, x0), "trazo", 1) for c in modelo["contornos"]]
    if "regiones" in modelo:
        bordes = {b["id"]: b["segmentos"] for b in modelo["contornos"]}
        for r in modelo["regiones"]:
            subpaths = [_subruta_svg({"segmentos": [s for k, adelante in lazo
                                                    for s in (bordes[k] if adelante else invertir(bordes[k]))]}, alto, x0)
                        for lazo in r["lazos"]]
            regiones.append((" ".join(subpaths), r["relleno"], len(subpaths)))
        return regiones
    for c in modelo["contornos"]:
        if c["padre"] is not None:
            continue
        subpaths = [_subruta_svg(c, alto, x0)]
        subpaths += [_subruta_svg(h, alto, x0) for h in modelo["contornos"] if h["padre"] == c["id"]]
        regiones.append((" ".join(subpaths), "#000000", len(subpaths)))
    return regiones


def texto_svg(modelo):
    """Modelo -> SVG válido (UTF-8, viewBox y width/height en mm, agujeros con evenodd, sin referencias). La hoja es la
    caja del dibujo: mide lo que se pidió en «Ancho final», sin el margen blanco de la imagen."""
    x0, y0, x1, y1 = caja_del_dibujo(modelo)
    ancho, alto = x1 - x0, y1 - y0
    regiones = [(d, relleno) for d, relleno, _n in _regiones_svg(modelo)]
    lineas = ['<?xml version="1.0" encoding="UTF-8"?>',
              (f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(ancho)}mm" height="{_fmt(alto)}mm" '
               f'viewBox="0 0 {_fmt(ancho)} {_fmt(alto)}">'),
              "<title>OmniCAD Trace PRO</title>"]
    grosor = _fmt(max(0.05, modelo.get("grosor_mm", 0.0)))
    for region, relleno in regiones:
        if relleno == "trazo":
            lineas.append(f'<path fill="none" stroke="#000000" stroke-width="{grosor}" d="{region}"/>')
        else:
            lineas.append(f'<path fill-rule="evenodd" fill="{relleno}" d="{region}"/>')
    lineas.append("</svg>")
    return "\n".join(lineas) + "\n"


def guardar_svg(modelo, destino):
    """Escribe el SVG y lo relee: confirma contenido, medidas y cantidades contra el modelo."""
    destino = str(destino or "")
    if not destino:
        raise ErrorTrazado("Falta elegir dónde guardar el SVG.")
    if Path(destino).suffix.lower() != ".svg":
        raise ErrorTrazado("El SVG tiene que terminar en .svg.")
    texto = texto_svg(modelo)
    try:
        Path(destino).write_text(texto, encoding="utf-8")
    except PermissionError:
        raise ErrorTrazado("Sin permiso para guardar el SVG.", f"Ruta: {_una_linea(destino)}") from None
    except OSError as exc:
        raise ErrorTrazado("No se pudo guardar el SVG.", _una_linea(exc.strerror or exc)) from None
    try:
        raiz = ET.parse(destino).getroot()
    except (ET.ParseError, OSError) as exc:
        raise ErrorTrazado("El SVG guardado no se pudo releer.", _una_linea(exc)) from None
    ns = "{http://www.w3.org/2000/svg}"
    caminos = raiz.findall(f"{ns}path")
    subpaths = sum(el.get("d", "").count("M") for el in caminos)
    esperadas = _regiones_svg(modelo)
    x0, y0, x1, y1 = caja_del_dibujo(modelo)
    ancho, alto = x1 - x0, y1 - y0
    contornos = sum(n for _d, _r, n in esperadas)
    if len(caminos) != len(esperadas) or subpaths != contornos:
        raise ErrorTrazado("El SVG releído no coincide con el modelo.", "Cambió la cantidad de regiones o de contornos.")
    return {"archivo": destino, "regiones": len(esperadas), "contornos": contornos,
            "hoja_ancho_mm": round(ancho, 5), "hoja_alto_mm": round(alto, 5),
            "bytes": len(texto.encode("utf-8"))}
