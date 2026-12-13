"""P-276: autoprueba real del ejecutable y la biblioteca del ejemplo Rust."""
import importlib.util
import threading
import time
from pathlib import Path

import pytest

from omnicad import api, sdk
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad.cli import main
from test_sdk_ejecutor_nativo import NATIVO, WIN

_EJEMPLO = Path(__file__).resolve().parents[2] / "clon" / "tests" / "plugins_prueba" / "motor_nativo"


@NATIVO
def test_autoprueba_rust(tmp_path, monkeypatch):
    if not (_EJEMPLO / "target/release" / ("motor.exe" if WIN else "motor")).is_file():
        pytest.skip("Falta compilar el ejemplo Rust")
    carpeta = tmp_path / "datos"
    for modulo in (sdk, gestor, ejecutor):
        monkeypatch.setattr(modulo, "carpeta_datos", lambda: carpeta)
    monkeypatch.setattr(gestor.paquetes, "plataforma_actual", lambda: "win-amd64" if WIN else "linux-x64")
    spec = importlib.util.spec_from_file_location("empaquetar", _EJEMPLO / "empaquetar.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    gestor.instalar(modulo.empaquetar(tmp_path / "motor.omplugin", formato=5))
    sesion = api.Sesion()
    args = {"plugin": "motor_nativo", "engine": "motor"}
    r = api.llamar(sesion, "diagnose_native_plugin", args)
    assert r["ok"] and r["result"]["motors"][0]["state"] == "not_granted"
    gestor.conceder("motor_nativo")
    antes = sesion.doc.a_dict()
    r = api.llamar(sesion, "diagnose_native_plugin", args)
    assert r["ok"], r
    motor = r["result"]["motors"][0]
    assert motor["state"] == "passed" and motor["checks"] == [
        {"name": "biblioteca", "ok": True, "message": "Versión 1"},
        {"name": "calculo", "ok": True, "message": "Punto [2,4,6]"}]
    assert sesion.doc.a_dict() == antes and gestor.concedido("motor_nativo")
    assert not list(ejecutor.carpeta_trabajos().iterdir())
    assert main(["plugin-diagnose", "motor_nativo", "--engine", "motor", "--json"]) == 0
    if not WIN:
        with monkeypatch.context() as sin_systemd:
            buscar = ejecutor.aislamiento._ruta_sistema

            def falta(n):
                if n == "/usr/bin/systemd-run":
                    raise OSError("systemd ausente")
                return buscar(n)

            sin_systemd.setattr(ejecutor.aislamiento, "_ruta_sistema", falta)
            ejecutor.aislamiento._estado.cache_clear()
            r = api.llamar(sesion, "diagnose_native_plugin", args)["result"]
            assert not r["available"] and r["motors"][0]["state"] == "unavailable"
            assert r["motors"][0]["message"] == gestor.motivo_no_disponible()
            assert not list(ejecutor.carpeta_trabajos().iterdir())
        ejecutor.aislamiento._estado.cache_clear()


@NATIVO
@pytest.mark.parametrize("caso,estado,mensaje", [
    ("tiempo", "failed", "Pasó su tope de tiempo"),
    ("cancelar", "canceled", "Diagnóstico cancelado"),
    ("salida", "failed", "El motor salió con código 77"),
    ("disco", "failed", "Pasó su tope de disco"),
])
def test_diagnostico_motor_python_real(tmp_path, monkeypatch, caso, estado, mensaje):
    """El trabajo real termina y se limpia por tope, cancelación o código de error."""
    import hashlib
    from omnicad import sdk_diagnostico_nativo as diag
    from test_sdk_ejecutor_nativo import PY, _entorno

    raiz = tmp_path / "extraido"
    raiz.mkdir()
    archivo = raiz / "motor"
    archivo.write_bytes(b"motor")
    tarea = {"engine": "motor", "title": "Prueba", "inputs": {},
             "outputs": {"report": {"format": "json", "label": "Informe"}},
             "command": ["autoprueba", "{report}"],
             "limits": {"seconds": 10 if caso == "cancelar" else 1, "memory_mb": 256, "disk_mb": 16}}
    registro = {"sha256": "a" * 64, "manifest": {"engines": {"motor": "motor"},
                "platform": "win-amd64" if WIN else "linux-x64",
                "files": {"motor": hashlib.sha256(b"motor").hexdigest()}, "tasks": {"prueba": tarea},
                "self_tests": {"motor": "prueba"}}, "files": {"motor": [5, archivo.stat().st_mtime_ns]}}
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": registro})
    monkeypatch.setattr(gestor, "concedido", lambda _: True)
    monkeypatch.setattr(gestor, "extraccion", lambda _: raiz)
    monkeypatch.setattr(gestor, "disponible", lambda: True)  # Se sustituye el lanzamiento; solo se prueban sus límites.
    monkeypatch.setattr(gestor.paquetes, "plataforma_actual", lambda: registro["manifest"]["platform"])
    carpeta = tmp_path / "trabajo"
    cancelar = threading.Event()
    procesos = []

    def iniciar(*args, **kwargs):
        carpeta.mkdir()
        codigo = {"salida": "raise SystemExit(77)",
                  "disco": "from pathlib import Path; Path('exceso').write_bytes(bytes(17 * 2**20))"
                  }.get(caso, "import time; time.sleep(60)")
        proceso = ejecutor.Ejecucion([PY, "-c", codigo], carpeta, _entorno(carpeta),
                                     {**tarea["limits"], "cpu_seconds": 10})
        procesos.append(proceso)
        if caso == "cancelar":
            assert proceso._proceso.poll() is None
            cancelar.set()
        return proceso

    monkeypatch.setattr(ejecutor, "iniciar_tarea", iniciar)
    inicio = time.monotonic()
    r = diag.diagnosticar("motor", cancelacion=cancelar)
    assert r["motors"][0]["state"] == estado and r["motors"][0]["message"] == mensaje
    assert procesos[0]._proceso.poll() is not None
    assert time.monotonic() - inicio < 8
    assert not carpeta.exists() and gestor.concedido("motor")
