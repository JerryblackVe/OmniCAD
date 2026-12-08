"""Ayudas de prueba para armar paquetes `.omplugin` (P-268), válidos o manipulados a propósito."""
import hashlib
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def id_valido(nombre):
    return isinstance(nombre, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,23}", nombre) is not None


def manifiesto(archivos, nombre="motor", version="1.0.0", **cambios):
    """Manifiesto `format: 1` válido para `archivos` ({ruta: bytes}); `cambios` pisa claves de arriba."""
    datos = {"format": 1, "id": nombre, "version": version, "platform": "win-amd64",
             "compat": {"omnicad": ">=0.4", "sdk": "2"}, "permissions": ["motores"],
             "engines": {"motor": "engines/motor.exe"},
             "files": {n: hashlib.sha256(d).hexdigest() for n, d in archivos.items()}}
    datos.update(cambios)
    return datos


def escribir(ruta, archivos, datos, compresion=ZIP_DEFLATED):
    """Escribe el ZIP con los nombres CRUDOS (Windows no convierte `\\` en `/` al escribir)."""
    with ZipFile(ruta, "w", compresion) as paquete:
        paquete.writestr("manifest.json", json.dumps(datos))
        for nombre, contenido in archivos.items():
            info = ZipInfo("x")
            info.filename = nombre
            info.compress_type = compresion
            paquete.writestr(info, contenido)
    return ruta
