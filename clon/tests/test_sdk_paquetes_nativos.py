"""Pruebas del lector inerte de P-268 (sin Qt ni motores)."""
import json
import os
import stat
from zipfile import ZIP_STORED, ZipFile, ZipInfo

import pytest
from _omplugin import escribir, id_valido, manifiesto

from omnicad import sdk_paquetes_nativos as nativos
from omnicad.sdk_paquetes_nativos import inspeccionar

_EXE = {"engines/motor.exe": b"No se ejecuta"}
_TAREA = {"engine": "motor", "title": "Escalar", "input": "stl", "output": "stl",
          "args": {"factor": {"type": "float", "label": "Factor", "default": 2.0, "min": 0.1, "max": 10}},
          "command": ["--entrada", "{entrada}", "--salida", "{salida}", "--factor", "{factor}"],
          "limits": {"seconds": 99999, "memory_mb": 256}}
_LICENCIA = {"component": "motor", "spdx": "MIT", "notice": "LICENSES/motor.txt"}


def _paquete(tmp_path, archivos=None, compresion=ZIP_STORED, **cambios):
    archivos = dict(_EXE if archivos is None else archivos)
    return escribir(tmp_path / "ejemplo.omplugin", archivos, manifiesto(archivos, **cambios), compresion)


def _completo(tmp_path, **cambios):
    archivos = {**_EXE, "LICENSES/motor.txt": b"MIT", "resources/datos.txt": b"1 2 3"}
    datos = {"permissions": ["motores", "mallas", "aplicar_resultados"], "tasks": {"escalar": _TAREA},
             "resources": ["resources/datos.txt"], "config": {"precision": 3, "modo": "rapido"},
             "licenses": [_LICENCIA], **cambios}
    return _paquete(tmp_path, archivos, **datos)


def test_paquete_grande(tmp_path):
    archivos = {**_EXE, "engines/motor.dll": b"DLL", "resources/datos.bin": os.urandom(17 * 1024**2)}
    ruta = _paquete(tmp_path, archivos)
    assert ruta.stat().st_size > 16 * 1024**2
    assert inspeccionar(ruta, id_valido)["id"] == "motor"
    with pytest.raises(ValueError, match="Paquete demasiado grande"):
        inspeccionar(ruta, id_valido, tope_archivo=16 * 1024**2)
    with pytest.raises(ValueError, match="Contenido demasiado grande"):
        inspeccionar(ruta, id_valido, tope_contenido=16 * 1024**2)


@pytest.mark.parametrize("nombre", ["../escape", "/absoluta", "C:/archivo", "a\b", "aux.txt", "a:flujo",
                                    "engines/MOTOR.exe", "engines/motor.exe/otro", "ENGINES/otro.exe",
                                    "archivo.", "a /b"])
def test_rutas_inseguras(tmp_path, nombre):
    ruta = _paquete(tmp_path, {**_EXE, nombre: b"y"})
    with pytest.raises(ValueError, match="inseguro|incompatible"):
        inspeccionar(ruta, id_valido)


@pytest.mark.parametrize("atributos", [(stat.S_IFLNK | 0o777) << 16, 0x400], ids=["enlace", "reparse"])
def test_enlaces_rechazados(tmp_path, atributos):
    """Un miembro marcado como enlace simbólico (Unix) o punto de reanálisis (Windows) no se instala (P-268, criterio 3)."""
    destino = b"../../fuera"
    ruta = tmp_path / "enlace.omplugin"
    with ZipFile(ruta, "w") as paquete:
        paquete.writestr("manifest.json", json.dumps(manifiesto({**_EXE, "engines/enlace": destino})))
        paquete.writestr("engines/motor.exe", _EXE["engines/motor.exe"])
        info = ZipInfo("engines/enlace")
        info.external_attr = atributos
        paquete.writestr(info, destino)
    with pytest.raises(ValueError, match="inseguro"):
        inspeccionar(ruta, id_valido)


def test_hash_incorrecto(tmp_path):
    ruta = _paquete(tmp_path, files={"engines/motor.exe": "0" * 64})
    with pytest.raises(ValueError, match="Integridad"):
        inspeccionar(ruta, id_valido)


@pytest.mark.parametrize("cambios", [{"permissions": []}, {"platform": "linux-x64"}, {"format": True},
                                     {"engines": {"otro": "fuera.exe"}}, {"files": {}}, {"version": 1},
                                     {"compat": {"omnicad": ">=0.4", "sdk": "1"}},
                                     {"compat": {"omnicad": "0.4", "sdk": "2"}},
                                     {"compat": {"omnicad": ">=99.0", "sdk": "2"}},
                                     {"compat": {"omnicad": ">=0.4", "sdk": "2", "extra": 1}},
                                     {"extra": 1}])
