"""P-278: contrato de bibliotecas incorporadas, sin modificar el entorno anfitrión."""
import re
from pathlib import Path, PurePosixPath

FORMATO = 9
TOPE_RUTAS = 16


def _biblioteca(ruta, windows):
    nombre = PurePosixPath(ruta).name.lower()
    return nombre.endswith(".dll") if windows else bool(re.search(r"\.so(?:\.[0-9]+)*$", nombre))


def validar(datos, hashes, ruta_valida):
    if datos["format"] != FORMATO:
        if "dependencies" in datos:
            raise ValueError("Dependencias incorporadas requieren formato 9")
        return
    dependencias = datos.get("dependencies")
    if not isinstance(dependencias, dict) or not 1 <= len(dependencias) <= 8:
        raise ValueError("Dependencias de motores inválidas")
    directorios = {str(p) for r in hashes for p in PurePosixPath(r).parents}
    bibliotecas = {str(PurePosixPath(r).parent) for r in hashes if _biblioteca(r, datos["platform"] == "win-amd64")}
    licencias = {li["component"] for li in datos.get("licenses", [])}
    for motor, dep in dependencias.items():
        if motor not in datos["engines"] or not isinstance(dep, dict) or set(dep) != {
                "libraries", "python_paths", "components"}:
            raise ValueError("Declaración de dependencias inválida")
        for clave in ("libraries", "python_paths"):
            rutas = dep[clave]
            if (not isinstance(rutas, list) or len(rutas) > TOPE_RUTAS
                    or not all(ruta_valida(r) and r.startswith(("engines/", "libraries/"))
                               and not any(c in r for c in ":;$") and r in directorios for r in rutas)
                    or len({r.lower() for r in rutas}) != len(rutas)):
                raise ValueError("Ruta de dependencia inválida o no incluida")
        if not dep["libraries"] and not dep["python_paths"]:
            raise ValueError("Faltan rutas de dependencias")
        if not set(dep["libraries"]) <= bibliotecas:
            raise ValueError("Directorio sin bibliotecas de la plataforma")
        if dep["python_paths"] and motor not in datos.get("python_engines", {}):
            raise ValueError("Rutas Python requieren un motor Python")
        componentes = dep["components"]
        if (not isinstance(componentes, list) or not 1 <= len(componentes) <= 50
                or not all(isinstance(c, str) and c in licencias for c in componentes)
                or len(set(componentes)) != len(componentes)):
            raise ValueError("Componentes sin licencia o repetidos")
        if motor not in datos.get("self_tests", {}):
            raise ValueError("Las dependencias requieren autoprueba")


def archivos_control(datos):
    carpetas = {r for d in datos.get("dependencies", {}).values() for r in d["libraries"]}
    windows = datos["platform"] == "win-amd64"
    return {r for r in datos["files"] if str(PurePosixPath(r).parent) in carpetas and _biblioteca(r, windows)}


def rutas(paquete, datos, motor, clave, *, aislado=False):
    relativas = datos.get("dependencies", {}).get(motor, {}).get(clave, [])
    return ["/paquete/" + r if aislado else str(Path(paquete).joinpath(*r.split("/"))) for r in relativas]


def path_windows(ejecutable, bibliotecas):
    rutas = [str(Path(ejecutable).parent), *bibliotecas]
    if any(not r or ";" in r for r in rutas):
        raise ValueError("Ruta de biblioteca incompatible con PATH")
    return ";".join(rutas)


def metadatos(datos, motor):
    dep = datos.get("dependencies", {}).get(motor)
    return {"dependencies": dep} if dep is not None else {}
