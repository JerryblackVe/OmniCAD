"""P-407 · Recargar un plugin autorizado sin cerrar la app: vuelve a importar su código y cambia solo sus registros.

Para quien hace un plugin (`pip install -e` + OMNICAD_PLUGINS, o «Actualizar…» con la rueda nueva). Si el código
nuevo no carga, queda la versión de antes. Sin Qt: la ventana (ui/recarga_plugins.py), la CLI y el MCP (herramienta
`reload_plugin`) usan estas funciones. Los .omplugin no las necesitan: corren fuera del proceso. Lo que el plugin dejó
andando (un hilo, una conexión) no se corta."""
import importlib
import os
import sys
import zipimport

from . import sdk, sdk_aprobaciones, sdk_comandos_nativos, sdk_fabrica, sdk_formatos_archivo, sdk_macros, sdk_paquetes, sdk_trabajos
from .api import catalogo_atajos, catalogo_cinta
from .api.registro import _CATALOGO, herramienta
from .nucleo import aislado
from .timeline import operaciones

_SECCION = "UTILIDADES/COMPLEMENTOS"


def _registros():
    """Los diccionarios donde un plugin deja algo al cargar (además de los manejadores de eventos)."""
    return (_CATALOGO, operaciones.TIPOS_OPERACION, sdk.COMANDOS_VISUALES, sdk.UBICACIONES, sdk.SIGUIENTES, sdk.VISTAS,
            sdk.BOCETOS, sdk.CARGADOS, sdk.ERRORES_CARGA, sdk_formatos_archivo.REGISTRADOS, catalogo_atajos.CATALOGO, catalogo_cinta.SECCIONES,
            sdk._temas_ui().PLUGINS, sdk.MENUS, sdk.ICONOS, sdk.CLIC_DERECHO, sdk.ESTILOS_VISUALES)


def _olvidar_zip(ruta):
    """Python guarda el índice de cada .whl que leyó: sin esto, tras reemplazarlo lee posiciones viejas."""
    for cache in (sys.path_importer_cache, zipimport._zip_directory_cache):
        for clave in [c for c in cache if c.startswith(str(ruta))]:
            del cache[clave]
    importlib.invalidate_caches()


def _quitar(nombre):
    prefijo = f"plugin_{nombre}__"
    for registro in (_CATALOGO, operaciones.TIPOS_OPERACION, sdk.COMANDOS_VISUALES, sdk.UBICACIONES,
                     sdk.SIGUIENTES, sdk.VISTAS, sdk.BOCETOS, catalogo_atajos.CATALOGO, sdk._temas_ui().PLUGINS, sdk.MENUS,
                     sdk.ICONOS, sdk.CLIC_DERECHO, sdk.ESTILOS_VISUALES):
        for clave in [c for c in registro if c.removeprefix("sk_").startswith(prefijo)]:
            del registro[clave]
    formatos = sdk_formatos_archivo.REGISTRADOS
    for extension in [e for e, f in formatos.items() if f.plugin == nombre]:
        del formatos[extension]
    for lista in sdk._MANEJADORES.values():
        lista[:] = [(plugin, funcion) for plugin, funcion in lista if plugin != nombre]
    sdk.CARGADOS.pop(nombre, None)
    sdk.ERRORES_CARGA.pop(nombre, None)
    sdk_trabajos.cancelar_de(nombre)     # sus trabajos largos cortan en el próximo avance
    # La sección vuelve a la de fábrica: `_publicar_comandos` le suma los botones como al arrancar.
    catalogo_cinta.SECCIONES[_SECCION] = [c for c in catalogo_cinta.SECCIONES[_SECCION]
                                          if not (c.startswith("plugin_") and "__" in c)]


