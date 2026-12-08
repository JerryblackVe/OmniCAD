"""Arma `target/motor_nativo.omplugin` con lo que dejó `cargo build --release --offline`. Solo usa la biblioteca
estándar de Python. Uso, desde esta carpeta: `python empaquetar.py`."""
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

AQUI = Path(__file__).resolve().parent
COMPILADO = AQUI / "target" / "release"
ARCHIVOS = {
    "engines/motor.exe": COMPILADO / "motor.exe",
    "engines/calculo.dll": COMPILADO / "calculo.dll",
    "resources/aviso.txt": AQUI / "resources" / "aviso.txt",
    "LICENSES/motor_nativo.txt": AQUI / "LICENSE",
}
TAREA = {
    "engine": "motor", "title": "Escalar malla",
    "help": "Agranda o achica una malla STL con el motor nativo de ejemplo.",
    "input": "stl", "output": "stl", "command": ["{entrada}", "{salida}", "{escala}"],
    "args": {"escala": {"type": "float", "label": "Escala", "default": 2.0, "min": 0.01, "max": 100}},
    "limits": {"seconds": 120, "memory_mb": 512, "disk_mb": 512},
}


def manifiesto(datos):
    return {
        "format": 1, "id": "motor_nativo", "version": "1.0.0", "platform": "win-amd64",
        "compat": {"omnicad": ">=0.4", "sdk": "2"},
        "permissions": ["motores", "mallas", "aplicar_resultados"],
        "files": {ruta: hashlib.sha256(contenido).hexdigest() for ruta, contenido in datos.items()},
        "engines": {"motor": "engines/motor.exe"},
        "tasks": {"escalar": TAREA},
        "resources": ["resources/aviso.txt"],
        "config": {"centrar": True},
        "licenses": [{"component": "motor_nativo", "spdx": "MIT", "notice": "LICENSES/motor_nativo.txt"}],
    }


def empaquetar(destino=AQUI / "target" / "motor_nativo.omplugin"):
    faltan = [str(r) for r in ARCHIVOS.values() if not r.is_file()]
    if faltan:
        raise SystemExit("Falta compilar: cargo build --release --offline\n" + "\n".join(faltan))
    datos = {ruta: origen.read_bytes() for ruta, origen in ARCHIVOS.items()}
    with ZipFile(destino, "w", ZIP_DEFLATED) as paquete:
        paquete.writestr("manifest.json", json.dumps(manifiesto(datos), indent=2))
        for ruta, contenido in datos.items():
            paquete.writestr(ruta, contenido)
    return destino


if __name__ == "__main__":
    print(empaquetar(Path(sys.argv[1]) if len(sys.argv) > 1 else AQUI / "target" / "motor_nativo.omplugin"))
