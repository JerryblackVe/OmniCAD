"""P-274: datos científicos validados, sin Qt ni geometría."""
import csv
import io
import json
import math
import stat
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

TOPE_JSON = 64 * 2**20
TOPE_CSV = 256 * 2**20
TOPE_3MF = TOPE_BREP = TOPE_GCODE = TOPE_VTK = TOPE_VTU = 256 * 2**20
TOPE_LECTURA_JSON = 2**20
TOPE_PROFUNDIDAD = 64
TOPE_COLUMNAS = 1000
TOPE_FILAS = 5_000_000


class SalidaDemasiadoGrande(ValueError):
    pass


class _Pares(list):
    """Distingue objetos de listas hasta validar sus claves con la ruta."""


def _validar_json(valor, ruta="$", profundidad=0):
    from .sdk_paquetes_nativos import _objeto

    if isinstance(valor, list):
        if profundidad >= TOPE_PROFUNDIDAD:
            raise ValueError(f"JSON profundo en {ruta}")
        if isinstance(valor, _Pares):
            try:
                objeto = _objeto(valor)
            except ValueError:
                raise ValueError(f"Clave repetida en {ruta}") from None
            for k in objeto:
                _validar_json(k, _ruta(ruta, k), profundidad + 1)
            return {k: _validar_json(v, _ruta(ruta, k), profundidad + 1) for k, v in objeto.items()}
        return [_validar_json(v, _ruta(ruta, i), profundidad + 1) for i, v in enumerate(valor)]
    if type(valor) is float and not math.isfinite(valor):
        raise ValueError(f"Número no finito en {ruta}")
    if isinstance(valor, str):
        try:
            valor.encode("utf-8")
        except UnicodeError:
            raise ValueError(f"Texto inválido en {ruta}") from None
    return valor


def _ruta(ruta, clave):
    texto = f"{ruta}[{json.dumps(clave, ensure_ascii=True)}]"
    return texto if len(texto) <= 80 else texto[:77] + "..."


def _json(datos):
    try:
        valor = json.loads(datos.decode("utf-8"), object_pairs_hook=_Pares)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido, fila {exc.lineno}") from None
    except UnicodeError:
        raise ValueError("JSON no es UTF-8") from None
    except RecursionError:
        raise ValueError("JSON profundo en $") from None
    except ValueError:
        raise ValueError("Número JSON inválido en $") from None
    return _validar_json(valor)


def _filas(datos):
    with io.TextIOWrapper(io.BytesIO(datos), encoding="utf-8-sig", newline="") as texto:
        lector = csv.reader(texto, strict=True)
        try:
            for fila in lector:
                yield fila
        except UnicodeError:
            raise ValueError(f"CSV no es UTF-8, fila {lector.line_num + 1}") from None
        except csv.Error:
            raise ValueError(f"CSV inválido, fila {lector.line_num}") from None


def _resumen_csv(datos):
    filas = _filas(datos)
    encabezado = next(filas, None)
    if not encabezado or not all(c.strip() for c in encabezado):
        raise ValueError("CSV sin encabezado, fila 1")
    columnas = len(encabezado)
    if columnas > TOPE_COLUMNAS:
        raise ValueError("CSV: demasiadas columnas, fila 1")
    cantidad = 0
    for cantidad, fila in enumerate(filas, 1):
        if cantidad > TOPE_FILAS:
            raise ValueError(f"CSV: demasiadas filas, fila {cantidad + 1}")
        if len(fila) != columnas:
            raise ValueError(f"CSV: columnas distintas, fila {cantidad + 1}")
    return {"rows": cantidad, "columns": columnas, "header": encabezado}


@dataclass(frozen=True)
class Datos:
    formato: str
    contenido: bytes
    resumen: dict
    _rejilla: object = None

    def rejilla(self):
        if self._rejilla is None:
            raise ValueError("La salida no es una rejilla")
        return self._rejilla

    def leer(self, desplazamiento=0, limite=100, field=None):
        if field is not None and self.formato not in ("vtk", "vtu"):
            raise ValueError("Field requiere una rejilla")
        if self.formato == "json":
            if len(self.contenido) > TOPE_LECTURA_JSON:
                raise SalidaDemasiadoGrande("JSON demasiado grande: exportalo")
            return _json(self.contenido)
        if type(desplazamiento) is not int or desplazamiento < 0 or type(limite) is not int or not 1 <= limite <= 1000:
            raise ValueError("Página de datos inválida")
        if self.formato == "gcode":
            from .sdk_formatos_ciencia import renglones_gcode

            if desplazamiento >= self.resumen["lines"]:
                return []
            return list(islice(renglones_gcode(self.contenido), desplazamiento, desplazamiento + limite))
        if self.formato in ("vtk", "vtu"):
            rejilla = self.rejilla()
            if field is not None and field not in rejilla.campos:
                raise ValueError(f"Campo desconocido: {field}")
            valores = rejilla.puntos if field is None else rejilla.campos[field].valores
            return valores[desplazamiento:desplazamiento + limite].tolist()
        if desplazamiento >= self.resumen["rows"]:
            return []
        return list(islice(_filas(self.contenido), desplazamiento + 1, desplazamiento + 1 + limite))

    def exportar(self, ruta):
        ruta = Path(ruta)
        if ruta.suffix.lower() != f".{self.formato}":
            raise ValueError(f"Exportá como .{self.formato}")
        ruta.write_bytes(self.contenido)
        return ruta


