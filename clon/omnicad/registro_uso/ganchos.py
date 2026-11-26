"""Instrumentación compartida: sin Qt y sin alterar resultados ni excepciones."""
import inspect
import os
import sys
import time
import traceback
from functools import wraps
from pathlib import Path

from .. import registro_uso as registro

_RAIZ_PROYECTO = Path(__file__).resolve().parents[2]        # clon/: los cuadros quedan relativos a la raíz del repo


def _traza(excepcion):
    """Como mucho 15 cuadros del proyecto (omnicad/ y tests/), con su archivo relativo a la raíz del repo y línea."""
    marcos = []
    for marco in traceback.extract_tb(excepcion.__traceback__):
        try:
            relativa = Path(marco.filename).resolve().relative_to(_RAIZ_PROYECTO)
        except (ValueError, OSError):
            continue
        if relativa.parts[0] not in ("omnicad", "tests"):
            continue
        marcos.append({"archivo": relativa.as_posix(), "linea": marco.lineno, "funcion": marco.name})
    return marcos[-15:]


def pila_de(ident, maximo=8):
    """REN-01: la pila viva del hilo `ident`, de adentro hacia afuera: hasta `maximo` cuadros de omnicad/ con solo
    archivo relativo a la raíz del repo, línea y nombre de función (nunca rutas de la PC ni datos del documento)."""
    prefijo = os.path.normcase(str(_RAIZ_PROYECTO) + os.sep)
    cuadros, marco = [], sys._current_frames().get(ident)
    while marco is not None and len(cuadros) < maximo:
        archivo = marco.f_code.co_filename
        if os.path.normcase(archivo).startswith(prefijo + "omnicad"):
            cuadros.append({"archivo": archivo[len(prefijo):].replace("\\", "/"), "linea": marco.f_lineno,
                            "funcion": marco.f_code.co_name})
        marco = marco.f_back
    return cuadros


def calculo(funcion):
    """Difiere el enriquecimiento geométrico hasta terminar el recálculo (OCP retiene el GIL)."""
    @wraps(funcion)
    def ejecutar(*args, **kwargs):
        r = registro.activo
        if r is None:
            return funcion(*args, **kwargs)
        with r._cerrojo:
            r._calculos += 1
            r._calculo_libre.clear()
        try:
            return funcion(*args, **kwargs)
        finally:
            with r._cerrojo:
                r._calculos -= 1
                if not r._calculos:
                    r._calculo_libre.set()
    return ejecutar


def error(excepcion=None, *, origen="operacion", comando="", mensaje="", categoria="ErrorComando"):
    """Categoría, mensaje y traza del proyecto (archivo:línea); sin código fuente, rutas de la PC ni variables."""
    if registro.activo is None:
        return
    traza = _traza(excepcion) if excepcion is not None else []
    texto = str(excepcion) if excepcion is not None else mensaje
    registro.activo.emitir("error", {"origen": origen, "comando": comando,
        "excepcion": type(excepcion).__name__ if excepcion is not None else categoria,
        "mensaje": texto, "traza": traza})


def aviso(*, origen="operacion", comando="", mensaje=""):
    """Mensaje informativo (avisos, «calculando…», instrucciones): evento propio, no cuenta como error (B-332)."""
    if registro.activo is not None:
        registro.activo.emitir("aviso", {"origen": origen, "comando": comando, "mensaje": mensaje})


def archivo(tipo):
    """Decora un punto de E/S con argumento `ruta`; solo mide si el registro está activo."""
    def decorar(funcion):
        firma = inspect.signature(funcion)

        @wraps(funcion)
        def medir(*args, **kwargs):
            r = registro.activo
            if r is None:
                return funcion(*args, **kwargs)
            ruta = Path(firma.bind(*args, **kwargs).arguments["ruta"])
            inicio, exito = time.perf_counter(), False
            try:
                resultado = funcion(*args, **kwargs)
                exito = True
                if isinstance(resultado, Path):
                    ruta = resultado
                return resultado
            except Exception as e:
                error(e, origen=tipo)
                raise
            finally:
                try:
                    tamano = ruta.stat().st_size
                except OSError:
                    tamano = None
                r.emitir(tipo, {"formato": ruta.suffix.lower().lstrip("."), "tamano": tamano,
                               "duracion_ms": (time.perf_counter() - inicio) * 1000, "exito": exito})
        return medir
    return decorar


def medidas(cuerpos, cache=None):
    """Mide las formas en el escritor, sin volver a recorrer el documento de la UI."""
    import math

    from ..nucleo import geometria as geo
    volumen = 0.0
    for tipo, forma in cuerpos:
        if tipo != "solido":
            continue
        clave = id(forma)
        entrada = cache.get(clave) if cache is not None else None
        if entrada is not None and entrada[0] is forma:
            valor = entrada[1]
        else:
            try:
                valor = geo.volumen_exacto(forma)
            except Exception:
                valor = None
            if valor is not None and not math.isfinite(valor):
                valor = None
            if cache is not None:
                if len(cache) > 2048:
                    cache.clear()
                cache[clave] = (forma, valor)       # retiene la forma: un id reciclado no hereda el volumen
        if valor is None:
            return {"cuerpos": len(cuerpos), "volumen": None}
        volumen += valor
    return {"cuerpos": len(cuerpos), "volumen": volumen}
