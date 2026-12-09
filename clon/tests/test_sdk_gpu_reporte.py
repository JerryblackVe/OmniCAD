"""P-284: MCP y CLI informan el dispositivo elegido; la tarea GPU se anuncia, sin lanzar motores."""
import argparse
from threading import Event
from types import SimpleNamespace

from omnicad import sdk_gpu_nativa as gpu
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_tareas_nativas as tareas
from omnicad.api import herramientas_plugins as api
from omnicad.cli import cmd_plugin as cli

TAREA_GPU = {"engine": "motor", "title": "Calcular", "inputs": {}, "outputs": {},
             "gpu": "cuda", "command": ["calcular", "{device}"]}
TAREA_CPU = {"engine": "motor", "title": "Sumar", "inputs": {}, "outputs": {}, "command": ["sumar"]}


def _manifiesto(monkeypatch):
    monkeypatch.setattr(api.sdk_gestor_nativo, "instalados", lambda: {"motor": {"manifest": {
        "id": "motor", "version": "1.0.0", "permissions": ["gpu"],
        "engines": {"motor": "engines/motor.exe"},
        "tasks": {"calcular": TAREA_GPU, "sumar": TAREA_CPU}}}})
    monkeypatch.setattr(api.sdk_gestor_nativo, "concedido", lambda _: True)
    monkeypatch.setattr(api.sdk_gestor_nativo, "disponible", lambda: True)


def test_lista_de_tareas_muestra_gpu(monkeypatch):
    _manifiesto(monkeypatch)
    filas = {f["task"]: f for f in api.list_plugin_tasks(None)["tasks"]}
    assert filas["calcular"]["gpu"] == "cuda"
    assert "gpu" not in filas["sumar"]


def test_resumen_del_plugin_muestra_gpu(monkeypatch):
    monkeypatch.setattr(gestor, "concedido", lambda _: True)
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    registro = {"sha256": "a" * 64, "manifest": {
        "id": "motor", "version": "1.0.0", "permissions": ["gpu"],
        "engines": {"motor": "engines/motor.exe"},
        "tasks": {"calcular": TAREA_GPU, "sumar": TAREA_CPU}}}
    tareas = {t["id"]: t for t in gestor.resumen(registro)["tasks"]}
    assert tareas["calcular"]["gpu"] == "cuda" and "gpu" not in tareas["sumar"]


def _cli(monkeypatch, resultado, extra):
    parser = argparse.ArgumentParser()
    comun = argparse.ArgumentParser(add_help=False)
    comun.add_argument("--json", action="store_true")
    cli.registrar(parser.add_subparsers(), comun)
    ns = parser.parse_args(["plugin-task", "motor", "calcular", *extra])
    lineas = []
    monkeypatch.setattr(cli.util, "abrir_sesion", lambda _: (None, None, [], None))
    monkeypatch.setattr(cli.util, "api", lambda: SimpleNamespace(llamar=lambda *a: resultado))
    monkeypatch.setattr(cli.util, "mostrar", lambda *a, **k: None)
    monkeypatch.setattr(cli.util, "decir", lambda texto="", error=False: lineas.append(texto))
    return cli.correr_tarea(ns), lineas


def test_cli_avisa_cpu_en_un_renglon(monkeypatch):
    """Criterio 4: sin GPU, el aviso sale en un solo renglón de stderr (no con --json)."""
    listo = {"ok": True, "result": {"job": "j", "state": "listo", "has_result": False,
                                    "device": "cpu", "device_message": gpu.AVISO_CPU}}
    codigo, lineas = _cli(monkeypatch, listo, [])
    assert codigo == 0
    assert lineas == [gpu.AVISO_CPU]
    assert "\n" not in gpu.AVISO_CPU


def test_cli_json_no_escribe_el_aviso(monkeypatch):
    listo = {"ok": True, "result": {"job": "j", "state": "listo", "has_result": False,
                                    "device": "cpu", "device_message": gpu.AVISO_CPU}}
    _, lineas = _cli(monkeypatch, listo, ["--json"])
    assert gpu.AVISO_CPU not in lineas


def test_trabajo_datos_informa_dispositivo(tmp_path):
    """Criterio 4: `start_plugin_task` y `get_plugin_task` devuelven device y device_message."""
    liberar = Event()

    class Ejecucion:
        progreso, mensaje, salida_motor = 0.0, "", ""
        dispositivo, aviso_dispositivo = "cuda", gpu.AVISO_GPU
        carpeta = tmp_path / "trabajos" / "abcdef012345"

        def esperar(self, timeout=None):
            liberar.wait(timeout)
            return "corriendo"

        def cancelar(self):
            pass

    trabajo = tareas.Trabajo("motor", "calcular", {"title": "Cálculo", "inputs": {}, "outputs": {}}, Ejecucion())
    try:
        datos = trabajo.datos()
        assert datos["device"] == "cuda" and datos["device_message"] == gpu.AVISO_GPU
    finally:
        liberar.set()
        trabajo.esperar(5)


def test_resultado_informa_dispositivo(tmp_path, monkeypatch):
    """Criterio 4: `get_plugin_task_result` agrega el dispositivo del trabajo listo."""
    ruta = tmp_path / "informe.json"
    ruta.write_bytes(b'{"largo":20}')
    salidas = {"informe": {"format": "json", "label": "Informe",
                           "resultado": tareas.leer_resultado(ruta, "json")}}
    ejecucion = SimpleNamespace(dispositivo="cpu", aviso_dispositivo=gpu.AVISO_CPU)
    trabajo = SimpleNamespace(id="j", titulo="Datos", estado="listo", resultados=salidas,
                              tarea={"inputs": {}, "outputs": {"informe": {"format": "json"}}},
                              ejecucion=ejecucion)
    monkeypatch.setattr(api.tareas, "trabajo", lambda _: trabajo)
    datos = api.get_plugin_task_result(None, "j")
    assert datos["device"] == "cpu" and datos["device_message"] == gpu.AVISO_CPU
