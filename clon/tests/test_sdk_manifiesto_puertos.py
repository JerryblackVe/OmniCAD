"""P-273: paquetes de ambos formatos, sin instalar ni ejecutar motores."""
import importlib.util
import threading
from pathlib import Path

import pytest
from _omplugin import escribir, id_valido, manifiesto

from omnicad import sdk_paquetes_nativos as paquetes
from omnicad import sdk_puertos_nativos as puertos

_EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "motor_nativo"


@pytest.mark.parametrize("formato", [1, 2, 3, 4, 5])
@pytest.mark.parametrize("linux", [False, True])
def test_manifiesto_ejemplo(tmp_path, formato, linux):
    especificacion = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    elf = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)
    archivos = {n: elf if n == "engines/motor" else b"x" for n in modulo.archivos(linux=linux)}
    datos = modulo.manifiesto(archivos, linux=linux, formato=formato)
    ruta = escribir(tmp_path / "motor.omplugin", archivos, datos)
    leido = paquetes.inspeccionar(ruta, id_valido, plataforma=datos["platform"])
    assert leido == datos
    if formato == 1:
        tarea = leido["tasks"]["escalar"]
        assert tarea["command"] == ["{entrada}", "{salida}", "{escala}"]
        argv, _ = puertos.preparar_archivos(tmp_path, tarea, paquetes.EXTENSIONES,
                                           {"entrada": lambda p: p.write_bytes(b"stl")}, {"escala": "2.0"})
        assert argv == [str(tmp_path / "entrada.stl"), str(tmp_path / "salida.stl"), "2.0"]
    else:
        tarea = leido["tasks"]["unir_mallas"]
        assert set(tarea["inputs"]) == {"a", "b"} and set(tarea["outputs"]) == {"union", "solo_a"}
        if formato >= 3:
            assert leido["tasks"]["estadisticas"]["inputs"]["tabla"]["source"] == "file"
            assert leido["tasks"]["escalar_parametros"]["outputs"]["nuevos"]["apply"] == "parameters"
            assert {"datos", "parametros"} <= set(leido["permissions"])
            assert leido["tasks"]["aislamiento"]["command"] == ["aislamiento", "{informe}"]
        if formato >= 4:
            assert leido["tasks"]["campo_altura"]["outputs"]["campo_xml"]["format"] == "vtu"
            assert leido["tasks"]["espiral"]["outputs"]["trayectoria"]["format"] == "gcode"
        if formato == 5:
            assert leido["self_tests"] == {"motor": "autoprueba"}
            assert leido["tasks"]["autoprueba"]["limits"] == paquetes.LIMITES_AUTOPRUEBA


@pytest.mark.parametrize("formato", [3, 4])
def test_paquete_3mf_segun_version(tmp_path, formato):
    archivos = {"engines/motor.exe": b"no se ejecuta"}
    tarea = {"engine": "motor", "title": "Malla", "inputs": {"a": {"format": "3mf", "label": "A"}},
             "outputs": {}, "command": ["{a}"]}
    datos = manifiesto(archivos, format=formato, permissions=["motores", "mallas"], tasks={"malla": tarea})
    ruta = escribir(tmp_path / "motor.omplugin", archivos, datos)
    if formato == 3:
        with pytest.raises(ValueError, match="Formato de puerto desconocido"):
            paquetes.inspeccionar(ruta, id_valido, plataforma="win-amd64")
    else:
        assert paquetes.inspeccionar(ruta, id_valido, plataforma="win-amd64") == datos


@pytest.mark.parametrize("caso", ["marcador", "mezcla", "permiso", "repetido", "argumento", "nueve_salidas"])
def test_manifiesto_v2_rechaza(tmp_path, caso):
    archivos = {"engines/motor.exe": b"no se ejecuta"}
    tarea = {"engine": "motor", "title": "Unir", "inputs": {"a": {"format": "stl", "label": "A"}},
             "outputs": {"b": {"format": "stl", "label": "B"}}, "command": ["{a}", "{b}"]}
    permisos = ["motores", "mallas"]
    if caso == "marcador":
        tarea["command"].append("{fantasma}")
    elif caso == "mezcla":
        tarea["input"] = "stl"
    elif caso == "permiso":
        permisos.remove("mallas")
    elif caso == "repetido":
        tarea["outputs"]["a"] = tarea["outputs"]["b"]
    elif caso == "argumento":
        tarea["args"] = {"a": {"type": "bool", "label": "A", "default": False}}
    else:
        tarea["outputs"] = {f"p{i}": tarea["outputs"]["b"] for i in range(9)}
    datos = manifiesto(archivos, format=2, permissions=permisos, tasks={"unir": tarea})
    ruta = escribir(tmp_path / "motor.omplugin", archivos, datos)
    with pytest.raises(ValueError):
        paquetes.inspeccionar(ruta, id_valido, plataforma="win-amd64")


def test_cancelar_despues_de_dos_copias(tmp_path):
    tarea = {"inputs": {n: {"format": "stl", "label": n} for n in ("a", "b")},
             "outputs": {"union": {"format": "stl", "label": "Unión"}}, "command": ["{a}", "{b}", "{union}"]}
    cancelacion = threading.Event()

    def copiar_b(ruta):
        ruta.write_bytes(b"b")
        cancelacion.set()

    with pytest.raises(InterruptedError, match="Tarea cancelada"):
        puertos.preparar_archivos(tmp_path, tarea, paquetes.EXTENSIONES,
                                  {"a": lambda p: p.write_bytes(b"a"), "b": copiar_b}, {}, cancelacion)
    assert (tmp_path / "entrada/a.stl").read_bytes() == b"a"
    assert (tmp_path / "entrada/b.stl").read_bytes() == b"b"
    assert not (tmp_path / "salida").exists()


@pytest.mark.parametrize("formato", [4, 5])
def test_paquete_autoprueba_segun_version(tmp_path, formato):
    archivos = {"engines/motor.exe": b"no se ejecuta"}
    tarea = {"engine": "motor", "title": "Prueba", "inputs": {},
             "outputs": {"report": {"format": "json", "label": "Informe"}},
             "command": ["autoprueba", "{report}"], "limits": paquetes.LIMITES_AUTOPRUEBA}
    datos = manifiesto(archivos, format=formato, permissions=["motores", "datos"],
                       tasks={"prueba": tarea}, self_tests={"motor": "prueba"})
    ruta = escribir(tmp_path / "motor.omplugin", archivos, datos)
    if formato == 4:
        with pytest.raises(ValueError, match="formato 5"):
            paquetes.inspeccionar(ruta, id_valido, plataforma="win-amd64")
    else:
        assert paquetes.inspeccionar(ruta, id_valido, plataforma="win-amd64") == datos
