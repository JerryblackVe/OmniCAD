# -*- coding: utf-8 -*-
"""extrude, revolve, sweep y loft aceptan `name`, como las primitivas (F-01 de una prueba de usuario)."""
import pytest

from omnicad import api


def _ll(s, nombre, **argumentos):
    r = api.llamar(s, nombre, argumentos)
    assert r["ok"], r
    return r["result"]


def _rectangulo(s, nombre, plano="XY", x=10):
    _ll(s, "create_sketch", plane=plano, name=nombre)
    _ll(s, "draw_rectangle", sketch=nombre, x1=x, y1=0, x2=x + 5, y2=5)


@pytest.mark.parametrize("herramienta", ["extrude", "revolve", "sweep", "loft"])
def test_name_nombra_el_cuerpo_nuevo(herramienta):
    s = api.Sesion()
    _rectangulo(s, "A")
    argumentos = {"sketch": "A"}
    if herramienta == "revolve":
        argumentos["axis"] = "sketch_y"
    elif herramienta == "sweep":
        _ll(s, "create_sketch", plane="XZ", name="Ruta")
        _ll(s, "draw_line", sketch="Ruta", start_x=12, start_y=0, end_x=12, end_y=20)
        argumentos["path_sketch"] = "Ruta"
    elif herramienta == "loft":
        _ll(s, "create_construction_plane", plane="XY", offset=10, name="Alto")
        _rectangulo(s, "B", plano="Alto")
        argumentos = {"sketches": ["A", "B"]}
    r = _ll(s, herramienta, name="Estructura", **argumentos)
    assert [c["name"] for c in r["bodies_created"]] == ["Estructura"]
    assert s.nombre_cuerpo(s.cuerpo("Estructura")) == "Estructura"
    _ll(s, "undo")
    assert not s.doc.estado_final.cuerpos
