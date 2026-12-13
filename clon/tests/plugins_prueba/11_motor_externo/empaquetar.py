"""Arma el paquete «motor_torsion» (.omplugin) del ejemplo 11, con el motor en Rust o en Python.

    python empaquetar.py rust motor_torsion.omplugin        (antes: cargo build --release --offline en rust/)
    python empaquetar.py rust motor_torsion.omplugin --con-tarjeta     (un solo paquete: motor + tarjeta, SDK 1.28)
    python empaquetar.py python motor_torsion.omplugin --runtime CPYTHON --licencia LICENSE.txt
        --version 3.13.14 --clave clave.pem --publicador "Tu nombre"

CPYTHON es un CPython relocatable ya preparado (ver ../python_externo/README.md). No descarga nada."""
import argparse
import importlib.util
import json
import sys
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

AQUI = Path(__file__).resolve().parent
LINUX = sys.platform.startswith("linux")
PLATAFORMA = "linux-x64" if LINUX else "win-amd64"
TAREA = {
    "engine": "motor", "title": "Extrusión torcida",
    "inputs": {"pedido": {"format": "json", "label": "Pedido", "source": "file"}},
    "outputs": {"resultado": {"format": "stl", "label": "Resultado"}},
    "command": ["calcular", "{pedido}", "{resultado}"],
    "limits": {"seconds": 60, "memory_mb": 512, "disk_mb": 256},
}
# SDK 1.28: la tarjeta y las asas de tarjeta/omnicad_plugin_torsion.py, como datos del manifiesto (sin el .whl).
COMANDOS = {"extrusion_v1": {
    "title": "Extrusión torcida", "task": "calcular", "help": "Extruye girando: calcula un motor externo.",
    "icon": "extruir", "tab": "SÓLIDO", "group": "CREAR", "context": ["perfil"],
    "fields": [
        {"key": "caras", "label": "Caras", "type": ["perfiles", "caras_planas"],
         "help": "Perfiles de boceto o caras planas."},
        {"key": "altura", "label": "Altura", "type": "longitud", "default": "30 mm",
         "handle": {"type": "Flecha", "anchor": "caras"}},
        {"key": "giro", "label": "Giro", "type": "angulo", "default": "90 deg",
         "help": "Cuánto gira la punta respecto de la base.",
         "handle": {"type": "Angulo", "anchor": "caras", "min": -720, "max": 720}}]}}


def _de_python_externo():
    """Los ayudantes de huella, runtime y firma son los del ejemplo python_externo."""
    espec = importlib.util.spec_from_file_location("empaquetar_python", AQUI.parent / "python_externo/empaquetar.py")
    modulo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(modulo)
    return modulo


def _manifiesto(formato, version, archivos, ejecutable, huella):
    return {"format": formato, "id": "motor_torsion", "version": version, "platform": PLATAFORMA,
            "compat": {"omnicad": ">=0.4", "sdk": "2"},
            "permissions": ["motores", "datos", "mallas", "aplicar_resultados"],
            "files": {nombre: huella(ruta) for nombre, ruta in archivos.items()},
            "engines": {"motor": ejecutable}, "tasks": {"calcular": dict(TAREA)},
            "licenses": [{"component": "motor_torsion", "spdx": "MIT", "notice": "licenses/motor.txt"}]}


def _escribir(destino, datos, archivos):
    with ZipFile(destino, "x", ZIP_STORED) as z:       # «x»: no pisa un paquete que ya está
        z.writestr("manifest.json", json.dumps(datos, ensure_ascii=False))
        for nombre, ruta in archivos.items():
            z.write(ruta, nombre)
    return Path(destino)


def empaquetar_rust(destino, compilado=AQUI / "rust/target/release", con_tarjeta=False):
    exe = "motor_torsion" + ("" if LINUX else ".exe")
    archivos = {f"engines/{exe}": Path(compilado) / exe, "licenses/motor.txt": AQUI.parent / "motor_nativo/LICENSE"}
    huella = _de_python_externo().huella
    datos = _manifiesto(3, "1.0.0", archivos, f"engines/{exe}", huella)
    if con_tarjeta:
        datos["commands"] = COMANDOS
    return _escribir(destino, datos, archivos)


def empaquetar_python(destino, runtime, licencia, version, clave, publicador, con_tarjeta=False):
    comun = _de_python_externo()
    archivos = {"engines/app/motor.py": AQUI / "python/motor.py", "licenses/motor.txt": AQUI.parent / "motor_nativo/LICENSE",
                "licenses/python.txt": Path(licencia)}
    comun._incorporar(archivos, Path(runtime).resolve(), "engines/python")
    exe = "engines/python/" + ("bin/python3" if LINUX else "python.exe")
    datos = _manifiesto(8, "1.1.0", archivos, exe, comun.huella)
    datos["python_engines"] = {"motor": {"version": version, "runtime": "engines/python",
                                         "script": "engines/app/motor.py"}}
    datos["self_tests"] = {"motor": "autoprueba"}
    if con_tarjeta:
        datos["commands"] = COMANDOS
    datos["licenses"].append({"component": "CPython", "spdx": "PSF-2.0", "notice": "licenses/python.txt"})
    datos["tasks"]["autoprueba"] = {"engine": "motor", "title": "Autoprueba", "inputs": {},
                                    "outputs": {"report": {"format": "json", "label": "Informe"}},
                                    "command": ["autoprueba", "{report}"],
                                    "limits": {"seconds": 10, "memory_mb": 256, "disk_mb": 16}}
    return _escribir(destino, comun._firmar(datos, publicador, clave), archivos)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("lenguaje", choices=("rust", "python"))
    p.add_argument("destino", type=Path)
    p.add_argument("--runtime", type=Path)
    p.add_argument("--licencia", type=Path)
    p.add_argument("--version")
    p.add_argument("--clave", type=Path)
    p.add_argument("--publicador")
    p.add_argument("--con-tarjeta", action="store_true", help="un solo paquete: suma la tarjeta y las asas (SDK 1.28)")
    ns = p.parse_args()
    extras = (ns.runtime, ns.licencia, ns.version, ns.clave, ns.publicador)
    try:
        if ns.lenguaje == "python" and not all(extras):
            raise ValueError("Para Python faltan --runtime, --licencia, --version, --clave o --publicador")
        print(empaquetar_rust(ns.destino, con_tarjeta=ns.con_tarjeta) if ns.lenguaje == "rust"
              else empaquetar_python(ns.destino, *extras, con_tarjeta=ns.con_tarjeta))
    except (ValueError, OSError) as exc:
        p.exit(1, f"{exc}\n")
