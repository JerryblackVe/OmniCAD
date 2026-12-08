"""Prueba de CPython hijo con NumPy real, sin aislamiento del sistema operativo."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from omnicad import sdk_python_nativo as python


@pytest.mark.skipif(sys.platform != "linux", reason="Copia local del CPython Linux")
def test_numpy_en_proceso_externo(tmp_path):
    numpy = pytest.importorskip("numpy")
    gcc = shutil.which("gcc")
    if gcc is None:
        pytest.skip("Falta compilador C para biblioteca de prueba")
    version = ".".join(map(str, sys.version_info[:3]))
    runtime = tmp_path / "engines/python"
    exe = runtime / "bin/python3"
    exe.parent.mkdir(parents=True)
    shutil.copy2(sys.executable, exe)
    stdlib = Path(os.__file__).parent
    shutil.copytree(stdlib, runtime / "lib" / stdlib.name,
                    ignore=shutil.ignore_patterns("site-packages", "dist-packages", "__pycache__", "test", "tests"))
    site = tmp_path / "engines/site"
    site.mkdir()
    raiz_numpy = Path(numpy.__file__).parent
    shutil.copytree(raiz_numpy, site / "numpy", ignore=shutil.ignore_patterns("__pycache__", "tests"))
    libs_numpy = raiz_numpy.parent / "numpy.libs"
    if libs_numpy.is_dir():
        shutil.copytree(libs_numpy, site / "numpy.libs")
    (site / "no_ejecutar.pth").write_text("import sys; sys.exit(99)\n", encoding="utf-8")
    libs = tmp_path / "libraries/ciencia"
    libs.mkdir(parents=True)
    fuente = tmp_path / "prueba.c"
    fuente.write_text("int omnicad_prueba(void) { return 23; }\n", encoding="utf-8")
    subprocess.run([gcc, "-shared", "-fPIC", str(fuente), "-o", str(libs / "libomnicad_prueba.so")], check=True)
    script = tmp_path / "engines/calculo.py"
    script.write_text("import ctypes, json, sys, numpy as np\n"
                      "a = np.array([1,2,3], dtype=np.int64)\n"
                      "print(json.dumps({'suma': int(a @ a), 'lib': ctypes.CDLL('libomnicad_prueba.so').omnicad_prueba(),"
                      " 'args': sys.argv[1:], 'numpy': np.__file__}))\n", encoding="utf-8")
    manifiesto = {"format": 9, "engines": {"calculo": "engines/python/bin/python3"},
                  "python_engines": {"calculo": {"runtime": "engines/python", "script": "engines/calculo.py",
                                                "version": version}},
                  "dependencies": {"calculo": {"libraries": ["libraries/ciencia"], "python_paths": ["engines/site"],
                                               "components": ["NumPy"]}}}
    previo = list(sys.path), dict(os.environ)
    argv = python.comando(tmp_path, manifiesto, "calculo", ["-x", "con espacios"])
    entorno = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "LD_LIBRARY_PATH": str(libs),
               "PYTHONPATH": str(tmp_path / "ajeno"), "OPENBLAS_NUM_THREADS": "1", "LANG": "C.UTF-8"}
    r = subprocess.run(argv, env=entorno, cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    datos = json.loads(r.stdout)
    assert datos["suma"] == 14 and datos["lib"] == 23 and datos["args"] == ["-x", "con espacios"]
    assert Path(datos["numpy"]).is_relative_to(site)
    assert (list(sys.path), dict(os.environ)) == previo
    assert not (site / "numpy/__pycache__").exists()


def test_argv_anterior_y_rutas_aisladas(tmp_path):
    m = {"engines": {"nativo": "engines/motor", "py": "engines/python/bin/python3"},
         "python_engines": {"py": {"runtime": "engines/python", "script": "engines/calculo.py", "version": "3.13.5"}}}
    anterior = python.comando(tmp_path, m, "py", ["-x"], aislado=True)
    m["dependencies"] = {"py": {"libraries": ["libraries/ciencia"], "python_paths": ["engines/site"]}}
    argv = python.comando(tmp_path, m, "py", ["-x"], aislado=True)
    assert anterior[1:5] == argv[1:5] == ["-I", "-S", "-B", "-c"]
    assert anterior[6:9] == argv[6:9]
    assert anterior[9:] == ["-x"]
    assert json.loads(argv[9]) == ["/paquete/libraries/ciencia"]
    assert json.loads(argv[10]) == ["/paquete/engines/site"] and argv[11:] == ["-x"]
    assert python.comando(tmp_path, m, "nativo", ["-x"]) == [str(tmp_path / "engines/motor"), "-x"]
