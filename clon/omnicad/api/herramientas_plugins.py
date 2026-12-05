# -*- coding: utf-8 -*-
"""Herramientas para hacer y revisar plugins (guía: docs/plugins/README.md).

Instalar, actualizar, eliminar y autorizar siguen siendo decisiones locales de la persona (Archivo › Plugins): acá solo
se lista, se arma o revisa un paquete sin importarlo y se leen o cambian las preferencias de un plugin ya activo."""
import os
from pathlib import Path

from .. import sdk, sdk_paquetes
from .errores import error
from .registro import herramienta


def _plugin(nombre):
    try:
        return sdk._cargado(nombre)
    except ValueError as exc:
        raise error("PLUGIN_NOT_LOADED", str(exc)) from None


def _preferencias(nombre):
    plugin, valores = _plugin(nombre), sdk.preferencias_de(nombre)
    return {"plugin": nombre, "settings": [
        {"key": clave, "label": etiqueta, "value": valores[clave], "default": defecto, "type": type(defecto).__name__,
         "help": ayuda} for clave, (etiqueta, defecto, ayuda) in plugin._preferencias.items()]}


@herramienta("list_plugins", "avanzado", "Lista los plugins instalados o autorizados: si cargaron, el motivo si no "
             "cargaron, y sus herramientas, operaciones, paneles, eventos y preferencias; más la versión del SDK.")
def list_plugins(sesion):
    """Sin parámetros."""
    try:
        instalados = sdk.plugins_instalados()
    except Exception as exc:      # un paquete roto no impide ver el resto del estado
        instalados = {}
        sesion.avisar(f"No se pudieron listar los paquetes instalados: {exc}")
    autorizados = sdk.autorizados()
    plugins = []
    for nombre in sorted(set(instalados) | set(autorizados) | set(sdk.CARGADOS) | set(sdk.ERRORES_CARGA)):
        plugin = sdk.CARGADOS.get(nombre)
        prefijo = f"plugin_{nombre}__"
        plugins.append({
            "id": nombre, "installed": instalados.get(nombre, 0), "authorized": nombre in autorizados,
            "loaded": plugin is not None, "error": sdk.ERRORES_CARGA.get(nombre),
            "description": plugin.descripcion if plugin else "",
            "tools": [prefijo + clave for clave in plugin._herramientas] if plugin else [],
            "operations": [clase.TIPO for clase in plugin._operaciones] if plugin else [],
            "panels": [prefijo + clave for clave in plugin._paneles] if plugin else [],
            "events": sorted({evento for evento, _f in plugin._eventos}) if plugin else [],
            "settings": list(plugin._preferencias) if plugin else [],
        })
    return {"api_version": sdk.VERSION_API, "sdk_version": sdk.VERSION_SDK, "field_types": list(sdk.TIPOS_CAMPO),
            "events": list(sdk.EVENTOS), "controlled_by_env": "OMNICAD_PLUGINS" in os.environ, "plugins": plugins}


@herramienta("get_plugin_settings", "avanzado", "Lee las preferencias de un plugin activo: clave, etiqueta, valor, "
             "valor por defecto, tipo y ayuda.")
def get_plugin_settings(sesion, plugin: str):
    """plugin: ID del plugin (p. ej. 'mediciones'); list_plugins lo muestra."""
    return _preferencias(plugin)


@herramienta("set_plugin_settings", "avanzado", "Cambia preferencias de un plugin activo. Cada valor debe tener el "
             "tipo de su valor por defecto; se guardan para los próximos arranques.")
def set_plugin_settings(sesion, plugin: str, values: dict):
    """plugin: ID del plugin activo.
    values: {clave: valor}, p. ej. {"margen": 2.5, "avisar": true}."""
    _plugin(plugin)
    try:
        sdk.guardar_preferencias(plugin, values)
    except ValueError as exc:
        raise error("INVALID_ARGUMENTS", str(exc)) from None
    return _preferencias(plugin)


@herramienta("check_plugin_package", "avanzado", "Revisa un paquete .whl de plugin sin importar su código: dice su ID "
             "y su punto de entrada, o por qué Archivo › Plugins lo rechazaría.")
def check_plugin_package(sesion, path: str):
    """path: ruta del archivo .whl."""
    ruta = Path(path)
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el archivo {path}")
    try:
        punto = sdk_paquetes.inspeccionar(ruta, sdk.GRUPO_ENTRADA, sdk._id_valido,
                                          avisar=lambda aviso: sesion.avisar(" — ".join(aviso)))
    except Exception as exc:
        raise error("INVALID_PLUGIN_PACKAGE", str(exc) or type(exc).__name__) from None
    return {"id": punto.name, "entry_point": punto.value, "valid": True}


@herramienta("pack_plugin", "avanzado", "Arma el paquete .whl instalable de un plugin desde su carpeta con "
             "pyproject.toml, sin pip ni red, y lo valida como al instalarlo.")
def pack_plugin(sesion, folder: str, output: str | None = None):
    """folder: carpeta del plugin, con pyproject.toml y el módulo omnicad_plugin_<id>.
    output: carpeta donde dejar el .whl; por defecto, <folder>/dist."""
    carpeta = Path(folder)
    if not carpeta.is_dir():
        raise error("FILE_NOT_FOUND", f"No existe la carpeta {folder}")
    try:
        ruta = sdk_paquetes.empaquetar(carpeta, Path(output) if output else carpeta / "dist", sdk.GRUPO_ENTRADA,
                                       sdk._id_valido)
    except (ValueError, OSError) as exc:
        raise error("INVALID_PLUGIN_PACKAGE", str(exc) or type(exc).__name__) from None
    punto = sdk_paquetes.inspeccionar(ruta, sdk.GRUPO_ENTRADA, sdk._id_valido)
    return {"path": str(ruta), "id": punto.name, "next": "Archivo › Plugins › Instalar plugin, marcarlo y reiniciar"}
