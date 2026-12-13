"""P-268: lectura inerte del formato nativo `.omplugin`; no instala ni ejecuta motores.

Formatos 1–9 (guía: docs/plugins/README.md): manifiesto con claves exactas, motores nativos y tareas declaradas.
El formato 8 admite CPython incluido, siempre fuera de proceso; los `.whl` siguen siendo para el SDK interno."""
import hashlib
import json
import math
import os
import platform
import re
import stat
import struct
import sys
from pathlib import PureWindowsPath
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from . import sdk_comandos_nativos as comandos
from . import sdk_datos_nativos as datos
from . import sdk_dependencias_nativas as dependencias
from . import sdk_python_nativo as python
from . import sdk_firmas_nativas as firmas
from . import sdk_gpu_nativa as gpu
from . import sdk_zip_nativo as zip_nativo
from .sdk_puertos_nativos import _claves, _exigir, _texto, validar_puertos

VERSION_SDK = "2"
TOPE_ARCHIVO = 2 * 1024**3
TOPE_CONTENIDO = 4 * 1024**3
TOPE_MIEMBROS = 8192
TOPE_MANIFIESTO = 1024**2
TOPE_DIRECTORIO = 16 * 1024**2
TOPE_EXPANSION = 100           # descomprimido / comprimido, total y por archivo
_MINIMO_EXPANSION = 1024**2    # un archivo chico muy comprimible (un .json) no es una bomba
BLOQUE = 1024**2
_MANIFIESTO = "manifest.json"
_PERMISOS_ANTERIORES = {"motores", "solidos", "mallas", "aplicar_resultados"}
_PERMISOS = _PERMISOS_ANTERIORES | {"datos", "parametros"}
_TIPOS_ARG = ("float", "int", "bool", "choice")
MARCADORES = ("entrada", "salida")
# Máximos de OmniCAD: el paquete puede pedir menos, nunca más (se recorta).
LIMITES_MAXIMOS = {"seconds": 3600, "memory_mb": 4096, "disk_mb": 4096}
_RUTA_ABSOLUTA = re.compile(r"^[A-Za-z]:|^[\\/]|(^|[\\/])\.\.([\\/]|$)")


def _escribir_step(cuerpos, ruta):
    from .io_archivos.exportar import exportar_step
    return exportar_step(cuerpos, ruta)


def _escribir_stl(cuerpos, ruta):
    from .io_archivos.exportar import exportar_stl
    return exportar_stl(cuerpos, ruta)


def _leer_step(ruta):
    from .sdk_tareas_nativas import _leer_step as leer
    return leer(ruta)


def _leer_stl(ruta):
    from .sdk_tareas_nativas import _leer_stl as leer
    return leer(ruta)


def _escribir_json(origen, ruta):
    return datos.copiar_datos(origen, ruta, "json")


def _escribir_csv(origen, ruta):
    return datos.copiar_datos(origen, ruta, "csv")


def _leer_json(ruta):
    return datos.leer_datos(ruta, "json"), None


def _leer_csv(ruta):
    return datos.leer_datos(ruta, "csv"), None


def _escribir_3mf(cuerpos, ruta):
    from .io_archivos.exportar import exportar_malla
    return exportar_malla(cuerpos, ruta, formato="3mf")


def _escribir_brep(cuerpos, ruta):
    from .io_archivos.exportar import exportar_brep
    return exportar_brep(cuerpos, ruta)


def _leer_3mf(ruta):
    from .sdk_tareas_nativas import _leer_3mf as leer
    return leer(ruta)


def _leer_brep(ruta):
    from .sdk_tareas_nativas import _leer_brep as leer
    return leer(ruta)


def _escribir_dato(formato):
    return lambda origen, ruta: datos.copiar_datos(origen, ruta, formato)


def _leer_dato(formato):
    return lambda ruta: (datos.leer_datos(ruta, formato), None)


