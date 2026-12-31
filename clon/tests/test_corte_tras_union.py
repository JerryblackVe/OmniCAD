# -*- coding: utf-8 -*-
"""Un corte hecho después de una unión queda fijo en el espacio: avisa, salvo que el paso siga a la pieza."""
from omnicad import api
from omnicad.api.sesion import Sesion


def _ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r


def _mecanismo():
    s = Sesion()
    _ok(s, "create_box", length=20, width=20, height=10, name="base")
    _ok(s, "create_box", length=10, width=10, height=50, z=20, name="porta")
    _ok(s, "create_component", bodies=["base"], name="C1", grounded=True)
    _ok(s, "create_component", bodies=["porta"], name="C2")
    _ok(s, "create_as_built_joint", origin=[5, 5, 20], component2="C1", joint_type="slider", slide_axis="Z")
    return s


def _cortar(s, **mas):
    return _ok(s, "create_box", length=30, width=30, height=10, z=65, operation="cut", target=["porta"], **mas)


def test_corte_sobre_pieza_de_una_union_avisa():
    s = _mecanismo()
    assert any("fijo en el espacio" in a and "porta" in a for a in _cortar(s)["avisos"])


def test_sin_aviso_si_el_corte_sigue_a_la_pieza():
    s = _mecanismo()
    _ok(s, "activate_component", component="C2")
    assert not any("fijo en el espacio" in a for a in _cortar(s)["avisos"])


def test_sin_aviso_en_la_pieza_fija_ni_en_un_cuerpo_nuevo():
    s = _mecanismo()
    r = _ok(s, "create_box", length=5, width=5, height=5, z=5, operation="cut", target=["base"])
    r2 = _ok(s, "create_box", length=5, width=5, height=5, x=50)
    assert not any("fijo en el espacio" in a for a in r["avisos"] + r2["avisos"])


def test_sin_aviso_si_nace_de_una_cara_de_la_pieza():
    s = _mecanismo()
    r = _ok(s, "create_box", length=4, width=4, height=3, z=-3, plane=">Z", body="porta", operation="cut",
            target=["porta"])
    r2 = _ok(s, "create_hole", face=">Z", points=[[0, 0]], diameter=3, depth=5, body="porta")
    assert not any("fijo en el espacio" in a for a in r["avisos"] + r2["avisos"])


def test_avisa_tambien_sin_target_y_con_boceto_en_un_plano_fijo():
    s = _mecanismo()
    r = _ok(s, "create_box", length=30, width=30, height=10, z=65, operation="cut")
    assert any("fijo en el espacio" in a for a in r["avisos"])
    _ok(s, "sketch_from_spec", plane="XY", entities=[{"type": "circle", "center": [0, 0], "radius": 2}])
    r = _ok(s, "extrude", sketch=s.doc.operaciones[-1].nombre, distance=60, operation="cut", target=["porta"])
    assert any("fijo en el espacio" in a for a in r["avisos"])
