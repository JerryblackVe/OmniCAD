"""B-1307: un plugin aislado que manda pedidos sin esperar respuesta mantiene llena la cola del anfitrión; el plazo de la llamada
se miraba solo con la cola vacía y el hilo de OmniCAD que llamó giraba para siempre. Ahora el reloj se mira en cada vuelta y una
llamada tiene un tope de pedidos."""
import threading
import time

import pytest

from omnicad import sdk_proceso
from omnicad.sdk_proceso import Anfitrion, ErrorPlugin


@pytest.fixture
def anfitrion(tmp_path):
    a = Anfitrion("x", tmp_path, ())
    a._enviar = lambda m: None                      # sin proceso real: la cola la llena la prueba
    a._atender = lambda m: None                     # atender un pedido cuesta casi nada: el caso que no vencía nunca
    a.detenidos = []
    a.detener = lambda motivo: a.detenidos.append(motivo)
    return a


def _inundar(cola, segundos):
    parar = threading.Event()

    def mandar():
        fin = time.monotonic() + segundos
        while not parar.is_set() and time.monotonic() < fin:
            cola.put({"op": "algo"})
            time.sleep(0.0005)
    hilo = threading.Thread(target=mandar, daemon=True)
    hilo.start()
    return parar, hilo


def test_una_llamada_con_la_cola_siempre_llena_vence_en_su_plazo(anfitrion):
    parar, hilo = _inundar(anfitrion.cola, 4)
    inicio = time.monotonic()
    try:
        with pytest.raises(ErrorPlugin, match="no respondió"):
            anfitrion._pedir("funcion", 0.4)
        assert time.monotonic() - inicio < 2, "el plazo no corrió con la cola llena"
    finally:
        parar.set()
        hilo.join()
    assert anfitrion.detenidos and "no respondió" in anfitrion.detenidos[0]


def test_una_llamada_tiene_tope_de_pedidos(anfitrion, monkeypatch):
    monkeypatch.setattr(sdk_proceso, "TOPE_PEDIDOS", 50)
    for _ in range(80):
        anfitrion.cola.put({"op": "algo"})
    inicio = time.monotonic()
    with pytest.raises(ErrorPlugin, match="demasiadas cosas"):
        anfitrion._pedir("funcion", 30)
    assert time.monotonic() - inicio < 5
    assert anfitrion.detenidos and "pidió más de 50" in anfitrion.detenidos[0]


def test_la_respuesta_atrasada_tambien_vence_con_la_cola_llena(anfitrion):
    anfitrion.tardia = [7, None, time.monotonic() + 0.4]
    parar, hilo = _inundar(anfitrion.cola, 4)
    inicio = time.monotonic()
    try:
        anfitrion._prof = 0
        anfitrion._recibir_tardia(esperar=True)
        assert time.monotonic() - inicio < 2
    finally:
        parar.set()
        hilo.join()
    assert anfitrion.detenidos and "no respondió" in anfitrion.detenidos[0]


def test_una_llamada_normal_con_pedidos_en_el_medio_sigue_andando(anfitrion):
    for _ in range(5):
        anfitrion.cola.put({"op": "algo"})
    anfitrion.cola.put({"re": 1, "ok": 42})
    assert anfitrion._pedir("funcion", 5) == 42
    assert anfitrion.detenidos == []