# Registro único, con importaciones diferidas de OCC.
REGISTRO_FORMATOS = {
    "step": {"extension": "step", "permiso": "solidos", "tope_bytes": 256 * 2**20,
             "escribir": _escribir_step, "leer": _leer_step, "aplicable": True},
    "stl": {"extension": "stl", "permiso": "mallas", "tope_bytes": 84 + 50 * 2_000_000,
            "escribir": _escribir_stl, "leer": _leer_stl, "aplicable": True},
    "json": {"extension": "json", "permiso": "datos", "tope_bytes": datos.TOPE_JSON,
             "escribir": _escribir_json, "leer": _leer_json, "aplicable": False},
    "csv": {"extension": "csv", "permiso": "datos", "tope_bytes": datos.TOPE_CSV,
            "escribir": _escribir_csv, "leer": _leer_csv, "aplicable": False},
    "3mf": {"extension": "3mf", "permiso": "mallas", "tope_bytes": datos.TOPE_3MF,
            "escribir": _escribir_3mf, "leer": _leer_3mf, "aplicable": True},
    "brep": {"extension": "brep", "permiso": "solidos", "tope_bytes": datos.TOPE_BREP,
             "escribir": _escribir_brep, "leer": _leer_brep, "aplicable": True},
    "gcode": {"extension": "gcode", "permiso": "datos", "tope_bytes": datos.TOPE_GCODE,
              "escribir": _escribir_dato("gcode"), "leer": _leer_dato("gcode"), "aplicable": False},
    "vtk": {"extension": "vtk", "permiso": "datos", "tope_bytes": datos.TOPE_VTK,
            "escribir": _escribir_dato("vtk"), "leer": _leer_dato("vtk"), "aplicable": False},
    "vtu": {"extension": "vtu", "permiso": "datos", "tope_bytes": datos.TOPE_VTU,
            "escribir": _escribir_dato("vtu"), "leer": _leer_dato("vtu"), "aplicable": False},
}
FORMATOS_ANTERIORES = ("step", "stl")
FORMATOS_V3 = ("step", "stl", "json", "csv")
FORMATOS = tuple(REGISTRO_FORMATOS)
EXTENSIONES = {n: f["extension"] for n, f in REGISTRO_FORMATOS.items()}
_PERMISO_FORMATO = {n: f["permiso"] for n, f in REGISTRO_FORMATOS.items()}


def _ruta_valida(ruta):
    # Un subconjunto portable de Windows: sin ADS, dispositivos ni alias por punto final.
    return (isinstance(ruta, str) and 0 < len(ruta) <= 240
            and all(re.fullmatch(r"[A-Za-z0-9_.+ -]{1,100}", parte)      # «+»: libstdc++.so, terminfo del runtime
                    and parte not in (".", "..") and not parte.endswith((".", " "))
                    and not PureWindowsPath(parte).is_reserved()
                    for parte in ruta.split("/")))


def _objeto(pares):
    resultado = {}
    for clave, valor in pares:
        if clave in resultado:
            raise ValueError("Clave repetida en manifiesto")
        resultado[clave] = valor
    return resultado


def _numero(valor):
    return type(valor) in (int, float) and math.isfinite(valor)


def _version(texto, partes):
    return tuple(int(p) for p in texto.split(".")) if re.fullmatch(
        r"[0-9]{1,6}(\.[0-9]{1,6}){%d}" % (partes - 1), texto) else None


def _argumento(nombre, arg):
    """Argumento tipado de una tarea; en el formato 1 no hay texto libre."""
    _exigir(isinstance(arg, dict) and arg.get("type") in _TIPOS_ARG, f"Tipo inválido en «{nombre}»")
    tipo = arg["type"]
    extra = {"float": ("min", "max"), "int": ("min", "max"), "bool": (), "choice": ("options",)}[tipo]
    _claves(arg, ("type", "label", "default"), ("help", *extra), f"el argumento «{nombre}»")
    _exigir(_texto(arg["label"], 60) and _texto(arg.get("help", "-")), f"Textos inválidos en «{nombre}»")
    defecto = arg["default"]
    if tipo == "bool":
        _exigir(type(defecto) is bool, f"Valor por defecto inválido en «{nombre}»")
    elif tipo == "choice":
        opciones = arg["options"]
        _exigir(isinstance(opciones, list) and 0 < len(opciones) <= 50 and all(_texto(o, 60) for o in opciones)
                and len(set(opciones)) == len(opciones) and defecto in opciones, f"Opciones inválidas en «{nombre}»")
    else:
        numerico = _numero if tipo == "float" else (lambda v: type(v) is int)
        _exigir(all(numerico(arg[k]) for k in ("min", "max") if k in arg) and numerico(defecto)
                and arg.get("min", defecto) <= defecto <= arg.get("max", defecto), f"Rango inválido en «{nombre}»")


