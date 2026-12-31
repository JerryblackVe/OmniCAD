# -*- coding: utf-8 -*-
"""Bobina: mensajes claros con una expresión en centro_xyz y con un paso que no entra."""
from omnicad import api
from omnicad.api.sesion import Sesion


def test_expresion_en_centro_xyz_dice_que_solo_admite_numeros():
    s = Sesion()
    paso = api.llamar(s, "create_coil", {"center_point": [0, 0, 5]})["result"]["feature"]["id"]
    r = api.llamar(s, "edit_feature", {"feature": paso, "params": {"centro_xyz": [0, 0, "2 * 5"]}})
    assert not r["ok"] and "solo números" in r["mensaje"] and "inesperado" not in r["mensaje"], r
    assert api.llamar(s, "edit_feature", {"feature": paso, "params": {"centro_xyz": [0, 0, 9]}})["ok"]


def test_paso_que_no_entra_dice_las_dos_medidas():
    r = api.llamar(Sesion(), "create_coil", {"height": 30, "revolutions": 7, "section_size": 5})
    assert not r["ok"] and "4.28571 mm" in r["mensaje"] and "5 mm" in r["mensaje"], r
