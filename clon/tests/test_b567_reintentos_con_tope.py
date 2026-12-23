# -*- coding: utf-8 -*-
"""B-567: cuando el kernel insiste en fallar, los reintentos de una booleana tardaban 34-45 s antes del error. Ahora
paran en `_TOPE_REINTENTOS_S` (o el doble de la primera pasada); el reintento que más rescata va primero."""
import time

import pytest

from omnicad.nucleo import geometria as geo


def _trabajar(segundos):
    """Una pasada lenta del kernel: gasta CPU. Dormir no vale: esperar no cuenta para el presupuesto (B-2056)."""
    fin = time.process_time() + segundos
    while time.process_time() < fin:
        pass


def test_b567_el_error_llega_en_segundos_y_no_tras_todos_los_reintentos(monkeypatch):
    monkeypatch.setattr(geo, "_TOPE_REINTENTOS_S", 1.0)
    pasadas, original = [], geo._booleana

    def lenta(*a, **k):
        pasadas.append(k)
        _trabajar(0.3)                                    # una pasada lenta, como con caras libres
        return original(*a, **k)
    monkeypatch.setattr(geo, "_booleana", lenta)
    monkeypatch.setattr(geo, "_problema_booleana", lambda *a, **k: (2, "el resultado quedó vacío", 1.0, 0.0))
    t = time.process_time()
    with pytest.raises(geo.ErrorGeometria, match="imposible"):
        geo.booleano(geo.caja(10, 10, 10), geo.caja(10, 10, 10, origen=(5, 5, 5)), "unir")
    assert time.process_time() - t < 2.5
    assert 2 < len(pasadas) < 1 + len(geo._REINTENTOS_BOOLEANA)      # reintenta, pero no todos
    assert pasadas[1].get("paralelo") is False                        # primero el que más rescata


def test_b567_una_primera_pasada_lenta_deja_el_doble_para_reintentar(monkeypatch):
    monkeypatch.setattr(geo, "_TOPE_REINTENTOS_S", 1.0)
    pasadas, original = [], geo._booleana

    def lenta(*a, **k):
        pasadas.append(k)
        _trabajar(2.0 if len(pasadas) == 1 else 0.1)      # una pieza pesada: la primera pasada tarda más que el tope
        return original(*a, **k)
    monkeypatch.setattr(geo, "_booleana", lenta)
    rescate = {"n": 0}

    def problema(*a, **k):
        rescate["n"] += 1
        return None if rescate["n"] == 5 else (2, "el resultado quedó vacío", 1.0, 0.0)
    monkeypatch.setattr(geo, "_problema_booleana", problema)
    geo.booleano(geo.caja(10, 10, 10), geo.caja(10, 10, 10, origen=(5, 5, 5)), "unir")    # el 4.º reintento rescata
    assert len(pasadas) == 5


@pytest.mark.parametrize("texto, lenta_s, pasadas_esperadas", [
    ("0 aristas libres y 22 no manifold", 1.2, 1),                      # B-594: roscas que se tocan, pasada lenta
    ("0 aristas libres y 22 no manifold", 0.0, 2),                      # rápida: se sigue reintentando
    ("0 aristas libres y 22 no manifold y sólido inválido", 1.2, 2),    # inválido: se reintenta igual
    ("3 aristas libres y 0 no manifold", 1.2, 2),
])
def test_b594_solo_aristas_compartidas_en_una_pasada_lenta_no_reintenta(monkeypatch, texto, lenta_s, pasadas_esperadas):
    pasadas, original = [], geo._booleana

    def lenta(*a, **k):
        pasadas.append(k)
        _trabajar(lenta_s if len(pasadas) == 1 else 0)
        return original(*a, **k)
    monkeypatch.setattr(geo, "_booleana", lenta)
    # el primer reintento sale bien: así se cuenta si hubo reintentos
    monkeypatch.setattr(geo, "_problema_booleana", lambda *a, **k: (1, texto, 22.0, 0.0) if len(pasadas) == 1 else None)
    avisos = []
    r = geo.booleano(geo.caja(10, 10, 10), geo.caja(10, 10, 10, origen=(5, 5, 5)), "unir", avisos)
    assert len(pasadas) == pasadas_esperadas and geo.es_valida(r)
    assert geo.volumen(r) == pytest.approx(1875)
