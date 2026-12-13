# -*- coding: utf-8 -*-
"""P-516 · Herramienta de solo lectura sobre los plugins .whl que corren en su propio proceso.

Aprobar no es una herramienta: lo que un plugin puede hacer lo decide la persona en Archivo › Plugins (el botón «Aprobar…» de la
tarjeta de un plugin cuya rueda cambió lo aprueba de nuevo). Acá solo se mira qué está aprobado y qué le pasó al proceso."""
from .. import sdk, sdk_aprobaciones, sdk_proceso
from .errores import error
from .registro import herramienta

_PERMISOS_DEL_SISTEMA = (("red", "network"), ("programas", "programs"))   # P-521: los hace cumplir el sistema operativo


@herramienta("get_plugin_permissions", "avanzado", "Qué aprobó la persona de un plugin .whl y qué hizo su proceso: si la "
             "aprobación sigue valiendo para la rueda actual (se ata al hash), los permisos aprobados y los que su código "
             "declara, cuáles hace cumplir OmniCAD (lee, cambia, datos, eventos, archivos), qué confina el sistema operativo "
             "de ese proceso (confinement: backend appcontainer / job-object / linux-namespaces / none y, por red, programas y "
             "archivos, enforced = cerrado, allowed = la persona lo aprobó, not_enforced = esta máquina no puede cerrarlo), y el "
             "estado del proceso: vivo, reinicios, lo que se le negó y lo último que escribió en su salida de errores; "
             "«deferred» es true mientras el plugin está registrado desde su manifiesto guardado y su proceso aún no arrancó "
             "(arranca en el primer uso). No aprueba ni cambia nada.")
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
    confinamiento = None if host is None else dict(host.trabajo.confinamiento)
    sin_cerrar = [permiso for permiso, clave in _PERMISOS_DEL_SISTEMA
                  if confinamiento is None or confinamiento[clave] == "not_enforced"]
    return {"plugin": plugin, "isolated": host is not None, "approved": estado["aprobado"],
            "approval_current": estado["vigente"], "approved_permissions": estado["permisos"],
            "declared_permissions": sdk_aprobaciones.declarados(rutas[plugin]),
            "enforced": list(sdk_aprobaciones.APLICABLES), "not_confined": sin_cerrar,
            "confinement": confinamiento,
            "note": ("El sistema operativo confina este proceso: sin red ni programas salvo lo que aprobaste, y solo sus "
                     "propios archivos." if not sin_cerrar else
                     "El sistema operativo NO confina «" + "» ni «".join(sin_cerrar) + "» de este plugin (esta máquina "
                     "no puede aislarlo, o su proceso todavía no arrancó): el plugin puede usarlos aunque no los apruebes."),
            "process": proceso}
