"""Lo que cruza entre OmniCAD y el proceso de un plugin Python (P-516): solo datos, nunca objetos vivos.

JSON con marcas: tuplas, bytes, conjuntos, dataclasses del SDK (lista cerrada), arreglos numpy, formas OpenCascade
(BREP binario) y funciones o clases del plugin por número (`$fn`, `$k`). Un nombre de clase que no está en la lista
cerrada no se crea nunca: el hijo no elige qué se instancia del lado de OmniCAD. Sin Qt."""
import base64
import contextlib
import dataclasses
import json
import sys
import threading
from importlib import import_module

from .nucleo.formas_ipc import es_forma, forma_a_bytes, forma_de_bytes, orientada, partes

TOPE_MENSAJE = 64 * 1024 * 1024
TOPE_ESTRUCTURAS = 4_000_000     # B-1348: listas y objetos JSON de un mensaje; medido: 22 M de `[]` (64 MiB) piden 1,5 GB y 2 s al decodificar
_MODULOS_DATOS = ("sdk", "sdk_vista", "sdk_boceto", "sdk_interfaz", "sdk_formatos_archivo")
_CLASES = {}


class ErrorCodec(ValueError):
    pass


def _clases():
    if not _CLASES:
        for nombre in _MODULOS_DATOS:
            modulo = import_module(f"omnicad.{nombre}")
            for clase in vars(modulo).values():
                # CuerpoExportado lleva una función: no se copia, viaja como asa (sdk_proceso.LECTURAS/METODOS)
                if isinstance(clase, type) and dataclasses.is_dataclass(clase) and clase.__name__ != "CuerpoExportado":
                    _CLASES.setdefault(clase.__name__, clase)
    return _CLASES


def _b64(datos):
    return base64.b64encode(datos).decode("ascii")


def _forma(texto):
    forma = forma_de_bytes(base64.b64decode(texto))
    if forma is None:
        raise ErrorCodec("Forma vacía")
    return forma


class Identidad:
    """Qué formas ya viajaron por esta conexión, para que una cara o arista de un cuerpo que ya se mandó llegue como ESA
    cara (la misma `TShape`) y no como una copia suelta: sin esto, `geo.empalme(cuerpo, [arista])` no encuentra la arista.
    Cada forma mandada lleva un número; una parte de ella se nombra como `$sub` (de quién, número, índice, orientación).
    Solo vale entre formas ya mandadas (la parte se manda después de su cuerpo). Se guardan las últimas 512 mandadas y 256
    recibidas: quien manda guarda más de lo que el otro recuerda, así una referencia nunca llega a algo ya olvidado."""
    MANDADAS, RECIBIDAS = 512, 256

    def __init__(self):
        self.mandadas, self.recibidas, self._n = {}, {}, 0
        self._cerrojo = threading.Lock()

    @staticmethod
    def _mapa(entrada):
        if entrada[1] is None:
            entrada[1] = partes(entrada[0])
        return entrada[1]

    def buscar(self, forma):
        """(quién la mandó, número, índice) si `forma` es una forma (o parte de una) que ya viajó; None si no."""
        if forma.IsNull():
            return None
        with self._cerrojo:
            for quien, tabla, tope in (("m", self.mandadas, self.RECIBIDAS), ("p", self.recibidas, self.RECIBIDAS)):
                for i in reversed(list(tabla)[-tope:]):
                    k = self._mapa(tabla[i]).FindIndex(forma)
                    if k:
                        return quien, i, k
        return None

    def mandar(self, forma):
        with self._cerrojo:
            self._n += 1
            self.mandadas[self._n] = [forma, None]
            while len(self.mandadas) > self.MANDADAS:
                del self.mandadas[min(self.mandadas)]
            return self._n

    def recibir(self, i, forma):
        with self._cerrojo:
            self.recibidas[i] = [forma, None]
            while len(self.recibidas) > self.RECIBIDAS:
                del self.recibidas[min(self.recibidas)]

    def resolver(self, quien, i, k, orientacion):
        with self._cerrojo:
            entrada = (self.recibidas if quien == "m" else self.mandadas).get(i) if quien in ("m", "p") else None
            if entrada is None:
                raise ErrorCodec("Una forma nombrada ya no está: mandala de nuevo")
            mapa = self._mapa(entrada)
            if not isinstance(k, int) or not 1 <= k <= mapa.Extent():
                raise ErrorCodec("Índice de forma fuera de rango")
            try:
                return orientada(mapa.FindKey(k), orientacion)
            except (ValueError, TypeError) as exc:
                raise ErrorCodec("Orientación de forma inválida") from exc