def _tarea(nombre, tarea, motores, permisos, id_valido, formato=1):
    que = f"la tarea «{nombre}»"
    campos = ("input", "output") if formato == 1 else ("inputs", "outputs")
    opcionales = ("help", "args", "limits", "gpu") if formato >= 7 else ("help", "args", "limits")
    _claves(tarea, ("engine", "title", "command", *campos), opcionales, que)
    _exigir(id_valido(nombre) and isinstance(tarea["engine"], str) and tarea["engine"] in motores,
            f"Motor no declarado en {que}")
    _exigir(_texto(tarea["title"], 60) and _texto(tarea.get("help", "-")), f"Textos inválidos en {que}")
    if formato == 1:
        _exigir(tarea["input"] in (None, *FORMATOS_ANTERIORES) and tarea["output"] in (None, *FORMATOS_ANTERIORES),
                f"Formato inválido en {que}")
        # Leer o devolver geometría pide su permiso; aplicar pide además «aplicar_resultados».
        for tipo in (tarea["input"], tarea["output"]):
            permiso = _PERMISO_FORMATO.get(tipo)
            _exigir(permiso is None or permiso in permisos, f"{que.capitalize()} usa «{tipo}» sin pedir «{permiso}»")
    args = tarea.get("args", {})
    _exigir(isinstance(args, dict) and len(args) <= 15, f"Argumentos inválidos en {que}")
    for clave, arg in args.items():
        _exigir(id_valido(clave) and clave not in MARCADORES, f"Nombre de argumento inválido en {que}")
        _argumento(clave, arg)
    if formato == 1:
        marcadores = {*args, *(m for m, f in (("entrada", "input"), ("salida", "output")) if tarea[f])}
    else:
        permitidos = FORMATOS if formato >= 4 else FORMATOS_V3 if formato == 3 else FORMATOS_ANTERIORES
        formatos = {n: _PERMISO_FORMATO[n] for n in permitidos}
        entradas, salidas = validar_puertos(tarea, permisos, formatos, formato)
        marcadores = {*args, *entradas, *salidas}
    comando = tarea["command"]
    _exigir(isinstance(comando, list) and len(comando) <= 64 and all(_texto(t, 200) for t in comando),
            f"Comando inválido en {que}")
    gpu.validar_recurso(tarea, permisos, formato, marcadores)
    for token in comando:
        marcador = re.fullmatch(r"\{([a-z][a-z0-9_]*)\}", token)
        _exigir(marcador and marcador[1] in marcadores or not marcador and not re.search(r"[{}]", token),
                f"Marcador no declarado en {que}: {token}")
    limites = tarea.get("limits", {})
    _claves(limites, (), LIMITES_MAXIMOS, f"los límites de {que}")
    _exigir(all(type(v) is int and v > 0 for v in limites.values()), f"Límites inválidos en {que}")


def limites_efectivos(tarea):
    """Lo que el paquete pide, recortado a los máximos de OmniCAD (nunca más)."""
    pedidos = tarea.get("limits", {})
    return {k: min(pedidos.get(k, tope), tope) for k, tope in LIMITES_MAXIMOS.items()}


def _version_omnicad():
    from . import VERSION
    return _version(VERSION, 3)


def plataforma_actual():
    """Plataforma de motores que corre esta PC: «win-amd64», «linux-x64» o None (no soportada)."""
    if platform.machine().lower() not in ("amd64", "x86_64"):
        return None
    return {"win32": "win-amd64", "linux": "linux-x64"}.get(sys.platform)


