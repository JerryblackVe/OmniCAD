"""P-281: integrar cola con preparación real, historial y revalidación de autorización."""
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
    trabajo = tmp_path / "trabajos"
    monkeypatch.setattr(ejecutor, "carpeta_trabajos", lambda: trabajo)
    monkeypatch.setattr(gestor, "carpeta", lambda: tmp_path / "plugins")
    monkeypatch.setattr(gestor, "extraccion", lambda _: tmp_path)
    monkeypatch.setattr(gestor, "disponible", lambda: True)
    monkeypatch.setattr(gestor, "concedido", lambda _: estado["concedido"])
    monkeypatch.setattr(gestor, "config", lambda _: dict(estado["config"]))
    monkeypatch.setattr(gestor, "instalados", lambda: {"motor": {"sha256": estado["sha"], "manifest": {
        "format": 3, "engines": {"motor": "motor.exe"}, "tasks": {"datos": TAREA},
        "permissions": ["motores", "datos"]}}})
    monkeypatch.setattr(tareas, "_TRABAJOS", {})

    def ejecutar(argv, carpeta, entorno_motor, limites, **opciones):
        estado["entradas"].append((carpeta / "entrada/tabla.csv").read_bytes())
        (carpeta / "salida/informe.json").write_bytes(b'{"media":5}')
        motor = Motor()
        estado["motores"].append(motor)
        return motor

    monkeypatch.setattr(ejecutor, "Ejecucion", ejecutar)
    return estado, archivo, trabajo


def _iniciar(archivo, **opciones):
    return tareas.iniciar("motor", "datos", entradas={"tabla": {"file": str(archivo)}}, **opciones)


def _hasta(condicion):
    fin = time.monotonic() + 5
    while not condicion():
        assert time.monotonic() < fin
        time.sleep(0.02)


@pytest.mark.parametrize("cambio", ["permiso", "sha", "config", "entrada", "cancelar"])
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
