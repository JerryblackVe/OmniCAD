# -*- coding: utf-8 -*-
"""B-887: un paso de ~30 ms (los cientos de combinar de un motor) entra a la caché del proyecto: con el umbral de 0,1 s
se recalculaban todos al abrir y `motor_impreso` tardaba 4,3 s en lugar de 0,6 s."""
from omnicad import api


def test_paso_de_30_ms_va_a_la_cache():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 30, "width": 20, "height": 10})["ok"]
    s.doc._duraciones[0] = 0.03
    assert [d["indice"] for d, _ in s.doc.pasos_para_cache()] == [0]


def test_paso_de_5_ms_no_va_a_la_cache():
    s = api.Sesion()
    assert api.llamar(s, "create_box", {"length": 30, "width": 20, "height": 10})["ok"]
    s.doc._duraciones[0] = 0.005
    assert s.doc.pasos_para_cache() == []
