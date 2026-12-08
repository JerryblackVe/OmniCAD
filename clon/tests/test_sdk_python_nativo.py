"""Contrato Python, arranque y proceso externo (sin controles del SO)."""
import copy
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from omnicad import sdk_python_nativo as py


def ruta_valida(r):
    return isinstance(r, str) and all(p and p not in (".", "..") and ":" not in p and "\\" not in p
                                      for p in r.split("/"))


def manifiesto(windows=False):
    runtime = "engines/python"
    script = "engines/app/calculo.py"
    exe = runtime + ("/python.exe" if windows else "/bin/python3")
    rutas = [exe, script, "licencias/PSF.txt"]
    if windows:
        rutas += [runtime + "/python313" + e for e in (".dll", ".zip", "._pth")]
    else:
        rutas += [runtime + "/lib/python3.13/" + e for e in ("os.py", "encodings/__init__.py")]
    return {"format": 8, "platform": "win-amd64" if windows else "linux-x64", "engines": {"motor": exe},
            "python_engines": {"motor": {"version": "3.13.5", "runtime": runtime, "script": script}},
            "files": dict.fromkeys(rutas, "a" * 64), "self_tests": {"motor": "prueba"},
            "licenses": [{"component": "Python", "spdx": "PSF-2.0", "notice": "licencias/PSF.txt"}]}


@pytest.mark.parametrize("windows", [False, True])
def test_valido(windows):
    m = manifiesto(windows)
    py.validar(m, m["files"], ruta_valida)
    assert py.metadatos(m, "motor")["python"]["version"] == "3.13.5"


@pytest.mark.parametrize("caso", ["viejo", "extra", "externo", "script", "exe", "version", "stdlib", "venv",
                                  "licencia", "autoprueba", "otro_motor", "dentro"])
def test_rechazo(caso):
    m = manifiesto()
    p = m["python_engines"]["motor"]
    if caso == "viejo":
        m["format"] = 5
    elif caso == "extra":
        p["flags"] = ["-E"]
    elif caso == "externo":
        p["runtime"] = "engines/../python"
    elif caso == "script":
        p["script"] = "engines/app/otro.py"
    elif caso == "exe":
        m["engines"]["motor"] = "engines/otro"
    elif caso == "version":
        p["version"] = "3.13"
    elif caso == "stdlib":
        del m["files"]["engines/python/lib/python3.13/os.py"]
    elif caso == "venv":
        m["files"]["engines/python/pyvenv.cfg"] = "a" * 64
    elif caso == "licencia":
        m["licenses"] = []
    elif caso == "autoprueba":
        m["self_tests"] = {}
    elif caso == "otro_motor":
        m["python_engines"]["otro"] = p
    else:
        p["script"] = "engines/python/calculo.py"
        m["files"][p["script"]] = "a" * 64
    with pytest.raises(ValueError):
        py.validar(m, m["files"], ruta_valida)


@pytest.mark.parametrize("contenido", [b"python313.zip\n.\nimport site\n", b"C:/Python\n.\n", b"../otro.zip\n.\n", b"\xff"])
def test_pth_rechazado(contenido):
    with pytest.raises(ValueError, match="inseguro"):
        py.comprobar_control("python313.zip", contenido, len(contenido))


def test_pth_y_pe():
    contenido = b"# comentario\r\npython313.zip\r\n.\r\n\r\n"
    py.comprobar_control("python313.zip", contenido, len(contenido))
    cabecera = bytearray(128)
    cabecera[:2] = b"MZ"
    struct.pack_into("<I", cabecera, 60, 64)
    cabecera[64:68] = b"PE\0\0"
    struct.pack_into("<H", cabecera, 68, 0x8664)
    struct.pack_into("<H", cabecera, 88, 0x20B)
    py.comprobar_control("pe", cabecera, len(cabecera))
    struct.pack_into("<H", cabecera, 68, 0x14C)
    with pytest.raises(ValueError, match="PE x64"):
        py.comprobar_control("pe", cabecera, len(cabecera))
    assert len(py.archivos_control(manifiesto(True))) == 3
    assert py.archivos_control(manifiesto()) == {}


def test_comando_y_compatibilidad(tmp_path):
    m = manifiesto()
    args = ["-c", "con espacios", "{script}"]
    argv = py.comando(tmp_path, m, "motor", args, aislado=True)
    assert argv[1:5] == ["-I", "-S", "-B", "-c"]
    assert argv[6:9] == ["/paquete/engines/python", "3.13.5", "/paquete/engines/app/calculo.py"]
    assert argv[9:] == args
    anterior = copy.deepcopy(m)
    del anterior["python_engines"]
    anterior["format"] = 5
    assert py.comando(tmp_path, anterior, "motor", args) == [str(tmp_path / m["engines"]["motor"]), *args]
    py.validar(anterior, anterior["files"], ruta_valida)


@pytest.mark.skipif(sys.platform != "linux", reason="Copia local del CPython Linux")
def test_cpython_real_reubicado(tmp_path):
    # Prueba de arranque: copia real de intérprete y stdlib, no el aislamiento P-271.
    m = manifiesto()
    p = m["python_engines"]["motor"]
    p["version"] = ".".join(map(str, sys.version_info[:3]))
    runtime = tmp_path / p["runtime"]
    exe = tmp_path / m["engines"]["motor"]
    exe.parent.mkdir(parents=True)
    shutil.copy2(sys.executable, exe)
    lib = Path(os.__file__).parent
    destino = runtime / "lib" / lib.name
    shutil.copytree(lib, destino, ignore=shutil.ignore_patterns("site-packages", "dist-packages", "__pycache__", "test", "tests"))
    script = tmp_path / p["script"]
    script.parent.mkdir(parents=True)
    (script.parent / "propio.py").write_text("def cuadrado(n): return n*n\n", encoding="utf-8")
    script.write_text("import sys, propio\nprint(propio.cuadrado(int(sys.argv[1])))\nprint(sys.executable)\n", encoding="utf-8")
    entorno = dict(os.environ, PYTHONPATH=str(tmp_path / "ajeno"), PYTHONHOME=str(tmp_path / "ajeno"))
    argv = py.comando(tmp_path, m, "motor", ["7"])
    r = subprocess.run(argv, env=entorno, cwd=tmp_path, capture_output=True, text=True, timeout=20, check=True)
    assert r.stdout.splitlines() == ["49", str(exe)]
    assert not (script.parent / "__pycache__").exists()
    p["version"] = "3.99.0"
    r = subprocess.run(py.comando(tmp_path, m, "motor", ["7"]), capture_output=True, text=True, timeout=20)
    assert r.returncode != 0 and "Runtime Python incompatible" in r.stderr and not r.stdout
