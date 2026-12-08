"""Arma `target/motor_nativo.omplugin` con lo que dejó `cargo build --release --offline`. Solo usa la biblioteca
estándar de Python. Uso, desde esta carpeta: `python empaquetar.py`. El paquete es de la plataforma donde se
compiló: win-amd64 (motor.exe + calculo.dll) en Windows, linux-x64 (motor + libcalculo.so) en Linux."""
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

AQUI = Path(__file__).resolve().parent
COMPILADO = AQUI / "target" / "release"
LINUX = sys.platform.startswith("linux")


def archivos(linux=LINUX):
    motor, biblioteca = ("motor", "libcalculo.so") if linux else ("motor.exe", "calculo.dll")
    return {
        f"engines/{motor}": COMPILADO / motor,
        f"engines/{biblioteca}": COMPILADO / biblioteca,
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


def manifiesto(datos, linux=LINUX, *, formato=5):
    if formato not in (1, 2, 3, 4, 5):
        raise ValueError("Formato de ejemplo desconocido")
    tareas = {"escalar": TAREA}
    if formato >= 2:
        escalar = {k: v for k, v in TAREA.items() if k not in ("input", "output", "command")}
        escalar.update(inputs={"pieza": {"format": "stl", "label": "Cuerpos", "multiple": True}},
                       outputs={"resultado": {"format": "stl", "label": "Resultado"}},
                       command=["{pieza}", "{resultado}", "{escala}"])
        tareas = {"escalar": escalar, "unir_mallas": {
            "engine": "motor", "title": "Unir mallas",
            "help": "Concatena los triángulos de A y B y devuelve también una copia de A (no es una unión booleana).",
            "inputs": {"a": {"format": "stl", "label": "Malla A"}, "b": {"format": "stl", "label": "Malla B"}},
            "outputs": {"union": {"format": "stl", "label": "Unión"},
                        "solo_a": {"format": "stl", "label": "Copia A"}},
            "command": ["unir_mallas", "{a}", "{b}", "{union}", "{solo_a}"],
            "limits": {"seconds": 120, "memory_mb": 512, "disk_mb": 512}}}
    permisos = ["motores", "mallas", "aplicar_resultados"]
    if formato >= 3:
        permisos += ["datos", "parametros"]
        tareas["estadisticas"] = {
            "engine": "motor", "title": "Estadísticas",
            "inputs": {"tabla": {"format": "csv", "label": "Tabla", "source": "file"}},
            "outputs": {"resumen": {"format": "json", "label": "Resumen"},
                        "normalizada": {"format": "csv", "label": "Normalizada"}},
            "command": ["estadisticas", "{tabla}", "{resumen}", "{normalizada}"],
            "limits": {"seconds": 120, "memory_mb": 512, "disk_mb": 512},
        }
        tareas["escalar_parametros"] = {
            "engine": "motor", "title": "Escalar parámetros",
            "inputs": {"caso": {"format": "json", "label": "Caso", "source": "parameters"}},
            "outputs": {"nuevos": {"format": "json", "label": "Nuevos valores", "apply": "parameters"}},
            "command": ["escalar_parametros", "{caso}", "{nuevos}", "{factor}"],
            "args": {"factor": {"type": "float", "label": "Factor", "default": 2.0, "min": -100, "max": 100}},
            "limits": {"seconds": 120, "memory_mb": 512, "disk_mb": 512},
        }
    if formato >= 4:
        tareas["campo_altura"] = {
            "engine": "motor", "title": "Campo de altura",
            "inputs": {"pieza": {"format": "stl", "label": "Pieza"}},
            "outputs": {"campo": {"format": "vtk", "label": "Campo VTK"},
                        "campo_xml": {"format": "vtu", "label": "Campo VTU"}},
            "command": ["campo_altura", "{pieza}", "{campo}", "{campo_xml}"],
            "limits": {"seconds": 120, "memory_mb": 512, "disk_mb": 1024},
        }
        tareas["espiral"] = {
            "engine": "motor", "title": "Vaso por capas",
            "inputs": {}, "outputs": {"trayectoria": {"format": "gcode", "label": "Trayectoria"}},
            "command": ["espiral", "{trayectoria}", "{radio}", "{altura}", "{capa}"],
            "args": {"radio": {"type": "float", "label": "Radio", "default": 20.0, "min": 0.1, "max": 1000},
                     "altura": {"type": "float", "label": "Altura", "default": 10.0, "min": 0.1, "max": 1000},
                     "capa": {"type": "float", "label": "Capa", "default": 0.2, "min": 0.05, "max": 10}},
            "limits": {"seconds": 120, "memory_mb": 512, "disk_mb": 512},
        }
    if formato >= 3:
        tareas["aislamiento"] = {
            "engine": "motor", "title": "Probar aislamiento", "inputs": {},
            "outputs": {"informe": {"format": "json", "label": "Informe"}},
            "command": ["aislamiento", "{informe}"],
            "limits": {"seconds": 10, "memory_mb": 128, "disk_mb": 16},
        }
    if formato == 5:
        tareas["autoprueba"] = {
            "engine": "motor", "title": "Autoprueba", "inputs": {},
            "outputs": {"report": {"format": "json", "label": "Informe"}},
            "command": ["autoprueba", "{report}"],
            "limits": {"seconds": 10, "memory_mb": 256, "disk_mb": 16},
        }
    return {
        **({"self_tests": {"motor": "autoprueba"}} if formato == 5 else {}),
        "format": formato, "id": "motor_nativo", "version": {1: "1.0.0", 2: "1.1.0", 3: "1.2.0", 4: "1.3.0", 5: "1.4.0"}[formato],
        "platform": "linux-x64" if linux else "win-amd64",
        "compat": {"omnicad": ">=0.4", "sdk": "2"},
        "permissions": permisos,
        "files": {ruta: hashlib.sha256(contenido).hexdigest() for ruta, contenido in datos.items()},
        "engines": {"motor": "engines/motor" if linux else "engines/motor.exe"},
        "tasks": tareas,
        "resources": ["resources/aviso.txt"],
        "config": {"centrar": True},
        "licenses": [{"component": "motor_nativo", "spdx": "MIT", "notice": "LICENSES/motor_nativo.txt"}],
    }


def empaquetar(destino=AQUI / "target" / "motor_nativo.omplugin", *, formato=5):
    origenes = archivos()
    faltan = [str(r) for r in origenes.values() if not r.is_file()]
    if faltan:
        raise SystemExit("Falta compilar: cargo build --release --offline\n" + "\n".join(faltan))
    datos = {ruta: origen.read_bytes() for ruta, origen in origenes.items()}
    with ZipFile(destino, "w", ZIP_DEFLATED) as paquete:
        paquete.writestr("manifest.json", json.dumps(manifiesto(datos, formato=formato), indent=2))
        for ruta, contenido in datos.items():
            paquete.writestr(ruta, contenido)
    return destino


if __name__ == "__main__":
    print(empaquetar(Path(sys.argv[1]) if len(sys.argv) > 1 else AQUI / "target" / "motor_nativo.omplugin"))
