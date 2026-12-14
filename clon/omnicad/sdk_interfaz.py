"""SDK 1.23 (P-430): lo que un plugin muestra en la interfaz además de la tarjeta (tablas, imágenes y gráficos en un
panel, y barras de botones). Son datos validados y serializables; sin Qt."""
import json
import math
import struct
import re
from dataclasses import dataclass

_TOPE_TEXTO = 20000
_TOPE_BLOQUES = 20
_TOPE_COLUMNAS = 16
_TOPE_FILAS = 1000
_TOPE_CELDA = 200
_TOPE_VALORES = 500
_TOPE_PNG = 1 << 20        # 1 MiB
_TOPE_LADO = 2048
TOPE_BOTONES = 12
_TIPOS_GRAFICO = {"barras": "bar", "lineas": "line", "puntos": "scatter", "area": "area"}     # SDK 1.55: puntos y área
CLAVE_OCULTAS = "plugins/barras_ocultas"     # preferencia: JSON con las barras que la persona cerró


_ACCION = re.compile(r"[a-z][a-z0-9_]{0,40}")


def _accion_valida(nombre):
    """SDK 1.42: el nombre de una `@plugin.accion` del mismo plugin (el panel la llama; sin «__», que lo agrega la app)."""
    if not (isinstance(nombre, str) and _ACCION.fullmatch(nombre) and "__" not in nombre and not nombre.endswith("_")):
        raise ValueError("La acción de un panel es el nombre de una de sus `@plugin.accion`, sin prefijo")
    return nombre


def _renglon(valor):
    if valor is None:
        return ""
    if not isinstance(valor, (str, int, float, bool)):
        raise ValueError("Una celda es un texto o un número")
    return str(valor)[:_TOPE_CELDA]


@dataclass(frozen=True)
class Tabla:
    """Una tabla de un panel: `columnas` (títulos) y `filas` (cada una con un valor por columna). Hasta 16 columnas y
    1000 filas. SDK 1.42: con `al_elegir` (el nombre de una `@plugin.accion`) tocar una fila la corre con
    `{"fila": número de fila, desde 0}`, que la acción declara como campo entero."""
    columnas: tuple
    filas: tuple
    al_elegir: str = ""

    def __post_init__(self):
        columnas = tuple(_renglon(c) for c in self.columnas)
        filas = tuple(self.filas)
        if not 1 <= len(columnas) <= _TOPE_COLUMNAS or len(filas) > _TOPE_FILAS:
            raise ValueError(f"Una tabla lleva de 1 a {_TOPE_COLUMNAS} columnas y hasta {_TOPE_FILAS} filas")
        if any(isinstance(f, str) or len(f) != len(columnas) for f in filas):
            raise ValueError("Cada fila lleva un valor por columna")
        object.__setattr__(self, "columnas", columnas)
        object.__setattr__(self, "filas", tuple(tuple(_renglon(v) for v in f) for f in filas))
        if self.al_elegir:
            _accion_valida(self.al_elegir)

    def a_dict(self, prefijo=""):
        d = {"type": "table", "columns": list(self.columnas), "rows": [list(f) for f in self.filas]}
        return {**d, "on_select": prefijo + self.al_elegir} if self.al_elegir else d


@dataclass(frozen=True)
class Boton:
    """SDK 1.42 · Un botón de un panel: al tocarlo corre la `@plugin.accion` `accion` del mismo plugin con `valores`
    ({campo: valor}, lo que no se pase usa su valor de fábrica) y el panel se vuelve a calcular. Es un solo paso de
    deshacer; si la acción falla, no queda nada a medias."""
    texto: str
    accion: str
    valores: dict | None = None

    def __post_init__(self):
        if not isinstance(self.texto, str) or not self.texto.strip():
            raise ValueError("Un botón de panel lleva su texto")
        object.__setattr__(self, "texto", _renglon(self.texto.strip()))
        _accion_valida(self.accion)
        valores = dict(self.valores or {})
        try:
            json.dumps(valores)
        except (TypeError, ValueError):
            raise ValueError("Los valores de un botón son datos simples (texto, número, lista o diccionario)") from None
        object.__setattr__(self, "valores", valores)

    def a_dict(self, prefijo=""):
        return {"type": "button", "text": self.texto, "tool": prefijo + self.accion, "values": dict(self.valores)}