def leer_datos(ruta, formato):
    """Lee un archivo regular acotado; conserva bytes validados, no rutas del motor."""
    tope = {"json": TOPE_JSON, "csv": TOPE_CSV, "gcode": TOPE_GCODE,
            "vtk": TOPE_VTK, "vtu": TOPE_VTU}[formato]
    ruta = Path(ruta)
    try:
        estado = ruta.stat()
    except FileNotFoundError:
        raise ValueError("No se encuentra el archivo") from None
    if not stat.S_ISREG(estado.st_mode):
        raise ValueError("No es un archivo regular")
    if estado.st_size > tope:
        raise ValueError("Datos superan el tamaño permitido")
    with ruta.open("rb") as archivo:
        contenido = archivo.read(tope + 1)
    if len(contenido) > tope:
        raise ValueError("Datos superan el tamaño permitido")
    rejilla = None
    if formato == "json":
        valor = _json(contenido)
        resumen = {"keys": list(islice(valor, 50)) if isinstance(valor, dict) else []}
    elif formato == "csv":
        resumen = _resumen_csv(contenido)
    else:
        from . import sdk_formatos_ciencia as ciencia

        if formato == "gcode":
            resumen = ciencia.resumen_gcode(contenido)
        else:
            rejilla = (ciencia.leer_vtk if formato == "vtk" else ciencia.leer_vtu)(contenido)
            resumen = rejilla.resumen()
    return Datos(formato, contenido, {"bytes": len(contenido), **resumen}, rejilla)


def copiar_datos(origen, destino, formato):
    """Copia exactamente lo validado; el motor no recibe la ruta original."""
    return leer_datos(origen, formato).exportar(destino)


def vista_previa(resultado):
    """Texto acotado para la tarjeta, calculado fuera del hilo de la ventana."""
    tope = 32_000
    if resultado.formato == "json":
        if len(resultado.contenido) > TOPE_LECTURA_JSON:
            return "Previa no disponible: exportá el JSON"
        texto = json.dumps(resultado.leer(), ensure_ascii=False, indent=2)
        lineas = texto.splitlines()
        if len(lineas) > 200 or len(texto) > tope:
            return "\n".join(lineas[:199])[:tope - 2] + "\n…"
        return texto
    if resultado.formato == "gcode":
        from .sdk_formatos_ciencia import renglones_gcode

        lineas, largo = [], 0
        for linea in islice(renglones_gcode(resultado.contenido), 200):
            if largo + len(linea) + 1 > tope - 2:
                break
            lineas.append(linea)
            largo += len(linea) + 1
        if len(lineas) < resultado.resumen["lines"]:
            if len(lineas) == 200:
                lineas.pop()
            lineas.append("…")
        return "\n".join(lineas)
    if resultado.formato in ("vtk", "vtu"):
        filas = ["Campo | Asociación | Componentes | Mínimo | Máximo"]
        for asociacion, etiqueta in (("point", "Puntos"), ("cell", "Celdas")):
            for campo in resultado.resumen[f"{asociacion}_fields"]:
                nombre = " ".join(campo["name"].split())[:128]
                filas.append(f"{nombre} | {etiqueta} | {campo['components']} | {campo['min']} | {campo['max']}")
        return "\n".join(filas)[:tope]

    def celda(c):
        texto = c.replace("\r", "\\r").replace("\n", "\\n")
        return texto if len(texto) <= 128 else texto[:127] + "…"

    filas = [resultado.resumen["header"], *resultado.leer(0, 20)]
    texto = "\n".join(" | ".join(celda(c) for c in f) for f in filas)
    if len(texto) > tope or resultado.resumen["rows"] > 20:
        return texto[:tope - 2] + "\n…"
    return texto