def _es_elf_x64(cabecera):
    """Cabecera ELF de 64 bits, little-endian, máquina x86-64 (e_machine 0x3E en el byte 18)."""
    return (len(cabecera) >= 20 and cabecera[:4] == b"\x7fELF" and cabecera[4] == 2 and cabecera[5] == 1
            and struct.unpack_from("<H", cabecera, 18)[0] == 0x3E)


LIMITES_AUTOPRUEBA = {"seconds": 10, "memory_mb": 256, "disk_mb": 16}


def _autopruebas(pruebas, motores, tareas):
    _exigir(isinstance(pruebas, dict) and len(pruebas) <= 8, "Autopruebas inválidas")
    for motor, nombre in pruebas.items():
        _exigir(motor in motores and isinstance(nombre, str) and nombre in tareas,
                "Motor o autoprueba desconocidos")
        tarea = tareas[nombre]
        _exigir(tarea["engine"] == motor and not tarea["inputs"] and not tarea.get("args"),
                "Autoprueba con entradas o motor incorrecto")
        salidas = tarea["outputs"]
        _exigir(set(salidas) == {"report"} and salidas["report"]["format"] == "json"
                and salidas["report"].get("required", True) and "apply" not in salidas["report"]
                and "{report}" in tarea["command"], "Salida de autoprueba inválida")
        limites = tarea.get("limits", {})
        _exigir(all(k in limites and limites[k] <= v for k, v in LIMITES_AUTOPRUEBA.items()),
                "Límites de autoprueba inválidos")


def _validar_manifiesto(datos, archivos, id_valido, plataforma):
    _claves(datos, ("format", "id", "version", "platform", "compat", "permissions", "files", "engines"),
            ("tasks", "resources", "config", "licenses", "self_tests", "publisher", "python_engines", "dependencies", "commands",
             "icon"))
    _exigir(type(datos["format"]) is int and datos["format"] in (1, 2, 3, 4, 5, 6, 7, python.FORMATO, dependencias.FORMATO),
            "Formato de manifiesto inválido")
    firmas.exigir_firma(datos)
    _exigir(id_valido(datos["id"]) and isinstance(datos["version"], str) and _version(datos["version"], 3),
            "ID o versión inválidos")
    if datos["platform"] != plataforma:
        raise ValueError("Plataforma incompatible")
    compat = datos["compat"]
    _claves(compat, ("omnicad", "sdk"), (), "compat")
    minima = isinstance(compat["omnicad"], str) and compat["omnicad"].startswith(">=") and _version(
        compat["omnicad"][2:], 2)
    _exigir(minima, "Compatibilidad inválida: «omnicad» va como «>=0.4»")
    _exigir(compat["sdk"] == VERSION_SDK, f"El paquete pide el SDK {compat['sdk']!r}; OmniCAD tiene el {VERSION_SDK}")
    _exigir(_version_omnicad()[:2] >= minima, f"Requiere OmniCAD {compat['omnicad'][2:]} o posterior")
    permisos = datos["permissions"]
    permitidos = _PERMISOS if datos["format"] >= 3 else _PERMISOS_ANTERIORES
    if datos["format"] >= 7:
        permitidos = permitidos | {"gpu"}
    if (not isinstance(permisos, list) or not all(isinstance(p, str) and p in permitidos for p in permisos)
            or len(set(permisos)) != len(permisos)):
        raise ValueError("Permisos inválidos")
    hashes = datos["files"]
    if (not isinstance(hashes, dict) or set(hashes) != archivos
            or not all(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes.values())):
        raise ValueError("Inventario de archivos inválido")
    motores = datos["engines"]
    if (not isinstance(motores, dict) or motores and "motores" not in permisos
            or not all(id_valido(n) and isinstance(r, str) and r in hashes
                       and r.startswith("engines/") and r.lower().endswith(".exe") == (plataforma == "win-amd64")
                       for n, r in motores.items())):
        raise ValueError("Declaración de motores inválida")
    tareas = datos.get("tasks", {})
    _exigir(isinstance(tareas, dict) and len(tareas) <= 50, "Tareas inválidas")
    for nombre, tarea in tareas.items():
        _tarea(nombre, tarea, motores, permisos, id_valido, datos["format"])
    if "icon" in datos:         # P-494: un archivo del paquete (PNG o SVG); su contenido se revisa al mostrarlo
        _exigir(_ruta_valida(datos["icon"]) and datos["icon"] in hashes and datos["icon"].lower().endswith((".png", ".svg")),
                "Ícono inválido: la ruta de un .png o .svg incluido en el paquete")
    if "commands" in datos:     # P-442: la tarjeta y las asas como datos (no cambia el número de formato)
        comandos.validar(datos, tareas, id_valido)
    if "self_tests" in datos:
        _exigir(datos["format"] >= 5, "Self_tests requiere formato 5")
        _autopruebas(datos["self_tests"], motores, tareas)
    recursos = datos.get("resources", [])
    _exigir(isinstance(recursos, list) and all(r in hashes for r in recursos) and len(set(recursos)) == len(recursos),
            "Recursos no incluidos en el paquete")
    config = datos.get("config", {})
    _exigir(isinstance(config, dict) and len(config) <= 50 and all(
        id_valido(k) and (type(v) is bool or _numero(v) or _texto(v) and not _RUTA_ABSOLUTA.search(v))
        for k, v in config.items()), "Configuración inválida: tipos simples y sin rutas absolutas")
    licencias = datos.get("licenses", [])
    _exigir(isinstance(licencias, list) and len(licencias) <= 100, "Licencias inválidas")
    for licencia in licencias:
        _claves(licencia, ("component", "spdx", "notice"), ("version", "source"), "una licencia")
        _exigir(_texto(licencia["component"], 100) and _texto(licencia.get("version", "-"), 40)
                and _texto(licencia.get("source", "-")) and _texto(licencia["spdx"], 100)
                and re.fullmatch(r"[A-Za-z0-9.+() -]+", licencia["spdx"])
                and licencia["notice"] in hashes, "Licencia inválida: SPDX y archivo de avisos incluido")
    python.validar(datos, hashes, _ruta_valida)
    dependencias.validar(datos, hashes, _ruta_valida)
    return hashes


