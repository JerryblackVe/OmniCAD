# -*- coding: utf-8 -*-
"""P-457 (lado API): drop_to_plane apoya sobre un plano de construcción o una cara plana, no solo sobre el piso Z = 0."""
import math

import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.timeline.ops_modificar import OpApoyar


def ok(s, nombre, **args):
    r = api.llamar(s, nombre, args)
    assert r["ok"], r
    return r["result"]


def caja(s, nombre):
    return next(c for c in ok(s, "get_scene_info")["bodies"] if c["name"] == nombre)["bounding_box"]


def _escena():
    s = api.Sesion()
    ok(s, "create_box", length=10, width=10, height=10, name="Base")
    ok(s, "create_box", length=10, width=10, height=10, x=60, name="Flota")
    ok(s, "move_body", body="Flota", translate=[0, 0, 100])
    return s


def test_apoya_sobre_un_plano_de_construccion():
    s = _escena()
    ok(s, "create_construction_plane", plane="XY", offset=20, name="Alto")
    r = ok(s, "drop_to_plane", body="Flota", plane="Alto")
    assert caja(s, "Flota")["min"][2] == pytest.approx(20)
    assert r["plane_distance"]["after"] == pytest.approx(0, abs=1e-6) and r["plane_distance"]["before"] > 50
    ok(s, "undo")
    assert caja(s, "Flota")["min"][2] > 50                      # se recalcula y se deshace como cualquier paso


def test_apoya_sobre_la_cara_de_otro_cuerpo():
    s = _escena()
    tapa = ok(s, "find_faces", body="Base", selector=">Z")["faces"][0]["id"]
    ok(s, "drop_to_plane", body="Flota", plane=tapa)
    techo = caja(s, "Base")["max"][2]
    assert caja(s, "Flota")["min"][2] == pytest.approx(techo)


def test_sin_plane_sigue_apoyando_en_el_piso():
    s = _escena()
    ok(s, "drop_to_plane", body="Flota")
    assert caja(s, "Flota")["min"][2] == pytest.approx(0, abs=1e-6)


def test_plane_rechaza_lo_que_no_es_plano():
    s = api.Sesion()
    ok(s, "create_cylinder", radius=5, height=10, name="Cil")
    ok(s, "create_box", length=10, width=10, height=10, x=60, name="Caja")
    lateral = ok(s, "find_faces", body="Cil", selector="%CYLINDER")["faces"][0]["id"]
    r = api.llamar(s, "drop_to_plane", {"body": "Caja", "plane": lateral})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r
    r = api.llamar(s, "drop_to_plane", {"body": "Caja", "plane": "NoExiste"})
    assert not r["ok"] and r["error_kind"] == "INVALID_ARGUMENTS", r


def test_distancia_minima_con_un_plano_inclinado_usa_el_teselado():
    s = api.Sesion()
    ok(s, "create_box", length=10, width=20, height=30, x=5, y=3, z=2, name="A")
    cuerpo = next(iter(s.doc.estado_final.cuerpos.values()))
    c = geo.caja_envolvente(cuerpo.forma)
    n = (1 / math.sqrt(2), 0, 1 / math.sqrt(2))
    esperado = (c[0][0] + c[0][2]) * n[0] - 4 * n[0]            # vértice más cercano al plano por (4, 0, 0)
    assert OpApoyar.distancia_minima(cuerpo, (4, 0, 0), n) == pytest.approx(esperado, abs=1e-3)
