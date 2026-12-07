"""P-268: lectura inerte del formato nativo; no instala ni ejecuta motores."""
import hashlib
import json
import os
import re
import stat
from pathlib import PureWindowsPath
from zipfile import BadZipFile, ZipFile

TOPE_ARCHIVO = 2 * 1024**3
TOPE_CONTENIDO = 4 * 1024**3
TOPE_MIEMBROS = 8192
TOPE_MANIFIESTO = 1024**2
BLOQUE = 1024**2
_MANIFIESTO = "manifest.json"
_PERMISOS = {"motores", "solidos", "mallas", "aplicar_resultados"}


def _ruta_valida(ruta):
    # Un subconjunto portable de Windows: sin ADS, dispositivos ni alias por punto final.
    return (isinstance(ruta, str) and 0 < len(ruta) <= 240
            and all(re.fullmatch(r"[A-Za-z0-9_. -]{1,100}", parte)
                    and parte not in (".", "..") and not parte.endswith((".", " "))
                    and not PureWindowsPath(parte).is_reserved()
                    for parte in ruta.split("/")))


def _objeto(pares):
    resultado = {}
    for clave, valor in pares:
        if clave in resultado:
            raise ValueError("Clave repetida en manifiesto")
        resultado[clave] = valor
    return resultado


def _validar_manifiesto(datos, archivos, id_valido, plataforma):
    if not isinstance(datos, dict) or set(datos) != {
        "format", "id", "version", "platform", "permissions", "files", "engines"
    } or type(datos["format"]) is not int or datos["format"] != 1:
        raise ValueError("Formato de manifiesto inválido")
    if not id_valido(datos["id"]) or not isinstance(datos["version"], str) or not re.fullmatch(
            r"[0-9]+\.[0-9]+\.[0-9]+", datos["version"]):
        raise ValueError("ID o versión inválidos")
    if datos["platform"] != plataforma:
        raise ValueError("Plataforma incompatible")
    permisos = datos["permissions"]
    if (not isinstance(permisos, list) or not all(isinstance(p, str) and p in _PERMISOS for p in permisos)
            or len(set(permisos)) != len(permisos)):
        raise ValueError("Permisos inválidos")
    hashes = datos["files"]
    if (not isinstance(hashes, dict) or set(hashes) != archivos
            or not all(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes.values())):
        raise ValueError("Inventario de archivos inválido")
    motores = datos["engines"]
    if (not isinstance(motores, dict) or motores and "motores" not in permisos
            or not all(id_valido(n) and isinstance(r, str) and r in hashes
                       and r.startswith("engines/") and r.lower().endswith(".exe") for n, r in motores.items())):
        raise ValueError("Declaración de motores inválida")
    return hashes


def inspeccionar(ruta, id_valido, *, plataforma="win-amd64", tope_archivo=TOPE_ARCHIVO,
                tope_contenido=TOPE_CONTENIDO, tope_miembros=TOPE_MIEMBROS):
    """Comprueba inventario y hashes por bloques. No extrae ni confía en el autor."""
    if any(type(n) is not int or n <= 0 for n in (tope_archivo, tope_contenido, tope_miembros)):
        raise ValueError("Límites inválidos")
    try:
        with open(ruta, "rb") as origen:
            if os.fstat(origen.fileno()).st_size > tope_archivo:
                raise ValueError("Paquete demasiado grande")
            with ZipFile(origen) as paquete:
                miembros = paquete.infolist()
                if len(miembros) > tope_miembros or sum(m.file_size for m in miembros) > tope_contenido:
                    raise ValueError("Contenido demasiado grande")
                nombres = set()
                directorios = {}
                for miembro in miembros:
                    ruta = miembro.filename
                    tipo = stat.S_IFMT(miembro.external_attr >> 16)
                    if (ruta != miembro.orig_filename or not _ruta_valida(ruta) or miembro.is_dir()
                            or tipo not in (0, stat.S_IFREG) or miembro.external_attr & 0x400
                            or miembro.flag_bits & 1):
                        raise ValueError("Archivo de paquete inseguro")
                    clave = ruta.lower()
                    if clave in nombres or clave in directorios:
                        raise ValueError("Ruta repetida o incompatible")
                    partes = ruta.split("/")
                    for i in range(1, len(partes)):
                        prefijo = "/".join(partes[:i])
                        plegado = prefijo.lower()
                        if plegado in nombres or directorios.setdefault(plegado, prefijo) != prefijo:
                            raise ValueError("Ruta repetida o incompatible")
                    nombres.add(clave)
                info = paquete.getinfo(_MANIFIESTO)
                if info.file_size > TOPE_MANIFIESTO:
                    raise ValueError("Manifiesto demasiado grande")
                with paquete.open(info) as archivo:
                    datos = json.loads(archivo.read(TOPE_MANIFIESTO + 1), object_pairs_hook=_objeto)
                hashes = _validar_manifiesto(datos, {m.filename for m in miembros} - {_MANIFIESTO},
                                             id_valido, plataforma)
                total = info.file_size
                for miembro in miembros:
                    if miembro.filename == _MANIFIESTO:
                        continue
                    suma = hashlib.sha256()
                    cantidad = 0
                    with paquete.open(miembro) as archivo:
                        while bloque := archivo.read(BLOQUE):
                            cantidad += len(bloque)
                            total += len(bloque)
                            if cantidad > miembro.file_size or total > tope_contenido:
                                raise ValueError("Contenido demasiado grande")
                            suma.update(bloque)
                    if cantidad != miembro.file_size or suma.hexdigest() != hashes[miembro.filename]:
                        raise ValueError("Integridad de archivo incorrecta")
                return datos
    except (BadZipFile, KeyError, UnicodeError, RecursionError) as exc:
        raise ValueError("Paquete nativo inválido") from exc