def _directorio_acotado(origen, tamano, tope_miembros):
    usa64, _ = zip_nativo.directorio(origen, tamano, tope_miembros, TOPE_DIRECTORIO)
    if usa64:
        raise ValueError("Directorio ZIP64 no admitido")


def inspeccionar(ruta, id_valido, *, plataforma=None, tope_archivo=None,
                tope_contenido=None, tope_miembros=None, tope_expansion=TOPE_EXPANSION):
    """Comprueba inventario y hashes por bloques. No extrae ni confía en el autor.

    `plataforma` None = la de esta PC; en Linux cada motor debe ser un ELF x86-64."""
    plataforma = plataforma or plataforma_actual()
    if plataforma not in ("win-amd64", "linux-x64"):
        raise ValueError("Plataforma no soportada")
    if (any(n is not None and (type(n) is not int or n <= 0)
            for n in (tope_archivo, tope_contenido, tope_miembros))
            or type(tope_expansion) is not int or tope_expansion <= 0):
        raise ValueError("Límites inválidos")
    tope_archivo = min(tope_archivo or zip_nativo.TOPE_ARCHIVO, zip_nativo.TOPE_ARCHIVO)
    tope_contenido = min(tope_contenido or zip_nativo.TOPE_CONTENIDO, zip_nativo.TOPE_CONTENIDO)
    tope_miembros = min(tope_miembros or zip_nativo.TOPE_MIEMBROS, zip_nativo.TOPE_MIEMBROS)
    try:
        with open(ruta, "rb") as origen:
            tamano = os.fstat(origen.fileno()).st_size
            if tamano > tope_archivo:
                raise ValueError("Paquete demasiado grande")
            usa64, directorio_bytes = zip_nativo.directorio(origen, tamano, tope_miembros, zip_nativo.TOPE_DIRECTORIO)
            with ZipFile(origen) as paquete:
                miembros = paquete.infolist()
                declarado = sum(m.file_size for m in miembros)
                if len(miembros) > tope_miembros or declarado > tope_contenido:
                    raise ValueError("Contenido demasiado grande")
                if (declarado > _MINIMO_EXPANSION and declarado > tope_expansion * tamano
                        or any(m.file_size > _MINIMO_EXPANSION and m.file_size > tope_expansion * m.compress_size
                               for m in miembros)):
                    raise ValueError("Relación de expansión excesiva")
                nombres = set()
                directorios = {}
                for miembro in miembros:
                    ruta = miembro.filename
                    tipo = stat.S_IFMT(miembro.external_attr >> 16)
                    if (ruta != miembro.orig_filename or not _ruta_valida(ruta) or miembro.is_dir()
                            or tipo not in (0, stat.S_IFREG) or miembro.external_attr & 0x400
                            or miembro.flag_bits & 1
                            or miembro.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
                        raise ValueError("Archivo de paquete inseguro")
                    clave = ruta.lower()
                    if clave in nombres or clave in directorios:
                        raise ValueError("Ruta repetida o incompatible")
                    partes = ruta.split("/")
                    for i in range(1, len(partes)):
                        prefijo = "/".join(partes[:i])
                        plegado = prefijo.lower()
                        if plegado in nombres or directorios.setdefault(plegado, prefijo) != prefijo:
                            raise ValueError("Ruta repetida o incompatible")
                    nombres.add(clave)
                info = paquete.getinfo(_MANIFIESTO)
                if info.file_size > zip_nativo.TOPE_MANIFIESTO:
                    raise ValueError("Manifiesto demasiado grande")
                with paquete.open(info) as archivo:
                    datos = json.loads(archivo.read(zip_nativo.TOPE_MANIFIESTO + 1), object_pairs_hook=_objeto)
                if not isinstance(datos, dict):
                    raise ValueError("Manifiesto inválido")
                if datos.get("format") != dependencias.FORMATO:
                    if tamano > TOPE_ARCHIVO:
                        raise ValueError("Paquete demasiado grande")
                    if declarado > TOPE_CONTENIDO or len(miembros) > TOPE_MIEMBROS:
                        raise ValueError("Contenido demasiado grande")
                    if info.file_size > TOPE_MANIFIESTO:
                        raise ValueError("Manifiesto demasiado grande")
                    if usa64 or directorio_bytes > TOPE_DIRECTORIO:
                        raise ValueError("Directorio ZIP no admitido")
                hashes = _validar_manifiesto(datos, {m.filename for m in miembros} - {_MANIFIESTO},
                                             id_valido, plataforma)
                elf = set(datos["engines"].values()) if plataforma == "linux-x64" else set()
                controles_python = python.archivos_control(datos)
                bibliotecas = dependencias.archivos_control(datos)
                total = info.file_size
                for miembro in miembros:
                    if miembro.filename == _MANIFIESTO:
                        continue
                    suma = hashlib.sha256()
                    cantidad = 0
                    cabecera = b""
                    with paquete.open(miembro) as archivo:
                        while bloque := archivo.read(BLOQUE):
                            cabecera = cabecera or bloque[:python.TOPE_CABECERA]
                            cantidad += len(bloque)
                            total += len(bloque)
                            if cantidad > miembro.file_size or total > tope_contenido:
                                raise ValueError("Contenido demasiado grande")
                            suma.update(bloque)
                    if cantidad != miembro.file_size or suma.hexdigest() != hashes[miembro.filename]:
                        raise ValueError("Integridad de archivo incorrecta")
                    if miembro.filename in elf and not _es_elf_x64(cabecera):
                        raise ValueError("El motor no es un ejecutable Linux x86-64")
                    if miembro.filename in controles_python:
                        python.comprobar_control(controles_python[miembro.filename], cabecera, cantidad)
                    if miembro.filename in bibliotecas:
                        if plataforma == "win-amd64":
                            python.comprobar_control("pe", cabecera, cantidad)
                        elif not _es_elf_x64(cabecera) or struct.unpack_from("<H", cabecera, 16)[0] != 3:
                            raise ValueError("Biblioteca no es ELF compartido x86-64")
                return datos
    except (BadZipFile, KeyError, TypeError, UnicodeError, RecursionError, struct.error) as exc:
        raise ValueError("Paquete nativo inválido") from exc
