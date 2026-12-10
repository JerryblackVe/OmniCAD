"""P-281: integrar cola con preparación real, historial y revalidación de autorización."""
import hashlib
import os
import threading
import time

import pytest
from test_sdk_cola_nativa import Motor

from omnicad import sdk_cola_nativa as cola
from omnicad import sdk_ejecutor_nativo as ejecutor
from omnicad import sdk_gestor_nativo as gestor
from omnicad import sdk_historial_nativo as historial
from omnicad import sdk_tareas_nativas as tareas

TAREA = {"engine": "motor", "title": "Datos",
         "inputs": {"tabla": {"format": "csv", "label": "Tabla", "source": "file"}},
         "outputs": {"informe": {"format": "json", "label": "Informe"}},
         "command": ["{tabla}", "{informe}"]}


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    estado = {"concedido": True, "sha": "a" * 64, "config": {}, "motores": [], "entradas": []}
    archivo = tmp_path / "datos.csv"
    archivo.write_bytes(b"a\n5\n")
    paquete = tmp_path / "paquete"
    motor = paquete / "engines/motor.exe"
    motor.parent.mkdir(parents=True)
    motor.write_bytes(b"motor")
    info = motor.stat()
    estado["ejecutable"] = motor
    trabajo = tmp_path / "trabajos"
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: trabajo)
    monkeypatch.setattr(gestor, "carpeta", lambda: tmp_path / "plugins")
    monkeypatch.setattr(gestor, "extraccion", lambda _: paquete)
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor, "concedido", lambda _: estado["concedido"])
    monkeypatch.setattr(gestor, "config", lambda _: dict(estado["config"]))
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"sha256": estado["sha"],
        "files": {"engines/motor.exe": [info.st_size, info.st_mtime_ns]}, "manifest": {
        "format": 3, "engines": {"motor": "engines/motor.exe"}, "tasks": {"datos": TAREA},
        "files": {"engines/motor.exe": hashlib.sha256(b"motor").hexdigest()},
        "permissions": ["motores", "datos"]}}})
    monkeypatch.setattr(tareas, "_TRABAJOS", {})

    def ejecutar(argv, carpeta, entorno_motor, limites, **opciones):
        estado["entradas"].append((carpeta / "entrada/tabla.csv").read_bytes())
        (carpeta / "salida/informe.json").write_bytes(b'{"media":5}')
        motor = Motor()
        estado["motores"].append(motor)
        return motor

    # Aquí se sustituye el límite del SO; el custodio real se prueba en test_sdk_custodia_nativa.
    # Sin el aislamiento real del sistema (en Linux lo tapa AppArmor; sus pruebas están en test_sdk_aislamiento_linux).
    monkeypatch.setattr(ejecutor.aislamiento, "usa_job_object", lambda: True)
    monkeypatch.setattr(ejecutor.custodia, "EjecucionCustodiada", lambda ruta, *a, **kw: ejecutar(*a, **kw))
    return estado, archivo, trabajo


def _iniciar(archivo, **opciones):
    return tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(archivo)}}, **opciones)


def _hasta(condicion):
    fin = time.monotonic() + 5
    while not condicion():
        assert time.monotonic() < fin
        time.sleep(0.02)


@pytest.mark.parametrize("cambio", ["permiso", "sha", "config", "entrada", "cancelar",
                                    "paquete", "copia", "config_copia"])
def test_cola_persistente_y_revalidacion(entorno, cambio):
    estado, archivo, base = entorno
    bloqueo = cola.Turno(cola.raiz(base), "123456abcdef", exclusivo=True)
    assert bloqueo.intentar()
    t = None
    try:
        t = _iniciar(archivo)
        assert t.datos()["state"] == "en_cola" and t.progreso is None
        guardado = historial.recuperar(historial.raiz(base) / t.id)
        assert guardado["state"] == "en_cola" and guardado["inputs_complete"]
        if cambio == "permiso":
            estado["concedido"] = False
        elif cambio == "sha":
            estado["sha"] = "b" * 64
        elif cambio == "config":
            estado["config"]["precision"] = 2
        elif cambio == "entrada":
            archivo.write_bytes(b"a\n9\n")
        elif cambio == "paquete":
            motor = estado["ejecutable"]
            info = motor.stat()
            motor.write_bytes(b"alter")
            os.utime(motor, ns=(info.st_atime_ns, info.st_mtime_ns))
        elif cambio == "copia":
            (base / t.id / "entrada/tabla.csv").write_bytes(b"a\n9\n")
        elif cambio == "config_copia":
            (base / t.id / "config.json").write_bytes(b"[]")
        else:
            t.cancelar()
            assert t.esperar(5) == "cancelado"
        bloqueo.cerrar()
        if cambio == "entrada":
            _hasta(lambda: bool(estado["motores"]))
            assert estado["entradas"] == [b"a\n5\n"]
            estado["motores"][0].terminar()
            assert t.esperar(5) == "listo"
            assert t.resultados["informe"]["resultado"].leer(0, 10)["media"] == 5
        elif cambio != "cancelar":
            assert t.esperar(5) == "fallido"
            assert not estado["motores"]
        else:
            assert not estado["motores"]
        carpeta = historial.raiz(base) / t.id
        registro = historial.recuperar(carpeta)
        assert registro["state"] == t.estado
        assert historial.verificar(carpeta, registro, 0)["tabla"].read_bytes() == b"a\n5\n"
    finally:
        bloqueo.cerrar()
        if t is not None and t.estado in tareas.ACTIVOS:
            t.cancelar()
            t.esperar(5)


