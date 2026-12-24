# -*- coding: utf-8 -*-
"""B-1620: un nervio más grueso que el cuerpo entero sale afuera; el paso lo avisa en un renglón y no cambia la forma."""
import pytest
from test_sol10_nervio_red import _linea, _ok

from omnicad import api


def _caja_con_bolsillo():
    s = api.Sesion()
    cid = _ok(s, "create_box", length=30, width=30, height=20, anchor="corner")["bodies_created"][0]["id"]
    _ok(s, "create_box", length=20, width=20, height=15, x=5, y=5, z=5, anchor="corner", operation="cut", target=cid)
    return s, cid


@pytest.mark.parametrize("grosor,avisa", [(2, False), (100, True)])
def test_el_grosor_que_pasa_el_cuerpo_se_avisa(grosor, avisa):
    s, cid = _caja_con_bolsillo()
    boceto = _linea(s, "XY", 12, 5, 15, 25, 15)
    _ok(s, "create_rib", sketch=boceto, thickness=grosor, target=cid)
    assert ("sobresale" in s.doc.resultados[-1].mensaje) is avisa
