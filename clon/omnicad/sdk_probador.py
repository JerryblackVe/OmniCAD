# -*- coding: utf-8 -*-
"""P-517 · Probador declarativo de plugins Python (.whl): casos en un JSON con la entrada y lo que se espera, sin escribir
un solo test. Carga el plugin en una carpeta de datos TEMPORAL (nunca toca lo que la persona tiene instalado ni
autorizado), lo aprueba con lo que su código declara (o con `permissions` del archivo de casos, para probar con menos),
corre cada caso en una sesión nueva y compara. Con `strict`, falla si una herramienta, acción u operación del plugin no
tiene caso (para CI). Corre en el proceso que lo llama y cambia el estado global de `sdk`: la CLI (`plugin-test`) y la
herramienta de agentes lo lanzan en un proceso aparte. Sin Qt.

Formato de casos (JSON):
    {"permissions": ["lee", "cambia"],              # opcional; por defecto, los que declara el código
     "cases": [{"name": "caja chica",
                "setup": [{"call": "create_box", "args": {"length": 10, "width": 10, "height": 10}}],   # opcional
                "tool": "caja",                      # herramienta o acción del plugin (sin el prefijo plugin_<id>__)
                "args": {"largo": 20},
                "expect": {"ok": true,               # por defecto true; con error_kind, false
                           "error_kind": "INVALID_ARGUMENTS",
                           "result": {"cuerpos": 1},        # subconjunto del resultado
                           "volume": 8000, "bbox": [20, 20, 20], "tolerance": 0.001}}]}
    En vez de `tool`, `operation`: un paso del timeline del plugin (se crea con run_operation; `args` son sus params).
    Las rutas relativas (campos «archivo» y herramientas de OmniCAD) son contra la carpeta del archivo de casos."""
import contextlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from . import sdk, sdk_aprobaciones, sdk_paquetes

TOPE_CASOS = 500
SEGUROS = frozenset({"lee", "cambia", "datos", "eventos"})   # lo que se concede solo; el resto, con `permitir`
_GLOBALES = ("COMANDOS_VISUALES", "UBICACIONES", "CARGADOS", "ERRORES_CARGA", "BOCETOS", "VISTAS", "MENUS", "ICONOS", "CLIC_DERECHO", "ESTILOS_VISUALES")


class ErrorCasos(ValueError):
    """El archivo de casos o el paquete no sirven para probar."""


def leer_casos(ruta):
    """Lee y valida el archivo de casos; devuelve el dict. `ErrorCasos` dice qué caso y qué campo está mal."""
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ErrorCasos(f"No se pudo leer el archivo de casos {ruta}: {exc}") from None
    casos = datos.get("cases") if isinstance(datos, dict) else None
    if not isinstance(casos, list) or not casos or len(casos) > TOPE_CASOS:
        raise ErrorCasos(f"El archivo de casos necesita «cases»: una lista de 1 a {TOPE_CASOS} casos.")
    permisos = datos.get("permissions")
    if permisos is not None and not (isinstance(permisos, list) and set(permisos) <= set(sdk_aprobaciones.TODOS)):
        raise ErrorCasos(f"«permissions» tiene que ser una lista con {', '.join(sdk_aprobaciones.TODOS)}.")
    nombres = set()
    for i, caso in enumerate(casos, 1):
        if not isinstance(caso, dict) or not isinstance(caso.get("name"), str) or not caso["name"].strip():
            raise ErrorCasos(f"Caso {i}: falta «name» (un texto).")
        if caso["name"] in nombres:
            raise ErrorCasos(f"Caso «{caso['name']}»: el nombre está repetido.")
        nombres.add(caso["name"])
        if (("tool" in caso) == ("operation" in caso)
                or not isinstance(caso.get("tool", caso.get("operation")), str)):
            raise ErrorCasos(f"Caso «{caso['name']}»: pide exactamente uno de «tool» u «operation» (un texto).")
        if not isinstance(caso.get("args", {}), dict) or not isinstance(caso.get("expect", {}), dict):
            raise ErrorCasos(f"Caso «{caso['name']}»: «args» y «expect» son objetos.")
        pasos = caso.get("setup", [])
        if not isinstance(pasos, list) or not all(isinstance(p, dict) and isinstance(p.get("call"), str)
                                                  and isinstance(p.get("args", {}), dict) for p in pasos):
            raise ErrorCasos(f"Caso «{caso['name']}»: «setup» es una lista de {{\"call\": herramienta, \"args\": {{…}}}}.")
    return datos


