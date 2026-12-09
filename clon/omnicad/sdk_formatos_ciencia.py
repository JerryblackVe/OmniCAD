"""Lectores de datos científicos de tareas nativas, sin Qt ni OCC."""
import base64
import binascii
import io
import math
import re
import xml.etree.ElementTree as ET
import zlib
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
# Presupuesto de memoria (P-286): el pico al leer una rejilla no pasa de este múltiplo de lo que retiene,
# sin contar la entrada que ya tiene quien llama. Medido antes → después: VTU binary 4,15× → 1,5×,
# raw+zlib 2,19× → 1,5×, VTK con muchas celdas 1,95× → 1,0×.
FACTOR_PICO_MEMORIA = 1.75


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
                  "cell_types": {str(int(k)): int(v) for k, v in zip(codigos, cantidades, strict=True)},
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
_FIN_BLOQUE_VTK = re.compile(
    rb"\r?\n\s*(?:\Z|(?:METADATA|CONNECTIVITY|VERTICES|LINES|POLYGONS|TRIANGLE_STRIPS|"
    rb"CELLS|CELL_TYPES|POINT_DATA|CELL_DATA|SCALARS|VECTORS|NORMALS|FIELD)(?=\s|\Z)|"
    rb"[^\s\x00-\x1f]+[ \t]+\d+[ \t]+\d+[ \t]+(?:"
    + b"|".join(tipo.encode("ascii") for tipo in _TIPOS_VTK)
    + rb")[ \t]*\r?(?:\n|\Z))"
)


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
            if n and tipo in ("long", "unsigned_long"):
                dtype = np.dtype(f">{dtype.kind}{self.ancho_long(n)}")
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

    def ancho_long(self, n):
        # Los escritores 32/64 bits comparten etiqueta; un salto dentro del binario no basta.
        # Si ambas fronteras parecen válidas, conservar la lectura de 64 bits anterior.
        for ancho in (8, 4):
            fin = self.pos + n * ancho
            if fin == len(self.contenido) or _FIN_BLOQUE_VTK.match(self.contenido, fin):
                return ancho
        raise ValueError("VTK: bloque long binario truncado o de ancho inválido")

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
        if not (bruto.flags.writeable and bruto.flags.owndata):
            bruto = bruto.copy()
        desplazamientos = np.empty(n + 1, dtype="i8")
        # Se compacta sobre el mismo arreglo (usado <= pos siempre): sin segunda copia de la conectividad.
        indices = bruto
        pos = usado = 0
        desplazamientos[0] = 0
        for i in range(n):
            if pos >= largo:
                raise ValueError("VTK: celdas truncadas")
            cantidad = int(bruto[pos])
            pos += 1
            if cantidad <= 0 or pos + cantidad > largo or usado + cantidad > largo - n:
                raise ValueError("VTK: tamaño de celda inválido")
            indices[usado:usado + cantidad] = bruto[pos:pos + cantidad]
            usado += cantidad
            pos += cantidad
            desplazamientos[i + 1] = usado
        if pos != largo or usado != largo - n:
            raise ValueError("VTK: conectividad sobrante")
        indices = bruto[:usado]
    if (desplazamientos[0] != 0 or desplazamientos[-1] != len(indices)
            or np.any(desplazamientos[1:] <= desplazamientos[:-1])):
        raise ValueError("VTK: desplazamientos inválidos")
    return indices, desplazamientos


def _guardar_campo(campos, nombre, campo):
    """Un nombre repetido en puntos y celdas se identifica como `point:NOMBRE` y `cell:NOMBRE` (P-288).

    Un nombre sin repetir conserva su clave simple, así las consultas existentes no cambian.
    Devuelve False si el nombre ya existe en la misma asociación."""
    prefijado = f"{campo.asociacion}:{nombre}"
    if prefijado in campos:
        return False
    previo = campos.get(nombre)
    if previo is not None:
        if previo.asociacion == campo.asociacion:
            return False
        orden = list(campos.items())  # el previo conserva su lugar: manda el orden del archivo
        campos.clear()
        campos.update((f"{previo.asociacion}:{k}" if k == nombre else k, v) for k, v in orden)
        nombre = prefijado
    campos[nombre] = campo
    return True


