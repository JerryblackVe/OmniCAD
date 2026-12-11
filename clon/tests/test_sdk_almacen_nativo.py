"""P-268: publicación inerte y límites del ZIP, sin Qt."""
import hashlib
import struct
from zipfile import ZIP_BZIP2, ZipFile

import pytest
from _omplugin import escribir, manifiesto
from _omplugin import id_valido as _id

from omnicad import sdk_almacen_nativo as almacen, sdk_paquetes_nativos as paquetes, sdk_zip_nativo as zip_nativo


def _archivo(tmp_path, version="1.0.0", hash_valido=True, nombre="motor"):
    archivos = {"engines/motor.exe": version.encode()}
    datos = manifiesto(archivos, nombre, version)
    if not hash_valido:
        datos["files"] = {"engines/motor.exe": "0" * 64}
    return escribir(tmp_path / "entrada.omplugin", archivos, datos)


def _prohibido(*_):
    pytest.fail("No debía llegar a preparar")


def test_entrega_a_preparar_y_no_guarda_otra_copia(tmp_path):
    """B-1091: el almacén verifica y entrega; no deja una segunda copia del `.omplugin` en disco."""
    carpeta = tmp_path / "plugins"
    ruta = _archivo(tmp_path)
    original = ruta.read_bytes()
    vistos = []

    def preparar(copia, datos, sha):
        vistos.append((copia.read_bytes(), datos["id"], sha))
        return lambda: vistos.append("confirmado")

    resultado = almacen.guardar(ruta, carpeta, _id, set, preparar=preparar)
    sha = hashlib.sha256(original).hexdigest()
    assert vistos == [(original, "motor", sha), "confirmado"]
    assert resultado["sha256"] == sha
    assert {p.name for p in carpeta.iterdir()} == {".cerrojo"}
    with pytest.raises(ValueError, match="Integridad"):
        almacen.guardar(_archivo(tmp_path, "2.0.0", False), carpeta, _id, set, actualizar="motor", preparar=_prohibido)
    assert almacen.guardar(_archivo(tmp_path, "2.0.0"), carpeta, _id, set, actualizar="motor")["version"] == "2.0.0"
    assert {p.name for p in carpeta.iterdir()} == {".cerrojo"}


@pytest.mark.parametrize("caso", ["ocupado", "id_distinto", "tope"])
def test_rechaza_sin_publicar(tmp_path, caso):
    ruta = _archivo(tmp_path)
    carpeta = tmp_path / "plugins"
    def ocupados():
        return {"motor"} if caso == "ocupado" else set()

    opciones = {"actualizar": "otro"} if caso == "id_distinto" else {}
    if caso == "tope":
        opciones["tope_archivo"] = 1
    with pytest.raises(ValueError):
        almacen.guardar(ruta, carpeta, _id, ocupados, preparar=_prohibido, **opciones)
    assert {p.name for p in carpeta.iterdir()} == {".cerrojo"}


def test_si_preparar_falla_no_queda_nada(tmp_path):
    carpeta = tmp_path / "plugins"

    def falla(*_):
        raise PermissionError("simulación de archivo ocupado")

    with pytest.raises(PermissionError):
        almacen.guardar(_archivo(tmp_path), carpeta, _id, set, preparar=falla)
    assert {p.name for p in carpeta.iterdir()} == {".cerrojo"}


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
    monkeypatch.setattr(zip_nativo, "TOPE_DIRECTORIO", 1)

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
    assert almacen.guardar(ruta, carpeta, _id, set)["id"] == "motor"
