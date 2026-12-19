# -*- coding: utf-8 -*-
"""B-1380: el tope de copias de patrón (1000) vale por boceto, no por patrón: dos de 1000 seguidos tardaban 20 s."""
import time

import pytest
from omnicad import api
from omnicad.restricciones import boceto as B


def _dos_circulos():
    b = B.Boceto()
    return b, b.agregar_circulo((30, 0), 3), b.agregar_circulo((60, 0), 3)


def test_un_patron_de_1000_copias_sigue_valiendo():
    b, c, _ = _dos_circulos()
    b.patron_circular([c], (0, 0), 1001)
    assert len(b.patrones[0]["copias"]) == 1000


def test_el_segundo_patron_que_pasa_del_total_avisa_rapido_y_no_toca_el_boceto():
    b, c, c2 = _dos_circulos()
    b.patron_circular([c], (0, 0), 601)                       # 600 copias
    n = len(b.curvas)
    t0 = time.time()
    with pytest.raises(B.ErrorBoceto, match="por boceto.*ya hay 600, pediste 401"):
        b.patron_circular([c2], (0, 0), 402)                  # 401 copias: 1001 en total
    assert time.time() - t0 < 1 and len(b.curvas) == n
    b.patron_circular([c2], (0, 0), 401)                      # 400 copias: justo el tope
    assert len(b.curvas) == n + 400


def test_editar_el_patron_no_cuenta_sus_propias_copias():
    b, c, _ = _dos_circulos()
    b.patron_circular([c], (0, 0), 601)
    pid = b.patrones[0]["id"]
    b.editar_patron(pid, cantidad=1001)                       # de 600 a 1000 copias: es el mismo patrón
    assert len(b.patrones[0]["copias"]) == 1000


def test_la_herramienta_de_la_api_rechaza_el_segundo_con_su_mensaje():
    s = api.Sesion()
    for n, a in (("create_sketch", {"name": "S", "plane": "XY"}),
                 ("draw_circle", {"sketch": "S", "center_x": 60, "center_y": 10, "radius": 5}),
                 ("draw_circle", {"sketch": "S", "center_x": 20, "center_y": 10, "radius": 5})):
        assert api.llamar(s, n, a)["ok"], n
    c = [e["id"] for e in api.llamar(s, "get_sketch", {"sketch": "S"})["result"]["entities"] if e["type"] == "circle"]
    assert api.llamar(s, "sketch_circular_pattern", {"sketch": "S", "entities": [c[0]], "count": 301})["ok"]
    t0 = time.time()
    r = api.llamar(s, "sketch_circular_pattern", {"sketch": "S", "entities": [c[1]], "count": 702})
    assert not r["ok"] and "por boceto" in str(r) and time.time() - t0 < 2


def test_un_boceto_viejo_que_ya_pasa_del_tope_se_edita_sin_crecer(monkeypatch):
    from omnicad.restricciones import boceto_patrones as bp
    b, c, c2 = _dos_circulos()
    b.patron_circular([c], (0, 0), 601)
    b.patron_circular([c2], (0, 0), 401)                      # 600 + 400 = 1000
    pid = b.patrones[1]["id"]
    monkeypatch.setattr(bp, "MAX_COPIAS_PATRON", 900)         # como si el archivo viniera de antes del tope por boceto
    b.editar_patron(pid, angulo_total=180.0)                  # no crece: se puede
    with pytest.raises(B.ErrorBoceto, match="por boceto"):
        b.editar_patron(pid, cantidad=402)                    # crece: no
