"""P-277: validador ZIP, instalación, API y ejecución controlada."""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from _omplugin import escribir, id_valido, manifiesto

from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_firmas_nativas as firmas
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_paquetes_nativos as paquetes

EJEMPLO = Path(__file__).resolve().parents[2] / "clon/tests/plugins_prueba/python_externo"


def _pe():
    b = bytearray(128)
    b[:2] = b"MZ"
    struct.pack_into("<I", b, 60, 64)
    b[64:68] = b"PE\0\0"
    struct.pack_into("<H", b, 68, 0x8664)
    struct.pack_into("<H", b, 88, 0x20B)
    return bytes(b)


def _paquete(tmp_path, plataforma, caso=None):
    windows = plataforma == "win-amd64"
    runtime = "engines/python"
    exe = runtime + ("/python.exe" if windows else "/bin/python3")
    script = "engines/app/calculo.py"
    elf = b"\x7fELF\x02\x01" + b"\x00" * 12 + b"\x3e\x00"
    archivos = {exe: _pe() if windows else elf, script: b"raise Exception('no ejecutar al instalar')",
                "licenses/python.txt": b"PSF"}
    if windows:
        archivos.update({runtime + "/python313.dll": _pe(), runtime + "/python313.zip": b"zip",
                         runtime + "/python313._pth": b"python313.zip\n.\n"})
    else:
        archivos.update({runtime + "/lib/python3.13/os.py": b"os",
                         runtime + "/lib/python3.13/encodings/__init__.py": b"encodings"})
    py = {"motor": {"version": "3.13.5", "runtime": runtime, "script": script}}
    prueba = {"engine": "motor", "title": "Prueba", "inputs": {},
              "outputs": {"report": {"format": "json", "label": "Informe"}},
              "command": ["{report}"], "limits": dict(paquetes.LIMITES_AUTOPRUEBA)}
    cambios = {"format": 8, "platform": plataforma, "permissions": ["motores", "datos"],
               "engines": {"motor": exe}, "python_engines": py, "tasks": {"prueba": prueba},
               "self_tests": {"motor": "prueba"},
               "licenses": [{"component": "Python", "spdx": "PSF-2.0", "notice": "licenses/python.txt"}]}
    if caso == "pth":
        archivos[runtime + "/python313._pth"] = b"C:/Python\n.\n"
    elif caso == "pe":
        archivos[exe] = b"MZ"
    elif caso == "script":
        del archivos[script]
    elif caso == "antiguo":
        cambios["format"] = 5
    elif caso == "clave":
        py["motor"]["interpreter"] = "/usr/bin/python3"
    datos = manifiesto(archivos, **cambios)
    if datos["format"] >= 6 and caso != "sin_firma":  # desde el formato 6 el publicador firma el manifiesto
        from cryptography.hazmat.primitives.asymmetric import ec
        datos = firmas.firmar(datos, "Publicador de prueba", ec.generate_private_key(ec.SECP256R1()))
    return escribir(tmp_path / "python.omplugin", archivos, datos)


@pytest.mark.parametrize("plataforma", ["win-amd64", "linux-x64"])
def test_inspeccion_estatica(tmp_path, plataforma):
    ruta = _paquete(tmp_path, plataforma)
    m = paquetes.inspeccionar(ruta, id_valido, plataforma=plataforma)
    assert m["format"] == 8 and m["python_engines"]["motor"]["version"] == "3.13.5"


@pytest.mark.parametrize("caso", ["pth", "pe", "script", "antiguo", "clave", "sin_firma"])
def test_paquete_invalido(tmp_path, caso):
    ruta = _paquete(tmp_path, "win-amd64", caso)
    with pytest.raises(ValueError):
        paquetes.inspeccionar(ruta, id_valido, plataforma="win-amd64")


