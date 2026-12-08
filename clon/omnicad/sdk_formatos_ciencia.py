"""Lectores de datos científicos de tareas nativas, sin Qt ni OCC."""
import io
import math
import re
from dataclasses import dataclass
from urllib.parse import unquote

import numpy as np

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


# Límites compartidos por los lectores de rejillas.
TOPE_PUNTOS = 20_000_000
TOPE_CELDAS = 20_000_000
TOPE_CAMPOS = 64
TOPE_COMPONENTES = 9
TOPE_DESCOMPRIMIDO = 2**30


@dataclass
class Campo:
    asociacion: str
    valores: np.ndarray


@dataclass
class Rejilla:
    puntos: np.ndarray
    conectividad: np.ndarray
    desplazamientos: np.ndarray
    tipos: np.ndarray
    campos: dict[str, Campo]

    def __post_init__(self):
        n, c = len(self.puntos), len(self.tipos)
        if n > TOPE_PUNTOS or c > TOPE_CELDAS:
            raise ValueError("Rejilla: demasiados puntos o celdas")
        if self.puntos.shape != (n, 3) or not np.isfinite(self.puntos).all():
            raise ValueError("Rejilla: puntos inválidos")
        d, indices = self.desplazamientos, self.conectividad
        if (d.shape != (c + 1,) or d[0] != 0 or d[-1] != len(indices)
                or np.any(d[1:] <= d[:-1])):
            raise ValueError("Rejilla: desplazamientos inválidos")
        if indices.ndim != 1 or (indices.size and (indices.min() < 0 or indices.max() >= n)):
            raise ValueError("Rejilla: índice fuera de rango")
        cantidades = {"point": 0, "cell": 0}
        for campo in self.campos.values():
            if campo.asociacion not in cantidades:
                raise ValueError("Rejilla: asociación inválida")
            cantidades[campo.asociacion] += 1
            valores = campo.valores
            if (cantidades[campo.asociacion] > TOPE_CAMPOS or valores.ndim != 2
                    or valores.shape[0] != (n if campo.asociacion == "point" else c)
                    or not 1 <= valores.shape[1] <= TOPE_COMPONENTES or not np.isfinite(valores).all()):
                raise ValueError("Rejilla: campo inválido")

    def resumen(self):
        codigos, cantidades = np.unique(self.tipos, return_counts=True)
        caja = [self.puntos.min(axis=0).tolist(), self.puntos.max(axis=0).tolist()] if len(self.puntos) else None
        salida = {"points": len(self.puntos), "cells": len(self.tipos), "bbox": caja,
                  "cell_types": {str(int(k)): int(v) for k, v in zip(codigos, cantidades)},
                  "point_fields": [], "cell_fields": []}
        for nombre, campo in self.campos.items():
            v = campo.valores
            salida[f"{campo.asociacion}_fields"].append({"name": nombre, "components": v.shape[1],
                "min": float(v.min()) if v.size else None, "max": float(v.max()) if v.size else None})
        return salida


_TIPOS_VTK = {"bit": "u1", "unsigned_char": "u1", "char": "i1", "unsigned_short": "u2", "short": "i2",
              "unsigned_int": "u4", "int": "i4", "unsigned_long": "u8", "long": "i8", "float": "f4",
              "double": "f8", "vtktypeint64": "i8", "vtktypeint32": "i4",
              "vtktypeuint64": "u8", "vtktypeuint32": "u4"}
_TOKEN = re.compile(rb"\S+")
_ESPACIO = re.compile(rb"\s*")


def _cantidad(texto, tope):
    try:
        n = int(texto)
    except (ValueError, OverflowError):
        raise ValueError("VTK: cantidad inválida") from None
    if not 0 <= n <= tope:
        raise ValueError("VTK: cantidad fuera del tope")
    return n


