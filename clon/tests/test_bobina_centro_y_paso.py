# -*- coding: utf-8 -*-
"""Bobina: mensajes claros con una expresión en centro_xyz y con un paso que no entra."""
from types import SimpleNamespace

import pytest

from omnicad import api
from omnicad.api.sesion import Sesion
from omnicad.timeline.documento import Documento
from omnicad.timeline.operaciones import Contexto
from omnicad.ui.comandos.crear import Bobina


def test_algo_que_no_es_numero_en_centro_xyz_lo_dice():
    s = Sesion()
    paso = api.llamar(s, "create_coil", {"center_point": [0, 0, 5]})["result"]["feature"]["id"]
    r = api.llamar(s, "edit_feature", {"feature": paso, "params": {"centro_xyz": [0, 0, {"x": 1}]}})
    assert not r["ok"] and "números en mm o expresiones" in r["mensaje"] and "inesperado" not in r["mensaje"], r
    assert api.llamar(s, "edit_feature", {"feature": paso, "params": {"centro_xyz": [0, 0, 9]}})["ok"]


def test_centro_xyz_con_parametros_y_un_diseno_guardado_da_lo_mismo():
    """B-2498: el centro sigue a un parámetro; con números (como se guardaba antes) la pieza es la misma."""
    def caja(s):
        return api.llamar(s, "get_scene_info", {})["result"]["bodies"][0]["bounding_box"]

    for herramienta in ("create_coil", "create_surface_coil"):
        s, numeros = Sesion(), Sesion()
        assert api.llamar(s, "create_parameter", {"name": "lejos", "expression": "15 mm"})["ok"]
        assert api.llamar(s, herramienta, {"center_point": ["lejos", "2 * lejos", 5]})["ok"]
        assert api.llamar(numeros, herramienta, {"center_point": [15, 30, 5]})["ok"]
        assert caja(s) == caja(numeros)
        x = caja(s)["min"][0]
        assert api.llamar(s, "set_parameter", {"name": "lejos", "expression": "40 mm"})["ok"]
        assert caja(s)["min"][0] == pytest.approx(x + 25)
        assert caja(Sesion(Documento.desde_dict(s.doc.a_dict()))) == caja(s)


def test_paso_que_no_entra_dice_las_dos_medidas():
    r = api.llamar(Sesion(), "create_coil", {"height": 30, "revolutions": 7, "section_size": 5})
    assert not r["ok"] and "4.28571 mm" in r["mensaje"] and "5 mm" in r["mensaje"], r


def test_editar_en_la_tarjeta_conserva_las_expresiones_del_centro():
    s = Sesion()
    api.llamar(s, "create_parameter", {"name": "lejos", "expression": "15 mm"})
    assert api.llamar(s, "create_coil", {"center_point": ["lejos", 0, 5]})["ok"]
    op = s.doc.operaciones[-1]
    ctx = SimpleNamespace(op=op, doc=s.doc, estado=s.doc.estado_final, al_abrir=None,
                          evaluar=lambda e: Contexto(s.doc.parametros.valores()).evaluar(e))
    v = Bobina().desde_op(op, ctx)
    assert v["plano"][0]["punto"] == [15.0, 0.0, 5.0]
    assert Bobina().construir(v, ctx).p["centro_xyz"] == ["lejos", 0.0, 5.0]
    v["plano"] = [{k: x for k, x in v["plano"][0].items() if k != "punto"}]     # sin punto marcado quedan igual
    assert Bobina().construir(v, ctx).p["centro_xyz"] == ["lejos", 0.0, 5.0]
