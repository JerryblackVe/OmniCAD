"""Pruebas del lector inerte de P-268 (sin Qt ni motores)."""
import hashlib
import json
import os
import re
from zipfile import ZIP_STORED, ZipFile

import pytest

from omnicad.sdk_paquetes_nativos import inspeccionar


def _id_valido(nombre):
    return isinstance(nombre, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,23}", nombre) is not None


def _paquete(tmp_path, archivos, **cambios):
    ruta = tmp_path / "ejemplo.omplugin"
    manifiesto = {"format": 1, "id": "ejemplo", "version": "1.0.0", "platform": "win-amd64",
                  "permissions": ["motores"], "engines": {"ejemplo": "engines/ejemplo.exe"},
                  "files": {n: hashlib.sha256(d).hexdigest() for n, d in archivos.items()}}
    manifiesto.update(cambios)
    with ZipFile(ruta, "w", ZIP_STORED) as paquete:
        paquete.writestr("manifest.json", json.dumps(manifiesto))
        for nombre, datos in archivos.items():
            paquete.writestr(nombre, datos)
    return ruta


def test_paquete_grande(tmp_path):
    archivos = {"engines/ejemplo.exe": b"No se ejecuta", "engines/ejemplo.dll": b"DLL",
                "resources/datos.bin": os.urandom(17 * 1024**2)}
    ruta = _paquete(tmp_path, archivos)
    assert ruta.stat().st_size > 16 * 1024**2
    assert inspeccionar(ruta, _id_valido)["id"] == "ejemplo"
    with pytest.raises(ValueError, match="Paquete demasiado grande"):
        inspeccionar(ruta, _id_valido, tope_archivo=16 * 1024**2)
    with pytest.raises(ValueError, match="Contenido demasiado grande"):
        inspeccionar(ruta, _id_valido, tope_contenido=16 * 1024**2)


@pytest.mark.parametrize("nombre", ["../escape", "/absoluta", "C:/archivo", "a\\b", "aux.txt", "a:flujo",
                                    "engines/EJEMPLO.exe", "engines/ejemplo.exe/otro", "ENGINES/otro.exe",
                                    "archivo.", "a /b"])
def test_rutas_inseguras(tmp_path, nombre):
    ruta = _paquete(tmp_path, {"engines/ejemplo.exe": b"x", nombre: b"y"})
    with pytest.raises(ValueError, match="inseguro|incompatible"):
        inspeccionar(ruta, _id_valido)


def test_hash_incorrecto(tmp_path):
    ruta = _paquete(tmp_path, {"engines/ejemplo.exe": b"x"}, files={"engines/ejemplo.exe": "0" * 64})
    with pytest.raises(ValueError, match="Integridad"):
        inspeccionar(ruta, _id_valido)


@pytest.mark.parametrize("cambios", [{"permissions": []}, {"platform": "linux-x64"}, {"format": True},
                                     {"engines": {"otro": "fuera.exe"}}, {"files": {}}, {"version": 1}])
def test_manifiesto_invalido(tmp_path, cambios):
    ruta = _paquete(tmp_path, {"engines/ejemplo.exe": b"x"}, **cambios)
    with pytest.raises(ValueError):
        inspeccionar(ruta, _id_valido)
