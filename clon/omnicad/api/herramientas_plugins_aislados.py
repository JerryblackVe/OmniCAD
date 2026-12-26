# -*- coding: utf-8 -*-
"""P-516 · Herramienta de solo lectura sobre los plugins .whl que corren en su propio proceso.

Aprobar no es una herramienta: lo que un plugin puede hacer lo decide la persona en Archivo › Administrar plugins (el botón «Aprobar…» de la
tarjeta de un plugin cuya rueda cambió lo aprueba de nuevo). Acá solo se mira qué está aprobado y qué le pasó al proceso."""
from .. import sdk, sdk_aprobaciones, sdk_proceso
from .errores import error
from .registro import herramienta

_PERMISOS_DEL_SISTEMA = (("red", "network"), ("programas", "programs"))   # P-521: los hace cumplir el sistema operativo


@herramienta("get_plugin_isolation_status", "avanzado", "Si esta máquina puede aislar los plugins .whl: isolated (true = el sistema "
             "operativo los confina, false = no, null = no se pudo probar), reason (por qué no, en un renglón), detail (cómo "
             "arreglarlo, si se sabe) y blocked (algo impide arrancarlos aunque el sistema sepa aislar: la carpeta de datos "
             "sin permiso o sin disco). No lanza ningún plugin ni cambia nada (prueba la carpeta de datos con una carpeta que borra al terminar).")
def get_plugin_isolation_status(sesion):
    return sdk_proceso.estado_de_plugins()


@herramienta("get_plugin_permissions", "avanzado", "Qué aprobó la persona de un plugin .whl y qué hizo su proceso: si la "
             "aprobación sigue valiendo para la rueda actual (se ata al hash), los permisos aprobados y los que su código "
             "declara, cuáles hace cumplir OmniCAD (lee, cambia, datos, eventos, archivos), qué confina el sistema operativo "
             "de ese proceso (confinement: backend appcontainer / job-object / linux-namespaces / none y, por red, programas y "
             "archivos, enforced = cerrado, allowed = la persona lo aprobó, not_enforced = esta máquina no puede cerrarlo), y el "
             "estado del proceso: vivo, reinicios, lo que se le negó y lo último que escribió en su salida de errores; "
             "«deferred» es true mientras el plugin está registrado desde su manifiesto guardado y su proceso aún no arrancó "
             "(arranca en el primer uso). Un plugin que llegó como paquete de pip no tiene proceso aparte: contesta "
             "isolated false y confinement «in_process». Si esta máquina no pudo aislarlo, unconfined_reason dice por qué. "
             "No aprueba ni cambia nada.")
def get_plugin_permissions(sesion, plugin: str):
    """plugin: id del plugin instalado como .whl (o como paquete de pip, que corre dentro de OmniCAD)."""
    entradas = list(sdk._entradas())
    rutas = {punto.name: ruta for punto, ruta in entradas if ruta is not None}
    if plugin not in rutas and any(punto.name == plugin for punto, _ruta in entradas):     # B-1317: un entry point de pip
        return {"plugin": plugin, "isolated": False, "confinement": "in_process", "approved": False,
                "note": "Este plugin llegó como paquete de pip: corre dentro de OmniCAD, sin proceso aparte, sin hash ni "
                        "permisos aprobados. Solo instalá paquetes de gente de confianza."}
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
            "unconfined_reason": None if host is None else host.trabajo.sin_aislamiento,
            "note": ("El sistema operativo confina este proceso: sin red ni programas salvo lo que aprobaste, y solo sus "
                     "propios archivos." if not sin_cerrar else
                     "El sistema operativo NO confina «" + "» ni «".join(sin_cerrar) + "» de este plugin (esta máquina "
                     "no puede aislarlo, o su proceso todavía no arrancó): el plugin puede usarlos aunque no los apruebes."),
            "process": proceso}
