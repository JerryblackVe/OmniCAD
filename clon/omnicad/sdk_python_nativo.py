"""P-277: contrato y arranque fijo de CPython incluido en un paquete nativo."""
import json
import re
import struct
from pathlib import Path, PurePosixPath

from . import sdk_dependencias_nativas as dependencias

FORMATO = 8
TOPE_CABECERA = 4096


def validar(datos, hashes, ruta_valida):
    motores = datos.get("python_engines", {})
    if datos["format"] == dependencias.FORMATO and "python_engines" not in datos:
        return
    if datos["format"] not in (FORMATO, dependencias.FORMATO):
        if "python_engines" in datos:
            raise ValueError("Python incluido requiere formato 8 o 9")
        return
    if not isinstance(motores, dict) or not 1 <= len(motores) <= 8:
        raise ValueError("Motores Python inválidos")
    windows = datos["platform"] == "win-amd64"
    for nombre, motor in motores.items():
        if nombre not in datos["engines"] or not isinstance(motor, dict) or set(motor) != {
                "version", "runtime", "script"}:
            raise ValueError("Declaración de Python inválida")
        version, runtime, script = (motor[k] for k in ("version", "runtime", "script"))
        if not isinstance(version, str) or not re.fullmatch(r"3\.(?:[89]|[1-9][0-9])\.(?:0|[1-9][0-9]{0,2})", version):
            raise ValueError("Versión de CPython inválida")
        if not all(ruta_valida(r) and r.startswith("engines/") for r in (runtime, script)):
            raise ValueError("Ruta de Python insegura")
        if script not in hashes or not script.endswith(".py") or script.startswith(runtime + "/"):
            raise ValueError("Script Python no incluido o dentro del runtime")
        menor = version.split(".")[1]
        exe = runtime + ("/python.exe" if windows else "/bin/python3")
        if datos["engines"][nombre] != exe:
            raise ValueError("Intérprete Python incorrecto")
        if windows:
            base = f"{runtime}/python3{menor}"
            requeridos = {exe, base + ".dll", base + ".zip", base + "._pth"}
            pth = {r for r in hashes if r.startswith(runtime + "/") and r.lower().endswith("._pth")}
            if pth != {base + "._pth"}:
                raise ValueError("Archivo ._pth de Python incorrecto")
        else:
            base = f"{runtime}/lib/python3.{menor}"
            requeridos = {exe, base + "/os.py", base + "/encodings/__init__.py"}
        if not requeridos <= hashes.keys():
            raise ValueError("Runtime Python incompleto")
        ancestros = {str(p).lower() for p in PurePosixPath(exe).parents}
        if any(r.lower().endswith("/pyvenv.cfg") and (
                str(PurePosixPath(r).parent).lower() in ancestros or r.lower().startswith(runtime.lower() + "/"))
                or r.lower() == "pyvenv.cfg" for r in hashes):
            raise ValueError("No se admite pyvenv.cfg")
        if nombre not in datos.get("self_tests", {}):
            raise ValueError("El motor Python requiere autoprueba")
    if not any(li.get("component", "").lower() in ("python", "cpython") and li.get("spdx") == "PSF-2.0"
               and li.get("notice") in hashes for li in datos.get("licenses", [])):
        raise ValueError("Falta la licencia PSF-2.0 de Python")


def archivos_control(datos):
    """Archivos cuyo encabezado o contenido requiere comprobación adicional al SHA."""
    if datos["platform"] != "win-amd64":
        return {}
    resultado = {}
    for n, motor in datos.get("python_engines", {}).items():
        base = motor["runtime"] + "/python3" + motor["version"].split(".")[1]
        resultado[datos["engines"][n]] = "pe"
        resultado[base + ".dll"] = "pe"
        resultado[base + "._pth"] = PurePosixPath(base).name + ".zip"
    return resultado


def comprobar_control(tipo, contenido, cantidad):
    if tipo == "pe":
        if len(contenido) >= 64 and contenido[:2] == b"MZ":
            offset = struct.unpack_from("<I", contenido, 60)[0]
            if 64 <= offset <= len(contenido) - 26 and contenido[offset:offset + 4] == b"PE\0\0":
                maquina = struct.unpack_from("<H", contenido, offset + 4)[0]
                magia = struct.unpack_from("<H", contenido, offset + 24)[0]
                if maquina == 0x8664 and magia == 0x20B:
                    return
        raise ValueError("El intérprete Python no es PE x64")
    if cantidad <= TOPE_CABECERA:
        try:
            lineas = contenido.decode("utf-8").splitlines()
        except UnicodeError:
            lineas = []
        if [l for l in lineas if l and not l.startswith("#")] == [tipo, "."]:
            return
    raise ValueError("Archivo ._pth de Python inseguro")


# Código fijo del SDK, nunca interpolar datos del manifiesto en este texto.
ARRANQUE = '''import os, sys
raiz, version, script = sys.argv[1:4]
raiz = os.path.normcase(os.path.realpath(raiz))
def dentro(ruta):
    if not ruta or not os.path.isabs(ruta):
        return False
    try:
        return os.path.commonpath((raiz, os.path.normcase(os.path.realpath(ruta)))) == raiz
    except ValueError:
        return False
if (sys.implementation.name != "cpython" or sys.version_info[:3] != tuple(map(int, version.split(".")))
        or not sys.flags.isolated or not sys.flags.no_site or not sys.flags.dont_write_bytecode
        or not all(dentro(p) for p in [sys.executable, sys.prefix, sys.base_prefix, *sys.path])):
    raise SystemExit("Runtime Python incompatible: revisa version y biblioteca estandar")
import runpy
sys.path.append(os.path.dirname(script))
sys.argv = [script, *sys.argv[4:]]
runpy.run_path(script, run_name="__main__")
'''


# Solo los motores con dependencias reciben los dos argumentos JSON adicionales.
ARRANQUE_DEPENDENCIAS = ARRANQUE.replace(
    "import runpy\n",
    "import json, runpy\n"
    "bibliotecas, paquetes = map(json.loads, sys.argv[4:6])\n"
    "handles = [os.add_dll_directory(p) for p in bibliotecas] if os.name == 'nt' else []\n"
    "sys.path.extend(paquetes)\n",
).replace("sys.argv[4:]", "sys.argv[6:]")


def comando(paquete, manifiesto, motor, argumentos, *, aislado=False):
    """La primera ruta siempre es el ejecutable inventariado, sin shell ni flags del usuario."""
    exe = str(Path(paquete).joinpath(*manifiesto["engines"][motor].split("/")))
    python = manifiesto.get("python_engines", {}).get(motor)
    if python is None:
        return [exe, *argumentos]

    def ruta(relativa):
        if aislado:
            return "/paquete/" + relativa
        return str(Path(paquete).joinpath(*relativa.split("/")))

    arranque, extras = ARRANQUE, []
    if motor in manifiesto.get("dependencies", {}):
        arranque = ARRANQUE_DEPENDENCIAS
        extras = [json.dumps(dependencias.rutas(paquete, manifiesto, motor, clave, aislado=aislado))
                  for clave in ("libraries", "python_paths")]
    return [exe, "-I", "-S", "-B", "-c", arranque, ruta(python["runtime"]),
            python["version"], ruta(python["script"]), *extras, *argumentos]


def metadatos(manifiesto, motor):
    python = manifiesto.get("python_engines", {}).get(motor)
    return {"python": dict(python)} if python is not None else {}
