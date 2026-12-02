"""Paquetes Python de confianza: conserva la rueda ZIP, sin pip ni extracción."""
import configparser
import logging
import os
import re
import sys
from email.parser import Parser
from importlib.metadata import EntryPoint
from importlib.util import find_spec
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

_LOG = logging.getLogger(__name__)
TOPE_ARCHIVO = 16 * 1024 * 1024
TOPE_CONTENIDO = 64 * 1024 * 1024
TOPE_MIEMBROS = 1024


def inspeccionar(ruta, grupo, id_valido):
    """Lee metadatos sin importar código; admite una sola extensión Python pura."""
    if ruta.stat().st_size > TOPE_ARCHIVO:
        raise ValueError("Paquete demasiado grande")
    with ZipFile(ruta) as zip_:
        miembros = zip_.infolist()
        nombres = [m.filename for m in miembros]
        if (len(miembros) > TOPE_MIEMBROS or len(set(nombres)) != len(nombres)
                or sum(m.file_size for m in miembros) > TOPE_CONTENIDO):
            raise ValueError("Paquete demasiado grande o duplicado")
        if any("\\" in n or any(p in ("", ".", "..") for p in n.rstrip("/").split("/"))
               for n in nombres):
            raise ValueError("Ruta de paquete inválida")
        raices = {n.split("/", 1)[0] for n in nombres}
        infos = [n for n in raices if n.endswith(".dist-info")]
        if len(infos) != 1:
            raise ValueError("Metadatos de plugin inválidos")
        info = infos[0]
        rueda = Parser().parsestr(zip_.read(f"{info}/WHEEL").decode("utf-8"))
        if rueda.get("Root-Is-Purelib", "").lower() != "true" or rueda.get_all("Tag") != ["py3-none-any"]:
            raise ValueError("Solo paquetes Python puros")
        if not {f"{info}/METADATA", f"{info}/RECORD"}.issubset(nombres):
            raise ValueError("Metadatos de plugin incompletos")
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.optionxform = str
        cfg.read_string(zip_.read(f"{info}/entry_points.txt").decode("utf-8"))
        if cfg.sections() != [grupo] or cfg.defaults() or len(cfg[grupo]) != 1:
            raise ValueError("Se requiere un solo plugin")
        nombre, valor = next(iter(cfg[grupo].items()))
        if not id_valido(nombre):
            raise ValueError("ID de plugin inválido")
        modulo = f"omnicad_plugin_{nombre}"
        if not re.fullmatch(rf"{modulo}(?:\.[a-zA-Z_]\w*)*:[a-zA-Z_]\w*", valor):
            raise ValueError("Nombre de módulo incompatible")
        if raices - {info} not in ({modulo}, {modulo + ".py"}):
            raise ValueError("Contenido de plugin incompatible")
        if not ({modulo + ".py", modulo + "/__init__.py"} & set(nombres)):
            raise ValueError("Falta el módulo del plugin")
    return EntryPoint(name=nombre, value=valor, group=grupo)


def entradas_locales(carpeta, grupo, id_valido):
    """Descubre ruedas guardadas sin añadirlas a sys.path."""
    for ruta in sorted(carpeta.glob("*.whl")):
        try:
            punto = inspeccionar(ruta, grupo, id_valido)
            if ruta.stem != punto.name:
                raise ValueError("ID de paquete distinto del archivo")
            yield punto, ruta
        except Exception:
            _LOG.exception("No se pudo leer un paquete local")


def instalar(ruta, carpeta, grupo, id_valido, instalados, *, actualizar=None):
    """Valida y copia; solo reemplaza al actualizar explícitamente el mismo ID."""
    ruta = Path(ruta)
    if not ruta.name.endswith("-py3-none-any.whl"):
        raise ValueError("Elegí un paquete Python .whl")
    carpeta.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with ruta.open("rb") as origen, NamedTemporaryFile(dir=carpeta, delete=False) as destino:
            temporal = Path(destino.name)
            datos = origen.read(TOPE_ARCHIVO + 1)
            if len(datos) > TOPE_ARCHIVO:
                raise ValueError("Paquete demasiado grande")
            destino.write(datos)
        punto = inspeccionar(temporal, grupo, id_valido)
        destino = carpeta / f"{punto.name}.whl"
        if actualizar is not None:
            if punto.name != actualizar:
                raise ValueError("El paquete es de otro plugin")
            if punto.name not in instalados() or not destino.is_file():
                raise ValueError("Plugin no disponible para actualizar")
            os.replace(temporal, destino)
        else:
            if punto.name in instalados():
                raise ValueError("Ya existe un plugin con ese ID")
            # Publicación atómica sin reemplazar un archivo de otra sesión.
            os.link(temporal, destino)
        return punto.name
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


def cargar(punto, ruta):
    """Importa solo al autorizar; no deja la rueda en la búsqueda global."""
    if ruta is None:
        return punto.load()
    raiz = punto.module.split(".", 1)[0]
    if raiz in sys.modules or find_spec(raiz) is not None:
        raise ValueError("Módulo de plugin ya existente")
    sys.path.append(str(ruta))
    try:
        return punto.load()
    finally:
        sys.path.remove(str(ruta))
