"""P-284: contrato y detección de GPU sin necesitar una placa real."""
import subprocess
from types import SimpleNamespace

import pytest

from omnicad import sdk_gpu_nativa as gpu


@pytest.mark.parametrize("modo,codigo,esperado", [
    (b"Default\n", 0, True), (b"Prohibited\nExclusive_Process\n", 0, True),
    (b"Prohibited\nExclusive Process\nExclusive Thread\n", 0, True),
    (b"Prohibited\n", 0, False), (b"", 0, False), (b"N/A\n", 0, False),
    (b"Default\n", 1, False),
])
def test_deteccion(monkeypatch, tmp_path, modo, codigo, esperado):
    ruta = tmp_path / "nvidia-smi"
    ruta.touch()
    monkeypatch.setattr(gpu, "_rutas", lambda: (ruta,))

    def consulta(argv, **opciones):
        assert argv == [str(ruta), "--query-gpu=compute_mode", "--format=csv,noheader,nounits"]
        assert opciones["shell"] is False and opciones["timeout"] == 2
        assert opciones["cwd"] == ruta.parent and "LD_PRELOAD" not in opciones["env"]
        return SimpleNamespace(stdout=modo, returncode=codigo)

    monkeypatch.setattr(gpu.subprocess, "run", consulta)
    assert gpu.cuda_disponible() is esperado


def test_salida_enorme_invalida(monkeypatch, tmp_path):
    """Una respuesta enorme y mal formada vuelve a CPU, sin excepción ni trazas."""
    ruta = tmp_path / "nvidia-smi"
    ruta.touch()
    monkeypatch.setattr(gpu, "_rutas", lambda: (ruta,))
    monkeypatch.setattr(gpu.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout=b"x" * (2 * 1024**2), returncode=0))
    assert gpu.elegir_dispositivo({"gpu": "cuda"}) == ("cpu", gpu.AVISO_CPU)


@pytest.mark.parametrize("error", [OSError("sin controlador"), subprocess.TimeoutExpired("nvidia-smi", 2)])
def test_error_de_deteccion(monkeypatch, tmp_path, error):
    ruta = tmp_path / "nvidia-smi"
    ruta.touch()
    monkeypatch.setattr(gpu, "_rutas", lambda: (ruta,))

    def fallar(*args, **kwargs):
        raise error

    monkeypatch.setattr(gpu.subprocess, "run", fallar)
    assert gpu.elegir_dispositivo({"gpu": "cuda"}) == ("cpu", "Sin GPU CUDA: usando CPU.")


def test_sin_herramienta(monkeypatch):
    monkeypatch.setattr(gpu, "_rutas", lambda: ())
    assert gpu.elegir_dispositivo({"gpu": "cuda"}) == ("cpu", gpu.AVISO_CPU)


def test_tarea_anterior_no_detecta(monkeypatch):
    def fallar():
        pytest.fail("No debe detectar GPU")

    monkeypatch.setattr(gpu, "cuda_disponible", fallar)
    assert gpu.elegir_dispositivo({}) == (None, "")
    assert gpu.datos_dispositivo(object()) == {}


@pytest.mark.parametrize("detectada,dispositivo,aviso", [(True, "cuda", gpu.AVISO_GPU), (False, "cpu", gpu.AVISO_CPU)])
def test_eleccion_y_resultado(monkeypatch, detectada, dispositivo, aviso):
    monkeypatch.setattr(gpu, "cuda_disponible", lambda: detectada)
    elegido, mensaje = gpu.elegir_dispositivo({"gpu": "cuda"})
    assert (elegido, mensaje) == (dispositivo, aviso)
    assert "\n" not in mensaje
    assert gpu.datos_dispositivo(SimpleNamespace(dispositivo=elegido, aviso_dispositivo=mensaje)) == {
        "device": dispositivo, "device_message": aviso}


@pytest.mark.parametrize("formato,permisos,backend,comando,marcadores", [
    (6, ["gpu"], "cuda", ["{device}"], set()),
    (7, [], "cuda", ["{device}"], set()),
    (7, ["gpu"], "otro", ["{device}"], set()),
    (7, ["gpu"], "cuda", ["cpu"], set()),
    (7, ["gpu"], "cuda", ["{device}"], {"device"}),
])
def test_recurso_invalido(formato, permisos, backend, comando, marcadores):
    with pytest.raises(ValueError):
        gpu.validar_recurso({"gpu": backend, "command": comando}, permisos, formato, marcadores)


def test_recurso_valido():
    marcadores = {"entrada", "salida"}
    gpu.validar_recurso({"gpu": "cuda", "command": ["{device}"]}, ["gpu"], 7, marcadores)
    assert marcadores == {"entrada", "salida", "device"}
