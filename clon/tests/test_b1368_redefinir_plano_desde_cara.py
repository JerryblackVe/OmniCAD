# -*- coding: utf-8 -*-
"""B-1368: «Redefinir el plano de boceto» de un boceto que está sobre una cara (plana o curva) a otro plano: `edit_feature` acepta
`cara: null` y `ancla: null` (vuelven al valor por defecto) y el boceto sigue su camino sobre el plano nuevo."""
import pytest

from omnicad import api


def _ok(r):
    assert r["ok"], r
    return r["result"]


def _llamar(s, nombre, **args):
    return _ok(api.llamar(s, nombre, args))


def _boceto_sobre(s, selector):
    _llamar(s, "create_cylinder", height=60, radius=10)
    cara = _llamar(s, "find_faces", selector=selector)["faces"][0]["id"]
    sk = _llamar(s, "create_sketch", plane=cara)["sketch"]["id"]
    _llamar(s, "draw_rectangle", sketch=sk, x1=-5, y1=-5, x2=5, y2=5)
    return sk


@pytest.mark.parametrize("selector", [">Z", "%CYLINDER"])
def test_pasar_un_boceto_sobre_cara_al_plano_xy(selector):
    s = api.Sesion()
    sk = _boceto_sobre(s, selector)
    op = s.doc.operacion(sk)
    assert op.p["cara"] is not None
    r = api.llamar(s, "edit_feature", {"feature": sk, "params": {"plano": "XY", "marco": None, "cara": None, "ancla": None}})
    assert r["ok"], r
    op = s.doc.operacion(sk)
    assert op.p["plano"] == "XY" and op.p["cara"] is None and op.p["ancla"] is None
    assert s.doc.estado_final.bocetos[sk].mapa is None
    assert not _llamar(s, "get_sketch", sketch=sk).get("wrapped")


def test_un_texto_en_un_campo_de_referencia_sigue_rechazado():
    s = api.Sesion()
    sk = _boceto_sobre(s, ">Z")
    r = api.llamar(s, "edit_feature", {"feature": sk, "params": {"cara": ">Z"}})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS"


import os  # noqa: E402

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_p76_f2_interfaz as F2  # noqa: E402

ventana = F2.ventana


def test_redefinir_en_la_ventana_un_boceto_de_una_cara_curva_a_xy(ventana):
    from PySide6.QtTest import QTest

    from omnicad.nucleo import geometria as geo
    v = ventana
    sk = api.llamar(api.Sesion(v.doc), "create_sketch", {"plane": "XY"})["result"]["sketch"]["id"]
    v._elegir_plano(f"redefinir:{sk}", "Seleccione el nuevo plano")
    v._plano_elegido(F2._tocar(v, [0, -10, 30]))          # a la cara curva
    QTest.qWait(200)
    assert v.doc.operacion(sk).p["cara"] is not None
    v._elegir_plano(f"redefinir:{sk}", "Seleccione el nuevo plano")
    v._plano_elegido({"ref": "XY", "plano": geo.Plano("XY"), "marco": None})      # y de vuelta al plano
    QTest.qWait(200)
    op = v.doc.operacion(sk)
    assert op.p["plano"] == "XY" and op.p["cara"] is None and op.p["ancla"] is None and v.doc.estado_final.bocetos[sk].mapa is None
