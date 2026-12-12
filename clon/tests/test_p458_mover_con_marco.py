# -*- coding: utf-8 -*-
"""P-458 (lado API): move_body acepta `frame` (plano o cara plana): translate y rotate se miden sobre sus ejes."""
import pytest

from omnicad import api


def ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def caja(s, nombre):
    return next(c for c in ok(s, "get_scene_info")["bodies"] if c["name"] == nombre)["bounding_box"]


def _escena():
    s = api.Sesion()
    ok(s, "create_box", length=10, width=10, height=10, name="Base")
    ok(s, "create_box", length=10, width=20, height=10, x=60, name="Mov")
    cara = ok(s, "find_faces", body="Base", selector=">X")["faces"][0]["id"]      # normal +X
    return s, cara


def test_translate_se_mide_sobre_los_ejes_de_la_cara():
    s, cara = _escena()
    antes = caja(s, "Mov")["min"]
    ok(s, "move_body", body="Mov", translate=[0, 0, 7], frame=cara)             # Z del marco = la normal = +X
    d = [a - b for a, b in zip(caja(s, "Mov")["min"], antes, strict=True)]
    assert d == pytest.approx([7, 0, 0], abs=1e-6)


def test_rotate_gira_alrededor_de_los_ejes_del_marco():
    s, cara = _escena()
    ok(s, "move_body", body="Mov", rotate=[0, 0, 90], frame=cara)               # 90° alrededor de la normal (X)
    b = caja(s, "Mov")
    assert b["max"][1] - b["min"][1] == pytest.approx(10) and b["max"][2] - b["min"][2] == pytest.approx(20)


def test_sin_frame_sigue_en_los_ejes_del_diseno():
    s, _ = _escena()
    antes = caja(s, "Mov")["min"]
    ok(s, "move_body", body="Mov", translate=[0, 0, 7])
    d = [a - b for a, b in zip(caja(s, "Mov")["min"], antes, strict=True)]
    assert d == pytest.approx([0, 0, 7], abs=1e-6)


@pytest.mark.parametrize("extra", [dict(type="rotate", axis="X"), dict(position=[0, 0, 0])])
def test_frame_con_otro_tipo_se_rechaza(extra):
    s, cara = _escena()
    r = api.llamar(s, "move_body", {"body": "Mov", "frame": cara, **extra})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r


def test_frame_que_no_es_plano_se_rechaza_y_no_crea_paso():
    s = api.Sesion()
    ok(s, "create_cylinder", radius=5, height=10, name="Cil")
    ok(s, "create_box", length=10, width=10, height=10, x=60, name="Mov")
    lateral = ok(s, "find_faces", body="Cil", selector="%CYLINDER")["faces"][0]["id"]
    pasos = len(ok(s, "get_timeline")["steps"])
    r = api.llamar(s, "move_body", {"body": "Mov", "translate": [1, 0, 0], "frame": lateral})
    assert not r["ok"], r
    assert len(ok(s, "get_timeline")["steps"]) == pasos