class _LectorVTK:
    def __init__(self, contenido):
        self.contenido = contenido
        self.pos = 0
        self.binario = False
        self.presupuesto = TOPE_DESCOMPRIMIDO

    def linea(self):
        self.pos = _ESPACIO.match(self.contenido, self.pos).end()
        if self.pos == len(self.contenido):
            return []
        fin = self.contenido.find(b"\n", self.pos)
        fin = len(self.contenido) if fin < 0 else fin
        try:
            texto = self.contenido[self.pos:fin].decode("utf-8").split()
        except UnicodeError:
            raise ValueError("VTK: encabezado inválido") from None
        self.pos = min(fin + 1, len(self.contenido))
        return texto

    def matriz(self, tipo, n, destino):
        if tipo not in _TIPOS_VTK:
            raise ValueError("VTK: tipo de dato desconocido")
        dtype = np.dtype(">" + _TIPOS_VTK[tipo])
        destino = np.dtype(destino)
        coste = n * max(dtype.itemsize, destino.itemsize)
        if n < 0 or coste > self.presupuesto:
            raise ValueError("VTK: datos superan el tope")
        self.presupuesto -= coste
        if self.binario:
            largo = (n + 7) // 8 if tipo == "bit" else n * dtype.itemsize
            if largo > len(self.contenido) - self.pos:
                raise ValueError("VTK: bloque binario truncado")
            if tipo == "bit":
                origen = np.frombuffer(self.contenido, dtype="u1", count=largo, offset=self.pos)
                valores = np.unpackbits(origen, count=n)
            else:
                valores = np.frombuffer(self.contenido, dtype=dtype, count=n, offset=self.pos)
            self.pos += largo
        else:
            if n > len(self.contenido) - self.pos:
                raise ValueError("VTK: bloque ASCII truncado")
            entero = dtype.kind in "iu"
            rango = np.iinfo(dtype) if entero else None

            def numeros():
                for _ in range(n):
                    self.pos = _ESPACIO.match(self.contenido, self.pos).end()
                    m = _TOKEN.match(self.contenido, self.pos)
                    if m is None:
                        raise ValueError("VTK: bloque ASCII truncado")
                    self.pos = m.end()
                    v = int(m[0]) if entero else float(m[0])
                    if entero and not rango.min <= v <= rango.max:
                        raise ValueError("VTK: entero fuera de rango")
                    yield v
            try:
                with np.errstate(over="ignore", invalid="ignore"):
                    valores = np.fromiter(numeros(), dtype=dtype, count=n)
            except (ValueError, OverflowError):
                raise ValueError("VTK: números ASCII inválidos") from None
        if tipo == "bit" and valores.size and valores.max() > 1:
            raise ValueError("VTK: bit inválido")
        if destino.kind in "iu":
            if valores.dtype.kind not in "iu":
                raise ValueError("VTK: se esperaba un entero")
            rango = np.iinfo(destino)
            if valores.size and (int(valores.min()) < rango.min or int(valores.max()) > rango.max):
                raise ValueError("VTK: entero fuera de rango")
        salida = valores.astype(destino, copy=False)
        if destino.kind == "f" and not np.isfinite(salida).all():
            raise ValueError("VTK: número no finito")
        return salida

    def encabezado_datos(self):
        linea = self.linea()
        while linea == ["METADATA"]:
            self.metadatos()
            linea = self.linea()
        return linea

    def metadatos(self):
        # VTK separa el bloque METADATA del siguiente encabezado por una línea vacía.
        while self.pos < len(self.contenido):
            fin = self.contenido.find(b"\n", self.pos)
            fin = len(self.contenido) if fin < 0 else fin
            vacia = not self.contenido[self.pos:fin].strip()
            self.pos = min(fin + 1, len(self.contenido))
            if vacia:
                return


