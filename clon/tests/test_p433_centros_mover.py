# -*- coding: utf-8 -*-
"""P-433: Mover/copiar › «Punto de giro», «Origen» y «Destino» aceptan el centro de una cara, de una arista o de un círculo."""
import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import construccion as cs
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import entidades as ent


def _ok(s, nombre, **kw):
    r = api.llamar(s, nombre, kw)
    assert r["ok"], r
    return r["result"]


def test_punto_a_punto_de_centro_de_cara_a_centro_de_cara():
    s = api.Sesion()
    _ok(s, "create_box", length=20, width=20, height=20, x=0, name="A")
    _ok(s, "create_box", length=20, width=20, height=20, x=100, name="B")
    _ok(s, "move_body", body="B", type="point_to_point", origin_point="B/F6", destination_point="A/F6")
    caja = next(c for c in _ok(s, "get_scene_info")["bodies"] if c["name"] == "B")["bounding_box"]
    assert (caja["min"][0] + caja["max"][0]) / 2 == pytest.approx(0, abs=1e-6)


def test_centro_de_una_arista_circular_es_el_del_circulo():
    cilindro = geo.cilindro(5.0, 10.0) if hasattr(geo, "cilindro") else None
    assert cilindro is not None
    arista = next(a for a in refs.subformas(cilindro, "arista") if cs.centro_arista(a)[2] > 9)      # el borde de la tapa
    e = ent.Entidad("arista", forma=arista)
    assert np.allclose(ent.como_punto_centro(e), cs.centro_arista(arista), atol=1e-6)
    assert ent.como_punto_centro(e)[0] == pytest.approx(0, abs=1e-6)       # el punto medio del arco no estaría en el centro