def recargar(nombre, en_uso=()):
    """Vuelve a cargar el plugin activado `nombre`. `en_uso`: tipos de operación de los diseños abiertos; si la versión
    nueva ya no trae uno de los suyos, no se cambia nada. Devuelve {"id", "tools", "operations"}."""
    if nombre not in (*sdk.autorizados(), sdk_macros.ID) and nombre not in sdk_comandos_nativos.activos():
        raise ValueError(f"El plugin {nombre!r} no está activado (Archivo › Administrar plugins)")
    prefijo = f"plugin_{nombre}__"
    coincidencias = [(punto, ruta) for punto, ruta in sdk._entradas() if punto.name == nombre]
    raices = {punto.module.split(".", 1)[0] for punto, _ruta in coincidencias} - {"omnicad"}

    def propios():
        return [m for m in sys.modules if m.split(".", 1)[0] in raices]

    antes = [dict(r) for r in _registros()]
    manejadores = {evento: list(lista) for evento, lista in sdk._MANEJADORES.items()}
    modulos = {m: sys.modules[m] for m in propios()}

    def reponer():
        for registro, copia in zip(_registros(), antes, strict=True):
            registro.clear()
            registro.update(copia)
        for evento, lista in list(sdk._MANEJADORES.items()):
            lista[:] = manejadores.get(evento, [])      # también los «temporizador:N» que la carga nueva alcanzó a sumar
        for m in propios():
            del sys.modules[m]
        sys.modules.update(modulos)

    try:
        _quitar(nombre)
        for m in propios():
            del sys.modules[m]
        for _punto, ruta in coincidencias:
            if ruta is not None:
                _olvidar_zip(ruta)
        sdk._cargar_plugins(herramienta, _CATALOGO, operaciones, solo=nombre)
        sdk._publicar_comandos(catalogo_atajos.CATALOGO, catalogo_cinta.SECCIONES)
        motivo = sdk.ERRORES_CARGA.get(nombre)
        faltan = sorted(t for t in set(en_uso) if t.startswith(prefijo) and t not in operaciones.TIPOS_OPERACION)
        if not motivo and faltan:
            motivo = f"el diseño abierto usa {', '.join(faltan)} y la versión nueva no lo trae"
    except BaseException:
        reponer()
        raise
    if motivo:
        reponer()
        if nombre not in sdk.CARGADOS:
            sdk.ERRORES_CARGA[nombre] = motivo
            raise ValueError(f"No se pudo cargar {nombre}: {motivo}")
        raise ValueError(f"No se recargó {nombre}, sigue como antes: {motivo}")
    aislado.cerrar_trabajador()     # el proceso de cálculo (y su repuesto) tiene el código viejo
    return {"id": nombre, "tools": sorted(c for c in _CATALOGO if c.startswith(prefijo)),
            "operations": sorted(c for c in operaciones.TIPOS_OPERACION if c.startswith(prefijo))}


def actualizar_activo(nombre, ruta, en_uso=(), aceptados=()):
    """«Actualizar…» sobre una rueda activada: la cambia y la recarga; si la nueva no carga, vuelve la de antes.
    `aceptados`: los permisos de más que la persona ya dijo que sí (se los nombraron antes de llamar)."""
    if "OMNICAD_PLUGINS" in os.environ:
        raise ValueError("La variable OMNICAD_PLUGINS tiene prioridad")
    destino = sdk.carpeta_datos() / "plugins" / f"{nombre}.whl"
    anterior = destino.read_bytes()
    previa = sdk_aprobaciones.estado(nombre, destino)
    sdk_paquetes.instalar(ruta, destino.parent, sdk.GRUPO_ENTRADA, sdk._id_valido, sdk.plugins_instalados,
                          actualizar=nombre)
    permitidos = {*previa["permisos"], *aceptados, *sdk_fabrica.aceptados(nombre, destino)}
    if previa["vigente"] and set(sdk_aprobaciones.declarados(destino)) <= permitidos:
        sdk_aprobaciones.aprobar(nombre, destino, permitidos)     # la persona la eligió y no pide más de lo que aceptó
    try:
        return recargar(nombre, en_uso)
    except BaseException:
        temporal = destino.with_suffix(".anterior")
        temporal.write_bytes(anterior)
        os.replace(temporal, destino)
        _olvidar_zip(destino)
        if previa["vigente"]:
            sdk_aprobaciones.aprobar(nombre, destino, previa["permisos"])
        raise