def _celdas_vtk(lector, encabezado, moderno):
    n = _cantidad(encabezado[1], TOPE_CELDAS + int(moderno))
    largo = _cantidad(encabezado[2], TOPE_DESCOMPRIMIDO // 8)
    if moderno:
        linea = lector.linea()
        if len(linea) != 2 or linea[0] != "OFFSETS" or n == 0:
            raise ValueError("VTK: faltan desplazamientos")
        desplazamientos = lector.matriz(linea[1], n, "i8")
        linea = lector.linea()
        if len(linea) != 2 or linea[0] != "CONNECTIVITY":
            raise ValueError("VTK: falta conectividad")
        indices = lector.matriz(linea[1], largo, "i8")
    else:
        if largo < n:
            raise ValueError("VTK: celdas truncadas")
        bruto = lector.matriz("int", largo, "i8")
        desplazamientos = np.empty(n + 1, dtype="i8")
        indices = np.empty(largo - n, dtype="i8")
        pos = usado = 0
        desplazamientos[0] = 0
        for i in range(n):
            if pos >= largo:
                raise ValueError("VTK: celdas truncadas")
            cantidad = int(bruto[pos])
            pos += 1
            if cantidad <= 0 or pos + cantidad > largo or usado + cantidad > len(indices):
                raise ValueError("VTK: tamaño de celda inválido")
            indices[usado:usado + cantidad] = bruto[pos:pos + cantidad]
            usado += cantidad
            pos += cantidad
            desplazamientos[i + 1] = usado
        if pos != largo or usado != len(indices):
            raise ValueError("VTK: conectividad sobrante")
    if (desplazamientos[0] != 0 or desplazamientos[-1] != len(indices)
            or np.any(desplazamientos[1:] <= desplazamientos[:-1])):
        raise ValueError("VTK: desplazamientos inválidos")
    return indices, desplazamientos


def _campo_vtk(lector, campos, nombre, tipo, componentes, cantidad, asociacion):
    nombre = unquote(nombre)
    if (not nombre or nombre in campos or not 1 <= componentes <= TOPE_COMPONENTES
            or sum(c.asociacion == asociacion for c in campos.values()) >= TOPE_CAMPOS):
        raise ValueError("VTK: nombre o componentes inválidos")
    valores = lector.matriz(tipo, cantidad * componentes, "f8").reshape(cantidad, componentes)
    campos[nombre] = Campo(asociacion, valores)


def leer_vtk(contenido):
    """VTK legacy 2.0–5.1, ASCII o big-endian, sin usar vtk."""
    lector = _LectorVTK(contenido)
    cabecera = lector.linea()
    if len(cabecera) != 5 or cabecera[:4] != ["#", "vtk", "DataFile", "Version"]:
        raise ValueError("VTK: encabezado inválido")
    if cabecera[4] not in ("2.0", "3.0", "4.0", "4.1", "4.2", "5.0", "5.1"):
        raise ValueError("VTK: versión no disponible")
    moderno = cabecera[4] in ("5.0", "5.1")
    # El título puede estar vacío, a diferencia de los otros encabezados.
    fin = contenido.find(b"\n", lector.pos)
    if fin < 0:
        raise ValueError("VTK: falta título")
    lector.pos = fin + 1
    modo = lector.linea()
    if modo not in (["ASCII"], ["BINARY"]):
        raise ValueError("VTK: modo inválido")
    lector.binario = modo == ["BINARY"]
    conjunto = lector.linea()
    if len(conjunto) != 2 or conjunto[0] != "DATASET":
        raise ValueError("VTK: falta DATASET")
    if conjunto[1] not in ("UNSTRUCTURED_GRID", "POLYDATA"):
        raise ValueError(f"No disponible: VTK {conjunto[1]}; usá UNSTRUCTURED_GRID o POLYDATA")
    poligonos = conjunto[1] == "POLYDATA"
    linea = lector.linea()
    if len(linea) != 3 or linea[0] != "POINTS":
        raise ValueError("VTK: faltan puntos")
    n = _cantidad(linea[1], TOPE_PUNTOS)
    puntos = lector.matriz(linea[2], n * 3, "f8").reshape(n, 3)
    grupos = {}
    tipos = None
    campos = {}
    asociacion, cantidad = None, 0
    codigos = {"VERTICES": 1, "LINES": 4, "POLYGONS": 7, "TRIANGLE_STRIPS": 6}
    while linea := lector.linea():
        clave = linea[0]
        if clave == "METADATA" and len(linea) == 1:
            lector.metadatos()
        elif clave in (codigos if poligonos else ("CELLS",)) and len(linea) == 3 and asociacion is None:
            if clave in grupos:
                raise ValueError("VTK: celdas repetidas")
            grupos[clave] = _celdas_vtk(lector, linea, moderno)
            if sum(len(d) - 1 for _, d in grupos.values()) > TOPE_CELDAS:
                raise ValueError("VTK: demasiadas celdas")
        elif clave == "CELL_TYPES" and not poligonos and len(linea) == 2 and tipos is None and asociacion is None:
            tipos = lector.matriz("int", _cantidad(linea[1], TOPE_CELDAS), "u1")
        elif clave in ("POINT_DATA", "CELL_DATA") and len(linea) == 2:
            asociacion = "point" if clave == "POINT_DATA" else "cell"
            cantidad = n if asociacion == "point" else sum(len(d) - 1 for _, d in grupos.values())
            if _cantidad(linea[1], max(TOPE_PUNTOS, TOPE_CELDAS)) != cantidad:
                raise ValueError("VTK: cantidad de datos incorrecta")
        elif asociacion and clave in ("SCALARS", "VECTORS", "NORMALS") and len(linea) in (3, 4):
            componentes = 3 if clave != "SCALARS" else _cantidad(linea[3], TOPE_COMPONENTES) if len(linea) == 4 else 1
            if clave == "SCALARS":
                tabla = lector.linea()
                if len(tabla) != 2 or tabla[0] != "LOOKUP_TABLE":
                    raise ValueError("VTK: falta LOOKUP_TABLE")
            elif len(linea) != 3:
                raise ValueError("VTK: vector inválido")
            _campo_vtk(lector, campos, linea[1], linea[2], componentes, cantidad, asociacion)
        elif asociacion and clave == "FIELD" and len(linea) == 3:
            for _ in range(_cantidad(linea[2], TOPE_CAMPOS)):
                campo = lector.encabezado_datos()
                if len(campo) != 4 or _cantidad(campo[2], max(TOPE_PUNTOS, TOPE_CELDAS)) != cantidad:
                    raise ValueError("VTK: FIELD incompatible")
                _campo_vtk(lector, campos, campo[0], campo[3], _cantidad(campo[1], TOPE_COMPONENTES), cantidad, asociacion)
        else:
            raise ValueError(f"VTK: bloque no disponible: {clave[:20]}")
    if poligonos:
        conexiones, offsets, clases = [], [np.array([0], dtype="i8")], []
        base = 0
        for clave, codigo in codigos.items():
            if clave in grupos:
                indices, d = grupos[clave]
                conexiones.append(indices)
                offsets.append(d[1:] + base)
                clases.append(np.full(len(d) - 1, codigo, dtype="u1"))
                base += len(indices)
        indices = np.concatenate(conexiones) if conexiones else np.empty(0, dtype="i8")
        desplazamientos = np.concatenate(offsets)
        tipos = np.concatenate(clases) if clases else np.empty(0, dtype="u1")
    else:
        indices, desplazamientos = grupos.get("CELLS", (np.empty(0, dtype="i8"), np.array([0], dtype="i8")))
        if tipos is None:
            tipos = np.empty(0, dtype="u1")
    return Rejilla(puntos, indices, desplazamientos, tipos, campos)
