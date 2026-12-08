"""Arma un .omplugin offline con un CPython relocatable ya preparado por el autor."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

BASE = Path(__file__).resolve().parent


def huella(ruta):
    suma = hashlib.sha256()
    with ruta.open("rb") as f:
        while bloque := f.read(1024**2):
            suma.update(bloque)
    return suma.hexdigest()


def empaquetar(runtime, licencia, destino, plataforma, version):
    if plataforma not in ("win-amd64", "linux-x64") or not re.fullmatch(r"3\.\d+\.\d+", version):
        raise ValueError("Plataforma o versión inválida")
    runtime, licencia, destino = Path(runtime), Path(licencia), Path(destino).absolute()
    if runtime.is_symlink() or not runtime.is_dir() or not licencia.is_file() or licencia.is_symlink():
        raise ValueError("Elegí el runtime y su archivo de licencia")
    runtime = runtime.resolve()
    if destino.resolve().is_relative_to(runtime) or destino.suffix != ".omplugin":
        raise ValueError("La salida .omplugin debe estar fuera del runtime")
    archivos = {"engines/app/calculo.py": BASE / "calculo.py", "engines/app/propio.py": BASE / "propio.py",
                "licenses/python.txt": licencia}
    for ruta in runtime.rglob("*"):
        if ruta.is_symlink():
            raise ValueError(f"El runtime contiene un enlace: {ruta.relative_to(runtime)}")
        if ruta.is_dir():
            continue
        if not ruta.is_file():
            raise ValueError("Runtime con archivo no regular")
        archivos["engines/python/" + ruta.relative_to(runtime).as_posix()] = ruta
    if len(archivos) >= 8192 or sum(p.stat().st_size for p in archivos.values()) > 2 * 1024**3:
        raise ValueError("Runtime supera los topes del ejemplo")
    exe = "engines/python/" + ("python.exe" if plataforma == "win-amd64" else "bin/python3")
    if exe not in archivos:
        raise ValueError("Falta el intérprete incluido")
    datos = {"format": 8, "id": "python_externo", "version": "1.0.0", "platform": plataforma,
             "compat": {"omnicad": ">=0.4", "sdk": "2"}, "permissions": ["motores", "datos"],
             "files": {nombre: huella(ruta) for nombre, ruta in archivos.items()}, "engines": {"calculo": exe},
             "python_engines": {"calculo": {"version": version, "runtime": "engines/python",
                                           "script": "engines/app/calculo.py"}},
             "self_tests": {"calculo": "autoprueba"},
             "licenses": [{"component": "Python", "spdx": "PSF-2.0", "notice": "licenses/python.txt"}],
             "tasks": {
                 "cuadrado": {"engine": "calculo", "title": "Cuadrado", "inputs": {},
                              "outputs": {"resultado": {"format": "json", "label": "Resultado"}},
                              "args": {"numero": {"type": "int", "label": "Número", "default": 7,
                                                  "min": -100000, "max": 100000}},
                              "command": ["calcular", "{resultado}", "{numero}"]},
                 "autoprueba": {"engine": "calculo", "title": "Autoprueba Python", "inputs": {},
                                "outputs": {"report": {"format": "json", "label": "Informe"}},
                                "command": ["autoprueba", "{report}"],
                                "limits": {"seconds": 10, "memory_mb": 256, "disk_mb": 16}}}}
    # 'x': no sobrescribir el paquete de otra persona; los nombres ZIP son relativos.
    with ZipFile(destino, "x", ZIP_STORED) as z:
        z.writestr("manifest.json", json.dumps(datos, ensure_ascii=False))
        for nombre, ruta in archivos.items():
            z.write(ruta, nombre)
    return destino


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("runtime", type=Path)
    p.add_argument("licencia", type=Path)
    p.add_argument("destino", type=Path)
    p.add_argument("--platform", choices=("win-amd64", "linux-x64"), required=True)
    p.add_argument("--version", required=True)
    ns = p.parse_args()
    print(empaquetar(ns.runtime, ns.licencia, ns.destino, ns.platform, ns.version))