@contextlib.contextmanager
def _hondura():
    """B-1367: una lista metida en otra miles de veces no es un plugin roto a medias: es un dato que no se puede mandar. Sin esto
    salía un `RecursionError` crudo (el anfitrión ya lo atajaba, pero el mensaje no decía nada)."""
    try:
        yield
    except RecursionError:
        raise ErrorCodec("Los datos están metidos unos dentro de otros a demasiada hondura") from None


def codificar(x, cuando_funcion=None, cuando_clase=None, cuando_objeto=None, identidad=None):
    """`cuando_funcion(f)` y `cuando_clase(c)` devuelven el número con que el otro lado las nombra (o None si no se
    permite mandarlas). `cuando_objeto(o)`: (nombre, {atributo: valor}) de un objeto de OmniCAD que viaja como copia
    (una cara, un cuerpo, un plano), o un número si el otro lado lo maneja por referencia (`$h`); None si no viaja."""
    def cod(v):
        if v is None or isinstance(v, (bool, int, str)):
            return v
        if isinstance(v, float):
            return v if v == v and abs(v) != float("inf") else {"$f": repr(v)}
        if isinstance(v, bytes):
            return {"$b": _b64(v)}
        if isinstance(v, tuple):
            return {"$t": [cod(i) for i in v]}
        if isinstance(v, (set, frozenset)):
            return {"$s": [cod(i) for i in v]}
        if isinstance(v, list):
            return [cod(i) for i in v]
        if isinstance(v, dict):
            if all(isinstance(k, str) and not k.startswith("$") for k in v):
                return {k: cod(i) for k, i in v.items()}
            return {"$m": [[cod(k), cod(i)] for k, i in v.items()]}
        if es_forma(v):
            if identidad is None:
                return {"$brep": _b64(forma_a_bytes(v))}
            if (r := identidad.buscar(v)) is not None:
                return {"$sub": [*r, v.Orientation().value]}
            return {"$brep": _b64(forma_a_bytes(v)), "i": identidad.mandar(v)}
        if isinstance(v, type):
            n = cuando_clase(v) if cuando_clase else None
            if n is None:
                raise ErrorCodec(f"No se puede mandar la clase {v.__name__}")
            return {"$k": n}
        if dataclasses.is_dataclass(v) and (_clases().get(type(v).__name__) is type(v) or cuando_objeto is None):
            if _clases().get(type(v).__name__) is not type(v):
                raise ErrorCodec(f"No se puede mandar un {type(v).__name__}")
            return {"$d": type(v).__name__,
                    "f": {f.name: cod(getattr(v, f.name)) for f in dataclasses.fields(v) if f.init}}
        if "numpy" in sys.modules:
            import numpy as np
            if isinstance(v, np.ndarray):
                return {"$n": [str(v.dtype), list(v.shape), _b64(np.ascontiguousarray(v).tobytes())]}
            if isinstance(v, np.generic):
                return cod(v.item())
        if cuando_objeto is not None and (o := cuando_objeto(v)) is not None:
            if isinstance(o, int):
                return {"$h": o}
            return {"$o": o[0], "a": {k: cod(i) for k, i in o[1].items()}}
        if callable(v):
            n = cuando_funcion(v) if cuando_funcion else None
            if n is None:
                raise ErrorCodec("No se puede mandar una función")
            return {"$fn": n}
        raise ErrorCodec(f"No se puede mandar un {type(v).__name__}")

    with _hondura():
        return cod(x)


