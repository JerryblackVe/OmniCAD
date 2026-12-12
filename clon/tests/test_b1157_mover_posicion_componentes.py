# -*- coding: utf-8 -*-
"""B-1157: move_body tiene «punto a posición» (type=point_to_position) y el modo componentes (components), como la
tarjeta Mover/copiar."""
import pytest

from omnicad import api


def ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def falla(s, nombre, esperado="INVALID_ARGUMENTS", **args):
    r = api.llamar(s, nombre, args)
    assert not r["ok"] and r["error_kind"] == esperado, r
    return r


def cuerpos(s):
    return {c["name"]: c["bounding_box"] for c in ok(s, "get_scene_info")["bodies"]}


def test_punto_a_posicion_lleva_el_vertice_a_la_posicion_absoluta():
    s = api.Sesion()
    ok(s, "create_box", length=20, width=10, height=5, x=7, name="A")
    esquina = cuerpos(s)["A"]["min"]
    ok(s, "move_body", body="A", type="point_to_position", origin_point=esquina, target_position=[50, 60, 70])
    assert cuerpos(s)["A"]["min"] == pytest.approx([50, 60, 70])
    ok(s, "create_parameter", name="largo", expression="15 mm")
    ok(s, "move_body", body="A", type="point_to_position", origin_point=[50, 60, 70], target_position=["largo", 0, 0])
    assert cuerpos(s)["A"]["min"] == pytest.approx([15, 0, 0])


def test_punto_a_posicion_pide_sus_dos_datos():
    s = api.Sesion()
    ok(s, "create_box", length=20, width=10, height=5, name="A")
    falla(s, "move_body", body="A", type="point_to_position", target_position=[1, 2, 3])
    falla(s, "move_body", body="A", type="point_to_position", origin_point=[0, 0, 0])
    falla(s, "move_body", body="A", type="point_to_position", origin_point=[0, 0, 0], target_position=[1, 2])
    falla(s, "move_body", body="A", type="translate", translate=[1, 0, 0], target_position=[1, 2, 3])


def _con_componente():
    s = api.Sesion()
    ok(s, "create_box", length=10, width=10, height=10, name="A")
    ok(s, "create_box", length=10, width=10, height=10, x=40, name="B")
    ok(s, "create_component", name="Pieza", bodies=["A", "B"])
    return s


def test_modo_componentes_mueve_y_copia_el_componente_entero():
    s = _con_componente()
    antes = cuerpos(s)
    ok(s, "move_body", components=["Pieza"], translate=[0, 0, 30])
    despues = cuerpos(s)
    assert despues["A"]["min"][2] - antes["A"]["min"][2] == pytest.approx(30)
    assert despues["B"]["min"][2] - antes["B"]["min"][2] == pytest.approx(30)
    ok(s, "move_body", components=["Pieza"], translate=[0, 100, 0], copy=True)
    assert len(cuerpos(s)) == 4


def test_modo_componentes_valida():
    s = _con_componente()
    falla(s, "move_body", components=["Nada"], translate=[0, 0, 1], esperado="ENTITY_NOT_FOUND")
    falla(s, "move_body", components=[], translate=[0, 0, 1])
    falla(s, "move_body", components=["Pieza"], body="A", translate=[0, 0, 1])
    falla(s, "move_body", components=["Pieza"], translate=[0, 0, 1], copy=True, lightweight=True)
