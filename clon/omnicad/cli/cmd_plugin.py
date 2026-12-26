# -*- coding: utf-8 -*-
"""Subcomando `plugin-task`: corre una tarea de un plugin nativo de punta a punta y espera (P-268). Usa las mismas
herramientas que el MCP y el Asistente (start_plugin_task, get_plugin_task, cancel_plugin_task,
get_plugin_task_result); Ctrl+C cancela el trabajo y no deja procesos ni temporales."""
import json
import re
import time

from . import util

PAUSA = 0.25   # segundos entre consultas del estado


def _args(pares):
    args = {}
    for par in pares:
        clave, igual, texto = par.partition("=")
        if not igual or not clave:
            raise util.UsoError(f"Los argumentos de la tarea van como clave=valor, no '{par}'.")
        try:
            args[clave] = json.loads(texto)
        except ValueError:
            args[clave] = texto
    return args


def _entradas(pares):
    if pares is None:
        return None
    entradas = {}
    for par in pares:
        clave, igual, texto = par.partition("=")
        cuerpos = [ref.strip() for ref in texto.split(",")]
        if not igual or not clave or clave in entradas or not texto.strip():
            raise util.UsoError("Usá --input puerto=valor sin repetir puerto")
        if texto == "@parametros":
            entradas[clave] = {"parameters": True}
        elif texto.startswith("@job:"):
            from ..sdk_enlaces_nativos import desde_cli

            try:
                entradas[clave] = desde_cli(texto)
            except ValueError as exc:
                raise util.UsoError(str(exc)) from None
        elif texto.startswith("@"):
            if not texto[1:].strip():
                raise util.UsoError("Falta la ruta del archivo de entrada")
            entradas[clave] = {"file": texto[1:]}
        elif all(cuerpos):
            entradas[clave] = cuerpos
        else:
            raise util.UsoError("Lista de cuerpos inválida")
    return entradas


def _exportacion(ruta, puerto):
    if ruta is not None and puerto is None:
        clave, igual, destino = ruta.partition("=")
        if igual and re.fullmatch(r"[a-z][a-z0-9_]{0,31}", clave):
            if not destino.strip():
                raise util.UsoError("Falta la ruta de exportación")
            return destino, clave
    return ruta, puerto


