# -*- coding: utf-8 -*-
"""Reparación de Boceto, paso I4: H79 (aviso), H101, H103, H107 y H117."""

import pytest

import test_boceto_reparacion as base
from omnicad import api

app_qt, ventana_del_modulo, ventana = base.app_qt, base.ventana_del_modulo, base.ventana      # las mismas fixtures


def _sesion():
    s = api.Sesion()

    def ok(nombre, **a):
        r = api.llamar(s, nombre, a)
        assert r["ok"], r
        return r
    return s, ok


# ---------------------------------------------------------------- H101
def _punto(ok, pid):
    return next([p["x"], p["y"]] for p in ok("get_sketch", sketch="S")["result"]["points"] if p["id"] == pid)


def test_h101_escalar_un_boceto_entero_escala_los_puntos_sueltos():
    _s, ok = _sesion()
    ok("create_sketch", name="S", plane="XY")
    ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)
    suelto = ok("draw_point", sketch="S", x=10, y=5)["result"]["points"][0]
    ok("scale_body", sketches=["S"], factor=2)
    assert _punto(ok, suelto) == pytest.approx([20, 10], abs=1e-6)


def test_h101_un_punto_suelto_fijo_se_queda_y_no_traba_la_escala():
    _s, ok = _sesion()
    ok("create_sketch", name="S", plane="XY")
    ok("draw_rectangle", sketch="S", x1=0, y1=0, x2=40, y2=20)
    suelto = ok("draw_point", sketch="S", x=10, y=5)["result"]["points"][0]
    ok("add_constraint", sketch="S", type="fix", entities=[suelto])
    ok("scale_body", sketches=["S"], factor=2)
    assert _punto(ok, suelto) == pytest.approx([10, 5], abs=1e-6)
