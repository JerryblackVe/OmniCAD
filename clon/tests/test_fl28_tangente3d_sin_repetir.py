# -*- coding: utf-8 -*-
"""FL-28: al agregar una tangente 3D con el comando, `acomodar_tangente` resolvía TODO el boceto (jacobiano y rango de cada
parte, también las que ya cumplían) y el paso del boceto lo volvía a hacer enseguida. Ahora acomoda solo lo que no
cumple: las partes quietas se calculan una sola vez, en la resolución del paso, y el resultado es el mismo."""
import copy

import numpy as np
from scipy.optimize import _numdiff

from omnicad.restricciones import boceto3d as b3
from omnicad.restricciones.boceto import Boceto


def test_acomodar_la_tangente_no_recalcula_las_partes_que_ya_cumplen(monkeypatch):
    b = Boceto()
    a = b3.agregar_arco(b, (12, 0, 0), (0, 12, 0), (-12, 0, 0))
    l = b3.agregar_linea(b, (20, 3, -15), (22, 3, 15))
    cotas = {b3.agregar_cota(b, [l], "30"): 30.0}
    otras = [b3.agregar_linea(b, (100 + 5 * i, 0, 0), (100 + 5 * i, 7, 3)) for i in range(5)]
    cotas |= {b3.agregar_cota(b, [k], "9"): 9.0 for k in otras}
    assert b3.resolver(b, cotas).ok
    quietas = {p: list(b3.datos(b)["puntos"][p]) for k in otras for p in b3.datos(b)["curvas"][k]["puntos"]}
    b3.agregar_restriccion(b, "tangente", [l, a])
    gdl = b3.resolver(copy.deepcopy(b), cotas).gdl     # los grados de libertad no dependen de cómo se acomodó
    jacobianos, original = [], _numdiff.approx_derivative
    monkeypatch.setattr(_numdiff, "approx_derivative", lambda *x, **k: jacobianos.append(1) or original(*x, **k))
    b3.acomodar_tangente(b, [l, a], cotas)
    assert not jacobianos                              # antes: uno por cada línea quieta (5)
    r = b3.resolver(b, cotas)                          # la única resolución completa: la del paso del boceto
    assert r.ok and len(jacobianos) == 6 and r.gdl == gdl     # cada parte una vez, la de la tangente ya acomodada
    g = b3.datos(b)
    assert {p: g["puntos"][p] for p in quietas} == quietas                 # lo que ya cumplía no se movió
    centro = np.array(b3.centro(b, a))
    assert np.allclose(centro, 0) and np.isclose(np.linalg.norm(np.array(g["puntos"][g["curvas"][a]["puntos"][0]])
                                                                 - centro), 12)            # el arco no cambió
    p, q = (np.array(g["puntos"][i]) for i in (g["curvas"][l]["puntos"][0], g["curvas"][l]["puntos"][-1]))
    assert np.isclose(np.linalg.norm(q - p), 30)                           # la línea conserva su cota
