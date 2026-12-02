"""SDK v1: herramientas Python de confianza, sin Qt ni dependencias nuevas."""
import logging
import os
import re
from importlib.metadata import entry_points

VERSION_API = 1
GRUPO_ENTRADA = "omnicad.plugins"
_LOG = logging.getLogger(__name__)
_NOMBRE = re.compile(r"[a-z][a-z0-9_]{0,23}\Z")


class Plugin:
    """Declara herramientas antes de registrarlas en OmniCAD."""

    def __init__(self, version_api: int):
        self.version_api = version_api
        self._herramientas = {}

    def herramienta(self, nombre, descripcion, *, modifica=False):
        """Declara una función con sesión, anotaciones y docstring de la API."""
        if not isinstance(nombre, str) or not _NOMBRE.fullmatch(nombre):
            raise ValueError("Nombre de herramienta inválido")

        def declarar(funcion):
            if nombre in self._herramientas:
                raise ValueError("Herramienta repetida en el plugin")
            self._herramientas[nombre] = (descripcion, modifica, funcion)
            return funcion

        return declarar


def _cargar_plugins(registrar, catalogo):
    """Carga solo los plugins autorizados al arrancar; revierte el registro fallido.

    No aísla código Python: los paquetes deben ser de confianza. La lista vacía
    no descubre ni importa paquetes. Los cambios requieren reiniciar el proceso.
    """
    autorizados = dict.fromkeys(
        nombre.strip() for nombre in os.environ.get("OMNICAD_PLUGINS", "").split(",")
        if nombre.strip()
    )
    if not autorizados:
        return
    try:
        entradas = tuple(entry_points(group=GRUPO_ENTRADA))
    except Exception:
        _LOG.exception("No se pudieron descubrir plugins")
        return
    for nombre in autorizados:
        anterior = catalogo.copy()
        try:
            if not _NOMBRE.fullmatch(nombre):
                raise ValueError("Nombre de plugin inválido")
            coincidencias = [punto for punto in entradas if punto.name == nombre]
            if len(coincidencias) != 1:
                raise ValueError("Plugin ausente o duplicado")
            plugin = coincidencias[0].load()
            if not isinstance(plugin, Plugin) or plugin.version_api != VERSION_API:
                raise ValueError("Versión de plugin incompatible")
            if not plugin._herramientas:
                raise ValueError("Plugin sin herramientas")
            for clave, (descripcion, modifica, funcion) in plugin._herramientas.items():
                # El separador doble evita colisiones entre IDs y nombres de herramienta.
                if "__" in nombre or "__" in clave or nombre.endswith("_") or clave.startswith("_"):
                    raise ValueError("Nombre de plugin o herramienta inválido")
                registrar(f"plugin_{nombre}__{clave}", "avanzado", descripcion,
                          modifica=modifica)(funcion)
        except Exception:
            catalogo.clear()
            catalogo.update(anterior)
            _LOG.exception("No se pudo cargar el plugin %s", nombre)
