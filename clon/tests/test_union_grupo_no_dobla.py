# -*- coding: utf-8 -*-
"""Una unión como está entre dos piezas del mismo grupo rígido no vuelve a mover la pieza que ya siguió a otra unión:
el vínculo de movimiento corría el doble a la pieza de referencia."""
import itertools

import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline.ops_ensamblar import poses_de_estudio


def _ll(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _pieza(s, nombre, x, z, **extra):
    cid = _ll(s, "create_box", length=10, width=10, height=10, x=x, z=z)["bodies_created"][0]["id"]
    _ll(s, "create_component", bodies=[cid], name=nombre, **extra)
    return cid


@pytest.mark.parametrize("con_tercera", [False, True])
@pytest.mark.parametrize("orden", list(itertools.permutations(["grupo", "fija", "vinculo"])))
def test_grupo_union_rigida_y_vinculo_en_cualquier_orden(orden, con_tercera):
    s = api.Sesion()
    _pieza(s, "Base", 0, 0, grounded=True)
    palanca = _pieza(s, "Palanca", 40, 0)
    carro = _pieza(s, "Carro", 80, 0)
    punta = _pieza(s, "Punta", 80, 10)
    contra = _pieza(s, "Contra", 80, 20)       # tercera pieza, atada al carro antes: tampoco se mueve dos veces
    _ll(s, "create_as_built_joint", origin=">Z", body=palanca, component2="Base", joint_type="revolute", name="Giro")
    _ll(s, "create_as_built_joint", origin=">X", body=carro, component2="Base", joint_type="slider", name="Desliza")
    if con_tercera:
        _ll(s, "create_as_built_joint", origin="<Z", body=contra, component2="Carro", joint_type="rigid", name="Atada")
    pasos = {"grupo": lambda: _ll(s, "create_rigid_group", components=["Carro", "Punta", *(["Contra"] if con_tercera else [])]),
             "fija": lambda: _ll(s, "create_as_built_joint", origin="<Z", body=punta, component2="Carro",
                                 joint_type="rigid", name="Fija"),
             "vinculo": lambda: _ll(s, "create_motion_link", joint1="Giro", joint2="Desliza", ratio=2)}
    for p in orden:
        pasos[p]()

    def centro(cid):
        return np.asarray(geo.centro_masa(s.cuerpo(cid).forma), float)

    piezas = [carro, punta, *([contra] if con_tercera else [])]
    antes = [centro(c) for c in piezas]
    _ll(s, "drive_joint", joint="Giro", rotation=-13)
    corrido = [centro(c) - a for c, a in zip(piezas, antes, strict=True)]
    for d in corrido:
        assert np.linalg.norm(d) == pytest.approx(26, abs=1e-6)
    assert np.allclose(corrido, corrido[0], atol=1e-6)
    # el estudio de movimiento (sin recalcular) muestra lo mismo que accionar
    giro = next(k for k, u in s.doc.estado_final.uniones.items() if u["nombre"] == "Giro")
    poses = poses_de_estudio(s.doc.estado_final, {giro: {"giro": 0.0}})
    for c, a in zip(piezas, antes, strict=True):
        assert np.allclose((poses[c] @ np.r_[centro(c), 1])[:3], a, atol=1e-6)
