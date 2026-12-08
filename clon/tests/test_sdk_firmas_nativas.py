"""P-269: Ed25519 real, manifiesto completo e inventario ZIP."""
import copy
import hashlib
import json
from zipfile import ZipFile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from omnicad import sdk_firmas_nativas as firmas
from omnicad import sdk_paquetes_nativos as paquetes

from _omplugin import id_valido, manifiesto, escribir


@pytest.fixture
def firmado():
    archivos = {"engines/motor.exe": b"motor", "resources/aviso.txt": b"aviso"}
    m = manifiesto(archivos, format=5)
    clave = Ed25519PrivateKey.generate()
    return archivos, firmas.firmar(m, "Publicador ñ", clave), clave


def revisar(ruta):
    return paquetes.inspeccionar(ruta, id_valido, plataforma="win-amd64")


def test_firma_real(tmp_path, firmado):
    archivos, m, clave = firmado
    ruta = escribir(tmp_path / "a.omplugin", archivos, m)
    assert revisar(ruta) == m
    estado = firmas.estado_firma(m)
    assert estado == {"state": "valid", "name": "Publicador ñ", "message": firmas.VALIDA,
                      "fingerprint": hashlib.sha256(clave.public_key().public_bytes_raw()).hexdigest()}
    clave.public_key().verify(bytes.fromhex(m["publisher"]["signature"]), firmas.bytes_firmados(m))
    assert firmas.estado_firma(dict(reversed(list(m.items())))) == estado


@pytest.mark.parametrize("campo", ["id", "version", "platform", "permissions", "engines", "tasks",
                                   "name", "public_key", "signature", "files", "format"])
def test_manifiesto_modificado(tmp_path, firmado, campo):
    archivos, m, _ = firmado
    if campo in ("name", "public_key", "signature"):
        m["publisher"][campo] = {"name": "Otro", "public_key": "00" * 32, "signature": "00" * 64}[campo]
    elif campo == "files":
        archivos["engines/motor.exe"] = b"otro"
        m["files"]["engines/motor.exe"] = hashlib.sha256(b"otro").hexdigest()
    else:
        m[campo] = {"id": "otro", "version": "2.0.0", "platform": "linux-x64", "permissions": [],
                    "engines": {}, "tasks": {}, "format": 5}[campo]
    with pytest.raises(ValueError, match="Firma"):
        revisar(escribir(tmp_path / "a.omplugin", archivos, m))


def test_bytes_modificados(tmp_path, firmado):
    archivos, m, _ = firmado
    archivos["engines/motor.exe"] = b"otro"
    with pytest.raises(ValueError, match="Integridad"):
        revisar(escribir(tmp_path / "a.omplugin", archivos, m))


@pytest.mark.parametrize("caso", ["ausente", "extra", "truncada", "mayuscula", "nombre", "nan"])
def test_firma_mal_formada(tmp_path, firmado, caso):
    archivos, m, _ = firmado
    if caso == "ausente":
        m.pop("publisher")
    elif caso == "extra":
        m["publisher"]["otro"] = 1
    elif caso == "truncada":
        m["publisher"]["signature"] = "aa"
    elif caso == "mayuscula":
        m["publisher"]["public_key"] = "AA" * 32
    elif caso == "nombre":
        m["publisher"]["name"] = "a\nb"
    else:
        m["config"] = {"a": float("nan")}
    with pytest.raises(ValueError, match="Firma"):
        revisar(escribir(tmp_path / "a.omplugin", archivos, m))


def test_duplicado(tmp_path, firmado):
    archivos, m, _ = firmado
    ruta = tmp_path / "a.omplugin"
    with ZipFile(ruta, "w") as z:
        z.writestr("manifest.json", '{"format":6,' + json.dumps(m)[1:])
        for nombre, contenido in archivos.items():
            z.writestr(nombre, contenido)
    with pytest.raises(ValueError, match="repetida|duplicada|inválido"):
        revisar(ruta)


@pytest.mark.parametrize("formato", [1, 2, 3, 4, 5])
def test_anteriores(tmp_path, firmado, formato):
    archivos, _, _ = firmado
    m = manifiesto(archivos, format=formato)
    assert revisar(escribir(tmp_path / "a.omplugin", archivos, m)) == m
    assert firmas.estado_firma(m)["state"] == "unsigned"


def test_sin_biblioteca(tmp_path, monkeypatch, firmado):
    archivos, m, _ = firmado
    def falta():
        raise ImportError("cryptography")
    monkeypatch.setattr(firmas, "_biblioteca", falta)
    assert firmas.estado_firma(m)["state"] == "unavailable"
    with pytest.raises(ValueError, match="No disponible"):
        revisar(escribir(tmp_path / "a.omplugin", archivos, m))
    assert firmas.estado_firma(manifiesto(archivos))["state"] == "unsigned"


def test_continuidad(firmado):
    archivos, m, clave = firmado
    nuevo = manifiesto(archivos, version="2.0.0", format=5)
    firmas.comprobar_actualizacion(m, firmas.firmar(nuevo, "Publicador ñ", clave))
    with pytest.raises(ValueError, match="Cambió"):
        firmas.comprobar_actualizacion(m, firmas.firmar(nuevo, "Publicador ñ", Ed25519PrivateKey.generate()))
    with pytest.raises(ValueError, match="falta la firma"):
        firmas.comprobar_actualizacion(m, nuevo)
    firmas.comprobar_actualizacion(nuevo, m)
    alterado = copy.deepcopy(m)
    alterado["version"] = "2.0.0"
    with pytest.raises(ValueError, match="Firma"):
        firmas.comprobar_actualizacion(m, alterado)
