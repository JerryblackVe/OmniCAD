"""Diagnóstico de plugins nativos: espera el informe y Ctrl+C cancela."""
from . import util


def diagnosticar(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    if falla is not None:
        util.mostrar("diagnose_native_plugin", falla, ns.json, previos)
        return 1
    try:
        r = util.api().llamar(sesion, "diagnose_native_plugin", {"plugin": ns.plugin, "engine": ns.engine,
                                                                 "run": not ns.static})
    except KeyboardInterrupt:
        util.decir("Diagnóstico cancelado", error=True)
        return 130
    if not r["ok"]:
        util.mostrar("diagnose_native_plugin", r, ns.json, previos)
        return 1
    informe = r["result"]
    aprobado = informe["integrity"] and all(m["state"] in ("passed", "not_declared", "not_run")
                                           for m in informe["motors"])
    if ns.json or aprobado:
        util.mostrar("diagnose_native_plugin", r, ns.json, previos)
    else:
        util.decir(f"Diagnóstico con fallas\n{util.texto_resultado('diagnose_native_plugin', informe)}", error=True)
    return 0 if aprobado else 1


def publicador(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    r = falla or util.api().llamar(sesion, "get_native_publisher_status", {"plugin": ns.plugin})
    util.mostrar("get_native_publisher_status", r, ns.json, previos)
    return 0 if r["ok"] and r["result"]["state"] == "valid" else 1


def registrar(sub, comun):
    firma = sub.add_parser("plugin-publisher", parents=[comun], help="muestra firma y huella del publicador")
    firma.add_argument("plugin", help="ID del plugin nativo instalado")
    firma.set_defaults(func=publicador)
    p = sub.add_parser("plugin-diagnose", parents=[comun], help="comprueba un plugin nativo instalado",
                       description="Revisa el inventario y ejecuta autopruebas solo si el plugin está autorizado.")
    p.add_argument("plugin", help="ID del plugin nativo")
    p.add_argument("--engine", metavar="motor", help="motor a comprobar; si falta, todos")
    p.add_argument("--static", action="store_true", help="solo revisar archivos, sin ejecutar motores")
    p.set_defaults(func=diagnosticar)
