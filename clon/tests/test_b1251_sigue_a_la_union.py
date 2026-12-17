# -*- coding: utf-8 -*-
"""B-1251 (visto en 0.2.0, ya arreglado por B-178/B-353 desde 0.3.0): un componente hijo, un nieto y un agujero con
punto absoluto creados DESPUÉS de una unión ya accionada siguen a su componente al accionarla de nuevo, con una unión
que gira y con una que desliza. El testigo es su posición en el sistema del componente «Bloque», que no debe cambiar."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def _ll(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _caja(s, p, z=10):
    return _ll(s, "create_box", length=2, width=2, height=2, x=float(p[0]), y=float(p[1]), z=z)["bodies_created"][0]["id"]


def _centro(s, cid):
    return np.asarray(geo.centro_masa(s.cuerpo(cid).forma), float)


def _agujero(s, cid):
    return np.mean([c["center"] for c in _ll(s, "find_faces", body=cid, selector="%CYLINDER")["faces"]], axis=0)


def _local(s, p):
    bloque = next(d for d in s.doc.estado_final.componentes.values() if d["nombre"] == "Bloque")
    return (np.linalg.inv(np.asarray(bloque["matriz"], float)) @ np.r_[p, 1])[:3]


def _hijo(s, bloque):
    h = _caja(s, _centro(s, bloque))
    _ll(s, "create_component", bodies=[h], name="Hijo", parent="Bloque")
    return lambda: _centro(s, h)


def _nieto(s, bloque):
    _hijo(s, bloque)
    n = _caja(s, _centro(s, bloque), z=12)
    _ll(s, "create_component", bodies=[n], name="Nieto", parent="Hijo")
    return lambda: _centro(s, n)


def _agujero_en_pieza_anterior(s, bloque):
    c = _centro(s, bloque)
    _ll(s, "create_hole", diameter=1, face=">Z", body=bloque, points=[[c[0] + 2, c[1] + 1, 10]], depth=5)
    return lambda: _agujero(s, bloque)


def _agujero_en_hijo(s, bloque):
    h = _caja(s, _centro(s, bloque))
    _ll(s, "create_component", bodies=[h], name="Hijo", parent="Bloque")
    c = _centro(s, h)
    _ll(s, "create_hole", diameter=0.5, face=">Z", body=h, points=[[c[0] + 0.5, c[1], 12]], depth=1)
    return lambda: _agujero(s, h)


@pytest.mark.parametrize("tipo, movimiento", [("revolute", "rotation"), ("slider", "slide")])
@pytest.mark.parametrize("caso", [_hijo, _nieto, _agujero_en_pieza_anterior, _agujero_en_hijo])
def test_lo_creado_despues_de_la_union_la_sigue(tipo, movimiento, caso):
    s = api.Sesion()
    base = _ll(s, "create_box", length=40, width=40, height=10)["bodies_created"][0]["id"]
    bloque = _ll(s, "create_box", length=10, width=10, height=10, x=100, y=50)["bodies_created"][0]["id"]
    _ll(s, "create_component", bodies=[base], name="Base", grounded=True)
    _ll(s, "create_component", bodies=[bloque], name="Bloque")
    union = _ll(s, "create_as_built_joint", origin=">Z", body=bloque, component2="Base", joint_type=tipo)["joint"]["id"]
    _ll(s, "drive_joint", joint=union, **{movimiento: 30 if tipo == "revolute" else 7})
    donde = caso(s, bloque)
    esperado = _local(s, donde())
    for valor in (60, 0, 25):
        _ll(s, "drive_joint", joint=union, **{movimiento: valor})
        assert _local(s, donde()) == pytest.approx(esperado, abs=1e-3), valor      # find_faces redondea a 4 decimales
    assert all(p["status"] == "ok" for p in _ll(s, "get_timeline", include_params=False)["steps"])
