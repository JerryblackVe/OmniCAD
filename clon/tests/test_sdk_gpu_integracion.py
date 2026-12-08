"""P-284: integración con el manifiesto firmado y el ejecutor real (sin GPU física)."""
from contextlib import nullcontext
from threading import Event
from types import SimpleNamespace

import pytest
from _omplugin import id_valido, manifiesto

from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_firmas_nativas as firmas
from omnicad import sdk_gpu_nativa as gpu
from omnicad import sdk_paquetes_nativos as paquetes


def _tarea():
    return {"engine": "motor", "title": "Cálculo", "inputs": {}, "outputs": {},
            "gpu": "cuda", "command": ["calcular", "{device}"]}


def test_manifiesto_firmado_y_permiso():
    ec = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ec")
    archivos = {"engines/motor.exe": b"motor"}
    datos = manifiesto(archivos, format=7, tasks={"calcular": _tarea()}, permissions=["motores", "gpu"])
    clave = ec.generate_private_key(ec.SECP256R1())
    firmado = firmas.firmar(datos, "Prueba", clave)
    assert firmado["format"] == 7
    assert firmas.estado_firma(firmado)["state"] == "valid"
    assert paquetes._validar_manifiesto(firmado, set(archivos), id_valido, "win-amd64") == datos["files"]
    alterado = {**firmado, "permissions": ["motores"]}
    with pytest.raises(ValueError, match="Firma"):
        paquetes._validar_manifiesto(alterado, set(archivos), id_valido, "win-amd64")
    sin_permiso = firmas.firmar({**datos, "permissions": ["motores"]}, "Prueba", clave)
    with pytest.raises(ValueError, match="GPU"):
        paquetes._validar_manifiesto(sin_permiso, set(archivos), id_valido, "win-amd64")
    antiguo = firmas.firmar({**datos, "format": 6}, "Prueba", clave)
    with pytest.raises(ValueError, match="Permisos"):
        paquetes._validar_manifiesto(antiguo, set(archivos), id_valido, "win-amd64")


@pytest.fixture
def lanzamiento(monkeypatch, tmp_path):
    tarea = _tarea()
    registro = {"sha256": "a", "manifest": {"format": 7, "tasks": {"calcular": tarea},
                "engines": {"motor": "engines/motor.exe"}, "permissions": ["gpu", "motores"]}}
    monkeypatch.setattr(ejecutor.gestor, "disponible", lambda: True)
    monkeypatch.setattr(ejecutor.gestor, "instalados", lambda: {"motor": registro})
    monkeypatch.setattr(ejecutor.gestor, "concedido", lambda nombre: True)
    monkeypatch.setattr(ejecutor.gestor, "extraccion", lambda nombre: tmp_path)
    monkeypatch.setattr(ejecutor.gestor, "config", lambda nombre: {})
    monkeypatch.setattr(ejecutor.gestor, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: tmp_path / "trabajos")
    monkeypatch.setattr(ejecutor.almacen, "_exclusion", lambda carpeta: nullcontext())
    argv = []

    def proceso(argumentos, carpeta, entorno, limites, **kwargs):
        argv.append(argumentos)
        return SimpleNamespace(carpeta=carpeta, cancelar=lambda: None)

    monkeypatch.setattr(ejecutor, "Ejecucion", proceso)
    return registro, argv


@pytest.mark.parametrize("disponible,dispositivo", [(False, "cpu"), (True, "cuda")])
def test_ejecutor_sustituye_dispositivo(monkeypatch, lanzamiento, disponible, dispositivo):
    _, argv = lanzamiento
    monkeypatch.setattr(gpu, "cuda_disponible", lambda: disponible)
    ejecucion = ejecutor.iniciar_tarea("motor", "calcular", entradas={})
    assert len(argv) == 1 and argv[0][1:] == ["calcular", dispositivo]
    assert gpu.datos_dispositivo(ejecucion)["device"] == dispositivo


def test_ejecutor_no_detecta_sin_autorizacion(monkeypatch, lanzamiento):
    _, argv = lanzamiento
    monkeypatch.setattr(ejecutor.gestor, "concedido", lambda nombre: False)
    monkeypatch.setattr(firmas, "exigir_firma", lambda manifiesto: None)
    monkeypatch.setattr(gpu, "cuda_disponible", lambda: pytest.fail("Detectó sin autorización"))
    with pytest.raises(PermissionError):
        ejecutor.iniciar_tarea("motor", "calcular", entradas={})
    assert not argv


def test_ejecutor_cancelado_durante_deteccion(monkeypatch, lanzamiento):
    _, argv = lanzamiento
    cancelar = Event()

    def detectar():
        cancelar.set()
        return False

    monkeypatch.setattr(gpu, "cuda_disponible", detectar)
    with pytest.raises(InterruptedError):
        ejecutor.iniciar_tarea("motor", "calcular", entradas={}, cancelacion=cancelar)
    assert not argv


def test_ejecutor_cambio_identidad_durante_deteccion(monkeypatch, lanzamiento):
    registro, argv = lanzamiento

    def detectar():
        registro["sha256"] = "b"
        return False

    monkeypatch.setattr(gpu, "cuda_disponible", detectar)
    with pytest.raises(PermissionError, match="Cambió"):
        ejecutor.iniciar_tarea("motor", "calcular", entradas={})
    assert not argv
