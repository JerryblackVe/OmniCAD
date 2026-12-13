# -*- coding: utf-8 -*-
"""P-516 · Herramienta de solo lectura sobre los plugins .whl que corren en su propio proceso.

Aprobar no es una herramienta: lo que un plugin puede hacer lo decide la persona en Archivo › Plugins (destildar y volver
a tildar un plugin cuya rueda cambió lo aprueba de nuevo). Acá solo se mira qué está aprobado y qué le pasó al proceso."""
from .. import sdk, sdk_aprobaciones, sdk_proceso
from .errores import error
from .registro import herramienta

NO_CONFINADOS = ("red", "programas")      # fase 2: hoy el sistema operativo no los frena


@herramienta("get_plugin_permissions", "avanzado", "Qué aprobó la persona de un plugin .whl y qué hizo su proceso: si la "
             "aprobación sigue valiendo para la rueda actual (se ata al hash), los permisos aprobados y los que su código "
             "declara, cuáles hace cumplir OmniCAD (lee, cambia, datos, eventos, archivos) y cuáles NO están confinados por "
             "el sistema operativo todavía (red, programas), y el estado del proceso: vivo, reinicios, lo que se le negó y "
             "lo último que escribió en su salida de errores; «deferred» es true mientras el plugin está registrado desde su "
             "manifiesto guardado y su proceso aún no arrancó (arranca en el primer uso). No aprueba ni cambia nada.")
def get_plugin_permissions(sesion, plugin: str):
    """plugin: id del plugin instalado como .whl."""
    rutas = {punto.name: ruta for punto, ruta in sdk._entradas() if ruta is not None}
    if plugin not in rutas:
        raise error("PLUGIN_NOT_LOADED", f"No hay un plugin .whl «{plugin}» instalado.",
                    "list_plugins muestra los instalados.")
    estado = sdk_aprobaciones.estado(plugin, rutas[plugin])
    cargado = sdk.CARGADOS.get(plugin)
    host = getattr(cargado, "_anfitrion", None)
    proceso = None
    if host is not None:
        proceso = {"alive": host.vivo(), "deferred": host.de_cache, "starts": host.arranques, "stopped_reason": host.caido,
                   "denied": list(host.denegados[-20:]), "stderr": list(host.errores)[-10:],
                   "limits": {"memory_mb": sdk_proceso.MEMORIA_MB, "cpu_seconds": sdk_proceso.CPU_SEGUNDOS,
                              "processes": sdk_proceso.MAX_PROCESOS}}
    return {"plugin": plugin, "isolated": host is not None, "approved": estado["aprobado"],
            "approval_current": estado["vigente"], "approved_permissions": estado["permisos"],
            "declared_permissions": sdk_aprobaciones.declarados(rutas[plugin]),
            "enforced": list(sdk_aprobaciones.APLICABLES), "not_confined": list(NO_CONFINADOS),
            "note": "«red» y «programas» quedan anotados pero el sistema operativo todavía no los frena: un plugin "
                    "aprobado puede abrir conexiones o lanzar programas (fase 2).",
            "process": proceso}