def _campo_vtk(lector, campos, nombre, tipo, componentes, cantidad, asociacion):
    nombre = unquote(nombre)
    if (not nombre or not 1 <= componentes <= TOPE_COMPONENTES
            or sum(c.asociacion == asociacion for c in campos.values()) >= TOPE_CAMPOS):
        raise ValueError("VTK: nombre o componentes inválidos")
    valores = lector.matriz(tipo, cantidad * componentes, "f8").reshape(cantidad, componentes)
    if not _guardar_campo(campos, nombre, Campo(asociacion, valores)):
        raise ValueError("VTK: nombre o componentes inválidos")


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


_TIPOS_VTU = {"Int8": "char", "UInt8": "unsigned_char", "Int16": "short", "UInt16": "unsigned_short",
              "Int32": "int", "UInt32": "unsigned_int", "Int64": "vtktypeint64", "UInt64": "vtktypeuint64",
              "Float32": "float", "Float64": "double"}


def _xml_vtu(contenido):
    """Separa los bytes appended raw antes de analizar el XML."""
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", contenido, re.I):
        raise ValueError("VTU: DTD o entidad prohibida")
    inicio = re.search(rb"<AppendedData\b[^>]*>", contenido)
    bruto = None
    if inicio:
        fin = contenido.rfind(b"</AppendedData>")
        marcador = _ESPACIO.match(contenido, inicio.end()).end()
        if fin < marcador or contenido[marcador:marcador + 1] != b"_":
            raise ValueError("VTU: AppendedData inválido")
        bruto = memoryview(contenido)[marcador + 1:fin]
        contenido = contenido[:inicio.end()] + b"_" + contenido[fin:]
    try:
        if b"\x00" in contenido:
            raise ValueError("VTU: XML debe ser UTF-8")
        # Por trozos y sin pasar por str: entregar todo de golpe duplica el pico (51 MB de entrada: 119 MB, así 52).
        analizador = ET.XMLParser(encoding="utf-8")
        vista = memoryview(contenido)
        for i in range(0, len(vista), 1 << 16):
            analizador.feed(vista[i:i + (1 << 16)])
        raiz = analizador.close()
    except (ET.ParseError, UnicodeError):
        raise ValueError("VTU: XML inválido") from None
    return raiz, bruto


