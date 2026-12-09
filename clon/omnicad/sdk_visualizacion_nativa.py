"""Modelos acotados de visualización científica (P-283), sin Qt."""
import math
import random
import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from . import sdk_datos_nativos as datos

TOPE_MUESTRAS = 5000
PALETA = ((68, 1, 84), (59, 82, 139), (33, 145, 140), (94, 201, 98), (253, 231, 37))
_PROYECCIONES = {
    "xy": ((1, 0, 0), (0, 1, 0)),
    "xz": ((1, 0, 0), (0, 0, 1)),
    "yz": ((0, 1, 0), (0, 0, 1)),
    "iso": ((1 / math.sqrt(2), -1 / math.sqrt(2), 0),
            (-1 / math.sqrt(6), -1 / math.sqrt(6), 2 / math.sqrt(6))),
}


def _normalizar(v, minimo, maximo):
    if minimo == maximo:
        return .5
    ancho = maximo - minimo
    if not math.isfinite(ancho):
        escala = max(abs(minimo), abs(maximo))
        v, minimo, maximo = v / escala, minimo / escala, maximo / escala
        ancho = maximo - minimo
    return min(1., max(0., (v - minimo) / ancho))


def _color(t):
    tramo = t * (len(PALETA) - 1)
    i = min(int(tramo), len(PALETA) - 2)
    return [round(a + (b - a) * (tramo - i)) for a, b in zip(PALETA[i], PALETA[i + 1], strict=True)]


def campos_escalares(resultado):
    return [nombre for nombre, campo in resultado.rejilla().campos.items()
            if campo.valores.shape[1] == 1 and len(campo.valores)]


def _campo(resultado, nombre, proyeccion, limite):
    rejilla = resultado.rejilla()
    nombres = campos_escalares(resultado)
    if nombre is None and nombres:
        nombre = nombres[0]
    if nombre not in nombres:
        raise ValueError("No disponible: campo escalar vacío o inválido")
    campo = rejilla.campos[nombre]
    valores = campo.valores[:, 0]
    total = len(valores)
    indices = np.linspace(0, total - 1, min(total, limite), dtype=np.int64)
    minimo, maximo = float(valores.min()), float(valores.max())
    caja = np.asarray(resultado.resumen["bbox"], dtype=float)
    escala = float(np.abs(caja).max()) or 1.
    caja = caja / escala
    centro = caja.mean(axis=0)
    ancho = float(np.ptp(caja, axis=0).max()) or 1.
    matriz = np.asarray(_PROYECCIONES[proyeccion])
    esquinas = np.asarray([[x, y, z] for x in caja[:, 0] for y in caja[:, 1] for z in caja[:, 2]])
    marco = ((esquinas - centro) / ancho) @ matriz.T
    medio = (marco.min(axis=0) + marco.max(axis=0)) / 2
    amplitud = float(np.ptp(marco, axis=0).max()) or 1.
    if campo.asociacion == "point":
        puntos = (rejilla.puntos[indices] / escala - centro) / ancho
    else:
        puntos = []
        for i in indices:
            a, b = map(int, rejilla.desplazamientos[i:i + 2])
            suma = np.zeros(3)
            for inicio in range(a, b, 4096):
                ids = rejilla.conectividad[inicio:min(inicio + 4096, b)]
                suma += ((rejilla.puntos[ids] / escala - centro) / ancho).sum(axis=0)
            puntos.append(suma / (b - a))
        puntos = np.asarray(puntos)
    proyectados = (puntos @ matriz.T - medio) / amplitud
    muestras = []
    for i, (u, v) in zip(indices, proyectados, strict=True):
        valor = float(valores[i])
        muestras.append([int(i), float(u), float(v), valor, _color(_normalizar(valor, minimo, maximo))])
    return {"kind": "field", "field": nombre, "association": campo.asociacion, "projection": proyeccion,
            "range": [minimo, maximo], "total": total, "shown": len(muestras), "sampled": len(muestras) < total,
            "samples": muestras}


def _csv(resultado, x_columna, y_columna, limite):
    encabezado = resultado.resumen["header"]
    y_columna = 0 if y_columna is None else y_columna
    for columna in (y_columna,) if x_columna is None else (x_columna, y_columna):
        if type(columna) is not int or not 0 <= columna < len(encabezado):
            raise ValueError("Columna inválida")
    filas = datos._filas(resultado.contenido)
    next(filas)
    azar = random.Random(0)
    muestras = []
    validas = total = 0
    x_min = y_min = math.inf
    x_max = y_max = -math.inf
    for total, fila in enumerate(filas, 1):
        try:
            x = float(total if x_columna is None else fila[x_columna])
            y = float(fila[y_columna])
        except (ValueError, OverflowError):
            continue
        if not math.isfinite(x) or not math.isfinite(y):
            continue
        validas += 1
        x_min, x_max = min(x_min, x), max(x_max, x)
        y_min, y_max = min(y_min, y), max(y_max, y)
        if len(muestras) < limite:
            muestras.append([total, x, y])
        else:
            i = azar.randrange(validas)
            if i < limite:
                muestras[i] = [total, x, y]
    if not validas:
        raise ValueError("No disponible: sin pares numéricos")
    muestras.sort()
    for muestra in muestras:
        _, x, y = muestra
        muestra.extend((_normalizar(x, x_min, x_max), _normalizar(y, y_min, y_max)))
    return {"kind": "csv", "x_column": x_columna, "y_column": y_columna,
            "x_label": "Fila" if x_columna is None else encabezado[x_columna], "y_label": encabezado[y_columna],
            "x_range": [x_min, x_max], "y_range": [y_min, y_max], "total": total, "valid": validas,
            "omitted": total - validas, "shown": len(muestras), "sampled": len(muestras) < validas,
            "samples": muestras}


