# -*- coding: utf-8 -*-
"""
Lector SVG para INSERTAR › Insertar SVG de Fusion [SLD-INS-SVG]: convierte la geometría del archivo en
primitivas 2D en milímetros (el eje Y del SVG apunta hacia abajo: acá se da vuelta para que el dibujo
quede derecho en el boceto).

Primitivas (las mismas que `dxf.leer_dxf` más las Bézier):
  ('linea', (x1, y1), (x2, y2)), ('circulo', (cx, cy), r), ('arco', (cx, cy), r, a0, a1),
  ('polilinea', [(x, y)…], cerrada), ('bezier', [p0, p1, p2, p3]).
Soporta path (M L H V C S Q T A Z, absolutos y relativos), rect, circle, ellipse, line, polyline,
polygon, grupos y el atributo transform (matrix, translate, scale, rotate, skewX/skewY).
No lee los textos ni los estilos por clase (CSS): `leer_svg` lo dice en `.aviso`.
"""
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from .topes_2d import TOPE_SVG, Cuenta, tramos

PX_MM = 25.4 / 96.0          # 96 px por pulgada (CSS)
_UNIDADES = {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72, "pc": 25.4 / 6, "px": PX_MM, "": PX_MM,
             "em": 16 * PX_MM, "ex": 8 * PX_MM}     # em/ex: la letra de 16 px que da por defecto un navegador (B-522)


class PrimitivasSVG(list):
    """Lista compatible con los lectores anteriores, con la jerarquía de importación."""
    aviso = ""            # lo que quedó afuera (H48); vacío si entró todo
    def __init__(self, primitivas=(), grupos=(), nombre="SVG"):
        super().__init__(primitivas)
        self.grupos, self.nombre = list(grupos), str(nombre)
        self.como_objeto = True
        self.tipo_origen = "SVG"


class ErrorSVG(ValueError):
    pass


def _longitud(texto):
    # B-522: el exponente solo con dígitos detrás; si no, la «e» de «40em» entraba al número y float('40e') fallaba.
    m = re.match(r"\s*([-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?)\s*([a-z%]*)", texto or "")
    if not m:
        return None, ""
    return float(m.group(1)), m.group(2)