def test_fallo_admision_guarda_estado(entorno, monkeypatch):
    estado, archivo, base = entorno
    bloqueo = cola.Turno(cola.raiz(base), "123456abcdef", exclusivo=True)
    assert bloqueo.intentar()
    monkeypatch.setattr(cola, "TOPE_ESPERA", 0)
    try:
        with pytest.raises(ValueError, match="Cola llena"):
            _iniciar(archivo)
        guardados = list(historial.raiz(base).iterdir())
        assert len(guardados) == 1 and not estado["motores"]
        r = historial.recuperar(guardados[0])
        assert r["state"] == "fallido" and "Cola llena" in r["message"]
        assert historial.verificar(guardados[0], r, 0)["tabla"].read_bytes() == b"a\n5\n"
        assert not list(base.iterdir())
    finally:
        bloqueo.cerrar()



def test_dispositivo_se_guarda_con_la_cola_ocupada(entorno, monkeypatch):
    """P-292: el dispositivo se escribe antes de que el hilo de la cola toque el registro (sin carrera)."""
    from omnicad import sdk_gpu_nativa as gpu

    estado, archivo, base = entorno
    monkeypatch.setitem(TAREA, "gpu", "cuda")      # el registro solo admite `device` en tareas con GPU
    monkeypatch.setitem(TAREA, "command", ["{tabla}", "{informe}", "{device}"])
    monkeypatch.setattr(ejecutor.gpu, "elegir_dispositivo", lambda tarea: ("cpu", gpu.AVISO_CPU))
    bloqueo = cola.Turno(cola.raiz(base), "123456abcdef", exclusivo=True)
    assert bloqueo.intentar()
    t = None
    try:
        t = _iniciar(archivo)
        guardado = historial.recuperar(historial.raiz(base) / t.id)
        assert guardado["state"] == "en_cola" and guardado["device"] == "cpu"
        bloqueo.cerrar()
        _hasta(lambda: bool(estado["motores"]))
        estado["motores"][0].terminar()
        assert t.esperar(5) == "listo"
        final = historial.recuperar(historial.raiz(base) / t.id)
        assert final["state"] == "listo" and (final["device"], final["device_message"]) == ("cpu", gpu.AVISO_CPU)
    finally:
        bloqueo.cerrar()
        if t is not None and t.estado in tareas.ACTIVOS:
            t.cancelar()
            t.esperar(5)


def test_seis_tareas_esperan_el_cerrojo_sin_fallar(entorno, monkeypatch):
    """B-1078: otra tarea verificando retiene el cerrojo de instalación más de 5 s; las seis terminan «listo»."""
    estado, archivo, _ = entorno
    monkeypatch.setattr(cola, "_en_ventana", lambda: False)     # como la CLI o un hilo de trabajo
    tomado = threading.Event()

    def retener():
        with cola._global(gestor.carpeta()):
            tomado.set()
            time.sleep(6)

    dueno = threading.Thread(target=retener)
    dueno.start()
    assert tomado.wait(5)
    trabajos = [_iniciar(archivo) for _ in range(6)]
    dueno.join()
    fin = time.monotonic() + 30
    while any(t.estado != "listo" for t in trabajos):
        assert not any(t.estado == "fallido" for t in trabajos), [t.mensaje for t in trabajos]
        assert time.monotonic() < fin, [t.estado for t in trabajos]
        for motor in list(estado["motores"]):
            motor.terminar()
        time.sleep(0.05)


def test_en_la_ventana_no_se_espera_el_tope_largo(tmp_path, monkeypatch):
    """B-1081: en el hilo de la ventana, un cerrojo retenido corta en el tope corto."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    otro = []
    hilo = threading.Thread(target=lambda: otro.append(cola._en_ventana()))
    hilo.start()
    hilo.join()
    assert app is not None and cola._en_ventana() and otro == [False]
    monkeypatch.setattr(cola, "ESPERA_VENTANA", 0.1)
    monkeypatch.setattr(cola, "_en_ventana", lambda: True)
    tomado, soltar = threading.Event(), threading.Event()

    def retener():
        with cola._global(tmp_path):
            tomado.set()
            soltar.wait(10)

    dueno = threading.Thread(target=retener)
    dueno.start()
    try:
        assert tomado.wait(5)
        t0 = time.monotonic()
        with pytest.raises(OSError, match="cola de motores"), cola._global(tmp_path):
            pass
        assert time.monotonic() - t0 < 2
    finally:
        soltar.set()
        dueno.join()