def test_manifiesto_invalido(tmp_path, cambios):
    ruta = _paquete(tmp_path, **cambios)
    with pytest.raises(ValueError):
        inspeccionar(ruta, id_valido)


_ELF = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)      # ELF de 64 bits, x86-64


@pytest.mark.parametrize("ruta, motor, valido", [
    ("engines/motor", _ELF, True),
    ("engines/motor", b"MZ" + bytes(62), False),                          # un EXE de Windows
    ("engines/motor", _ELF[:18] + b"\xb7\x00" + _ELF[20:], False),        # ELF de ARM64
    ("engines/motor", _ELF[:4] + b"\x01" + _ELF[5:], False),              # ELF de 32 bits
    ("engines/motor.exe", _ELF, False),                                   # en Linux el motor no lleva .exe
])
def test_motor_de_linux_es_elf_x64(tmp_path, ruta, motor, valido):
    paquete = _paquete(tmp_path, {ruta: motor}, platform="linux-x64", engines={"motor": ruta})
    if valido:
        assert inspeccionar(paquete, id_valido, plataforma="linux-x64")["platform"] == "linux-x64"
    else:
        with pytest.raises(ValueError):
            inspeccionar(paquete, id_valido, plataforma="linux-x64")
    with pytest.raises(ValueError):                                       # en Windows no se instala
        inspeccionar(paquete, id_valido, plataforma="win-amd64")


def test_plataforma_no_soportada(tmp_path):
    with pytest.raises(ValueError, match="Plataforma no soportada"):
        inspeccionar(_paquete(tmp_path), id_valido, plataforma="mac-arm64")


def test_manifiesto_completo_y_limites_recortados(tmp_path):
    datos = inspeccionar(_completo(tmp_path), id_valido)
    assert nativos.limites_efectivos(datos["tasks"]["escalar"]) == {
        "seconds": nativos.LIMITES_MAXIMOS["seconds"], "memory_mb": 256,
        "disk_mb": nativos.LIMITES_MAXIMOS["disk_mb"]}


def _con_tarea(**cambios):
    return {"tasks": {"escalar": {**_TAREA, **cambios}}}


@pytest.mark.parametrize("cambios", [
    _con_tarea(extra=1), _con_tarea(engine="otro"), _con_tarea(engine=["motor"]),
    _con_tarea(command=["{nada}"]), _con_tarea(command="motor {entrada}"), _con_tarea(command=["a{entrada}"]),
    _con_tarea(input="obj"), _con_tarea(input="step"), _con_tarea(output=None, command=["{salida}"]),
    _con_tarea(args={"factor": {"type": "str", "label": "x", "default": "y"}}),
    _con_tarea(args={"factor": {"type": "float", "label": "x", "default": 50, "max": 10}}),
    _con_tarea(args={"factor": {"type": "int", "label": "x", "default": 1, "extra": 2}}),
    _con_tarea(args={"factor": {"type": "choice", "label": "x", "default": "c", "options": ["a", "b"]}}),
    _con_tarea(args={"entrada": {"type": "bool", "label": "x", "default": True}}),
    _con_tarea(limits={"seconds": 0}), _con_tarea(limits={"cpu": 5}),
    {"permissions": ["motores", "aplicar_resultados"]},          # STL sin «mallas»
    {"resources": ["resources/falta.txt"]},
    {"config": {"ruta": "C:/Windows"}}, {"config": {"ruta": "../afuera"}}, {"config": {"lista": [1]}},
    {"licenses": [{**_LICENCIA, "notice": "LICENSES/otra.txt"}]}, {"licenses": [{**_LICENCIA, "spdx": "MIT;rm"}]},
    {"licenses": [{**_LICENCIA, "extra": 1}]},
])
def test_manifiesto_completo_invalido(tmp_path, cambios):
    with pytest.raises(ValueError):
        inspeccionar(_completo(tmp_path, **cambios), id_valido)


def test_salida_sin_aplicar_resultados_es_valida(tmp_path):
    """Sin «aplicar_resultados» el resultado se ve o se exporta, pero no se aplica (sdk_tareas_nativas)."""
    manifiesto = inspeccionar(_completo(tmp_path, permissions=["motores", "mallas"]), id_valido)
    assert "aplicar_resultados" not in manifiesto["permissions"]


def test_relacion_de_expansion(tmp_path):
    from zipfile import ZIP_DEFLATED
    ruta = _paquete(tmp_path, {**_EXE, "resources/ceros.bin": bytes(8 * 1024**2)}, compresion=ZIP_DEFLATED)
    with pytest.raises(ValueError, match="expansión"):
        inspeccionar(ruta, id_valido)
    assert inspeccionar(ruta, id_valido, tope_expansion=100_000)["id"] == "motor"
    chico = _paquete(tmp_path, {**_EXE, "config.json": bytes(4096)}, compresion=ZIP_DEFLATED)
    assert inspeccionar(chico, id_valido)["id"] == "motor"