def _contiene(real, esperado, tolerancia, donde="result"):
    """Problemas (lista de textos) de que `real` no contenga `esperado`: los objetos son subconjuntos, las listas se
    comparan entera y los números con `tolerancia` relativa."""
    numeros = (int, float)
    if (isinstance(esperado, numeros) and not isinstance(esperado, bool)
            and isinstance(real, numeros) and not isinstance(real, bool)):
        if abs(real - esperado) <= tolerancia * max(1.0, abs(esperado)):
            return []
        return [f"{donde}: esperaba {esperado}, dio {real}"]
    if isinstance(esperado, dict):
        if not isinstance(real, dict):
            return [f"{donde}: esperaba un objeto, dio {real!r}"]
        return [p for k, v in esperado.items()
                for p in (_contiene(real[k], v, tolerancia, f"{donde}.{k}") if k in real else [f"{donde}.{k}: falta"])]
    if isinstance(esperado, list):
        if not isinstance(real, list) or len(real) != len(esperado):
            return [f"{donde}: esperaba {esperado!r}, dio {real!r}"]
        return [p for i, (r, e) in enumerate(zip(real, esperado, strict=True)) for p in _contiene(r, e, tolerancia, f"{donde}[{i}]")]
    return [] if real == esperado else [f"{donde}: esperaba {esperado!r}, dio {real!r}"]


def _anclar(herramienta, args):
    """B-2116: los campos «archivo» piden la ruta completa; una relativa es contra la carpeta actual (la de los casos)."""
    tipo, clave = (args.get("type"), "params") if herramienta == "run_operation" else (herramienta, "values")
    campos, valores = sdk._campos_archivo(tipo), args.get(clave)
    if not campos or not isinstance(valores, dict):
        return args

    def completa(v):
        return os.path.abspath(os.path.expanduser(v)) if isinstance(v, str) and v else v

    return {**args, clave: {k: v if k not in campos else [completa(x) for x in v] if isinstance(v, list) else completa(v)
                            for k, v in valores.items()}}


def _correr_caso(api, caso, id_plugin, tipos):
    """(problemas, respuesta) de un caso, en una sesión nueva."""
    sesion = api.Sesion()
    for paso in caso.get("setup", []):
        previo = api.llamar(sesion, paso["call"], _anclar(paso["call"], paso.get("args", {})))
        if not previo["ok"]:
            return [f"setup «{paso['call']}» falló: {previo.get('mensaje')}"], None
    if "tool" in caso:
        nombre = f"plugin_{id_plugin}__{caso['tool']}"
        pedido = (nombre, caso.get("args", {}))
    else:
        tipo = caso["operation"] if caso["operation"].startswith("plugin_") else f"plugin_{id_plugin}__{caso['operation']}"
        if tipo not in tipos:
            return [f"el plugin no tiene la operación «{caso['operation']}»"], None
        pedido = ("run_operation", {"type": tipo, "params": caso.get("args", {})})
    if "tool" in caso and pedido[0] not in api.registro._CATALOGO:
        return [f"el plugin no tiene la herramienta o acción «{caso['tool']}»"], None
    respuesta = api.llamar(sesion, pedido[0], _anclar(*pedido))
    esperado = caso.get("expect", {})
    tolerancia = esperado.get("tolerance", 0.001)
    quiere_ok = esperado.get("ok", "error_kind" not in esperado)
    problemas = []
    if bool(respuesta["ok"]) != bool(quiere_ok):
        problemas.append("esperaba " + ("éxito" if quiere_ok else "un error") + ", dio "
                         + ("éxito" if respuesta["ok"] else f"{respuesta.get('error_kind')}: {respuesta.get('mensaje')}"))
    elif not respuesta["ok"] and "error_kind" in esperado and respuesta.get("error_kind") != esperado["error_kind"]:
        problemas.append(f"error_kind: esperaba {esperado['error_kind']}, dio {respuesta.get('error_kind')}")
    if respuesta["ok"] and "result" in esperado:
        problemas += _contiene(respuesta.get("result"), esperado["result"], tolerancia)
    if respuesta["ok"] and ("volume" in esperado or "bbox" in esperado):
        medido = api.llamar(sesion, "get_physical_properties", {})
        if not medido["ok"]:
            problemas.append(f"no se pudo medir: {medido.get('mensaje')}")
        else:
            total = medido["result"]["total"]
            if "volume" in esperado:
                problemas += _contiene(total["volume"], esperado["volume"], tolerancia, "volume")
            if "bbox" in esperado:
                problemas += _contiene(total["bounding_box"]["size"], esperado["bbox"], tolerancia, "bbox")
    return problemas, respuesta


