"""P-275: ejemplo Rust instalado y ejecutado con los límites reales."""
import importlib.util
import math
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad import sdk_datos_nativos as datos
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_tareas_nativas as tareas
from omnicad.cli import main
from test_sdk_ejecutor_nativo import NATIVO, WIN

_EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "motor_nativo"


@pytest.fixture
def motor_ciencia(tmp_path, monkeypatch):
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
    gestor.instalar(modulo.empaquetar(tmp_path / "motor.omplugin", formato=4))
    gestor.conceder("motor_nativo")


def _llamar(sesion, herramienta, argumentos):
    r = api.llamar(sesion, herramienta, argumentos)
    assert r["ok"], r
    return r["result"]


@NATIVO
def test_espiral_cli(tmp_path, motor_ciencia):
    ruta = tmp_path / "t.gcode"
    assert main(["plugin-task", "motor_nativo", "espiral", "radio=20", "altura=10", "capa=0.2",
                 "--export", f"trayectoria={ruta}"]) == 0
    r = datos.leer_datos(ruta, "gcode").resumen
    assert r["layers"] == 50 and r["units"] == "mm" and r["arcs"] == 0 and r["moves"] == 3650
    assert r["bbox"][0] == pytest.approx([-20, -20, .2], abs=1e-6)
    assert r["bbox"][1] == pytest.approx([20, 20, 10], abs=1e-6)
    assert r["extrude_mm"] == pytest.approx(3600 * .05 * 40 * math.sin(math.pi / 72), abs=1e-9, rel=0)


@NATIVO
def test_campo_altura_api(motor_ciencia):
    sesion = api.Sesion()
    _llamar(sesion, "create_box", {"length": 10, "width": 10, "height": 10})
    cuerpo = next(iter(sesion.doc.estado_final.cuerpos.values()))
    r = _llamar(sesion, "start_plugin_task", {"plugin": "motor_nativo", "task": "campo_altura",
                                             "inputs": {"pieza": [cuerpo.id]}})
    t = tareas.trabajo(r["job"])
    assert t.esperar(60) == "listo", t.mensaje
    for puerto in ("campo", "campo_xml"):
        resultado = tareas.resultado_listo(t, puerto)
        assert resultado.resumen["points"] == 36 and resultado.resumen["cells"] == 12
        assert resultado.rejilla().campos["altura"].valores.min() == 0
        assert resultado.rejilla().campos["altura"].valores.max() == 10
        assert resultado.rejilla().campos["area"].valores.sum() == pytest.approx(600, abs=1e-9, rel=0)
        pagina = _llamar(sesion, "read_plugin_task_output", {"job": t.id, "output": puerto,
                         "field": "altura", "offset": 30, "limit": 100})
        assert len(pagina["rows"]) == 6 and pagina["association"] == "point"