def correr_tarea(ns):
    if ns.field is not None and ns.read is None:
        raise util.UsoError("--field requiere --read")
    entradas = _entradas(ns.input)
    exportar, puerto = _exportacion(ns.export, ns.export_port)
    aplicar = ns.apply is not None
    salidas = ns.apply.split(",") if ns.apply else None
    sesion, abierto, previos, falla = util.abrir_sesion(ns.doc)
    if falla is not None:
        util.mostrar("open_document", falla, ns.json)
        return 1
    llamar = util.api().llamar
    r = llamar(sesion, "start_plugin_task", {"plugin": ns.plugin, "task": ns.tarea, "bodies": ns.bodies or None,
                                             "args": _args(ns.pares), "inputs": entradas,
                                             **({"sequential": True} if getattr(ns, "sequential", False) else {}),
                                             **({"use_cache": True} if getattr(ns, "use_cache", False) else {})})
    if not r["ok"]:
        util.mostrar("start_plugin_task", r, ns.json, previos)
        return 1
    job, ultimo = r["result"]["job"], None
    if not ns.json and (aviso := r["result"].get("device_message")):
        util.decir(aviso, error=True)
    try:
        while r["ok"] and r["result"]["state"] in ("en_cola", "corriendo", "revisando"):
            avance = r["result"]["progress"]
            linea = f"{r['result']['state']} {'' if avance is None else f'{round(100 * avance)} % '}{r['result']['message']}"
            if linea != ultimo and not ns.json:
                util.decir(linea, error=True)
                ultimo = linea
            time.sleep(PAUSA)
            r = llamar(sesion, "get_plugin_task", {"job": job})
    except KeyboardInterrupt:
        r = llamar(sesion, "cancel_plugin_task", {"job": job})
        util.mostrar("cancel_plugin_task", r, ns.json)
        return 130
    if not r["ok"] or r["result"]["state"] != "listo":
        util.mostrar("get_plugin_task", r, ns.json, previos)
        return 1
    cache_info = {k: r["result"][k] for k in ("cache_hit", "cache_source") if k in r["result"]}
    if cache_info.get("cache_hit") and not ns.json:
        util.decir("Resultado reutilizado de caché", error=True)
    if not r["result"]["has_result"] and not aplicar and exportar is None and ns.read is None:
        util.mostrar("get_plugin_task", r, ns.json, previos)     # la tarea no devuelve geometría: terminó bien
        return 0
    lectura = None
    if ns.read is not None:
        argumentos = {"job": job, "output": ns.read, "offset": ns.offset, "limit": ns.limit}
        if ns.field is not None:
            argumentos["field"] = ns.field
        lectura = llamar(sesion, "read_plugin_task_output", argumentos)
        if lectura["ok"]:
            lectura["result"].update(cache_info)
        if not lectura["ok"] or not aplicar and exportar is None:
            util.mostrar("read_plugin_task_output", lectura, ns.json, previos)
            return util.codigo(lectura)
    r = llamar(sesion, "get_plugin_task_result", {"job": job, "apply": aplicar, "export_path": exportar,
                                                  "name": ns.name, "outputs": salidas, "output": puerto})
    if r["ok"] and lectura is not None:
        r["result"]["read"] = lectura["result"]
    guardado = None
    if r["ok"] and aplicar and not ns.no_save and util.puede_guardar(sesion, abierto):
        falla, guardado = util.guardar(sesion)
        r = falla or r
    util.mostrar("plugin-task", r, ns.json, previos, guardado)
    return util.codigo(r)


