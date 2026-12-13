"""P-524 · Caché del manifiesto de cada plugin .whl: lo que su proceso declaró al arrancar (herramientas, paneles, clases…).

Con el manifiesto guardado, OmniCAD registra el plugin sin arrancar su proceso; el proceso arranca en el primer uso.
Un archivo por plugin en `<datos>/manifiestos/`, atado al hash de la rueda y al código de OmniCAD que genera y lee el
manifiesto: si cualquiera cambia, la entrada no vale y el plugin carga como siempre. Cualquier problema al leerla
(archivo roto, otra clave) es «no hay caché»: nunca un error para la persona. Sin Qt."""
import functools
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

_LOG = logging.getLogger(__name__)
CARPETA = "manifiestos"
TOPE_BYTES = 1 << 22
_FUENTES = ("sdk.py", "sdk_anfitrion.py", "sdk_codec.py", "sdk_paquetes.py")     # lo que da forma al manifiesto


@functools.cache
def _codigo():
    """Huella del código de OmniCAD que arma y lee el manifiesto (su VERSION_SDK sola no avisa de cada cambio)."""
    h = hashlib.sha256()
    try:
        for nombre in _FUENTES:
            h.update((Path(__file__).parent / nombre).read_bytes())
    except OSError:     # app congelada, sin los .py: el ejecutable cambia con cada versión
        h.update(str(os.stat(sys.executable).st_mtime_ns).encode())
    return h.hexdigest()


def clave(huella_rueda):
    from .sdk import VERSION_API, VERSION_SDK
    return hashlib.sha256(f"{huella_rueda}|{VERSION_API}|{VERSION_SDK}|{_codigo()}".encode()).hexdigest()


def _archivo(nombre):
    from .sdk import carpeta_datos
    return carpeta_datos() / CARPETA / f"{nombre}.json"


def leer(nombre, huella_rueda):
    """El manifiesto guardado de la rueda actual, o None."""
    try:
        with _archivo(nombre).open(encoding="utf-8") as f:
            datos = json.loads(f.read(TOPE_BYTES))
        if datos.get("clave") == clave(huella_rueda) and isinstance(datos.get("manifiesto"), dict):
            return datos["manifiesto"]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError):
        _LOG.warning("Caché de manifiesto ilegible: %s", nombre, exc_info=True)
    return None


def guardar(nombre, huella_rueda, manifiesto):
    from .sdk import _escribir_json
    try:
        _escribir_json(_archivo(nombre), {"clave": clave(huella_rueda), "manifiesto": manifiesto})
    except (OSError, TypeError, ValueError):
        _LOG.warning("No se pudo guardar el manifiesto de %s", nombre, exc_info=True)


def borrar(nombre):
    try:
        _archivo(nombre).unlink(missing_ok=True)
    except OSError:
        _LOG.warning("No se pudo borrar el manifiesto de %s", nombre, exc_info=True)
