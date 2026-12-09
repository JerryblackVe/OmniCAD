"""P-276: informe estricto, inventario real y ejecutor sustituido."""
import hashlib
import json
import os
import shutil
import threading
from types import SimpleNamespace

import pytest

from omnicad import sdk_diagnostico_nativo as diag
from omnicad import sdk_paquetes_nativos as paquetes


def _informe(ok=True):
    return {"ok": ok, "checks": [{"name": "calculo", "ok": ok, "message": "2+2=4"}]}


def _tarea(motor="motor"):
    return {"engine": motor, "title": "Prueba", "inputs": {},
            "outputs": {"report": {"format": "json", "label": "Informe"}},
            "command": ["autoprueba", "{report}"], "limits": dict(paquetes.LIMITES_AUTOPRUEBA)}


@pytest.mark.parametrize("caso", ["extra", "sin_checks", "entero", "duplicado", "multilinea", "incoherente", "nan"])
def test_informe_invalido(caso):
    r = _informe()
    if caso == "extra":
        r["otro"] = 1
    elif caso == "sin_checks":
        r["checks"] = []
    elif caso == "entero":
        r["checks"][0]["ok"] = 1
    elif caso == "duplicado":
        r["checks"] *= 2
    elif caso == "multilinea":
        r["checks"][0]["message"] = "a\nb"
    elif caso == "incoherente":
        r["ok"] = False
    else:
        r["checks"][0]["message"] = float("nan")
    with pytest.raises(ValueError):
        diag.validar_informe(json.dumps(r).encode())


def test_informe_exacto():
    for ok in (True, False):
        assert diag.validar_informe(json.dumps(_informe(ok)).encode()) == _informe(ok)
    with pytest.raises(ValueError):
        diag.validar_informe(b'{"ok":true,"ok":false}')
    with pytest.raises(ValueError, match="grande"):
        diag.validar_informe(b" " * (diag.TOPE_INFORME + 1))


@pytest.mark.parametrize("caso", ["motor", "tarea", "entrada", "args", "salida", "apply", "opcional", "limite", "marcador"])
def test_contrato_autoprueba(caso):
    motores = {"motor": "engines/motor", "otro": "engines/otro"}
    tarea = _tarea()
    pruebas = {"motor": "prueba"}
    if caso == "motor":
        pruebas = {"fantasma": "prueba"}
    elif caso == "tarea":
        pruebas = {"otro": "prueba"}
    elif caso == "entrada":
        tarea["inputs"] = {"a": {"format": "stl", "label": "A"}}
    elif caso == "args":
        tarea["args"] = {"a": {"type": "bool", "label": "A", "default": True}}
    elif caso == "salida":
        tarea["outputs"]["report"]["format"] = "csv"
    elif caso == "apply":
        tarea["outputs"]["report"]["apply"] = "parameters"
    elif caso == "opcional":
        tarea["outputs"]["report"]["required"] = False
    elif caso == "limite":
        tarea["limits"]["seconds"] = 11
    else:
        tarea["command"] = ["autoprueba"]
    with pytest.raises(ValueError):
        paquetes._autopruebas(pruebas, motores, {"prueba": tarea})


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    raiz = tmp_path / "extraido"
    raiz.mkdir()
    ruta = raiz / "motor"
    ruta.write_bytes(b"motor")
    tarea = _tarea()
    registro = {"sha256": "a" * 64, "manifest": {"engines": {"motor": "motor"}, "platform": "linux-x64",
        "files": {"motor": hashlib.sha256(b"motor").hexdigest()}, "tasks": {"prueba": tarea},
        "self_tests": {"motor": "prueba"}}, "files": {"motor": [5, ruta.stat().st_mtime_ns]}}
    estado = SimpleNamespace(registro=registro, ruta=ruta, autorizado=True, disponible=True, llamadas=[],
                             contenido=json.dumps(_informe()).encode(), final="terminado", accion=None)
    monkeypatch.setattr(diag.gestor, "instalados", lambda: {"p": estado.registro})
    monkeypatch.setattr(diag.gestor, "extraccion", lambda _: raiz, raising=False)
    monkeypatch.setattr(diag.gestor, "concedido", lambda _: estado.autorizado)
    monkeypatch.setattr(diag.gestor, "disponible", lambda: estado.disponible)
    monkeypatch.setattr(paquetes, "plataforma_actual", lambda: "linux-x64")

    def iniciar(nombre, tarea_id, **kw):
        assert nombre == "p" and tarea_id == "prueba" and kw["sha_esperado"] == estado.registro["sha256"]
        estado.llamadas.append(kw)
        carpeta = tmp_path / "trabajo"
        (carpeta / "salida").mkdir(parents=True)
        informe = carpeta / "salida/report.json"
        if estado.contenido is not None:
            informe.write_bytes(estado.contenido)
        if estado.accion:
            estado.accion(informe)
        return SimpleNamespace(carpeta=carpeta, estado=estado.final, salida_motor="x" * 3000, codigo=None, mensaje="",
                               esperar=lambda _: estado.final, descartar=lambda: shutil.rmtree(carpeta))

    monkeypatch.setattr(diag.ejecutor, "iniciar_tarea", iniciar)
    return estado