def aislamiento(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    r = falla or util.api().llamar(sesion, "get_native_isolation_status", {})
    if ns.json or not r["ok"]:
        util.mostrar("get_native_isolation_status", r, ns.json, previos)
    else:
        informe = r["result"]
        util.decir(f"Aislamiento: {informe['backend']}" if informe["available"] else informe["reason"],
                   error=not informe["available"])
        if informe.get("notice"):
            util.decir(informe["notice"])
    return 0 if r["ok"] and r["result"]["available"] else 1


def python_incluido(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    r = falla or util.api().llamar(sesion, "get_plugin_python_runtimes", {"plugin": ns.plugin})
    if ns.json or not r["ok"]:
        util.mostrar("get_plugin_python_runtimes", r, ns.json, previos)
    else:
        motores = r["result"]["python_engines"]
        if not motores:
            util.decir("Sin intérpretes Python incluidos")
        for motor, datos in motores.items():
            util.decir(f"{motor}: Python incluido {datos['version']} · fuera de OmniCAD")
            util.decir(f"  Runtime: {datos['runtime']} · Script: {datos['script']}")
    return util.codigo(r)


def dependencias_incluidas(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    r = falla or util.api().llamar(sesion, "get_plugin_dependencies", {"plugin": ns.plugin})
    if ns.json or not r["ok"]:
        util.mostrar("get_plugin_dependencies", r, ns.json, previos)
    else:
        motores = r["result"]["dependencies"]
        if not motores:
            util.decir("Sin dependencias declaradas")
        for motor, dep in motores.items():
            util.decir(f"{motor}: {', '.join(dep['components'])}")
            util.decir(f"  Bibliotecas: {', '.join(dep['libraries']) or 'ninguna'}")
            util.decir(f"  Módulos Python: {', '.join(dep['python_paths']) or 'ninguno'}")
    return util.codigo(r)


def graficar(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    if falla is not None:
        util.mostrar("open_document", falla, ns.json)
        return 1
    r = util.api().llamar(sesion, "visualize_plugin_data", {"path": ns.archivo, "field": ns.field,
                          "projection": ns.projection, "x_column": ns.x_column, "y_column": ns.y_column,
                          "limit": ns.limit, "svg_path": ns.svg})
    util.mostrar("visualize_plugin_data", r, ns.json, previos)
    return util.codigo(r)


def listar_trabajos(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    r = falla or util.api().llamar(sesion, "get_plugin_task", {})
    util.mostrar("get_plugin_task", r, ns.json, previos)
    return util.codigo(r)


def repetir_trabajo(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    if falla is not None:
        util.mostrar("retry_plugin_task", falla, ns.json, previos)
        return 1
    llamar = util.api().llamar
    r = llamar(sesion, "retry_plugin_task", {"job": ns.job})
    if not r["ok"]:
        util.mostrar("retry_plugin_task", r, ns.json, previos)
        return 1
    job = r["result"]["job"]
    try:
        while r["ok"] and r["result"]["state"] in ("en_cola", "corriendo", "revisando"):
            time.sleep(PAUSA)
            r = llamar(sesion, "get_plugin_task", {"job": job})
    except KeyboardInterrupt:
        util.mostrar("cancel_plugin_task", llamar(sesion, "cancel_plugin_task", {"job": job}), ns.json)
        return 130
    util.mostrar("get_plugin_task", r, ns.json, previos)
    return 0 if r["ok"] and r["result"]["state"] == "listo" else 1


def optimizar(ns):
    try:
        grilla = json.loads(ns.grid)
    except ValueError as exc:
        raise util.UsoError("La grilla debe ser un objeto JSON") from exc
    sesion, _, previos, falla = util.abrir_sesion(None)
    if falla is not None:
        util.mostrar("start_plugin_optimization", falla, ns.json, previos)
        return 1
    llamar = util.api().llamar
    r = llamar(sesion, "start_plugin_optimization", {
        "job": ns.job, "grid": grilla, "output": ns.output, "metric": ns.metric,
        "direction": ns.direction, "max_runs": ns.max_runs, "max_seconds": ns.max_seconds,
        "use_cache": ns.use_cache})
    if not r["ok"]:
        util.mostrar("start_plugin_optimization", r, ns.json, previos)
        return 1
    args = {"optimization": r["result"]["optimization"]}
    cortado = False
    try:
        while r["ok"] and r["result"]["state"] == "corriendo":
            time.sleep(PAUSA)
            r = llamar(sesion, "get_plugin_optimization", args)
    except KeyboardInterrupt:
        cortado = True
        r = llamar(sesion, "cancel_plugin_optimization", args)
        while r["ok"] and r["result"]["state"] == "corriendo":
            time.sleep(PAUSA)
            r = llamar(sesion, "get_plugin_optimization", args)
    util.mostrar("get_plugin_optimization", r, ns.json, previos)
    return 130 if cortado else (0 if r["ok"] and r["result"]["state"] == "listo" else 1)


def informe_optimizacion(ns):
    sesion, _, previos, falla = util.abrir_sesion(None)
    r = falla or util.api().llamar(sesion, "get_plugin_optimization", {"optimization": ns.optimization})
    util.mostrar("get_plugin_optimization", r, ns.json, previos)
    return util.codigo(r)


def revisar_paquete(ns):
    """`plugin-check`: la misma revisión de `check_plugin_package` (sin importar ni ejecutar el paquete)."""
    sesion, _, previos, falla = util.abrir_sesion(None)
    if falla is not None:
        util.mostrar("check_plugin_package", falla, ns.json, previos)
        return 1
    r = util.api().llamar(sesion, "check_plugin_package", {"path": ns.paquete})
    util.mostrar("check_plugin_package", r, ns.json, previos)
    return util.codigo(r)


def probar_plugin(ns):
    """`plugin-test`: corre los casos de un archivo JSON contra un plugin en una carpeta de datos temporal (P-517)."""
    from .. import sdk_probador
    try:
        informe = sdk_probador.probar(ns.paquete, ns.casos, ns.strict, ns.allow)
    except sdk_probador.ErrorCasos as exc:
        raise util.UsoError(str(exc)) from None
    if ns.json:
        util.mostrar("test_plugin", {"ok": True, "result": informe}, True)
        return 0 if informe["ok"] else 1
    for caso in informe["cases"]:
        util.decir(("OK    " if caso["ok"] else "FALLA ") + caso["name"])
        for problema in caso["problems"]:
            util.decir(f"      {problema}")
    if informe["uncovered"]:
        util.decir(("FALTA CASO: " if ns.strict else "sin caso: ") + ", ".join(informe["uncovered"]))
    if informe["denied"]:
        util.decir("sin conceder (probar no es aprobar): " + ", ".join(informe["denied"]) + "; usá --allow para dárselos")
    util.decir(f"{informe['plugin']}: {informe['passed']} de {informe['total']} casos bien"
               + (" · modo estricto" if ns.strict else ""))
    return 0 if informe["ok"] else 1


def registrar(sub, comun):
    chequeo = sub.add_parser("plugin-check", parents=[comun], help="revisa un paquete .whl o .omplugin sin ejecutarlo")
    chequeo.add_argument("paquete", help="ruta del .whl o .omplugin")
    chequeo.set_defaults(func=revisar_paquete)
    prueba = sub.add_parser(
        "plugin-test", parents=[comun], help="prueba un plugin .whl con casos de un JSON (entrada, resultado, volumen, caja)",
        description="Carga el plugin en una carpeta de datos temporal (no toca lo que tenés instalado), lo aprueba con lo "
                    "que su código declara y corre cada caso. Con --strict falla si el plugin ofrece una herramienta, "
                    "acción u operación sin caso (para CI).",
        epilog="Salida: 0 todo bien, 1 falló un caso o, con --strict, falta uno, 2 error de uso. Formato de los casos: "
               "docs/plugins/README.md › «Probar un plugin».")
    prueba.add_argument("paquete", help="ruta del .whl, o de la carpeta del plugin (con pyproject.toml)")
    prueba.add_argument("casos", help="archivo JSON con los casos")
    prueba.add_argument("--strict", action="store_true", help="falla si algo que ofrece el plugin no tiene caso")
    prueba.add_argument("--allow", nargs="+", default=[], choices=("archivos", "red", "programas"),
                        help="conceder también estos permisos delicados (por defecto no se dan)")
    prueba.set_defaults(func=probar_plugin)
    dep = sub.add_parser("plugin-dependencies", parents=[comun], help="consulta dependencias incorporadas sin ejecutar")
    dep.add_argument("plugin", help="ID del plugin nativo instalado")
    dep.set_defaults(func=dependencias_incluidas)
    py = sub.add_parser("plugin-python", parents=[comun], help="consulta Python incluido sin ejecutar el motor")
    py.add_argument("plugin", help="ID del plugin nativo instalado")
    py.set_defaults(func=python_incluido)
    opt = sub.add_parser("plugin-optimize", parents=[comun], help="optimiza argumentos de un trabajo base")
    opt.add_argument("job", help="ID del trabajo base")
    opt.add_argument("--grid", required=True, help="objeto JSON argumento a lista de valores")
    opt.add_argument("--output", required=True, help="puerto JSON de objetivo")
    opt.add_argument("--metric", required=True, help="clave numérica de objetivo")
    opt.add_argument("--direction", choices=("min", "max"), default="min")
    opt.add_argument("--max-runs", type=int, default=20)
    opt.add_argument("--max-seconds", type=int, default=300)
    opt.add_argument("--use-cache", action="store_true", help="reusar resultados deterministas sin efectos externos")
    opt.set_defaults(func=optimizar)
    informe = sub.add_parser("plugin-optimization", parents=[comun], help="consulta optimizaciones guardadas")
    informe.add_argument("optimization", nargs="?", help="ID; vacío lista informes")
    informe.set_defaults(func=informe_optimizacion)
    revision = sub.add_parser("plugin-isolation", parents=[comun], help="comprueba el aislamiento de motores nativos")
    revision.set_defaults(func=aislamiento)
    g = sub.add_parser("plugin-plot", parents=[comun], help="grafica datos CSV, VTK o VTU exportados")
    g.add_argument("archivo", help="archivo CSV, VTK o VTU")
    g.add_argument("--field", help="nombre del campo escalar")
    g.add_argument("--projection", choices=("iso", "xy", "xz", "yz"), default="iso")
    g.add_argument("--x-column", type=int, help="columna X desde cero; por defecto, fila")
    g.add_argument("--y-column", type=int, help="columna Y desde cero; por defecto, primera")
    g.add_argument("--limit", type=int, default=2000, help="máximo de muestras (1 a 5000)")
    g.add_argument("--svg", help="guardar vista en un archivo .svg nuevo")
    g.set_defaults(func=graficar)
    listar = sub.add_parser("plugin-jobs", parents=[comun], help="lista trabajos activos y guardados")
    listar.set_defaults(func=listar_trabajos)
    repetir = sub.add_parser("plugin-retry", parents=[comun], help="repite un trabajo con sus entradas guardadas")
    repetir.add_argument("job", help="ID del trabajo anterior")
    repetir.set_defaults(func=repetir_trabajo)
    p = sub.add_parser(
        "plugin-task", parents=[comun], help="corre una tarea de un plugin nativo y espera el resultado",
        description="Corre la tarea de un plugin nativo autorizado (Archivo › Administrar plugins) sobre una copia de los cuerpos "
                    "elegidos, muestra el avance y, al terminar, describe el resultado, lo exporta (--export) y/o lo "
                    "aplica como un paso del timeline (--apply, guarda el --doc salvo --no-save). Ctrl+C cancela. "
                    "`omnicad call list_plugin_tasks` lista las tareas y sus argumentos.",
        epilog="Salida: 0 ok, 1 la tarea falló o pasó un tope, 2 error de uso, 130 cancelada con Ctrl+C.")
    p.add_argument("plugin", help="ID del plugin nativo")
    p.add_argument("tarea", help="ID de la tarea")
    p.add_argument("pares", nargs="*", metavar="clave=valor", help="argumentos de la tarea")
    p.add_argument("--doc", metavar="archivo.omnicad", help="proyecto con los cuerpos (tiene que existir)")
    grupo = p.add_mutually_exclusive_group()
    grupo.add_argument("--bodies", nargs="+", metavar="cuerpo", help="cuerpos para una tarea de un solo puerto")
    grupo.add_argument("--input", action="append", metavar="puerto=c1,c2", help="cuerpos, @archivo, @parametros o @job:ID:salida por puerto (repetible)")
    p.add_argument("--apply", nargs="?", const="", metavar="puerto,…", help="aplicar las salidas elegidas o todas")
    p.add_argument("--name", help="nombre del paso al aplicar (si falta, el título de la tarea)")
    p.add_argument("--export", metavar="[puerto=]ruta", help="exportar STEP, STL, 3MF, BREP, JSON, CSV, G-code, VTK o VTU")
    p.add_argument("--export-port", metavar="puerto", help="salida a exportar si hay varias")
    p.add_argument("--read", metavar="puerto", help="leer JSON o páginas de CSV, G-code, VTK o VTU")
    p.add_argument("--field", metavar="nombre", help="campo VTK/VTU; sin campo lee puntos")
    p.add_argument("--offset", type=int, default=0, help="primera fila o renglón (desde 0)")
    p.add_argument("--limit", type=int, default=100, help="cantidad máxima de filas o renglones (1 a 1000)")
    p.add_argument("--sequential", action="store_true", help="espera un turno exclusivo sin otros motores")
    p.add_argument("--use-cache", action="store_true", help="reusar resultado de una tarea determinista sin efectos externos")
    p.add_argument("--no-save", action="store_true", help="no guardar el archivo aunque se aplique")
    p.set_defaults(func=correr_tarea)
