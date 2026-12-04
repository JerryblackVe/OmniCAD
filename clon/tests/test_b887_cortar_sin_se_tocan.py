# -*- coding: utf-8 -*-
"""B-887: Combinar › Cortar llamaba a `se_tocan` (~0,1 s por corte) antes de cortar, solo para el aviso «no le cortó
nada»: abrir motor_impreso desde su caché gastaba 2 s ahí. Si el volumen cambió, la herramienta tocaba: no hace falta."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _caja(s, x):
    r = api.llamar(s, "create_box", {"length": 10, "width": 10, "height": 10, "x": x})
    assert r["ok"], r
    return r["result"]["bodies_created"][0]["id"]


def _cortar(s, a, b):
    return api.llamar(s, "boolean_operation", {"target": a, "tools": [b], "operation": "cut"})


def test_cortar_con_volumen_que_cambia_no_llama_a_se_tocan(monkeypatch):
    s = api.Sesion()
    a, b = _caja(s, 0), _caja(s, 5)
    llamadas = []
    original = geo.se_tocan
    monkeypatch.setattr(geo, "se_tocan", lambda *x, **k: llamadas.append(1) or original(*x, **k))
    r = _cortar(s, a, b)
    assert r["ok"], r
    assert r["result"]["bodies_modified"][0]["volume"] == pytest.approx(500)
    assert not llamadas and not r["avisos"]


def test_cortar_con_herramienta_lejana_sigue_avisando():
    s = api.Sesion()
    a, b = _caja(s, 0), _caja(s, 50)
    r = _cortar(s, a, b)
    assert r["ok"], r
    assert any("no toca a" in x and "no le cortó nada" in x for x in r["avisos"])


def test_cortar_con_herramienta_apoyada_no_avisa():
    """Apoyada en una cara: el volumen no cambia, pero se tocan: el aviso sale solo si no hay contacto."""
    s = api.Sesion()
    a, b = _caja(s, 0), _caja(s, 10)
    r = _cortar(s, a, b)
    assert r["ok"], r
    assert not any("no le cortó nada" in x for x in r["avisos"])


def test_primitiva_que_corta_un_objetivo_elegido_no_llama_a_se_tocan(monkeypatch):
    """B-914: lo mismo en `aplicar_resultado` (primitiva, agujero, extrusión con objetivo elegido): 13 s al abrir el
    Brazo Robótico. Si corta, sin `se_tocan`; lejos, el aviso sigue."""
    s = api.Sesion()
    a = _caja(s, 0)
    llamadas = []
    original = geo.se_tocan
    monkeypatch.setattr(geo, "se_tocan", lambda *x, **k: llamadas.append(1) or original(*x, **k))
    caja = {"length": 10, "width": 10, "height": 10, "operation": "cut", "target": a}
    r = api.llamar(s, "create_box", caja | {"x": 5})
    assert r["ok"] and not llamadas and not r["avisos"], r
    r = api.llamar(s, "create_box", caja | {"x": 50})
    assert r["ok"] and llamadas and any("no toca a" in x and "no le cortó nada" in x for x in r["avisos"]), r