@dataclass(frozen=True)
class Grafico:
    """Un gráfico de un panel (`tipo`: barras, líneas, puntos o área): un número por etiqueta, hasta 500."""
    etiquetas: tuple
    valores: tuple
    tipo: str = "barras"
    titulo: str = ""

    def __post_init__(self):
        valores = tuple(self.valores)
        etiquetas = tuple(_renglon(e) for e in self.etiquetas)
        if not 1 <= len(valores) <= _TOPE_VALORES or len(etiquetas) != len(valores):
            raise ValueError(f"Un gráfico lleva de 1 a {_TOPE_VALORES} valores, cada uno con su etiqueta")
        if any(type(v) not in (int, float) or not -1e300 < v < 1e300 for v in valores):
            raise ValueError("Los valores de un gráfico son números finitos")
        if self.tipo not in _TIPOS_GRAFICO:
            raise ValueError(f"Tipo de gráfico: {' o '.join(_TIPOS_GRAFICO)}")
        object.__setattr__(self, "etiquetas", etiquetas)
        object.__setattr__(self, "valores", tuple(float(v) for v in valores))
        object.__setattr__(self, "titulo", _renglon(self.titulo))

    def a_dict(self):
        return {"type": "chart", "kind": _TIPOS_GRAFICO[self.tipo], "title": self.titulo,
                "labels": list(self.etiquetas), "values": list(self.valores)}


@dataclass(frozen=True)
class Imagen:
    """Una imagen PNG de un panel (los bytes, no una ruta): hasta 1 MiB y 2048 px de lado."""
    png: bytes
    texto: str = ""

    def __post_init__(self):
        png = self.png
        if (not isinstance(png, bytes) or not 24 <= len(png) <= _TOPE_PNG
                or png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR"):
            raise ValueError("La imagen son los bytes de un PNG de hasta 1 MiB")
        if not all(1 <= lado <= _TOPE_LADO for lado in self.medidas):
            raise ValueError(f"La imagen mide hasta {_TOPE_LADO} px de lado")
        object.__setattr__(self, "texto", _renglon(self.texto))

    @property
    def medidas(self):
        return struct.unpack(">II", self.png[16:24])

    def a_dict(self):
        ancho, alto = self.medidas
        return {"type": "image", "text": self.texto, "width": ancho, "height": alto}


def bloques(salida):
    """Lo que devolvió la función de un panel (un texto, un bloque o una lista) como tupla de textos y bloques."""
    lista = tuple(salida) if isinstance(salida, (list, tuple)) else (salida,)
    if len(lista) > _TOPE_BLOQUES or not all(isinstance(b, (str, Tabla, Grafico, Imagen, Boton)) for b in lista):
        raise ValueError(f"El panel devuelve textos, tablas, gráficos, imágenes o botones (hasta {_TOPE_BLOQUES})")
    return tuple(b[:_TOPE_TEXTO] if isinstance(b, str) else b for b in lista)


def resultado_de_panel(salida, prefijo=""):
    """Lo que ve un agente: `text` y, si el panel no es solo un texto, `blocks` y la primera imagen. `prefijo`:
    `plugin_<id>__`, para que las acciones de botones y filas salgan con el nombre de su herramienta."""
    from .api.registro import Imagen as ImagenDeAgente
    if isinstance(salida, str):
        return {"text": salida[:_TOPE_TEXTO]}
    lista = bloques(salida)
    resultado = {"text": "\n".join(b for b in lista if isinstance(b, str))[:_TOPE_TEXTO],
                 "blocks": [{"type": "text", "text": b} if isinstance(b, str) else b.a_dict(prefijo) if isinstance(b, (Tabla, Boton))
                    else b.a_dict() for b in lista]}
    if imagen := next((b for b in lista if isinstance(b, Imagen)), None):
        resultado["image"] = ImagenDeAgente(imagen.png, *imagen.medidas)
    return resultado


class Barra:
    """Una barra de botones de un plugin (ocupa el lugar de la clase de operación en los catálogos)."""

    def __init__(self, titulo, claves):
        self.ETIQUETA, self.claves = titulo, tuple(claves)


def altura_barra(valores):
    """Fracción (0 a 1) de cada valor de un gráfico, medida desde el cero (o el mínimo, si es negativo)."""
    piso, techo = min(0.0, *valores), max(0.0, *valores)
    ancho = techo - piso
    return [(v - piso) / ancho if ancho and math.isfinite(ancho) else 0.0 for v in valores]


def barras_ocultas(ajustes):
    try:
        datos = json.loads(ajustes.value(CLAVE_OCULTAS, "[]", type=str) or "[]")
    except (ValueError, RecursionError):
        return set()
    return {d for d in datos if isinstance(d, str)} if isinstance(datos, list) else set()


def ver_barra(ajustes, tipo, visible):
    """Anota si la barra `tipo` se ve; False si no se pudo guardar."""
    ocultas = barras_ocultas(ajustes) - {tipo} if visible else barras_ocultas(ajustes) | {tipo}
    ajustes.setValue(CLAVE_OCULTAS, json.dumps(sorted(ocultas)))
    ajustes.sync()
    return ajustes.status() == ajustes.Status.NoError