class _Aislado:
    """Carpeta de datos y registros de `sdk` aparte mientras dura la prueba; al salir deja todo como estaba."""

    def __enter__(self):
        from .api import registro
        from .timeline import operaciones
        self.registro, self.operaciones = registro, operaciones
        self.tmp = Path(tempfile.mkdtemp(prefix="omnicad_probador_"))
        self.guardado = {n: getattr(sdk, n) for n in (*_GLOBALES, "carpeta_datos", "_MANEJADORES")}
        self.catalogo, self.tipos = dict(registro._CATALOGO), dict(operaciones.TIPOS_OPERACION)
        self.formatos = dict(sdk.sdk_formatos_archivo.REGISTRADOS)
        for nombre in _GLOBALES:
            setattr(sdk, nombre, {})
        sdk._MANEJADORES = {e: [] for e in sdk.EVENTOS}
        for tabla in (registro._CATALOGO, operaciones.TIPOS_OPERACION):      # sin lo que ya cargó la app (macros, plugins)
            for nombre in [n for n in tabla if n.startswith("plugin_")]:
                del tabla[nombre]
        self.fijados = os.environ.pop("OMNICAD_PLUGINS", None)     # esa variable pisa la instalación de prueba
        sdk.carpeta_datos = lambda: self.tmp
        return self

    def __exit__(self, *_):
        for cargado in list(sdk.CARGADOS.values()):
            host = getattr(cargado, "_anfitrion", None)
            if host is not None:
                host.cerrar()
        for nombre, valor in self.guardado.items():
            setattr(sdk, nombre, valor)
        for destino, copia in ((self.registro._CATALOGO, self.catalogo), (self.operaciones.TIPOS_OPERACION, self.tipos),
                               (sdk.sdk_formatos_archivo.REGISTRADOS, self.formatos)):
            destino.clear()
            destino.update(copia)
        if self.fijados is not None:
            os.environ["OMNICAD_PLUGINS"] = self.fijados
        shutil.rmtree(self.tmp, ignore_errors=True)


def probar(paquete, ruta_casos, estricto=False, permitir=()):
    """Prueba el plugin `paquete` (.whl, o carpeta con pyproject.toml) con los casos de `ruta_casos`.

    Se aprueba con lo que el código declara (o con «permissions» del archivo), pero «archivos», «red» y «programas» solo
    si van en `permitir`: probar no es aprobar, y quien llama desde un agente nunca los pasa. Lo no concedido queda en
    `denied`.

    Devuelve {"ok", "plugin", "granted", "denied", "total", "passed", "failed", "cases": [{"name", "ok", "problems"}],
    "uncovered": [lo que el plugin ofrece y ningún caso prueba], "strict"}; `ok` es False si falló un caso o, con
    `estricto`, si queda algo sin caso. `ErrorCasos` si el archivo, el paquete o la carga no sirven."""
    from . import api
    datos = leer_casos(ruta_casos)
    ruta = Path(paquete)
    if not ruta.exists():
        raise ErrorCasos(f"No existe {paquete}")
    with _Aislado() as aislado:
        try:
            if ruta.is_dir():
                ruta = sdk_paquetes.empaquetar(ruta, aislado.tmp / "dist", sdk.GRUPO_ENTRADA, sdk._id_valido)
            punto = sdk_paquetes.inspeccionar(ruta, sdk.GRUPO_ENTRADA, sdk._id_valido)
        except (ValueError, OSError) as exc:
            raise ErrorCasos(f"El paquete no sirve: {exc}") from None
        id_plugin = punto.name
        sdk.instalar_plugin(ruta)
        sdk.guardar_autorizados([id_plugin])
        instalado = aislado.tmp / "plugins" / f"{id_plugin}.whl"
        pedidos = datos.get("permissions")
        pedidos = sdk_aprobaciones.declarados(instalado) if pedidos is None else pedidos
        concedidos = sdk_aprobaciones.aprobar(id_plugin, instalado, [p for p in pedidos if p in SEGUROS | set(permitir)])["permisos"]
        sdk._cargar_plugins(api.registro.herramienta, api.registro._CATALOGO, aislado.operaciones)
        if id_plugin not in sdk.CARGADOS:
            raise ErrorCasos(f"El plugin «{id_plugin}» no cargó: {sdk.ERRORES_CARGA.get(id_plugin, 'motivo desconocido')}")
        plugin = sdk.CARGADOS[id_plugin]
        ofrece = {*plugin._herramientas, *plugin._acciones, *(c.TIPO.split("__", 1)[1] for c in plugin._operaciones)}
        tipos = set(aislado.operaciones.TIPOS_OPERACION)
        informe = []
        with contextlib.chdir(Path(ruta_casos).resolve().parent):      # B-2116
            for caso in datos["cases"]:
                try:
                    problemas, _ = _correr_caso(api, caso, id_plugin, tipos)
                except Exception as exc:         # un plugin que revienta no corta los demás casos
                    problemas = [f"se cayó: {type(exc).__name__}: {exc}"]
                informe.append({"name": caso["name"], "ok": not problemas, "problems": problemas})
    probado = {c.get("tool", c.get("operation", "")).removeprefix(f"plugin_{id_plugin}__") for c in datos["cases"]}
    sin_caso = sorted(ofrece - probado)
    fallaron = sum(1 for c in informe if not c["ok"])
    return {"ok": not fallaron and not (estricto and sin_caso), "plugin": id_plugin, "granted": concedidos,
            "denied": sorted(set(pedidos) - set(concedidos)),
            "total": len(informe), "passed": len(informe) - fallaron, "failed": fallaron, "cases": informe,
            "uncovered": sin_caso, "strict": bool(estricto)}
