"""Lectores de datos científicos de tareas nativas, sin Qt ni OCC."""
import io
import math
import re

TOPE_RENGLON_GCODE = 64 * 1024
TOPE_RENGLONES_GCODE = 20_000_000
_PALABRA = re.compile(r"([A-Z])\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))", re.ASCII)
_COMENTARIO = re.compile(r"\([^)]*(?:\)|$)|;.*")


def renglones_gcode(contenido):
    """Renglones UTF-8 sin terminador; valida antes de interpretar."""
    archivo = io.BytesIO(contenido)
    if contenido.startswith(b"\xef\xbb\xbf"):
        archivo.seek(3)
    n = 0
    while bruto := archivo.readline(TOPE_RENGLON_GCODE + 3):
        n += 1
        if n > TOPE_RENGLONES_GCODE:
            raise ValueError("G-code: demasiados renglones")
        bruto = bruto.removesuffix(b"\n").removesuffix(b"\r")
        if len(bruto) > TOPE_RENGLON_GCODE:
            raise ValueError(f"G-code: renglón {n} muy largo")
        try:
            yield bruto.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError(f"G-code no es UTF-8, renglón {n}") from None


def _palabras(linea):
    texto = _COMENTARIO.sub("", linea).split("*", 1)[0].upper().strip()
    palabras = [(m[1], m[2]) for m in _PALABRA.finditer(texto)]
    if palabras and palabras[0][0] == "N":
        palabras.pop(0)
    return palabras


def resumen_gcode(contenido):
    """Describe movimientos y extrusión; los arcos aportan solo sus extremos."""
    posicion = dict.fromkeys("XYZ", 0.0)
    origen = dict.fromkeys("XYZ", 0.0)
    e, escala, absoluto, extrusion_absoluta = 0.0, 1.0, True, None
    unidad = "mm"
    movimientos = arcos = cantidad = 0
    extruido = 0.0
    capas = set()
    minima = maxima = None
    modal = None
    for cantidad, linea in enumerate(renglones_gcode(contenido), 1):
        palabras = _palabras(linea)
        if not palabras:
            continue
        letra, valor = palabras[0]
        if letra in ("G", "M"):
            codigo = letra + str(float(valor))
            argumentos = palabras[1:]
        elif letra in "XYZE" and modal is not None:
            codigo, argumentos = modal, palabras
        else:
            continue
        if codigo == "G20.0":
            unidad, escala = "inch", 25.4
        elif codigo == "G21.0":
            unidad, escala = "mm", 1.0
        elif codigo in ("G90.0", "G91.0"):
            absoluto = codigo == "G90.0"
        elif codigo in ("M82.0", "M83.0"):
            extrusion_absoluta = codigo == "M82.0"
        elif codigo in ("G0.0", "G1.0", "G2.0", "G3.0", "G92.0"):
            valores = {l: float(v) * escala for l, v in argumentos if l in "XYZE"}
            if not all(math.isfinite(v) for v in valores.values()):
                raise ValueError(f"G-code no finito, renglón {cantidad}")
            if codigo == "G92.0":
                for eje in "XYZ":
                    if eje in valores:
                        origen[eje] = posicion[eje] - valores[eje]
                e = valores.get("E", e)
                if not all(math.isfinite(v) for v in origen.values()):
                    raise ValueError(f"G-code no finito, renglón {cantidad}")
                continue
            modal = codigo
            anterior = list(posicion.values())
            for eje in "XYZ":
                if eje in valores:
                    posicion[eje] = valores[eje] + (origen[eje] if absoluto else posicion[eje])
            delta = 0.0
            if "E" in valores:
                es_absoluta = absoluto if extrusion_absoluta is None else extrusion_absoluta
                delta = valores["E"] - e if es_absoluta else valores["E"]
                e = valores["E"] if es_absoluta else e + delta
            if not all(math.isfinite(v) for v in (*posicion.values(), e, delta, *origen.values())):
                raise ValueError(f"G-code no finito, renglón {cantidad}")
            movimientos += 1
            arcos += codigo in ("G2.0", "G3.0")
            if delta > 0:
                extruido += delta
                if not math.isfinite(extruido):
                    raise ValueError(f"G-code no finito, renglón {cantidad}")
                capas.add(posicion["Z"])
                final = list(posicion.values())
                bajos = list(map(min, anterior, final))
                altos = list(map(max, anterior, final))
                minima = bajos if minima is None else list(map(min, minima, bajos))
                maxima = altos if maxima is None else list(map(max, maxima, altos))
    return {"bytes": len(contenido), "lines": cantidad, "moves": movimientos, "arcs": arcos,
            "extrude_mm": extruido, "layers": len(capas), "bbox": None if minima is None else [minima, maxima],
            "units": unidad}
