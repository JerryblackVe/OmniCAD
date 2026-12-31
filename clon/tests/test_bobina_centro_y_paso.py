# -*- coding: utf-8 -*-
"""Bobina: mensajes claros."""
from omnicad import api
from omnicad.api.sesion import Sesion


def test_paso_que_no_entra_dice_las_dos_medidas():
    r = api.llamar(Sesion(), "create_coil", {"height": 30, "revolutions": 7, "section_size": 5})
    assert not r["ok"] and "4.28571 mm" in r["mensaje"] and "5 mm" in r["mensaje"], r
