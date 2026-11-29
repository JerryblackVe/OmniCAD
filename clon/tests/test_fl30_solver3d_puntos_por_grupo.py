# -*- coding: utf-8 -*-
"""FL-30: el solver 3D armaba el diccionario de TODOS los puntos del boceto en cada evaluación de los residuos de cada
parte, así que resolver una parte costaba como el boceto entero (con 100 partes, 4,1 s). Ahora se arma una vez por
parte y cada evaluación pisa solo sus incógnitas (1,1 s), con el mismo resultado."""
import numpy as np

from omnicad.restricciones import boceto3d as b3
from omnicad.restricciones.boceto import Boceto


def test_cada_parte_arma_los_puntos_una_vez_y_el_resultado_cumple(monkeypatch):
    b = Boceto()
    a = b3.agregar_arco(b, (12, 0, 0), (0, 12, 0), (-12, 0, 0))
    l = b3.agregar_linea(b, (20, 3, -15), (22, 3, 15))
    cotas = {b3.agregar_cota(b, [l], "30"): 30.0}
    otras = [b3.agregar_linea(b, (100 + 5 * i, 0, 0), (100 + 5 * i, 7, 3)) for i in range(10)]
    cotas |= {b3.agregar_cota(b, [k], "9"): 9.0 for k in otras}
    b3.agregar_restriccion(b, "tangente", [l, a])
    armados, original = [], b3._P
    monkeypatch.setattr(b3, "_P", lambda b_: armados.append(1) or original(b_))
    r = b3.resolver(b, cotas)
    assert r.ok and r.gdl == 10 * 5 + 9 + 6 - 1 - 3         # cada línea suelta 5; arco 9 y línea 6, menos cota y tangente (coplanar y toca)
    assert len(armados) <= 11 + 5                            # una por parte más unas pocas fijas del resolver (hoy 15; antes 2348)
    g, largo = b3.datos(b), lambda k: np.linalg.norm(np.subtract(*(g["puntos"][p] for p in g["curvas"][k]["puntos"])))
    assert all(np.isclose(largo(k), 9) for k in otras) and np.isclose(largo(l), 30)
    centro = b3.centro(b, a)
    radio = np.linalg.norm(np.subtract(g["puntos"][g["curvas"][a]["puntos"][0]], centro))
    p, q = (np.array(g["puntos"][i]) for i in g["curvas"][l]["puntos"])
    d = (q - p) / np.linalg.norm(q - p)
    t = np.clip((centro - p) @ d, -1e9, 1e9)
    assert np.isclose(np.linalg.norm(p + t * d - centro), radio, atol=1e-6)   # la recta de la línea toca el círculo
