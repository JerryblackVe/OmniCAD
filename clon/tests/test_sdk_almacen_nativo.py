"""P-268: publicación inerte y límites del ZIP, sin Qt."""
import hashlib
import json
import re
import struct
from zipfile import ZIP_BZIP2, ZipFile

import pytest

from omnicad import sdk_almacen_nativo as almacen, sdk_paquetes_nativos as paquetes


def _id(nombre):
    return isinstance(nombre, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,23}", nombre) is not None


def _archivo(tmp_path, version="1.0.0", hash_valido=True, nombre="motor"):
    ruta = tmp_path / "entrada.omplugin"
    contenido = version.encode()
    archivo = "engines/motor.exe"
    manifiesto = {"format": 1, "id": nombre, "version": version, "platform": "win-amd64",
                  "permissions": ["motores"], "engines": {"motor": archivo},
                  "files": {archivo: hashlib.sha256(contenido).hexdigest() if hash_valido else "0" * 64}}
    with ZipFile(ruta, "w") as zip_:
        zip_.writestr("manifest.json", json.dumps(manifiesto))
        zip_.writestr(archivo, contenido)
    return ruta


def test_instala_actualiza_sin_ejecutar(tmp_path):
    carpeta = tmp_path / "plugins"
    ruta = _archivo(tmp_path)
    original = ruta.read_bytes()
    resultado = almacen.guardar(ruta, carpeta, _id, set)
    final = carpeta / "motor.omplugin"
    assert final.read_bytes() == original
    assert resultado["sha256"] == hashlib.sha256(original).hexdigest()
    with pytest.raises(FileExistsError):
        almacen.guardar(ruta, carpeta, _id, set)
    ruta = _archivo(tmp_path, "2.0.0", False)
    with pytest.raises(ValueError, match="Integridad"):
        almacen.guardar(ruta, carpeta, _id, set, actualizar="motor")
    assert final.read_bytes() == original
    ruta = _archivo(tmp_path, "2.0.0")
    assert almacen.guardar(ruta, carpeta, _id, set, actualizar="motor")["version"] == "2.0.0"
    assert final.read_bytes() == ruta.read_bytes()
    assert {p.name for p in carpeta.iterdir()} == {".cerrojo", "motor.omplugin"}


@pytest.mark.parametrize("caso", ["ocupado", "id_distinto", "no_instalado", "tope"])
def test_rechaza_sin_publicar(tmp_path, caso):
    ruta = _archivo(tmp_path)
    carpeta = tmp_path / "plugins"
    def ocupados():
        return {"motor"} if caso == "ocupado" else set()

    opciones = {"actualizar": "otro"} if caso == "id_distinto" else {}
    if caso == "no_instalado":
        opciones["actualizar"] = "motor"
    if caso == "tope":
        opciones["tope_archivo"] = 1
    with pytest.raises(ValueError):
        almacen.guardar(ruta, carpeta, _id, ocupados, **opciones)
    assert {p.name for p in carpeta.iterdir()} == {".cerrojo"}


def test_publicacion_fallida_conserva_anterior(tmp_path, monkeypatch):
    carpeta = tmp_path / "plugins"
    ruta = _archivo(tmp_path)
    almacen.guardar(ruta, carpeta, _id, set)
    original = (carpeta / "motor.omplugin").read_bytes()
    ruta = _archivo(tmp_path, "2.0.0")

    def falla(*_):
        raise PermissionError("simulación de archivo ocupado")

    monkeypatch.setattr(almacen.os, "replace", falla)
    with pytest.raises(PermissionError):
        almacen.guardar(ruta, carpeta, _id, set, actualizar="motor")
    assert (carpeta / "motor.omplugin").read_bytes() == original
    assert {p.name for p in carpeta.iterdir()} == {".cerrojo", "motor.omplugin"}


@pytest.mark.parametrize("caso", ["truncado", "cantidad", "disco", "longitud", "comentario"])
def test_directorio_invalido(tmp_path, caso):
    ruta = _archivo(tmp_path)
    datos = bytearray(ruta.read_bytes())
    if caso == "truncado":
        del datos[-1:]
    elif caso == "cantidad":
        struct.pack_into("<HH", datos, len(datos) - 14, 1, 1)
    elif caso == "disco":
        struct.pack_into("<H", datos, len(datos) - 18, 1)
    elif caso == "longitud":
        struct.pack_into("<I", datos, len(datos) - 10, 0x7fffffff)
    else:
        struct.pack_into("<H", datos, len(datos) - 2, 1)
        datos.extend(b"x")
    ruta.write_bytes(datos)
    with pytest.raises(ValueError):
        paquetes.inspeccionar(ruta, _id)


def test_limite_directorio_antes_de_zipfile(tmp_path, monkeypatch):
    ruta = _archivo(tmp_path)
    monkeypatch.setattr(paquetes, "TOPE_DIRECTORIO", 1)

    def prohibido(*_):
        pytest.fail("Se abrió ZipFile antes del límite")

    monkeypatch.setattr(paquetes, "ZipFile", prohibido)
    with pytest.raises(ValueError, match="Directorio ZIP demasiado grande"):
        paquetes.inspeccionar(ruta, _id)


def test_rechaza_compresion_no_acotada(tmp_path):
    ruta = _archivo(tmp_path)
    with ZipFile(ruta) as origen:
        datos = {n: origen.read(n) for n in origen.namelist()}
    with ZipFile(ruta, "w", ZIP_BZIP2) as destino:
        for nombre, contenido in datos.items():
            destino.writestr(nombre, contenido)
    with pytest.raises(ValueError, match="inseguro"):
        paquetes.inspeccionar(ruta, _id)


def test_exclusion_impide_publicar(tmp_path):
    ruta = _archivo(tmp_path)
    carpeta = tmp_path / "plugins"
    carpeta.mkdir()
    with almacen._exclusion(carpeta), pytest.raises(OSError):
        almacen.guardar(ruta, carpeta, _id, set)
    assert not (carpeta / "motor.omplugin").exists()
    assert almacen.guardar(ruta, carpeta, _id, set)["id"] == "motor"
