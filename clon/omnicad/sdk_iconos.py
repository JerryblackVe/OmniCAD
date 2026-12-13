"""P-494 · Ícono propio de un plugin: un PNG cuadrado de hasta 128 px o un SVG chico sin script, leído del paquete sin
importar su código. Si falta o no pasa la validación, la tarjeta usa el ícono genérico (nunca falla el plugin).

Plugin Python (`.whl`): archivo `omnicad_plugin_<id>/icono.png` o `icono.svg` (el plugin tiene que ser una carpeta).
Plugin nativo (`.omplugin`): clave opcional `"icon"` del manifiesto, con la ruta de un archivo del paquete."""
import re
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from . import sdk

TOPE_SVG = 16 * 1024
_TOPE_ELEMENTOS = 500
_SVG = "{http://www.w3.org/2000/svg}"
# Solo formas y degradados: nada de script, estilos, imágenes, enlaces ni objetos incrustados.
_ELEMENTOS = frozenset({"svg", "g", "defs", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "title",
                        "desc", "linearGradient", "radialGradient", "stop", "clipPath", "mask"})
_URL_NO_LOCAL = re.compile(r"url\((?!\s*['\"]?#)")


def _atributo_seguro(nombre, valor):
    nombre = nombre.rsplit("}", 1)[-1].lower()
    valor = valor.lower()
    return not (nombre.startswith("on") or nombre in ("href", "style")
                or "javascript:" in valor or "data:" in valor or "://" in valor or _URL_NO_LOCAL.search(valor))


def svg_valido(datos):
    """True si `datos` es un SVG chico con solo formas: sin script, DOCTYPE, entidades, enlaces ni imágenes."""
    if not isinstance(datos, bytes) or not 1 <= len(datos) <= TOPE_SVG:
        return False
    minusculas = datos.lower()
    # Sin entidades no hay «billion laughs». Un NUL es UTF-16: ahí el DOCTYPE no se vería en la búsqueda de bytes.
    if b"\0" in datos or b"<!doctype" in minusculas or b"<!entity" in minusculas:
        return False
    try:
        raiz = ElementTree.fromstring(datos)
    except (ElementTree.ParseError, ValueError):
        return False
    if raiz.tag != _SVG + "svg":
        return False
    elementos = list(raiz.iter())
    return len(elementos) <= _TOPE_ELEMENTOS and all(
        e.tag.startswith(_SVG) and e.tag[len(_SVG):] in _ELEMENTOS
        and all(_atributo_seguro(k, v) for k, v in e.attrib.items()) for e in elementos)


def validar(datos):
    """('png' | 'svg', bytes) si `datos` es un ícono permitido; None si no."""
    if sdk._icono_valido(datos):
        return "png", datos
    return ("svg", datos) if svg_valido(datos) else None


def resumen(icono):
    """Lo que ven los agentes: {'format', 'size'} del ícono propio, o None (se usa el genérico)."""
    return None if icono is None else {"format": icono[0], "size": len(icono[1])}


def _tope(formato):
    return sdk._TOPE_ICONO if formato == "png" else TOPE_SVG


def de_archivo(ruta):
    """Ícono del archivo `ruta` (lee como mucho el tope del formato), o None si falta o no es válido."""
    try:
        formato = ruta.suffix.lower().lstrip(".")
        if formato not in ("png", "svg") or ruta.stat().st_size > _tope(formato):
            return None
        return validar(ruta.read_bytes())
    except (OSError, ValueError):
        return None


def de_rueda(punto, ruta):
    """Ícono de un plugin Python: `omnicad_plugin_<id>/icono.png|svg` de su rueda (`ruta`) o de su paquete instalado
    (`ruta` None); None si no hay uno válido."""
    try:
        for formato in ("png", "svg"):
            miembro = f"omnicad_plugin_{punto.name}/icono.{formato}"
            if ruta is None:
                icono = de_archivo(Path(punto.dist.locate_file(miembro)))
            else:
                with ZipFile(ruta) as zip_:
                    try:
                        info = zip_.getinfo(miembro)
                    except KeyError:
                        continue
                    if info.file_size > _tope(formato):
                        continue
                    with zip_.open(info) as archivo:
                        icono = validar(archivo.read(_tope(formato) + 1))
            if icono is not None:
                return icono
    except Exception:    # noqa: BLE001 — un paquete roto no impide ver el resto: queda el ícono genérico
        return None
    return None
