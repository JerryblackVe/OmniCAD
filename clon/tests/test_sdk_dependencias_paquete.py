"""P-278: integración con ZIP, almacén, diagnóstico, controles, MCP, CLI y Qt."""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZIP_STORED

import pytest
from _omplugin import escribir, id_valido, manifiesto

from omnicad import sdk_almacen_nativo as almacen
from omnicad import sdk_firmas_nativas as firmas
from omnicad import sdk_paquetes_nativos as paquetes
from omnicad import sdk_zip_nativo as zip_nativo


def _elf(tipo=3):
    b = bytearray(64)
    b[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<HH", b, 16, tipo, 0x3e)
    return bytes(b)


def _pe():
    b = bytearray(128)
    b[:2] = b"MZ"
    struct.pack_into("<I", b, 60, 64)
    b[64:68] = b"PE\0\0"
    struct.pack_into("<H", b, 68, 0x8664)
    struct.pack_into("<H", b, 88, 0x20b)
    return bytes(b)


def _paquete(ruta, plataforma="linux-x64", *, formato=9, biblioteca_invalida=False, version="1.0.0"):
    windows = plataforma == "win-amd64"
    exe = "engines/motor.exe" if windows else "engines/motor"
    lib = "libraries/ciencia/ciencia.dll" if windows else "libraries/ciencia/libciencia.so.1"
    archivos = {exe: _pe() if windows else _elf(2),
                lib: b"mal" if biblioteca_invalida else (_pe() if windows else _elf()),
                "licenses/ciencia.txt": b"MIT", "resources/relleno": b"x" * 256}
    tarea = {"engine": "motor", "title": "Prueba", "inputs": {},
             "outputs": {"report": {"format": "json", "label": "Informe"}},
             "command": ["{report}"], "limits": dict(paquetes.LIMITES_AUTOPRUEBA)}
    cambios = {"format": formato, "platform": plataforma, "permissions": ["motores", "datos"],
               "engines": {"motor": exe}, "tasks": {"prueba": tarea}, "self_tests": {"motor": "prueba"},
               "licenses": [{"component": "Ciencia", "spdx": "MIT", "notice": "licenses/ciencia.txt"}]}
    if formato == 9:
        cambios["dependencies"] = {"motor": {"libraries": ["libraries/ciencia"], "python_paths": [],
                                             "components": ["Ciencia"]}}
    datos = manifiesto(archivos, version=version, **cambios)
    if formato >= 6:  # desde el formato 6 el publicador firma el manifiesto
        from cryptography.hazmat.primitives.asymmetric import ec
        datos = firmas.firmar(datos, "Publicador de prueba", ec.generate_private_key(ec.SECP256R1()))
    return escribir(ruta, archivos, datos, ZIP_STORED)


@pytest.mark.parametrize("plataforma", ["win-amd64", "linux-x64"])
def test_formato9_nativo(tmp_path, plataforma):
    ruta = _paquete(tmp_path / "ciencia.omplugin", plataforma)
    m = paquetes.inspeccionar(ruta, id_valido, plataforma=plataforma)
    assert m["format"] == 9 and "python_engines" not in m
    assert m["dependencies"]["motor"]["components"] == ["Ciencia"]
    malo = _paquete(tmp_path / "malo.omplugin", plataforma, biblioteca_invalida=True)
    with pytest.raises(ValueError, match="PE x64|ELF compartido"):
        paquetes.inspeccionar(malo, id_valido, plataforma=plataforma)


def test_zip64_solo_formato9(tmp_path, monkeypatch):
    import zipfile

    viejo = _paquete(tmp_path / "viejo.omplugin", formato=5)
    assert paquetes.inspeccionar(viejo, id_valido, plataforma="linux-x64")["format"] == 5
    monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 100)
    nuevo = _paquete(tmp_path / "nuevo.omplugin")
    viejo64 = _paquete(tmp_path / "viejo64.omplugin", formato=5)
    assert paquetes.inspeccionar(nuevo, id_valido, plataforma="linux-x64")["format"] == 9
    with pytest.raises(ValueError, match="ZIP"):
        paquetes.inspeccionar(viejo64, id_valido, plataforma="linux-x64")


