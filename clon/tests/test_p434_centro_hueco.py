# -*- coding: utf-8 -*-
"""P-434: el centro de un hueco no circular es el de lo que encierra su contorno, no el centroide de la cara."""
from types import SimpleNamespace

import numpy as np
import pytest

from omnicad.nucleo import construccion as cs
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import referencias as refs
from omnicad.timeline import entidades as ent


def _marco():
    placa = geo.caja(100, 40, 10)
    hueco = geo.trasladar(geo.caja(10, 10, 30), (10, 15, -10))          # centro (15, 20) en XY
    return geo.booleano(placa, hueco, "cortar")


def _arista_del_hueco(forma):
    for a in refs.subformas(forma, "arista"):
        if cs.centro_hueco(forma, a) is not None and cs.centro_arista(a)[2] > 9:
            return a
    raise AssertionError("no se encontró una arista del hueco en la tapa")


def test_centro_de_un_hueco_rectangular_asimetrico():
    forma = _marco()
    a = _arista_del_hueco(forma)
    c = cs.centro_hueco(forma, a)
    assert c[0] == pytest.approx(15, abs=1e-6) and c[1] == pytest.approx(20, abs=1e-6) and c[2] == pytest.approx(10, abs=1e-6)
    estado = SimpleNamespace(cuerpos={"c1": SimpleNamespace(forma=forma)})
    e = ent.Entidad("arista", forma=a, cuerpo="c1")
    assert np.allclose(ent.como_punto_centro(e, estado), c)
    assert np.linalg.norm(ent.como_punto_centro(e) - c) > 1       # sin estado: el punto medio de la arista, como antes


def test_una_arista_del_borde_exterior_no_es_de_un_hueco():
    forma = _marco()
    exterior = next(a for a in refs.subformas(forma, "arista") if abs(cs.centro_arista(a)[0] - 50) < 1e-6 and cs.centro_arista(a)[2] > 9)
    assert cs.centro_hueco(forma, exterior) is None
