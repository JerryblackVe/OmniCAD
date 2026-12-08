"""P-273: publicación conjunta de resultados. Motor y lector sustituidos, sin geometría real."""
import shutil
import threading

import pytest

from omnicad import sdk_tareas_nativas as tareas


class _Ejecucion:
    progreso = 1.0
    mensaje = ""
    salida_motor = ""

    def __init__(self, carpeta):
        self.carpeta = carpeta
        self.cancelado = False

    def esperar(self):
        return "terminado"

    def descartar(self):
        shutil.rmtree(self.carpeta)

    def cancelar(self):
        self.cancelado = True


def _trabajo(tmp_path, monkeypatch, *, falta=False, opcional=False, lector=None):
    carpeta = tmp_path / "trabajo"
    (carpeta / "salida").mkdir(parents=True)
    (carpeta / "salida/union.stl").write_bytes(b"abc")
    if not falta:
        (carpeta / "salida/solo_a.stl").write_bytes(b"a")
    declaracion = {"title": "Unir", "inputs": {}, "outputs": {
        "union": {"format": "stl", "label": "Unión"},
        "solo_a": {"format": "stl", "label": "Copia", "required": not opcional}}}
    monkeypatch.setattr(tareas, "leer_resultado", lector or (lambda ruta, formato: ruta.read_bytes()))
    return tareas.Trabajo("motor", "unir", declaracion, _Ejecucion(carpeta))


def test_publica_dos_salidas(tmp_path, monkeypatch):
    t = _trabajo(tmp_path, monkeypatch)
    assert t.esperar(5) == "listo"
    assert t.datos()["has_result"]
    assert tareas.resultados_listos(t)["union"]["bytes"] == 3
    assert tareas.resultado_listo(t, "union") == b"abc"
    assert tareas.resultado_listo(t, "solo_a") == b"a"
    with pytest.raises(ValueError, match="Elegí un puerto"):
        tareas.resultado_listo(t)
    assert not t.ejecucion.carpeta.exists()


def test_falta_obligatoria_no_publica_parcial(tmp_path, monkeypatch):
    t = _trabajo(tmp_path, monkeypatch, falta=True)
    assert t.esperar(5) == "fallido"
    assert t.mensaje == "La tarea no devolvió «Copia»"
    assert not t.resultados and not t.datos()["has_result"]
    assert not t.ejecucion.carpeta.exists()


def test_falta_opcional_publica_restantes(tmp_path, monkeypatch):
    t = _trabajo(tmp_path, monkeypatch, falta=True, opcional=True)
    assert t.esperar(5) == "listo"
    assert tareas.resultado_listo(t) == t.resultado == b"abc"
    with pytest.raises(ValueError, match="desconocido"):
        tareas.resultado_listo(t, "solo_a")
    assert not t.ejecucion.carpeta.exists()


def test_cancelar_durante_revision(tmp_path, monkeypatch):
    leyendo, seguir = threading.Event(), threading.Event()

    def leer(ruta, formato):
        leyendo.set()
        assert seguir.wait(5)
        return ruta.read_bytes()

    t = _trabajo(tmp_path, monkeypatch, lector=leer)
    try:
        assert leyendo.wait(5)
        t.cancelar()
    finally:
        seguir.set()
    assert t.esperar(5) == "cancelado"
    assert t.ejecucion.cancelado and not t.resultados
    assert not t.ejecucion.carpeta.exists()


def test_compatibilidad_una_salida(tmp_path, monkeypatch):
    carpeta = tmp_path / "trabajo"
    carpeta.mkdir()
    (carpeta / "salida.stl").write_bytes(b"malla")
    monkeypatch.setattr(tareas, "leer_resultado", lambda ruta, formato: ruta.read_bytes())
    t = tareas.Trabajo("motor", "copiar", {"title": "Copiar", "input": "stl", "output": "stl"},
                       _Ejecucion(carpeta))
    assert t.esperar(5) == "listo"
    assert tareas.resultado_listo(t) == t.resultado == b"malla"
    assert tareas.resultados_listos(t)["salida"]["bytes"] == 5
    assert not carpeta.exists()
