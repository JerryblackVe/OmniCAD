"""P-271: prueba real del motor Rust instalado; no se saltea si el backend falla."""
import importlib.util
import sys
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad import sdk_aislamiento_nativo as aislamiento
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_tareas_nativas as tareas
from test_sdk_ejecutor_nativo import NATIVO

_EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "motor_nativo"


@pytest.mark.skipif(sys.platform != "win32", reason="Control de AppContainer en Windows")
def test_windows_corre_con_appcontainer_lpac():
    """P-290: Windows prueba de verdad el AppContainer de privilegios reducidos y no avisa de falta de aislamiento."""
    aislamiento._estado.cache_clear()
    estado = aislamiento.estado_aislamiento()
    assert estado["available"] is True and estado["backend"] == "appcontainer"
    assert estado["reason"] is None and estado["notice"] is None


@NATIVO
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="AppContainer pendiente")
def test_ejemplo_rust_aislamiento(tmp_path, monkeypatch):
    if not (_EJEMPLO / "target/release/motor").is_file():
        pytest.skip("Falta compilar el ejemplo Rust")
    carpeta = tmp_path / "datos"
    for modulo in (sdk, gestor, ejecutor):
        monkeypatch.setattr(modulo, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(gestor.paquetes, "plataforma_actual", lambda: "linux-x64")
    monkeypatch.setattr(tareas, "_TRABAJOS", {})
    spec = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    gestor.instalar(modulo.empaquetar(tmp_path / "motor.omplugin", formato=4))
    gestor.conceder("motor_nativo")
    assert aislamiento.estado_aislamiento()["available"]
    sesion = api.Sesion()
    r = api.llamar(sesion, "start_plugin_task", {"plugin": "motor_nativo", "task": "aislamiento"})
    assert r["ok"], r
    t = tareas.trabajo(r["result"]["job"])
    assert t.esperar(30) == "listo", t.mensaje
    informe = tareas.resultado_listo(t, "informe").leer()
    assert informe == {"ok": True, "archivo_bloqueado": True, "ipv4_bloqueado": True,
                       "ipv6_bloqueado": True, "unix_bloqueado": True,
                       "paquete_leible": True, "paquete_no_escribible": True}
    assert not list(ejecutor.carpeta_trabajos().iterdir())