def test_exito_y_sin_temporales(entorno, tmp_path):
    r = diag.diagnosticar("p")
    assert r["integrity"] and r["motors"][0]["state"] == "passed"
    assert r["motors"][0]["checks"] == _informe()["checks"]
    assert len(r["motors"][0]["engine_output"]) == 2000
    assert len(entorno.llamadas) == 1 and not (tmp_path / "trabajo").exists()


@pytest.mark.parametrize("caso,estado", [("estatico", "not_run"), ("permiso", "not_granted"),
     ("plataforma", "unavailable"), ("sin_prueba", "not_declared"), ("cambiado", "failed"), ("extra", "failed"),
    ("borrado", "failed"), ("cancelado", "canceled")])
def test_no_lanza(entorno, caso, estado):
    cancelar = threading.Event()
    if caso == "permiso":
        entorno.autorizado = False
    elif caso == "plataforma":
        entorno.disponible = False
    elif caso == "sin_prueba":
        entorno.registro["manifest"]["self_tests"] = {}
    elif caso == "cambiado":
        fecha = entorno.ruta.stat()
        entorno.ruta.write_bytes(b"falso")
        os.utime(entorno.ruta, ns=(fecha.st_atime_ns, fecha.st_mtime_ns))
    elif caso == "borrado":
        entorno.ruta.unlink()
    elif caso == "extra":
        entorno.ruta.with_name("no-declarado").write_bytes(b"extra")
    elif caso == "cancelado":
        cancelar.set()
    r = diag.diagnosticar("p", ejecutar=caso != "estatico", cancelacion=cancelar)
    assert r["motors"][0]["state"] == estado and not entorno.llamadas


@pytest.mark.parametrize("contenido,final", [
    pytest.param(None, "terminado", id="ausente"),
    pytest.param(b"mal", "terminado", id="json-invalido"),
    pytest.param(json.dumps(_informe(False)).encode(), "terminado", id="check-falso"),
    pytest.param(b" " * 65537, "terminado", id="demasiado-grande"),
    pytest.param(None, "fallido", id="salida-no-cero"),
    pytest.param(None, "tiempo", id="tiempo"),
])
def test_fallo_y_limpieza(entorno, tmp_path, contenido, final):
    entorno.contenido, entorno.final = contenido, final
    assert diag.diagnosticar("p")["motors"][0]["state"] == "failed"
    assert not (tmp_path / "trabajo").exists()


def test_cambio_de_version(entorno):
    entorno.accion = lambda _: entorno.registro.update(sha256="b" * 64)
    r = diag.diagnosticar("p")
    assert r["motors"][0]["state"] == "changed" and not r["integrity"]


@pytest.mark.parametrize("enlace", ["duro", "simbolico"])
def test_informe_enlace(entorno, tmp_path, enlace):
    externo = tmp_path / "externo.json"
    externo.write_bytes(json.dumps(_informe()).encode())

    def sustituir(ruta):
        ruta.unlink()
        try:
            if enlace == "duro":
                os.link(externo, ruta)
            else:
                ruta.symlink_to(externo)
        except OSError:
            pytest.skip("Sistema sin soporte para este enlace")

    entorno.accion = sustituir
    assert diag.diagnosticar("p")["motors"][0]["state"] == "failed"
    assert externo.exists() and not (tmp_path / "trabajo").exists()


def test_cancelar_impide_siguiente(entorno, tmp_path):
    cancelar = threading.Event()
    m = entorno.registro["manifest"]
    m["engines"]["otro"] = "motor"
    m["tasks"]["prueba_otro"] = _tarea("otro")
    m["self_tests"]["otro"] = "prueba_otro"
    entorno.accion = lambda _: cancelar.set()
    r = diag.diagnosticar("p", cancelacion=cancelar)
    assert [m["state"] for m in r["motors"]] == ["canceled", "canceled"]
    assert len(entorno.llamadas) == 1 and not (tmp_path / "trabajo").exists()


def test_error_arranque(entorno, monkeypatch):
    def falla(*args, **kwargs):
        raise OSError("Control no disponible")

    monkeypatch.setattr(diag.ejecutor, "iniciar_tarea", falla)
    assert diag.diagnosticar("p")["motors"][0]["state"] == "failed"


def test_log_no_inyecta_controles():
    r = diag._fila("motor", "failed", "Falló", salida="\x1b[31mtexto\r\n\x00")
    assert r["engine_output"] == "[31mtexto\n"


def test_informa_dispositivo(entorno, monkeypatch):
    """P-284: la fila del diagnóstico informa el dispositivo elegido y su aviso."""
    from omnicad import sdk_gpu_nativa as gpu

    original = diag.ejecutor.iniciar_tarea

    def con_dispositivo(*args, **kwargs):
        ejecucion = original(*args, **kwargs)
        ejecucion.dispositivo, ejecucion.aviso_dispositivo = "cpu", gpu.AVISO_CPU
        return ejecucion

    monkeypatch.setattr(diag.ejecutor, "iniciar_tarea", con_dispositivo)
    fila = diag.diagnosticar("p")["motors"][0]
    assert fila["device"] == "cpu" and fila["device_message"] == gpu.AVISO_CPU
    assert "\n" not in fila["device_message"]
