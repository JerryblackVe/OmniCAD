"""P-268: concesiones exactas y extracción temporal sin ejecutar motores."""
import hashlib
import json
import re
from zipfile import ZipFile

import pytest

from omnicad import sdk_preparacion_nativa as preparacion


def _id(nombre):
    return isinstance(nombre, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,23}", nombre) is not None


def _paquete(tmp_path, version="1.0.0", contenido=b"motor", permisos=None):
    ruta = tmp_path / "motor.omplugin"
    archivos = {"engines/motor.exe": contenido, "engines/motor.dll": b"dll", "resources/a.txt": b"datos"}
    datos = {"format": 1, "id": "motor", "version": version, "platform": "win-amd64",
             "permissions": ["motores"] if permisos is None else permisos,
             "files": {n: hashlib.sha256(d).hexdigest() for n, d in archivos.items()},
             "engines": {"motor": "engines/motor.exe"}}
    with ZipFile(ruta, "w") as archivo:
        archivo.writestr("manifest.json", json.dumps(datos))
        for nombre, valor in archivos.items():
            archivo.writestr(nombre, valor)
    return ruta, archivos


def test_preparar_extraccion_y_limpieza(tmp_path):
    ruta, archivos = _paquete(tmp_path)
    concesion = preparacion.identidad(ruta, tmp_path, _id)
    assert concesion["sha256"] == hashlib.sha256(ruta.read_bytes()).hexdigest()
    with preparacion.preparar(ruta, tmp_path, _id, concesion, "motores") as (carpeta, datos):
        assert datos["id"] == "motor"
        assert {p.relative_to(carpeta).as_posix(): p.read_bytes()
                for p in carpeta.rglob("*") if p.is_file()} == archivos
    assert not carpeta.exists()
    assert list(tmp_path.iterdir()) == [ruta]


@pytest.mark.parametrize("caso", ["sin_concesion", "otro_hash", "otro_id", "otra_version", "otro_permiso",
                                  "permiso_no_declarado", "actualizado", "cambio_misma_version"])
def test_denegado(tmp_path, caso):
    ruta, _ = _paquete(tmp_path)
    concesion = preparacion.identidad(ruta, tmp_path, _id)
    permiso = "motores"
    if caso == "sin_concesion":
        concesion = None
    elif caso == "otro_hash":
        concesion["sha256"] = "0" * 64
    elif caso == "otro_id":
        concesion["id"] = "otro"
    elif caso == "otra_version":
        concesion["version"] = "2.0.0"
    elif caso == "otro_permiso":
        concesion["permissions"] = ["mallas", "motores"]
    elif caso == "permiso_no_declarado":
        permiso = "mallas"
    elif caso == "actualizado":
        _paquete(tmp_path, version="2.0.0")
    else:
        _paquete(tmp_path, contenido=b"modificado")
    with pytest.raises(PermissionError), preparacion.preparar(ruta, tmp_path, _id, concesion, permiso):
        pytest.fail("Se extrajo sin autorización")
    assert list(tmp_path.iterdir()) == [ruta]


def test_limpieza_si_falla_consumidor(tmp_path):
    ruta, _ = _paquete(tmp_path)
    concesion = preparacion.identidad(ruta, tmp_path, _id)
    with pytest.raises(RuntimeError), preparacion.preparar(ruta, tmp_path, _id, concesion, "motores"):
        raise RuntimeError("fallo del consumidor")
    assert list(tmp_path.iterdir()) == [ruta]


def test_copia_no_depende_de_ruta_original(tmp_path, monkeypatch):
    ruta, archivos = _paquete(tmp_path)
    concesion = preparacion.identidad(ruta, tmp_path, _id)
    inspeccionar = preparacion.paquetes.inspeccionar

    def sustituir(copia, *args, **kwargs):
        resultado = inspeccionar(copia, *args, **kwargs)
        _paquete(tmp_path, contenido=b"otro")
        return resultado

    monkeypatch.setattr(preparacion.paquetes, "inspeccionar", sustituir)
    with preparacion.preparar(ruta, tmp_path, _id, concesion, "motores") as (carpeta, _):
        assert (carpeta / "engines/motor.exe").read_bytes() == archivos["engines/motor.exe"]
    assert list(tmp_path.iterdir()) == [ruta]


def test_limite_copia(tmp_path):
    ruta, _ = _paquete(tmp_path)
    with pytest.raises(ValueError, match="Paquete demasiado grande"):
        preparacion.identidad(ruta, tmp_path, _id, tope_archivo=1)
    assert list(tmp_path.iterdir()) == [ruta]
