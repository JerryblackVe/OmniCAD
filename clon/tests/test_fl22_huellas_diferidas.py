"""FL-22: el 1.er envío del trabajador no calcula huellas (no hay con qué compararlas: 1450 caras, ~120 ms del 1.er
Terminar); se completan después y el envío siguiente sigue reconociendo por contenido una forma igual en otro objeto.
Se simula el trabajador en este proceso, sobre un cuerpo ya modificado por un paso anterior (B-453)."""
import pytest

from omnicad import api
from omnicad.nucleo import aislado, intercambio, motor
from omnicad.timeline import calculo_aislado


@pytest.fixture
def trabajador(monkeypatch):
    for nombre, valor in (("EN_HIJO", True), ("formas_enviadas", {}), ("huellas_enviadas", {}),
                          ("huellas_pendientes", []), ("marca_enviada", None)):
        monkeypatch.setattr(aislado, nombre, valor)
    with motor.fijar_motor("opencascade"):
        yield


def test_fl22_primer_envio_sin_huellas_y_el_siguiente_reconoce_por_contenido(trabajador, monkeypatch):
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 10, "height": 5})["ok"]
    assert api.llamar(s, "shell", {"body": next(iter(s.doc.estado_final.cuerpos)), "faces": [">Z"], "thickness": 1})["ok"]
    formas = [c.forma for c in s.doc.estado_final.cuerpos.values()]
    contadas, original = [], intercambio.huella_visual
    monkeypatch.setattr(intercambio, "huella_visual", lambda f: contadas.append(1) or original(f))

    calculo_aislado._codificar({"formas": formas})
    assert contadas == [] and len(aislado.huellas_pendientes) == len(formas)

    copias = [intercambio.forma_de_texto(intercambio.brep_a_texto(f)) for f in formas]   # mismo contenido, otro objeto
    grafo = calculo_aislado._codificar({"formas": copias})
    assert grafo["brep"] == []                                  # nada viaja otra vez
    assert sum(n[0] == "vieja" for n in grafo["nodos"]) == len(formas)
    assert aislado.huellas_pendientes == []


def test_fl22_leer_los_trozos_suelta_el_gil_sin_esperar_un_tiempo_fijo(trabajador, monkeypatch):
    """B-888 suelta el GIL entre trozos; con 0,001 s cada uno, los 182 trozos de GRANDE sumaban 0,2 s (4 s con la PC cargada)."""
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 20, "width": 10, "height": 5})["ok"]
    assert api.llamar(s, "shell", {"body": next(iter(s.doc.estado_final.cuerpos)), "faces": [">Z"], "thickness": 1})["ok"]
    grafo = calculo_aislado._codificar(s.doc.estado_final, transporte=False)
    esperas = []
    monkeypatch.setattr(calculo_aislado.time, "sleep", esperas.append)
    estado = calculo_aislado._decodificar(grafo)
    assert esperas == [0] * len(grafo["brep"]) and len(estado.cuerpos) == 1
