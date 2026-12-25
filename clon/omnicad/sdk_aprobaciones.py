"""P-516 · Qué aprobó la persona de cada plugin Python (.whl), atado al hash de la rueda.

`plugins_aprobados.json`, en la carpeta de datos: {id: {"sha256": hash de la rueda, "permisos": [...]}}. Un solo hash
cubre el código y el manifiesto (la rueda es un ZIP con todo). Si la rueda cambia (actualizar, reemplazar a mano), la
aprobación deja de valer y el plugin no carga hasta que la persona lo apruebe de nuevo: no se renueva sola
(salvo «Actualizar…», `sdk_recarga`, si el código nuevo no pide más permisos que los aprobados).
Los permisos que se hacen cumplir son los de `sdk_proceso` (lee, cambia, datos, eventos, archivos); «red» y «programas»
los cierra el sistema operativo al lanzar el proceso (`sdk_proceso._Trabajo`, P-521): sin aprobarlos, no hay red ni
programas. Sin Qt."""
import hashlib
import json
import logging
from pathlib import Path

from . import sdk_permisos

_LOG = logging.getLogger(__name__)
ARCHIVO = "plugins_aprobados.json"
APLICABLES = ("lee", "cambia", "datos", "eventos", "archivos")      # los que `sdk_proceso` hace cumplir
TODOS = (*APLICABLES, "red", "programas")


class ErrorAprobacion(ValueError):
    """El plugin no está aprobado o su rueda cambió desde que se aprobó."""


def huella(ruta):
    """sha256 de la rueda (el código, el manifiesto y los datos: todo lo que se ejecuta)."""
    h = hashlib.sha256()
    with Path(ruta).open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def _archivo():
    from .sdk import carpeta_datos       # por `sdk`, para que las pruebas (y quien lo cambie) tengan la misma carpeta
    return carpeta_datos() / ARCHIVO


def _leer():
    try:
        with _archivo().open(encoding="utf-8") as f:
            datos = json.loads(f.read(1 << 20))
        return datos if isinstance(datos, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        _LOG.exception("No se pudo leer %s", ARCHIVO)
        return {}


def _escribir(datos):
    from .sdk import _escribir_json
    _escribir_json(_archivo(), datos)


def declarados(ruta):
    """Los permisos que el código de la rueda dice usar (`sdk_permisos`), siempre con «lee»."""
    claves = {p["key"] for p in sdk_permisos.permisos_paquete(ruta)}
    return sorted(claves | {"lee"}, key=TODOS.index)


def aprobar(nombre, ruta, permisos=None):
    """Aprueba la rueda actual de `nombre` con `permisos` (por defecto, los que el código declara)."""
    permisos = sorted(set(permisos if permisos is not None else declarados(ruta)) | {"lee"}, key=TODOS.index)
    if not set(permisos) <= set(TODOS):
        raise ValueError(f"Permiso desconocido; los válidos son {', '.join(TODOS)}")
    datos = _leer()
    datos[nombre] = {"sha256": huella(ruta), "permisos": permisos}
    _escribir(datos)
    return datos[nombre]


def aprobar_si_falta(nombre, ruta):
    """Primera autorización de un plugin: queda aprobado con lo que declara. Una aprobación vieja no se toca."""
    if nombre not in _leer():
        aprobar(nombre, ruta)


def registro(nombre):
    """Lo aprobado de `nombre` ({"sha256", "permisos"}), o None."""
    r = _leer().get(nombre)
    return r if isinstance(r, dict) and isinstance(r.get("permisos"), list) else None


def revocar(nombre):
    datos = _leer()
    if datos.pop(nombre, None) is not None:
        _escribir(datos)


def estado(nombre, ruta):
    """{"aprobado", "vigente", "permisos"}: `vigente` es False si la rueda ya no es la que se aprobó."""
    registro = _leer().get(nombre)
    if not isinstance(registro, dict):
        return {"aprobado": False, "vigente": False, "permisos": []}
    return {"aprobado": True, "vigente": registro.get("sha256") == huella(ruta),
            "permisos": [p for p in registro.get("permisos", []) if p in TODOS]}


def permisos_vigentes(nombre, ruta):
    """Los permisos aprobados de la rueda actual; `ErrorAprobacion` (con qué hacer) si no vale."""
    e = estado(nombre, ruta)
    if not e["aprobado"]:
        raise ErrorAprobacion(f"El plugin «{nombre}» no está aprobado: aprobalo en Archivo › Administrar plugins.")
    if not e["vigente"]:
        raise ErrorAprobacion(f"El plugin «{nombre}» cambió desde que lo aprobaste: revisá sus permisos y aprobalo "
                              "de nuevo con el botón «Aprobar…» de su tarjeta en Archivo › Administrar plugins.")
    return frozenset(e["permisos"])