def _largo64(n):
    return 4 * ((n + 2) // 3)


class _BloqueVTU:
    def __init__(self, contenido, codificado, cabecera):
        self.contenido = contenido
        self.codificado = codificado
        self.cabecera = cabecera
        self.pos = 0

    def leer(self, n, avanzar=True):
        largo = _largo64(n) if self.codificado else n
        if n < 0 or largo > len(self.contenido) - self.pos:
            raise ValueError("VTU: bloque truncado")
        trozo = self.contenido[self.pos:self.pos + largo]
        if self.codificado:
            try:
                trozo = base64.b64decode(trozo, validate=True)
            except (ValueError, binascii.Error):
                raise ValueError("VTU: base64 inválido") from None
        if len(trozo) < n or avanzar and len(trozo) != n:
            raise ValueError("VTU: tamaño de bloque inválido")
        if avanzar:
            self.pos += largo
        return trozo[:n]

    def enteros(self, n, avanzar=True):
        return np.frombuffer(self.leer(n * self.cabecera.itemsize, avanzar), dtype=self.cabecera)


class _LectorVTU:
    def __init__(self, raiz, bruto):
        orden = {"LittleEndian": "<", "BigEndian": ">"}.get(raiz.get("byte_order"))
        cabecera = {"UInt32": "u4", "UInt64": "u8"}.get(raiz.get("header_type", "UInt32"))
        compresor = raiz.get("compressor")
        if orden is None or cabecera is None or compresor not in (None, "vtkZLibDataCompressor"):
            raise ValueError("VTU: codificación no disponible")
        self.orden = orden
        self.cabecera = np.dtype(orden + cabecera)
        self.comprimido = compresor is not None
        self.restante = TOPE_DESCOMPRIMIDO
        self.bruto = bruto
        apendice = raiz.find("AppendedData")
        self.codificado = apendice is not None and apendice.get("encoding") == "base64"
        if apendice is not None and apendice.get("encoding") not in ("base64", "raw"):
            raise ValueError("VTU: AppendedData no disponible")

    def reservar(self, n):
        if not 0 <= n <= self.restante:
            raise ValueError("VTU: datos superan el tope")
        self.restante -= n

    def bloque(self, elemento):
        modo = elemento.get("format", "ascii")
        if modo == "binary":
            contenido = re.sub(rb"\s+", b"", (elemento.text or "").encode("ascii"))
            elemento.text = None
            return _BloqueVTU(contenido, True, self.cabecera)
        if modo == "appended" and self.bruto is not None:
            offset = _cantidad(elemento.get("offset", ""), len(self.bruto))
            return _BloqueVTU(self.bruto[offset:], self.codificado, self.cabecera)
        raise ValueError("VTU: formato de datos no disponible")

    def binario(self, bloque, dtype, destino, cantidad):
        ancho = self.cabecera.itemsize
        if self.comprimido:
            n, tam, ultimo = map(int, bloque.enteros(3, False))
            if n == 0:
                total = 0
            else:
                if not 0 < tam <= TOPE_DESCOMPRIMIDO or not 0 <= ultimo <= tam:
                    raise ValueError("VTU: encabezado zlib inválido")
                total = (n - 1) * tam + (ultimo or tam)
            if total > self.restante or n > self.restante or (3 + n) * ancho > TOPE_DESCOMPRIMIDO:
                raise ValueError("VTU: datos superan el tope")
        else:
            total = int(bloque.enteros(1, False)[0])
        if total % dtype.itemsize or cantidad is not None and total != cantidad * dtype.itemsize:
            raise ValueError("VTU: tamaño de matriz inválido")
        self.reservar(max(total, total // dtype.itemsize * destino.itemsize))
        if not self.comprimido:
            return memoryview(bloque.leer(ancho + total))[ancho:]
        tamanos = bloque.enteros(3 + n)[3:]
        comprimido = bloque.leer(sum(map(int, tamanos)))
        salida = bytearray()
        pos = 0
        for i, largo in enumerate(tamanos):
            largo = int(largo)
            esperado = tam if i < n - 1 else (ultimo or tam)
            descompresor = zlib.decompressobj()
            try:
                datos = descompresor.decompress(comprimido[pos:pos + largo], esperado + 1)
            except zlib.error:
                raise ValueError("VTU: bloque zlib inválido") from None
            if len(datos) != esperado or not descompresor.eof or descompresor.unused_data:
                raise ValueError("VTU: tamaño zlib inválido")
            salida.extend(datos)
            pos += largo
        return salida

    def matriz(self, elemento, destino, cantidad=None):
        tipo = _TIPOS_VTU.get(elemento.get("type"))
        if tipo is None:
            raise ValueError("VTU: tipo de dato desconocido")
        dtype = np.dtype(self.orden + _TIPOS_VTK[tipo])
        destino = np.dtype(destino)
        if elemento.get("format", "ascii") == "ascii":
            contenido = (elemento.text or "").encode("utf-8")
            elemento.text = None
            if cantidad is None:
                cantidad = sum(1 for _ in _TOKEN.finditer(contenido))
            self.reservar(cantidad * max(dtype.itemsize, destino.itemsize))
            lector = _LectorVTK(contenido)
            valores = lector.matriz(tipo, cantidad, destino)
            if _TOKEN.search(contenido, lector.pos):
                raise ValueError("VTU: datos ASCII sobrantes")
            return valores
        datos = self.binario(self.bloque(elemento), dtype, destino, cantidad)
        valores = np.frombuffer(datos, dtype=dtype)
        if destino.kind in "iu":
            rango = np.iinfo(destino)
            if valores.dtype.kind not in "iu" or (valores.size and
                    (int(valores.min()) < rango.min or int(valores.max()) > rango.max)):
                raise ValueError("VTU: entero fuera de rango")
        salida = valores.astype(destino, copy=False)
        if destino.kind == "f" and not np.isfinite(salida).all():
            raise ValueError("VTU: número no finito")
        return salida


def _pieza_vtu(lector, pieza, n, c):
    puntos = pieza.findall("Points/DataArray")
    if len(puntos) != 1 or puntos[0].get("NumberOfComponents", "1") != "3":
        raise ValueError("VTU: puntos inválidos")
    puntos = lector.matriz(puntos[0], "f8", n * 3).reshape(n, 3)
    celdas = pieza.findall("Cells/DataArray")
    por_nombre = {a.get("Name"): a for a in celdas}
    if len(celdas) != 3 or set(por_nombre) != {"connectivity", "offsets", "types"}:
        raise ValueError("VTU: celdas inválidas")
    finales = lector.matriz(por_nombre["offsets"], "i8", c)
    largo = int(finales[-1]) if c else 0
    if largo < 0 or largo > TOPE_DESCOMPRIMIDO // 8:
        raise ValueError("VTU: conectividad fuera del tope")
    indices = lector.matriz(por_nombre["connectivity"], "i8", largo)
    offsets = np.concatenate((np.array([0], dtype="i8"), finales))
    tipos = lector.matriz(por_nombre["types"], "u1", c)
    campos = {}
    for etiqueta, asociacion, cantidad in (("PointData", "point", n), ("CellData", "cell", c)):
        arreglos = pieza.findall(f"{etiqueta}/DataArray")
        if len(arreglos) > TOPE_CAMPOS:
            raise ValueError("VTU: demasiados campos")
        for arreglo in arreglos:
            nombre = arreglo.get("Name")
            k = _cantidad(arreglo.get("NumberOfComponents", "1"), TOPE_COMPONENTES)
            if not nombre or not k:
                raise ValueError("VTU: campo inválido")
            valores = lector.matriz(arreglo, "f8", cantidad * k).reshape(cantidad, k)
            if not _guardar_campo(campos, nombre, Campo(asociacion, valores)):
                raise ValueError("VTU: campo inválido")
    return Rejilla(puntos, indices, offsets, tipos, campos)


def leer_vtu(contenido):
    """VTU UnstructuredGrid: ASCII, binary y appended raw/base64."""
    raiz, bruto = _xml_vtu(contenido)
    if raiz.tag != "VTKFile" or raiz.get("type") != "UnstructuredGrid":
        raise ValueError("No disponible: VTU requiere UnstructuredGrid")
    lector = _LectorVTU(raiz, bruto)
    piezas = raiz.findall("UnstructuredGrid/Piece")
    if not piezas:
        raise ValueError("VTU: faltan piezas")
    rejillas, npuntos, nceldas = [], 0, 0
    for pieza in piezas:
        n = _cantidad(pieza.get("NumberOfPoints", ""), TOPE_PUNTOS - npuntos)
        c = _cantidad(pieza.get("NumberOfCells", ""), TOPE_CELDAS - nceldas)
        rejilla = _pieza_vtu(lector, pieza, n, c)
        rejillas.append(rejilla)
        npuntos += n
        nceldas += c
    return rejillas[0] if len(rejillas) == 1 else _unir_piezas(rejillas)


def _unir_piezas(rejillas):
    """Une las piezas soltando cada arreglo de origen apenas se copia: el pico no duplica todo."""
    campos = rejillas[0].campos
    firmas = {k: (v.asociacion, v.valores.shape[1]) for k, v in campos.items()}
    for r in rejillas:
        if {k: (v.asociacion, v.valores.shape[1]) for k, v in r.campos.items()} != firmas:
            raise ValueError("VTU: campos distintos entre piezas")
    bases = np.cumsum([0] + [len(r.puntos) for r in rejillas[:-1]])
    largos = np.cumsum([0] + [len(r.conectividad) for r in rejillas[:-1]])
    puntos = np.concatenate([r.puntos for r in rejillas])
    tipos = np.concatenate([r.tipos for r in rejillas])
    indices = np.concatenate([r.conectividad for r in rejillas])
    offsets = np.concatenate([np.array([0], dtype="i8")] + [r.desplazamientos[1:] for r in rejillas])
    a = ncel = 0
    for r, base, largo in zip(rejillas, bases, largos, strict=True):
        b = a + len(r.conectividad)
        indices[a:b] += base
        offsets[1 + ncel:1 + ncel + len(r.tipos)] += largo
        ncel += len(r.tipos)
        a = b
        r.puntos = r.tipos = r.conectividad = r.desplazamientos = None
    unidos = {}
    for k, v in list(campos.items()):
        unidos[k] = Campo(v.asociacion, np.concatenate([r.campos[k].valores for r in rejillas]))
        for r in rejillas:
            del r.campos[k]
    return Rejilla(puntos, indices, offsets, tipos, unidos)