def test_limites_por_formato(tmp_path, monkeypatch):
    viejo = _paquete(tmp_path / "viejo.omplugin", formato=5)
    nuevo = _paquete(tmp_path / "nuevo.omplugin")
    monkeypatch.setattr(paquetes, "TOPE_MIEMBROS", 4)
    assert paquetes.inspeccionar(nuevo, id_valido, plataforma="linux-x64")["format"] == 9
    with pytest.raises(ValueError, match="Contenido"):
        paquetes.inspeccionar(viejo, id_valido, plataforma="linux-x64")
    for kw in ({"tope_archivo": 10}, {"tope_miembros": 4}, {"tope_contenido": 20}):
        with pytest.raises(ValueError, match="grande"):
            paquetes.inspeccionar(nuevo, id_valido, plataforma="linux-x64", **kw)
    monkeypatch.setattr(zip_nativo, "TOPE_DIRECTORIO", 46)
    with pytest.raises(ValueError, match="Directorio"):
        paquetes.inspeccionar(nuevo, id_valido, plataforma="linux-x64")


def test_sin_espacio_no_reemplaza(tmp_path, monkeypatch):
    ruta = _paquete(tmp_path / "v1.omplugin")
    destino = tmp_path / "almacen"
    almacen.guardar(ruta, destino, id_valido, set, plataforma="linux-x64")
    previo = (destino / "motor.omplugin").read_bytes()
    nueva = _paquete(tmp_path / "v2.omplugin", version="2.0.0")
    monkeypatch.setattr(almacen.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    with pytest.raises(ValueError, match="Espacio insuficiente"):
        almacen.guardar(nueva, destino, id_valido, set, plataforma="linux-x64", actualizar="motor")
    assert (destino / "motor.omplugin").read_bytes() == previo
    assert sorted(p.name for p in destino.iterdir()) == [".cerrojo", "motor.omplugin"]


@pytest.mark.skipif(sys.platform != "linux", reason="Lanzador Linux")
def test_bibliotecas_despues_de_controles(monkeypatch):
    from omnicad import sdk_aislamiento_linux as lanzador

    secuencia = []
    entorno = {}
    monkeypatch.setattr(lanzador.os, "getuid", lambda: 0)
    monkeypatch.setattr(lanzador.os, "getpid", lambda: 1)
    monkeypatch.setattr(lanzador, "_raiz", lambda *_: secuencia.append("raiz"))
    monkeypatch.setattr(lanzador, "_sin_privilegios", lambda: secuencia.append("privilegios"))
    monkeypatch.setattr(lanzador, "_seccomp", lambda: secuencia.append("seccomp"))

    def ejecutar(exe, argv, env):
        secuencia.append("motor")
        entorno.update(env)
        assert exe == "/paquete/engines/motor" and argv == [exe, "arg"]

    monkeypatch.setattr(lanzador.os, "execve", ejecutar)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/ajeno")
    monkeypatch.setattr(lanzador.sys, "argv", ["lanzador", "/paquete", "/trabajo", "--bibliotecas",
                                           "/paquete/libraries/ciencia", "/paquete/engines/motor", "arg"])
    lanzador.main()
    assert secuencia == ["raiz", "privilegios", "seccomp", "motor"]
    assert entorno["LD_LIBRARY_PATH"] == "/paquete/libraries/ciencia"
    assert os.environ["LD_LIBRARY_PATH"] == "/ajeno"
    assert "LD_LIBRARY_PATH" not in lanzador.entorno_motor(["/paquete/engines/motor"])
    with pytest.raises(ValueError):
        lanzador.entorno_motor(["/paquete/engines/motor"], ["/paquete/libraries/../ajeno"])


@pytest.fixture
def instalado(tmp_path, monkeypatch):
    from omnicad import sdk
    from omnicad import sdk_ejecutor_nativo as ejecutor
    from omnicad import sdk_gestor_nativo as gestor

    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor.aislamiento, "estado_aislamiento", lambda: {"available": True, "notice": None})
    monkeypatch.setattr(ejecutor, "Ejecucion", lambda *_a, **_k: pytest.fail("No debe ejecutar"))
    ruta = _paquete(tmp_path / "ciencia.omplugin", paquetes.plataforma_actual())
    gestor.instalar(ruta)
    return gestor


