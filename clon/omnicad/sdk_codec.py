"""Lo que cruza entre OmniCAD y el proceso de un plugin Python (P-516): solo datos, nunca objetos vivos.

JSON con marcas: tuplas, bytes, conjuntos, dataclasses del SDK (lista cerrada), arreglos numpy, formas OpenCascade
(BREP binario) y funciones o clases del plugin por número (`$fn`, `$k`). Un nombre de clase que no está en la lista
cerrada no se crea nunca: el hijo no elige qué se instancia del lado de OmniCAD. Sin Qt."""
import base64
import dataclasses
import io
import json
import sys
from importlib import import_module

TOPE_MENSAJE = 64 * 1024 * 1024
_MODULOS_DATOS = ("sdk", "sdk_vista", "sdk_boceto", "sdk_interfaz", "sdk_formatos_archivo")
_CLASES = {}


class ErrorCodec(ValueError):
    pass


def _clases():
    if not _CLASES:
        for nombre in _MODULOS_DATOS:
            modulo = import_module(f"omnicad.{nombre}")
            for clase in vars(modulo).values():
                if isinstance(clase, type) and dataclasses.is_dataclass(clase):
                    _CLASES.setdefault(clase.__name__, clase)
    return _CLASES


def _b64(datos):
    return base64.b64encode(datos).decode("ascii")


def _es_forma(x):
    if "OCP" not in sys.modules:
        return False
    from OCP.TopoDS import TopoDS_Shape
    return isinstance(x, TopoDS_Shape)


def forma_a_bytes(forma):
    from OCP.BinTools import BinTools
    flujo = io.BytesIO()
    BinTools.Write_s(forma, flujo)
    return flujo.getvalue()


def forma_de_bytes(datos):
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape
    forma = TopoDS_Shape()
    BinTools.Read_s(forma, io.BytesIO(datos))
    if forma.IsNull():
        raise ErrorCodec("Forma vacía")
    return forma


def codificar(x, cuando_funcion=None, cuando_clase=None, cuando_objeto=None):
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
        if _es_forma(v):
            return {"$brep": _b64(forma_a_bytes(v))}
        if isinstance(v, type):
            n = cuando_clase(v) if cuando_clase else None
            if n is None:
                raise ErrorCodec(f"No se puede mandar la clase {v.__name__}")
            return {"$k": n}
        if dataclasses.is_dataclass(v):
            if type(v).__name__ not in _clases() or _clases()[type(v).__name__] is not type(v):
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

    return cod(x)


def decodificar(x, funcion=None, clase=None, objeto=None, referencia=None):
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
            return forma_de_bytes(base64.b64decode(v["$brep"]))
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

    return dec(x)


def a_bytes(mensaje):
    datos = json.dumps(mensaje, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(datos) > TOPE_MENSAJE:
        raise ErrorCodec("Mensaje demasiado grande")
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
    return json.loads(datos)
