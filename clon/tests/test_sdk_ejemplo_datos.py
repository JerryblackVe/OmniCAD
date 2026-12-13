"""P-274: ejemplo Rust instalado, API, CLI y deshacer (Windows/Linux con motor real)."""
import csv
import importlib.util
import json
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_tareas_nativas as tareas
from omnicad.cli import main
from test_sdk_ejecutor_nativo import NATIVO, WIN

_EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "motor_nativo"


@pytest.fixture
def motor_datos(tmp_path, monkeypatch):
    if not (_EJEMPLO / "target/release" / ("motor.exe" if WIN else "motor")).is_file():
        pytest.skip("Falta compilar el ejemplo Rust")
    carpeta = tmp_path / "datos"
    for modulo in (sdk, gestor, ejecutor):
        monkeypatch.setattr(modulo, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(tareas, "_TRABAJOS", {})
    monkeypatch.setattr(gestor.paquetes, "plataforma_actual", lambda: "win-amd64" if WIN else "linux-x64")
    spec = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    gestor.instalar(modulo.empaquetar(tmp_path / "motor.omplugin", formato=3))
    gestor.conceder("motor_nativo")


def _llamar(sesion, herramienta, argumentos):
    r = api.llamar(sesion, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


def _correr(sesion, tarea, entradas, args=None):
    r = _llamar(sesion, "start_plugin_task", {"plugin": "motor_nativo", "task": tarea,
                                           "inputs": entradas, "args": args})
    t = tareas.trabajo(r["job"])
    assert t.esperar(60) == "listo", t.mensaje
    return t.id


@NATIVO
def test_estadisticas_api_y_cli(tmp_path, motor_datos):
    ruta = tmp_path / "medición.csv"
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(["a", "b", "c"])
        escritor.writerows((i, i * 2, 7) for i in range(1000))
    sesion = api.Sesion()
    job = _correr(sesion, "estadisticas", {"tabla": {"file": str(ruta)}})
    r = _llamar(sesion, "read_plugin_task_output", {"job": job, "output": "resumen"})["value"]
    assert r["rows"] == 1000
    for col, esperado in zip(r["columns"], [(0, 999, 499.5), (0, 1998, 999), (7, 7, 7)], strict=True):
        assert [col[k] for k in ("min", "max", "mean")] == pytest.approx(esperado, abs=1e-9)
    salida = tmp_path / "normalizada.csv"
    _llamar(sesion, "get_plugin_task_result", {"job": job, "output": "normalizada", "export_path": str(salida)})
    with salida.open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.reader(archivo))
    assert filas[0] == ["a", "b", "c"] and len(filas) == 1001
    for i, fila in enumerate(filas[1:]):
        assert [float(v) for v in fila] == pytest.approx([i / 999, i / 999, 0], abs=1e-9)
    resumen = tmp_path / "r.json"
    assert main(["plugin-task", "motor_nativo", "estadisticas", "--input", f"tabla=@{ruta}",
                 "--export", f"resumen={resumen}"]) == 0
    assert json.loads(resumen.read_text(encoding="utf-8")) == r


@NATIVO
def test_escalar_parametros_api_deshacer(motor_datos):
    sesion = api.Sesion()
    _llamar(sesion, "create_parameter", {"name": "largo", "expression": "10 mm", "unit": "mm"})
    job = _correr(sesion, "escalar_parametros", {"caso": {"parameters": True}}, {"factor": 2})
    r = _llamar(sesion, "get_plugin_task_result", {"job": job, "apply": True, "outputs": ["nuevos"]})
    assert r["parameters"] == {"nuevos": ["largo"]}
    assert tareas.instantanea_parametros(sesion.doc)["largo"]["value"] == 20
    _llamar(sesion, "undo", {})
    assert tareas.instantanea_parametros(sesion.doc)["largo"]["value"] == 10
