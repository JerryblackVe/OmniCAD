# -*- coding: utf-8 -*-
"""SOLIDO-4 · B-1520: `create_hole` con un punto en el centro de un agujero ya hecho (abocardar encima) corta, como en la ventana."""
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo


def llamar(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def _volumen(s):
    return sum(geo.volumen(c.forma) for c in s.doc.estado_final.cuerpos.values())


def test_b1520_abocardar_sobre_un_agujero_hecho_corta():
    s = api.Sesion()
    llamar(s, "create_box", length=20, width=20, height=10)
    llamar(s, "create_hole", face=">Z", diameter=5, depth=5, points=[[0, 0]])
    antes = _volumen(s)
    llamar(s, "create_hole", face=">Z", diameter=5, depth=5, points=[[0, 0]], hole_type="counterbore",
           counterbore_diameter=10, counterbore_depth=2)
    assert _volumen(s) < antes - 100.0


def test_b1520_punto_que_no_corta_nada_sigue_fallando_y_no_cambia_el_documento():
    s = api.Sesion()
    llamar(s, "create_box", length=20, width=20, height=10)
    r = api.llamar(s, "create_hole", {"face": ">Z", "diameter": 5, "depth": 5, "points": [[50, 50]]})
    assert not r["ok"] and "fuera de la cara" in r["mensaje"]
    assert _volumen(s) == pytest.approx(4000.0)
