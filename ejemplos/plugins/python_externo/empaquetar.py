"""Arma un .omplugin offline (formato 8, firmado) con un CPython relocatable ya preparado por el autor."""
import argparse
import hashlib
import importlib.util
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


def _incorporar(archivos, carpeta, prefijo):
    for ruta in carpeta.rglob("*"):
        # Descripciones de terminal del runtime de Linux: un motor no las usa y sus nombres chocan sin mayúsculas.
        if ruta.relative_to(carpeta).as_posix().startswith("share/terminfo/"):
            continue
        if ruta.is_symlink():
            raise ValueError(f"El runtime contiene un enlace: {ruta.relative_to(carpeta)}")
        if ruta.is_dir():
            continue
        if not ruta.is_file():
            raise ValueError("Runtime con archivo no regular")
        archivos[prefijo + "/" + ruta.relative_to(carpeta).as_posix()] = ruta


def _firmar(datos, nombre, ruta_clave):
    """Firma con una clave P-256 local sin cifrar (el formato 8 exige publicador); la clave nunca entra al paquete."""
    try:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        with Path(ruta_clave).open("rb") as f:
            crudo = f.read(65537)
        if len(crudo) > 65536:
            raise ValueError
        privada = load_pem_private_key(crudo, password=None)
    except (ImportError, OSError, ValueError, TypeError):
        raise ValueError("Hace falta cryptography y un PEM privado P-256 sin cifrar") from None
    espec = importlib.util.spec_from_file_location(
        "firmas_omnicad", BASE.parents[2] / "clon/omnicad/sdk_firmas_nativas.py")
    modulo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(modulo)
    return modulo.firmar(datos, nombre, privada)


def empaquetar(runtime, licencia, destino, plataforma, version, clave, publicador, *,
               dependencias=None, licencia_numpy=None, bibliotecas=()):
    if plataforma not in ("win-amd64", "linux-x64") or not re.fullmatch(r"3\.\d+\.\d+", version):
        raise ValueError("Plataforma o versión inválida")
    runtime, licencia, destino = Path(runtime), Path(licencia), Path(destino).absolute()
    if runtime.is_symlink() or not runtime.is_dir() or not licencia.is_file() or licencia.is_symlink():
        raise ValueError("Elegí el runtime y su archivo de licencia")
    runtime = runtime.resolve()
    if destino.resolve().is_relative_to(runtime) or destino.suffix != ".omplugin":
        raise ValueError("La salida .omplugin debe estar fuera del runtime")
    if Path(clave).resolve().is_relative_to(runtime) or Path(clave).resolve() == licencia.resolve():
        raise ValueError("La clave privada no puede estar dentro del runtime")
    archivos = {"engines/app/calculo.py": BASE / "calculo.py", "engines/app/propio.py": BASE / "propio.py",
                "licenses/python.txt": licencia}
    _incorporar(archivos, runtime, "engines/python")
    cientifico = dependencias is not None
    rutas = []
    if cientifico:
        dependencias = Path(dependencias)
        if dependencias.is_symlink() or not dependencias.is_dir() or licencia_numpy is None:
            raise ValueError("Elegí las dependencias preparadas y la licencia de NumPy")
        dependencias = dependencias.resolve()
        licencia_numpy = Path(licencia_numpy)
        if (not licencia_numpy.is_file() or licencia_numpy.is_symlink() or destino.resolve().is_relative_to(dependencias)
                or Path(clave).resolve().is_relative_to(dependencias)):
            raise ValueError("Licencia o destino inválido")
        for nombre in bibliotecas:
            if (not all(re.fullmatch(r"[A-Za-z0-9_. -]+", parte) and parte not in (".", "..")
                        for parte in nombre.split("/")) or not (dependencias / nombre).is_dir()):
                raise ValueError("Ruta de biblioteca inválida")
            rutas.append("engines/site/" + nombre)
        _incorporar(archivos, dependencias, "engines/site")
        archivos["engines/app/calculo_ciencia.py"] = BASE / "calculo_ciencia.py"
        archivos["licenses/numpy.txt"] = licencia_numpy
    elif licencia_numpy is not None or bibliotecas:
        raise ValueError("Las bibliotecas requieren --dependencias")
    if (len(archivos) >= (32768 if cientifico else 8192)
            or sum(p.stat().st_size for p in archivos.values()) > (8 if cientifico else 2) * 1024**3):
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
    if cientifico:
        datos.update(format=9, id="ciencia_externa")
        datos["python_engines"]["calculo"]["script"] = "engines/app/calculo_ciencia.py"
        datos["licenses"].append({"component": "NumPy", "spdx": "BSD-3-Clause", "notice": "licenses/numpy.txt"})
        datos["dependencies"] = {"calculo": {"libraries": rutas, "python_paths": ["engines/site"],
                                             "components": ["NumPy"]}}
        datos["tasks"]["suma"] = {"engine": "calculo", "title": "Suma de cuadrados", "inputs": {},
                                 "outputs": {"resultado": {"format": "json", "label": "Resultado"}},
                                 "command": ["calcular", "{resultado}"]}
        del datos["tasks"]["cuadrado"]
    datos = _firmar(datos, publicador, clave)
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
    p.add_argument("--dependencias", type=Path, help="carpeta preparada con NumPy y sus bibliotecas")
    p.add_argument("--licencia-numpy", type=Path, help="licencia y avisos completos de NumPy y sus bibliotecas")
    p.add_argument("--biblioteca", action="append", default=[], help="directorio relativo dentro de dependencias")
    p.add_argument("--clave", type=Path, required=True, help="PEM privado P-256 local, sin cifrar")
    p.add_argument("--publicador", required=True, help="nombre declarado del publicador")
    ns = p.parse_args()
    try:
        print(empaquetar(ns.runtime, ns.licencia, ns.destino, ns.platform, ns.version, ns.clave, ns.publicador,
                         dependencias=ns.dependencias, licencia_numpy=ns.licencia_numpy, bibliotecas=ns.biblioteca))
    except (ValueError, OSError) as exc:
        p.exit(1, f"{exc}"+chr(10))