def visualizar(resultado, *, field=None, projection="iso", x_column=None, y_column=None, limit=2000):
    """Prepara un modelo de puntos sin interpolar ni modificar los datos."""
    if type(limit) is not int or not 1 <= limit <= TOPE_MUESTRAS:
        raise ValueError("Límite de muestras inválido")
    if not isinstance(resultado, datos.Datos):
        raise ValueError("No disponible: se necesitan datos")
    if resultado.formato == "csv":
        if field is not None or projection != "iso":
            raise ValueError("Opciones de rejilla no válidas para CSV")
        return _csv(resultado, x_column, y_column, limit)
    if resultado.formato in ("vtk", "vtu"):
        if projection not in _PROYECCIONES or x_column is not None or y_column is not None:
            raise ValueError("Opciones de proyección inválidas")
        return _campo(resultado, field, projection, limit)
    raise ValueError("No disponible: formato sin gráfico")


def _etiqueta(texto):
    return " ".join("".join(c for c in texto[:240] if not unicodedata.category(c).startswith("C")
                            and c not in "\ufffe\uffff").split())[:60]


def svg(modelo, *, fondo="#ffffff", texto="#202020", borde="#888888", acento="#2678b5"):
    """SVG autónomo, solo elementos y atributos propios; los rótulos son texto."""
    if not all(re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in (fondo, texto, borde, acento)):
        raise ValueError("Color inválido")
    raiz = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "viewBox": "0 0 640 400"})

    def elemento(tipo, **atributos):
        return ET.SubElement(raiz, tipo, {k.replace("_", "-"): str(v) for k, v in atributos.items()})

    def rotulo(x, y, valor, ancla="start"):
        elemento("text", x=x, y=y, fill=texto, font_size=13, text_anchor=ancla).text = _etiqueta(str(valor))

    def punto(x, y, color):
        elemento("circle", cx=f"{x:.3f}", cy=f"{y:.3f}", r=2.6, fill=color)

    elemento("rect", width=640, height=400, fill=fondo)
    elemento("rect", x=100, y=45, width=500, height=250, fill="none", stroke=borde)
    if modelo["kind"] == "field":
        rotulo(350, 27, f"{modelo['field']} · {modelo['projection']} · "
               + ("Puntos" if modelo["association"] == "point" else "Centros de celdas"), "middle")
        for _, u, v, _, rgb in modelo["samples"]:
            punto(350 + u * 238, 170 - v * 238, "#%02x%02x%02x" % tuple(rgb))
        for i in range(50):
            elemento("rect", x=100 + i * 10, y=310, width=10, height=14,
                     fill="#%02x%02x%02x" % tuple(_color(i / 49)))
        minimo, maximo = modelo["range"]
        rotulo(100, 344, f"{minimo:.6g}")
        rotulo(600, 344, f"{maximo:.6g}", "end")
    else:
        rotulo(350, 27, modelo["y_label"], "middle")
        for _, _, _, u, v in modelo["samples"]:
            punto(104 + 492 * u, 291 - 242 * v, acento)
        rotulo(350, 344, modelo["x_label"], "middle")
        rotulo(100, 314, f"{modelo['x_range'][0]:.6g}")
        rotulo(600, 314, f"{modelo['x_range'][1]:.6g}", "end")
        rotulo(92, 50, f"{modelo['y_range'][1]:.6g}", "end")
        rotulo(92, 295, f"{modelo['y_range'][0]:.6g}", "end")
    resumen = f"{modelo['shown']} de {modelo['total']} · "
    resumen += f"{modelo['omitted']} omitidas" if modelo["kind"] == "csv" else "Sin interpolación"
    rotulo(350, 380, resumen, "middle")
    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True)


def exportar_svg(modelo, ruta):
    ruta = Path(ruta)
    if ruta.suffix.lower() != ".svg":
        raise ValueError("Elegí un archivo .svg")
    contenido = svg(modelo)
    with ruta.open("xb") as archivo:
        archivo.write(contenido)
    return ruta