def test_api_y_cli_estaticos(tmp_path, monkeypatch, capsys):
    from omnicad import api, sdk
    from omnicad.cli import main
    from omnicad.sdk_diagnostico_nativo import diagnosticar

    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: tmp_path / "datos")
    plataforma = paquetes.plataforma_actual()
    ruta = _paquete(tmp_path, plataforma)
    # El sondeo de aislamiento del SO no es un motor del paquete. No arrancarlo
    # en esta prueba estática tampoco: se comprueba en test_ejemplo_real.
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor.aislamiento, "estado_aislamiento", lambda: {"available": True, "notice": None})
    monkeypatch.setattr(ejecutor, "Ejecucion", lambda *_a, **_k: pytest.fail("No ejecutar"))
    gestor.instalar(ruta)
    assert not gestor.concedido("motor")
    sesion = api.Sesion()
    r = api.llamar(sesion, "get_plugin_python_runtimes", {"plugin": "motor"})
    assert r["ok"] and not r["result"]["executed"] and not r["result"]["granted"]
    assert r["result"]["python_engines"]["motor"]["version"] == "3.13.5"
    assert main(["plugin-python", "motor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == r["result"]
    informe = diagnosticar("motor", ejecutar=False)
    assert informe["integrity"] and informe["motors"][0]["state"] == "not_run"
    assert informe["motors"][0]["python"]["version"] == "3.13.5"


def test_ejemplo_real(tmp_path, monkeypatch):
    """El verificador proporciona el runtime de distribución, no un venv."""
    runtime = os.environ.get("OMNICAD_PYTHON_RUNTIME")
    licencia = os.environ.get("OMNICAD_PYTHON_LICENSE")
    version = os.environ.get("OMNICAD_PYTHON_VERSION")
    if not all((runtime, licencia, version)):
        pytest.skip("Falta runtime Python relocatable de prueba y su licencia/versión")
    if sys.platform == "linux":      # conftest finge win-amd64
        monkeypatch.setattr(paquetes, "plataforma_actual", lambda: "linux-x64")
    if not gestor.disponible():
        pytest.skip("Sin controles nativos disponibles")
    from omnicad import sdk
    from omnicad.sdk_diagnostico_nativo import diagnosticar

    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    clave = tmp_path / "clave.pem"
    clave.write_bytes(ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    paquete = tmp_path / "ejemplo.omplugin"
    subprocess.run([sys.executable, str(EJEMPLO / "empaquetar.py"), runtime, licencia, str(paquete),
                    "--platform", paquetes.plataforma_actual(), "--version", version,
                    "--clave", str(clave), "--publicador", "Publicador de prueba"], check=True, timeout=120)
    gestor.instalar(paquete)
    with pytest.raises(PermissionError):
        ejecutor.iniciar_tarea("python_externo", "cuadrado", {"numero": 7})
    gestor.conceder("python_externo")
    assert diagnosticar("python_externo")["motors"][0]["state"] == "passed"
    e = ejecutor.iniciar_tarea("python_externo", "cuadrado", {"numero": 7})
    try:
        assert e.esperar(30) == "terminado", e.salida_motor
        valor = json.loads((e.carpeta / "salida/resultado.json").read_text(encoding="utf-8"))
        assert valor == {"cuadrado": 49, "python": version}
    finally:
        if e.estado == "corriendo":
            e.cancelar()
            e.esperar()
        e.descartar()


def test_tarjetas_python(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from omnicad import api, sdk
    from omnicad.ui.dialogo_plugins import DialogoAutorizarNativo
    from omnicad.ui.dialogo_tarea_nativa import DialogoTareaNativa

    monkeypatch.setattr(sdk, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "carpeta_datos", lambda: tmp_path / "datos")
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor.aislamiento, "estado_aislamiento", lambda: {"available": True, "notice": None})
    gestor.instalar(_paquete(tmp_path, paquetes.plataforma_actual()))
    app = QApplication.instance() or QApplication([])
    autorizar = DialogoAutorizarNativo("motor")
    correr = DialogoTareaNativa("motor", api.Sesion().doc)
    try:
        assert "Python incluido 3.13.5" in autorizar.tareas.text()
        assert correr.python_incluido.text() == "Python incluido 3.13.5 · fuera de OmniCAD"
        assert not gestor.concedido("motor")
    finally:
        autorizar.close()
        correr.close()
        autorizar.deleteLater()
        correr.deleteLater()
        app.processEvents()