def test_mcp_cli_y_diagnostico_estaticos(instalado, capsys):
    from omnicad import api
    from omnicad.cli import main
    from omnicad.sdk_diagnostico_nativo import diagnosticar

    sesion = api.Sesion()
    r = api.llamar(sesion, "get_plugin_dependencies", {"plugin": "motor"})
    assert r["ok"] and not r["result"]["executed"] and not r["result"]["granted"]
    dep = r["result"]["dependencies"]["motor"]
    assert dep["components"] == ["Ciencia"]
    assert main(["plugin-dependencies", "motor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == r["result"]
    tareas = api.llamar(sesion, "list_plugin_tasks", {"plugin": "motor"})["result"]["tasks"]
    assert tareas[0]["dependencies"] == dep
    info = diagnosticar("motor", ejecutar=False)
    assert info["integrity"] and info["motors"][0]["state"] == "not_run"
    assert info["motors"][0]["dependencies"] == dep


def test_tarjetas_dependencias(instalado):
    from PySide6.QtWidgets import QApplication

    from omnicad import api
    from omnicad.ui.dialogo_plugins import DialogoAutorizarNativo
    from omnicad.ui.dialogo_tarea_nativa import DialogoTareaNativa

    app = QApplication.instance() or QApplication([])
    a = DialogoAutorizarNativo("motor")
    t = DialogoTareaNativa("motor", api.Sesion().doc)
    try:
        assert "Dependencias: Ciencia" in a.tareas.text()
        assert "libraries/ciencia" in a.tareas.toolTip()
        assert t.dependencias_incluidas.text() == "Dependencias: Ciencia"
        assert t.dependencias_incluidas.toolTip() == "libraries/ciencia"
        assert not instalado.concedido("motor")
    finally:
        a.close()
        t.close()
        a.deleteLater()
        t.deleteLater()
        app.processEvents()


def test_ejemplo_numpy_real(tmp_path, monkeypatch):
    from omnicad import sdk
    from omnicad import sdk_ejecutor_nativo as ejecutor
    from omnicad import sdk_gestor_nativo as gestor
    from omnicad import sdk_puertos_nativos as puertos
    from omnicad.sdk_diagnostico_nativo import diagnosticar

    nombres = ("OMNICAD_PYTHON_RUNTIME", "OMNICAD_PYTHON_LICENSE", "OMNICAD_PYTHON_VERSION",
               "OMNICAD_NUMPY_DEPS", "OMNICAD_NUMPY_LICENSE")
    valores = [os.environ.get(n) for n in nombres]
    if not all(valores):
        pytest.skip("Falta runtime científico de distribución y licencias")
    if sys.platform == "linux":      # conftest finge win-amd64
        monkeypatch.setattr(paquetes, "plataforma_actual", lambda: "linux-x64")
    if not gestor.disponible():
        pytest.skip("Sin controles nativos disponibles")
    runtime, licencia, version, deps, licencia_numpy = valores
    bibliotecas = json.loads(os.environ.get("OMNICAD_NUMPY_LIBRARIES", "[]"))
    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    ejemplo = Path(__file__).resolve().parents[2] / "ejemplos/plugins/python_externo/empaquetar.py"
    ruta = tmp_path / "ciencia.omplugin"
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    clave = tmp_path / "clave.pem"
    clave.write_bytes(ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    argv = [sys.executable, str(ejemplo), runtime, licencia, str(ruta), "--platform", paquetes.plataforma_actual(),
            "--version", version, "--dependencias", deps, "--licencia-numpy", licencia_numpy,
            "--clave", str(clave), "--publicador", "Publicador de prueba"]
    for b in bibliotecas:
        argv.extend(["--biblioteca", b])
    subprocess.run(argv, check=True, timeout=120)
    gestor.instalar(ruta)
    with pytest.raises(PermissionError):
        ejecutor.iniciar_tarea("ciencia_externa", "suma")
    gestor.conceder("ciencia_externa")
    informe = diagnosticar("ciencia_externa")
    assert informe["motors"][0]["state"] == "passed", informe
    e = ejecutor.iniciar_tarea("ciencia_externa", "suma")
    try:
        assert e.esperar(30) == "terminado", e.salida_motor
        tarea = gestor.instalados()["ciencia_externa"]["manifest"]["tasks"]["suma"]
        _, rutas = puertos.rutas(e.carpeta, tarea, paquetes.EXTENSIONES)
        salida = json.loads(rutas["resultado"].read_text(encoding="utf-8"))
        assert salida["suma"] == 14 and salida["numpy"]
    finally:
        if e.estado == "corriendo":
            e.cancelar()
            e.esperar()
        e.descartar()


def test_ruta_con_mas():
    """El runtime reubicable de Linux y libstdc++ traen «+» en sus nombres."""
    assert paquetes._ruta_valida("libraries/libstdc++.so.6")
    assert not paquetes._ruta_valida("engines/a:b")
