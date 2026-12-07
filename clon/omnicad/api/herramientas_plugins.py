# -*- coding: utf-8 -*-
"""Herramientas para hacer y revisar plugins (guía: docs/plugins/README.md).

Ruedas `.whl`: instalar, actualizar, eliminar y autorizar siguen siendo decisiones locales de la persona (Archivo ›
Plugins). Paquetes nativos `.omplugin`: un agente puede instalarlos, actualizarlos y quitarlos, pero quedan inactivos
hasta que la persona los autoriza en la ventana; ninguna herramienta de acá concede (test_sdk_gestor_nativo)."""
import os
from pathlib import Path

from .. import sdk, sdk_gestor_nativo, sdk_paquetes, sdk_paquetes_nativos
from .errores import error
from .registro import herramienta


def _plugin(nombre):
    try:
        return sdk._cargado(nombre)
    except ValueError as exc:
        raise error("PLUGIN_NOT_LOADED", str(exc)) from None


def _nativo(funcion, *args):
    """Errores del gestor nativo como fallas de la herramienta (el documento no cambia)."""
    try:
        return funcion(*args)
    except FileNotFoundError as exc:
        raise error("FILE_NOT_FOUND", str(exc)) from None
    except (ValueError, OSError) as exc:
        raise error("INVALID_PLUGIN_PACKAGE", str(exc) or type(exc).__name__) from None


def _preferencias_nativas(nombre):
    valores = _nativo(sdk_gestor_nativo.config, nombre)
    defectos = sdk_gestor_nativo.instalados()[nombre]["manifest"].get("config", {})
    return {"plugin": nombre, "settings": [{"key": clave, "label": clave, "value": valor, "default": defectos[clave],
                                            "type": type(defectos[clave]).__name__, "help": ""}
                                           for clave, valor in valores.items()]}


def _preferencias(nombre):
    if nombre in sdk_gestor_nativo.instalados():
        return _preferencias_nativas(nombre)
    plugin, valores = _plugin(nombre), sdk.preferencias_de(nombre)
    return {"plugin": nombre, "settings": [
        {"key": clave, "label": etiqueta, "value": valores[clave], "default": defecto, "type": type(defecto).__name__,
         "help": ayuda} for clave, (etiqueta, defecto, ayuda) in plugin._preferencias.items()]}


@herramienta("list_plugins", "avanzado", "Lista los plugins instalados o autorizados: si cargaron, el motivo si no "
             "cargaron, y sus herramientas, operaciones, paneles, eventos y preferencias; más la versión del SDK y los "
             "plugins nativos (.omplugin) con sus tareas, permisos, licencias y si la persona los autorizó.")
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
            "events": list(sdk.EVENTOS), "controlled_by_env": "OMNICAD_PLUGINS" in os.environ, "plugins": plugins,
            "native_plugins": [sdk_gestor_nativo.resumen(r) for r in sdk_gestor_nativo.instalados().values()]}


@herramienta("get_plugin_settings", "avanzado", "Lee las preferencias de un plugin activo o la configuración de "
             "un plugin nativo: clave, etiqueta, valor, valor por defecto, tipo y ayuda.")
def get_plugin_settings(sesion, plugin: str):
    """plugin: ID del plugin (p. ej. 'mediciones'); list_plugins lo muestra."""
    return _preferencias(plugin)


@herramienta("set_plugin_settings", "avanzado", "Cambia preferencias de un plugin activo o la configuración de un "
             "plugin nativo. Cada valor debe tener el tipo de su valor por defecto; se guardan para los próximos usos.")
def set_plugin_settings(sesion, plugin: str, values: dict):
    """plugin: ID del plugin activo o nativo.
    values: {clave: valor}, p. ej. {"margen": 2.5, "avisar": true}."""
    if plugin in sdk_gestor_nativo.instalados():
        try:
            sdk_gestor_nativo.guardar_config(plugin, values)
        except ValueError as exc:
            raise error("INVALID_ARGUMENTS", str(exc)) from None
        return _preferencias_nativas(plugin)
    _plugin(plugin)
    try:
        sdk.guardar_preferencias(plugin, values)
    except ValueError as exc:
        raise error("INVALID_ARGUMENTS", str(exc)) from None
    return _preferencias(plugin)


@herramienta("check_plugin_package", "avanzado", "Revisa un paquete de plugin (.whl o .omplugin) sin importar ni "
             "ejecutar su código: dice su ID y su punto de entrada o sus tareas, o por qué Archivo › Plugins lo rechazaría.")
def check_plugin_package(sesion, path: str):
    """path: ruta del archivo .whl o .omplugin."""
    ruta = Path(path)
    if not ruta.is_file():
        raise error("FILE_NOT_FOUND", f"No existe el archivo {path}")
    if ruta.suffix.lower() == ".omplugin":
        datos = _nativo(sdk_paquetes_nativos.inspeccionar, ruta, sdk._id_valido)
        return {"id": datos["id"], "version": datos["version"], "kind": "native",
                "tasks": sorted(datos.get("tasks", {})), "permissions": sorted(datos["permissions"]), "valid": True}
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


@herramienta("install_native_plugin", "avanzado", "Instala un plugin nativo .omplugin (motores de Windows fuera de "
             "proceso) sin ejecutarlo. Queda inactivo hasta que la persona lo autorice en Archivo › Plugins.")
def install_native_plugin(sesion, path: str):
    """path: ruta del archivo .omplugin."""
    resultado = _nativo(sdk_gestor_nativo.instalar, path)
    return {**resultado, "granted": False, "next": "La persona lo autoriza en Archivo › Plugins"}


@herramienta("update_native_plugin", "avanzado", "Reemplaza la versión de un plugin nativo instalado. Si algo falla "
             "queda la anterior entera; la versión nueva vuelve a pedir la autorización de la persona.")
def update_native_plugin(sesion, plugin: str, path: str):
    """plugin: ID del plugin nativo instalado; list_plugins lo muestra en native_plugins.
    path: ruta del .omplugin nuevo, con el mismo ID."""
    resultado = _nativo(sdk_gestor_nativo.actualizar, plugin, path)
    return {**resultado, "granted": False, "next": "La persona lo autoriza en Archivo › Plugins"}


@herramienta("uninstall_native_plugin", "avanzado", "Quita un plugin nativo: borra su paquete, sus archivos y su "
             "autorización. No toca proyectos ni otros plugins.")
def uninstall_native_plugin(sesion, plugin: str):
    """plugin: ID del plugin nativo instalado."""
    _nativo(sdk_gestor_nativo.desinstalar, plugin)
    return {"id": plugin, "removed": True}