def decodificar(x, funcion=None, clase=None, objeto=None, referencia=None, identidad=None):
    """`funcion(n)`, `clase(n)` y `referencia(n)` arman del lado receptor lo que el otro nombró con un número;
    `objeto(nombre, atributos)`, la copia de un objeto de OmniCAD."""
    def dec(v):
        if isinstance(v, list):
            return [dec(i) for i in v]
        if not isinstance(v, dict):
            return v
        if "$t" in v:
            return tuple(dec(i) for i in v["$t"])
        if "$s" in v:
            return frozenset(dec(i) for i in v["$s"])
        if "$b" in v:
            return base64.b64decode(v["$b"])
        if "$f" in v:
            return float(v["$f"])
        if "$m" in v:
            return {dec(k): dec(i) for k, i in v["$m"]}
        if "$brep" in v:
            forma = _forma(v["$brep"])
            if identidad is not None and isinstance(v.get("i"), int):
                identidad.recibir(v["i"], forma)
            return forma
        if "$sub" in v:
            if identidad is None:
                raise ErrorCodec("Esta orilla no recibe partes de formas")
            sub = v["$sub"]
            if not (isinstance(sub, list) and len(sub) == 4 and isinstance(sub[1], int) and isinstance(sub[3], int)):
                raise ErrorCodec("Parte de forma mal armada")
            return identidad.resolver(*sub)
        if "$n" in v:
            import numpy as np
            tipo, forma, datos = v["$n"]
            if tipo not in ("float64", "float32", "int64", "int32", "uint8", "bool"):
                raise ErrorCodec("Tipo de arreglo no permitido")
            return np.frombuffer(base64.b64decode(datos), dtype=tipo).reshape(forma).copy()
        if "$d" in v:
            cls = _clases().get(v["$d"])
            if cls is None:
                raise ErrorCodec(f"Clase no permitida: {v['$d']!r}")
            return cls(**{k: dec(i) for k, i in v["f"].items()})
        if "$fn" in v:
            if funcion is None:
                raise ErrorCodec("Esta orilla no recibe funciones")
            return funcion(v["$fn"])
        if "$o" in v:
            if objeto is None:
                raise ErrorCodec("Esta orilla no recibe objetos")
            return objeto(v["$o"], {k: dec(i) for k, i in v["a"].items()})
        if "$h" in v:
            if referencia is None:
                raise ErrorCodec("Esta orilla no recibe referencias")
            return referencia(v["$h"])
        if "$k" in v:
            if clase is None:
                raise ErrorCodec("Esta orilla no recibe clases")
            return clase(v["$k"])
        return {k: dec(i) for k, i in v.items()}

    with _hondura():
        return dec(x)


def _exigir_tamano(datos):
    """B-1348: los bytes no bastan: `[[],[],…]` ocupa unas 25 veces más ya decodificado. Contar los `[` y `{` es instantáneo
    (un texto que los traiga de más cuenta de más: sobra, no falta)."""
    if len(datos) > TOPE_MENSAJE:
        raise ErrorCodec("Mensaje demasiado grande")
    if datos.count(b"[") + datos.count(b"{") > TOPE_ESTRUCTURAS:
        raise ErrorCodec(f"Mensaje con demasiadas listas u objetos (hasta {TOPE_ESTRUCTURAS})")


def a_bytes(mensaje):
    with _hondura():
        datos = json.dumps(mensaje, separators=(",", ":"), allow_nan=False).encode("utf-8")
    _exigir_tamano(datos)
    return len(datos).to_bytes(4, "big") + datos


def leer_mensaje(flujo):
    """Un mensaje del flujo binario, o None si el otro lado cerró."""
    cabecera = flujo.read(4)
    if len(cabecera) < 4:
        return None
    n = int.from_bytes(cabecera, "big")
    if n > TOPE_MENSAJE:
        raise ErrorCodec("Mensaje demasiado grande")
    datos = flujo.read(n)
    if len(datos) < n:
        return None
    _exigir_tamano(datos)
    with _hondura():
        return json.loads(datos)