def _matriz(transform):
    """Matriz 3x3 de un atributo transform de SVG."""
    m = np.identity(3)
    for nombre, args in re.findall(r"\b(\w+)\s*\(([^()]*)\)", transform or ""):
        v = [float(x) for x in re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", args)]
        t = np.identity(3)
        if nombre == "matrix" and len(v) == 6:
            t = np.array([[v[0], v[2], v[4]], [v[1], v[3], v[5]], [0, 0, 1]])
        elif nombre == "translate":
            t[0, 2], t[1, 2] = v[0], (v[1] if len(v) > 1 else 0.0)
        elif nombre == "scale":
            t[0, 0], t[1, 1] = v[0], (v[1] if len(v) > 1 else v[0])
        elif nombre == "rotate":
            a = math.radians(v[0])
            r = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
            if len(v) == 3:
                t = np.array([[1, 0, v[1]], [0, 1, v[2]], [0, 0, 1]]) @ r @ np.array([[1, 0, -v[1]], [0, 1, -v[2]],
                                                                                      [0, 0, 1]])
            else:
                t = r
        elif nombre == "skewX":
            t[0, 1] = math.tan(math.radians(v[0]))
        elif nombre == "skewY":
            t[1, 0] = math.tan(math.radians(v[0]))
        m = m @ t
    return m


def _numeros(texto):
    return [float(x) for x in re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", texto or "")]


def _arco_svg(p0, rx, ry, phi, grande, barrido, p1):
    """Notación de extremos de SVG → arco elíptico analítico, sin aproximación cúbica."""
    if p0 == p1:
        return []
    if rx == 0 or ry == 0:
        return [("linea", p0, p1)]
    rx, ry = abs(rx), abs(ry)
    c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x1, y1 = c * dx + s * dy, -s * dx + c * dy
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    k = math.sqrt(max(num / den, 0.0)) * (-1 if grande == barrido else 1)
    cx1, cy1 = k * rx * y1 / ry, -k * ry * x1 / rx
    cx, cy = c * cx1 - s * cy1 + (p0[0] + p1[0]) / 2, s * cx1 + c * cy1 + (p0[1] + p1[1]) / 2
    ang = lambda ux, uy, vx, vy: math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)  # noqa: E731
    t1 = ang(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry)
    dt = ang((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry)
    if not barrido and dt > 0:
        dt -= 2 * math.pi
    elif barrido and dt < 0:
        dt += 2 * math.pi
    ini, fin = (t1, t1 + dt) if dt > 0 else (t1 + dt, t1)
    return [("arco_elipse", (cx, cy), rx, ry, math.radians(phi), ini, fin, 1 if dt > 0 else -1)]


def _path(d):
    """Comandos de un atributo d → lista de ('linea', a, b) | ('bezier', [4 puntos]) en coordenadas SVG."""
    fichas = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", d or "")
    salida, i = [], 0
    cur = inicio = (0.0, 0.0)
    ultimo_ctrl, ultimo_cmd, cmd = None, "", None

    def leer(n):
        nonlocal i
        vals = [float(x) for x in fichas[i:i + n]]
        i += n
        if len(vals) < n:
            raise ErrorSVG("Comando de trazado incompleto en el SVG.")
        return vals

    def indicadores():
        """Los dos indicadores de un arco: cada uno es un solo «0» o «1» y puede venir pegado a lo que sigue
        (H47: «a2 2 0 012 2»). Se acepta además el par «1.0 1.0», que la norma no podría leer de otro modo."""
        nonlocal i
        par = fichas[i:i + 2]
        if len(par) == 2 and all(re.fullmatch(r"[01]\.0*", f) for f in par):
            i += 2
            return [f[0] == "1" for f in par]
        salida = []
        for _ in range(2):
            if i >= len(fichas) or fichas[i][0] not in "01":
                raise ErrorSVG("Los indicadores de un arco SVG deben ser 0 o 1.")
            salida.append(fichas[i][0] == "1")
            if len(fichas[i]) > 1:
                fichas[i] = fichas[i][1:]
            else:
                i += 1
        return salida

    while i < len(fichas):
        if re.match(r"[A-Za-z]", fichas[i]):
            cmd = fichas[i]
            i += 1
            if cmd in "Zz":
                if cur != inicio:
                    salida.append(("linea", cur, inicio))
                cur = inicio
                ultimo_cmd = cmd
                continue
        if cmd is None:
            raise ErrorSVG("El trazado SVG no empieza con un comando.")
        if cmd in "Zz":
            raise ErrorSVG("Después de cerrar un trazado SVG hace falta otro comando.")
        rel = cmd.islower()
        base = cur if rel else (0.0, 0.0)
        c = cmd.upper()
        if c == "M":
            x, y = leer(2)
            cur = inicio = (base[0] + x, base[1] + y)
            cmd = "l" if rel else "L"            # los pares siguientes son líneas
        elif c == "L":
            x, y = leer(2)
            nuevo = (base[0] + x, base[1] + y)
            salida.append(("linea", cur, nuevo))
            cur = nuevo
        elif c == "H":
            (x,) = leer(1)
            nuevo = ((cur[0] + x) if rel else x, cur[1])
            salida.append(("linea", cur, nuevo))
            cur = nuevo
        elif c == "V":
            (y,) = leer(1)
            nuevo = (cur[0], (cur[1] + y) if rel else y)
            salida.append(("linea", cur, nuevo))
            cur = nuevo
        elif c in "CS":
            if c == "C":
                v = leer(6)
                c1 = (base[0] + v[0], base[1] + v[1])
                c2, fin = (base[0] + v[2], base[1] + v[3]), (base[0] + v[4], base[1] + v[5])
            else:
                v = leer(4)
                c1 = (2 * cur[0] - ultimo_ctrl[0], 2 * cur[1] - ultimo_ctrl[1]) if ultimo_cmd in "CcSs" else cur
                c2, fin = (base[0] + v[0], base[1] + v[1]), (base[0] + v[2], base[1] + v[3])
            salida.append(("bezier", [cur, c1, c2, fin]))
            ultimo_ctrl, cur = c2, fin
        elif c in "QT":
            if c == "Q":
                v = leer(4)
                q, fin = (base[0] + v[0], base[1] + v[1]), (base[0] + v[2], base[1] + v[3])
            else:
                v = leer(2)
                q = (2 * cur[0] - ultimo_ctrl[0], 2 * cur[1] - ultimo_ctrl[1]) if ultimo_cmd in "QqTt" else cur
                fin = (base[0] + v[0], base[1] + v[1])
            c1 = (cur[0] + 2 / 3 * (q[0] - cur[0]), cur[1] + 2 / 3 * (q[1] - cur[1]))
            c2 = (fin[0] + 2 / 3 * (q[0] - fin[0]), fin[1] + 2 / 3 * (q[1] - fin[1]))
            salida.append(("bezier", [cur, c1, c2, fin]))
            ultimo_ctrl, cur = q, fin
        elif c == "A":
            rx, ry, phi = leer(3)
            grande, barrido = indicadores()
            x, y = leer(2)
            fin = (base[0] + x, base[1] + y)
            salida.extend(_arco_svg(cur, rx, ry, phi, grande, barrido, fin))
            cur = fin
        ultimo_cmd = cmd
    return salida


def _rect(x, y, w, h, rx, ry, vista):
    """<rect> de SVG; con rx/ry las esquinas son cuartos de elipse (SVG 1.1 §9.2): el que falta copia al otro y
    ninguno pasa de medio lado. `vista`: (ancho, alto) sobre el que se miden los porcentajes."""
    radios = []
    for texto, base in zip((rx, ry), vista, strict=True):
        v, unidad = _longitud(texto)
        if v is not None and unidad == "%":
            v *= base / 100
        radios.append(v if v is not None and v >= 0 else None)         # ausente, «auto» o negativo
    rx, ry = radios
    rx, ry = ry if rx is None else rx, rx if ry is None else ry
    if min(rx or 0.0, ry or 0.0) <= 1e-9 or w <= 0 or h <= 0:
        return [("polilinea", [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)]
    rx, ry = min(rx, w / 2), min(ry, h / 2)
    x1, y1 = x + w, y + h
    p = [(x + rx, y), (x1 - rx, y), (x1, y + ry), (x1, y1 - ry), (x1 - rx, y1), (x + rx, y1), (x, y1 - ry), (x, y + ry)]
    salida = []
    for i in range(0, 8, 2):
        if math.dist(p[i], p[i + 1]) > 1e-9:                          # con rx = medio ancho no hay lado recto
            salida.append(("linea", p[i], p[i + 1]))
        salida += _arco_svg(p[i + 1], rx, ry, 0.0, False, True, p[(i + 2) % 8])
    return salida


def _transformar(prim, m):
    f = lambda p: tuple((m @ np.array([p[0], p[1], 1.0]))[:2])  # noqa: E731
    if prim[0] == "linea":
        return ("linea", f(prim[1]), f(prim[2]))
    if prim[0] == "bezier":
        return ("bezier", [f(p) for p in prim[1]])
    if prim[0] == "polilinea":
        return ("polilinea", [f(p) for p in prim[1]], prim[2])
    if prim[0] in ("circulo", "arco", "elipse", "arco_elipse"):
        from ..restricciones.objetos import transformar_primitiva
        p = transformar_primitiva((prim[0], None, *prim[1:]), m)
        return (p[0], *p[2:])
    raise ErrorSVG(prim[0])


def _elipse_beziers(cx, cy, rx, ry):
    k = 0.5522847498
    p = [(cx + rx, cy), (cx, cy + ry), (cx - rx, cy), (cx, cy - ry)]
    salida = []
    for i in range(4):
        a, b = p[i], p[(i + 1) % 4]
        ta = [(0, ry * k), (-rx * k, 0), (0, -ry * k), (rx * k, 0)][i]
        tb = [(rx * k, 0), (0, ry * k), (-rx * k, 0), (0, -ry * k)][i]
        salida.append(("bezier", [a, (a[0] + ta[0], a[1] + ta[1]), (b[0] + tb[0], b[1] + tb[1]), b]))
    return salida


_COLORES = {"black": "#000000", "white": "#ffffff", "red": "#ff0000", "green": "#008000", "lime": "#00ff00",
            "blue": "#0000ff", "yellow": "#ffff00", "cyan": "#00ffff", "magenta": "#ff00ff", "gray": "#808080",
            "grey": "#808080", "orange": "#ffa500", "purple": "#800080", "brown": "#a52a2a", "pink": "#ffc0cb"}
_NO_DIBUJAN = ("defs", "clipPath", "mask", "symbol", "style", "metadata", "title", "desc", "script")


def _color(valor):
    """Color de un atributo SVG en '#rrggbb' minúscula; 'none' si no se pinta; None si no está definido."""
    if valor is None:
        return None
    v = valor.strip().lower()
    if v in ("", "inherit", "currentcolor"):
        return None
    if v == "none" or v.startswith("url("):
        return "none"
    if v in _COLORES:
        return _COLORES[v]
    m = re.fullmatch(r"#([0-9a-f]{3})", v)
    if m:
        return "#" + "".join(c * 2 for c in m.group(1))
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", v)
    if m:
        return "#%02x%02x%02x" % tuple(min(255, int(g)) for g in m.groups())
    return v


def _estilo(nodo):
    """{propiedad: valor} del atributo style y de los atributos de presentación (style gana)."""
    d = {k: nodo.get(k) for k in ("stroke", "fill", "fill-rule", "display", "visibility",
                                 "opacity", "fill-opacity", "stroke-opacity") if nodo.get(k) is not None}
    for par in (nodo.get("style") or "").split(";"):
        if ":" in par:
            k, _, v = par.partition(":")
            d[k.strip().lower()] = v.strip()
    return d


# P-96: por debajo del 1 % el relleno apenas se ve, pero genera perfiles espurios.
OPACIDAD_MINIMA = 0.01


def _opacidad(valor, defecto=1.0):
    if valor is None or valor.strip().lower() == "inherit":
        return defecto
    try:
        texto = valor.strip()
        n = float(texto[:-1]) / 100 if texto.endswith("%") else float(texto)
        return max(0.0, min(1.0, n)) if math.isfinite(n) else defecto
    except ValueError:
        return defecto


def _recorrer(ruta, con_formas=False, omitido=None):
    """[(primitiva, capa, color)] del SVG: `capa` es la tupla de ids/etiquetas de los grupos que la contienen
    y `color` el '#rrggbb' del trazo (o del relleno si no hay trazo); None si no se pinta. En `omitido` (un dict)
    deja los textos que no se traen, como (capa, color), y si el archivo usa estilos por clase."""
    try:
        if Path(ruta).stat().st_size > TOPE_SVG:
            raise ErrorSVG("El SVG supera el límite de 20 MB.")
        raiz = ET.fromstring(Path(ruta).read_bytes())
    except (ET.ParseError, OSError) as e:
        raise ErrorSVG(f"No se pudo leer el SVG: {e}") from e
    ns = lambda t: t.split("}")[-1]  # noqa: E731
    ids = {n.get("id"): n for n in raiz.iter() if n.get("id")}
    if omitido is not None:
        omitido["textos"] = []
        omitido["imagenes"] = []
        omitido["css"] = (any(ns(n.tag) == "style" and "{" in (n.text or "") for n in raiz.iter())
                          and any(n.get("class") for n in raiz.iter()))
    # escala del documento: width/height con unidades + viewBox
    escala = PX_MM
    ancho, u = _longitud(raiz.get("width", ""))
    vb = _numeros(raiz.get("viewBox", ""))
    if ancho and len(vb) == 4 and vb[2] > 0:
        escala = ancho * _UNIDADES.get(u, PX_MM) / vb[2]
    elif ancho and u in _UNIDADES and u not in ("", "px", "em", "ex"):     # em/ex: el dibujo sigue en px
        escala = _UNIDADES[u]
    # Y hacia arriba y la esquina inferior izquierda del dibujo en el origen del boceto (como al
    # insertar un SVG en Fusion: el dibujo queda en el cuadrante positivo).
    if len(vb) == 4:
        x0, alto = vb[0], vb[1] + vb[3]
    else:
        alto_doc, u_alto = _longitud(raiz.get("height", ""))
        x0, alto = 0.0, (alto_doc * _UNIDADES.get(u_alto, PX_MM) / escala) if alto_doc else 0.0
    base = np.array([[escala, 0, -escala * x0], [0, -escala, escala * alto], [0, 0, 1.0]])
    alto_doc, u_alto = _longitud(raiz.get("height", ""))
    if len(vb) == 4:
        if min(vb[2:]) <= 0:
            raise ErrorSVG("El viewBox del SVG debe tener ancho y alto positivos.")
        w = ancho * _UNIDADES.get(u, PX_MM) if ancho else vb[2] * PX_MM
        h = alto_doc * _UNIDADES.get(u_alto, PX_MM) if alto_doc else w * vb[3] / vb[2]
        sx, sy = w / vb[2], h / vb[3]
        aspecto = raiz.get("preserveAspectRatio", "xMidYMid meet")
        if not aspecto.startswith("none"):
            sx = sy = max(sx, sy) if "slice" in aspecto else min(sx, sy)
        tx = -vb[0] * sx + (w - vb[2] * sx) * (0.5 if "xMid" in aspecto else 1 if "xMax" in aspecto else 0)
        ty = -vb[1] * sy + (h - vb[3] * sy) * (0.5 if "YMid" in aspecto else 1 if "YMax" in aspecto else 0)
        base = np.array([[sx, 0, tx], [0, -sy, h - ty], [0, 0, 1.0]])
    salida = []
    numero_forma = 0
    cuenta, vistos = Cuenta(ErrorSVG, "SVG"), set()

    def visitar(nodo, m, capa, heredado, profundidad=0):
        nonlocal numero_forma
        if profundidad > 40:
            raise ErrorSVG("El SVG supera 40 niveles de grupos o referencias use.")
        if nodo in vistos:                  # repetido por un `use`
            cuenta.gastar(trabajo=100 + len(nodo) + sum(len(v) for k, v in nodo.attrib.items()
                                                        if not (k.endswith("href") and v.startswith("data:"))))  # imagen
        vistos.add(nodo)
        est = _estilo(nodo)
        if est.get("display") == "none" or est.get("visibility") in ("hidden", "collapse"):
            return
        t = ns(nodo.tag)
        stroke = _color(est.get("stroke")) or heredado[0]
        fill = _color(est.get("fill")) or heredado[1]
        regla = est.get("fill-rule", heredado[2])
        opacidad = heredado[3] * _opacidad(est.get("opacity"))
        op_relleno = _opacidad(est.get("fill-opacity"), heredado[4])
        op_trazo = _opacidad(est.get("stroke-opacity"), heredado[5])
        heredado = (stroke, fill, regla, opacidad, op_relleno, op_trazo)
        if opacidad <= OPACIDAD_MINIMA:
            return
        relleno_transparente = opacidad * op_relleno <= OPACIDAD_MINIMA
        trazo_visible = stroke not in (None, "none") and opacidad * op_trazo > OPACIDAD_MINIMA
        if t == "g":
            nombre = nodo.get("{http://www.inkscape.org/namespaces/inkscape}label") or nodo.get("id")
            if nombre:
                capa = capa + (nombre,)
        if stroke not in (None, "none"):
            color = stroke
        elif fill not in (None, "none"):
            color = fill
        else:
            color = "#000000" if fill is None and stroke is None else None
        m = m @ _matriz(nodo.get("transform"))
        if not np.isfinite(m).all():
            raise ErrorSVG("El SVG contiene una transformación no finita.")
        numero_forma += 1
        forma = {"nombre": nodo.get("id") or f"Trazo {numero_forma}", "numero": numero_forma,
                 "regla": regla, "relleno": fill != "none" and not relleno_transparente}

        def sumar(p, sentido=1):
            salida.append((p, capa, color, dict(forma, sentido=sentido)) if con_formas else (p, capa, color))
        prims = []
        if t == "use":
            ref = (nodo.get("{http://www.w3.org/1999/xlink}href") or nodo.get("href") or "").lstrip("#")
            objetivo = ids.get(ref)
            if objetivo is not None:
                d = np.identity(3)
                d[0, 2], d[1, 2] = (float(_longitud(nodo.get(k, "0"))[0] or 0) for k in ("x", "y"))
                visitar(objetivo, m @ d, capa, heredado, profundidad + 1)
        elif t in ("text", "flowRoot"):
            if omitido is not None and color is not None and not (relleno_transparente and not trazo_visible):
                omitido["textos"].append((capa, color))
        elif t == "image":
            if omitido is not None:
                omitido["imagenes"].append(capa)
        elif t == "path":
            prims = _path(nodo.get("d"))
        elif t == "line":
            x1, y1, x2, y2 = (float(nodo.get(k, 0)) for k in ("x1", "y1", "x2", "y2"))
            prims = [("linea", (x1, y1), (x2, y2))]
        elif t in ("polyline", "polygon"):
            v = _numeros(nodo.get("points"))
            pts = list(zip(v[0::2], v[1::2], strict=False))
            if len(pts) >= 2:
                prims = [("polilinea", pts, t == "polygon")]
        elif t == "rect":
            x, y, w, h = (float(_longitud(nodo.get(k, "0"))[0] or 0) for k in ("x", "y", "width", "height"))
            vista = vb[2:] if len(vb) == 4 else (ancho or 0.0, alto_doc or 0.0)
            prims = _rect(x, y, w, h, nodo.get("rx"), nodo.get("ry"), vista)
        elif t in ("circle", "ellipse"):
            cx, cy = float(nodo.get("cx", 0)), float(nodo.get("cy", 0))
            rx = float(nodo.get("r", 0)) if t == "circle" else float(nodo.get("rx", 0))
            ry = float(nodo.get("r", 0)) if t == "circle" else float(nodo.get("ry", 0))
            if rx > 0 and ry > 0:
                prims = [("elipse", (cx, cy), rx, ry, 0.0)]
        if relleno_transparente and not trazo_visible:
            prims = []
        for p in prims:
            cuenta.gastar(tramos=tramos(p))
            sentido = (p[7] if len(p) == 8 else 1) * (1 if np.linalg.det(m[:2, :2]) > 0 else -1) \
                if p[0] == "arco_elipse" else 1
            sumar(_transformar(p, m), sentido)
        for hijo in nodo:
            if ns(hijo.tag) not in _NO_DIBUJAN:
                visitar(hijo, m, capa, heredado, profundidad + 1)

    try:
        visitar(raiz, base, (), (None, None, "nonzero", 1.0, 1.0, 1.0))
    except ErrorSVG:
        raise
    except (ValueError, IndexError, OverflowError, ZeroDivisionError) as e:
        raise ErrorSVG(f"El SVG contiene geometría o una transformación inválida: {e}") from e
    return salida


def leer_svg(ruta, capas=None, colores=None):
    """Primitivas 2D en mm del SVG (Y hacia arriba). Los círculos y arcos de círculo sin deformar quedan como
    círculos/arcos; las curvas como Bézier cúbicas. Soporta `use`, grupos anidados y oculta lo que tiene
    display:none. `capas`: solo lo que está dentro de un grupo con alguno de esos ids o etiquetas;
    `colores`: solo los trazos (o rellenos) de esos '#rrggbb'. Ver `listar_capas_svg`."""
    capas = {str(c).casefold() for c in capas} if capas else None
    colores = {_color(c) or str(c).casefold() for c in colores} if colores else None
    def elegido(capa, color):
        return ((capas is None or any(g.casefold() in capas for g in capa))
                and (colores is None or color in colores))

    salida, grupos, formas, omitido = [], [], [], {}
    for prim, capa, color, forma in _recorrer(ruta, con_formas=True, omitido=omitido):
        if not elegido(capa, color):
            continue
        salida.append(prim)
        grupos.append(capa)
        formas.append(forma)
    frases = []
    n = sum(elegido(*t) for t in omitido["textos"])
    if n:
        frases.append(f"No se pudo traer del SVG: {n} texto{'s' * (n > 1)} (convertilos a trazados antes de exportar).")
    n = sum(capas is None or any(g.casefold() in capas for g in capa) for capa in omitido["imagenes"])
    if n:                       # una foto no tiene color de trazo: solo la filtra la capa
        frases.append(f"No se pudo traer del SVG: {n} imagen{'es' * (n > 1)} (para calcar una foto: trace_image).")
    if omitido["css"]:
        frases.append("No se leen los estilos por clase (CSS) del SVG: revisá colores y partes ocultas.")
    aviso = " ".join(frases)
    if not salida:
        filtro = " con ese filtro de capas o colores" if (capas or colores) else ""
        raise ErrorSVG(f"El SVG no tiene geometría que se pueda importar{filtro}. {aviso}".strip())
    resultado = PrimitivasSVG(salida, grupos, Path(ruta).stem)
    resultado.aviso = aviso
    resultado.formas = formas
    return resultado


def listar_capas_svg(ruta):
    """Resumen del SVG para elegir qué importar: {'capas': {nombre: cantidad}, 'colores': {'#rrggbb': cantidad},
    'total': n} (cantidad de primitivas)."""
    capas, colores, total = {}, {}, 0
    for _prim, capa, color in _recorrer(ruta):
        total += 1
        for g in capa:
            capas[g] = capas.get(g, 0) + 1
        if color is not None:
            colores[color] = colores.get(color, 0) + 1
    return {"capas": capas, "colores": colores, "total": total}


def _n(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def escribir_svg(ruta, primitivas, construccion=()):
    """Escribe un SVG en milímetros con las primitivas de `Boceto.geometria()` ('linea', 'circulo', 'arco',
    'elipse' y, muestreadas en polilíneas, 'arco_elipse' y 'spline'). La esquina inferior izquierda del dibujo
    queda en el origen del archivo y el eje Y se da vuelta (SVG crece hacia abajo): al insertarlo de nuevo con
    `leer_svg` vuelve a su lugar. `construccion`: ids de curvas que van en un grupo aparte con trazos.
    Devuelve (ancho, alto) en mm."""
    from ..restricciones.boceto import puntos_primitiva
    construccion = set(construccion)
    pts = []
    for p in primitivas:
        if p[0] == "circulo":
            (cx, cy), r = p[2], p[3]
            pts += [(cx - r, cy - r), (cx + r, cy + r)]
        else:
            pts += puntos_primitiva(p)
    if not pts:
        raise ErrorSVG("El boceto no tiene geometría para guardar.")
    x0, y0 = min(q[0] for q in pts), min(q[1] for q in pts)
    ancho, alto = max(q[0] for q in pts) - x0, max(q[1] for q in pts) - y0
    X = lambda x: _n(x - x0)           # noqa: E731
    Y = lambda y: _n(alto - (y - y0))  # noqa: E731
    normales, aparte = [], []
    for p in primitivas:
        t, cid = p[0], p[1]
        if t == "linea":
            d = f"<line x1=\"{X(p[2][0])}\" y1=\"{Y(p[2][1])}\" x2=\"{X(p[3][0])}\" y2=\"{Y(p[3][1])}\"/>"
        elif t == "circulo":
            d = f"<circle cx=\"{X(p[2][0])}\" cy=\"{Y(p[2][1])}\" r=\"{_n(p[3])}\"/>"
        elif t == "arco":
            (cx, cy), r, a0, a1 = p[2], p[3], p[4], p[5]
            barrido = (a1 - a0) % (2 * math.pi)
            ini = (cx + r * math.cos(a0), cy + r * math.sin(a0))
            fin = (cx + r * math.cos(a1), cy + r * math.sin(a1))
            grande = 1 if barrido > math.pi else 0
            # El arco del boceto es antihorario y con la Y dada vuelta sigue siéndolo en pantalla: sweep-flag 0.
            d = (f"<path d=\"M {X(ini[0])} {Y(ini[1])} A {_n(r)} {_n(r)} 0 {grande} 0 {X(fin[0])} {Y(fin[1])}\"/>")
        elif t == "elipse":
            (cx, cy), a, b, ang = p[2], p[3], p[4], p[5]
            d = (f"<ellipse cx=\"{X(cx)}\" cy=\"{Y(cy)}\" rx=\"{_n(a)}\" ry=\"{_n(b)}\" "
                 f"transform=\"rotate({_n(-math.degrees(ang))} {X(cx)} {Y(cy)})\"/>")
        else:
            q = puntos_primitiva(p, pasos=128)
            d = "<path d=\"M " + " L ".join(f"{X(a)} {Y(b)}" for a, b in q) + "\"/>"
        (aparte if cid in construccion else normales).append(d)
    lineas = [f"<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"{_n(ancho)}mm\" height=\"{_n(alto)}mm\" "
              f"viewBox=\"0 0 {_n(ancho)} {_n(alto)}\">",
              "<g id=\"boceto\" fill=\"none\" stroke=\"#000000\" stroke-width=\"0.1\">", *normales, "</g>"]
    if aparte:
        lineas += ["<g id=\"construccion\" fill=\"none\" stroke=\"#0000ff\" stroke-width=\"0.1\" "
                   "stroke-dasharray=\"1 1\">", *aparte, "</g>"]
    lineas.append("</svg>")
    Path(ruta).write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return ancho, alto
