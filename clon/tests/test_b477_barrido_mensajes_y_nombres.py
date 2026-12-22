# -*- coding: utf-8 -*-
"""B-477 (parte del Barrido): el motivo en vez de «sólido inválido» / «no encierra volumen» (Paralela que se acuesta
sobre el plano del perfil, esquina que casi vuelve sobre la ruta), `edit_feature` con los nombres en inglés de `sweep`,
ruta de 100 000 mm y conicidad negativa."""
import math

import pytest

from omnicad import api

CIRCULO = [{"type": "circle", "center": [0, 0], "radius": 3}]
RECTANGULO = [{"type": "rectangle", "corner1": [-3, -2], "corner2": [3, 2]}]


def _sesion(perfil, ruta, plano_ruta="XZ", plano_perfil=None):
    s = api.Sesion()
    perfil_args = {"name": "Perfil", "entities": perfil, **({"plane": plano_perfil} if plano_perfil else {})}
    for args in (perfil_args, {"plane": plano_ruta, "name": "Ruta", "entities": ruta}):
        assert api.llamar(s, "sketch_from_spec", args)["ok"]
    return s


def _barrer(s, **extra):
    return api.llamar(s, "sweep", {"sketch": "Perfil", "profile": 0, "path_sketch": "Ruta", **extra})


def _codo(grados, largo=30):
    """Ruta de dos rectas con un quiebre de `grados` entre ellas."""
    ang = math.radians(90 - grados)
    fin = [largo * math.cos(ang), largo + largo * math.sin(ang)]
    return [{"type": "line", "start": [0, 0], "end": [0, largo]}, {"type": "line", "start": [0, largo], "end": fin}]


def test_paralela_con_esquina_de_90_dice_que_queda_de_canto():
    r = _barrer(_sesion(RECTANGULO, _codo(90)), orientation="parallel")
    assert not r["ok"]
    assert "Paralela" in r["mensaje"] and "de canto" in r["mensaje"] and "inválido" not in r["mensaje"]


def test_paralela_en_ruta_cerrada_dice_que_queda_de_canto():
    ruta = [{"type": "circle", "center": [0, 0], "radius": 15}]
    s = _sesion([{"type": "circle", "center": [15, 0], "radius": 3}], ruta, "XY", "XZ")
    r = _barrer(s, orientation="parallel")
    assert not r["ok"]
    assert "Paralela" in r["mensaje"] and "de canto" in r["mensaje"] and "no encierra volumen" not in r["mensaje"]
    assert _barrer(s)["ok"]                                        # Perpendicular sobre la misma ruta anda


@pytest.mark.parametrize("perfil", [CIRCULO, RECTANGULO])
def test_esquina_casi_plana_dice_el_angulo(perfil):
    r = _barrer(_sesion(perfil, _codo(175)))
    assert not r["ok"]
    assert "esquina de 175°" in r["mensaje"] and "inválido" not in r["mensaje"]


def test_una_esquina_de_150_grados_perpendicular_sigue_andando():
    r = _barrer(_sesion(RECTANGULO, _codo(150)))
    assert r["ok"], r
    assert r["result"]["bodies_created"][0]["volume"] == pytest.approx(24 * 60, rel=1e-3)


def test_ruta_de_100000_mm():
    s = _sesion(CIRCULO, [{"type": "line", "start": [0, 0], "end": [0, 100000]}])
    r = _barrer(s)
    assert r["ok"], r
    assert r["result"]["bodies_created"][0]["volume"] == pytest.approx(math.pi * 9 * 100000, rel=1e-6)


def test_conicidad_negativa_en_una_ruta_corta_anda():
    s = _sesion(CIRCULO, [{"type": "line", "start": [0, 0], "end": [0, 10]}])
    r = _barrer(s, taper_angle=-10)
    assert r["ok"], r
    r1 = 3 - 10 * math.tan(math.radians(10))
    assert r["result"]["bodies_created"][0]["volume"] == pytest.approx(math.pi * 10 / 3 * (9 + 3 * r1 + r1 * r1), rel=1e-4)


def test_edit_feature_acepta_los_nombres_de_sweep():
    s = _sesion(CIRCULO, [{"type": "line", "start": [0, 0], "end": [0, 30]}])
    paso = _barrer(s)["result"]["feature"]["id"]
    r = api.llamar(s, "edit_feature", {"feature": paso, "params": {
        "taper_angle": 5, "path_distance": 0.5, "orientation": "parallel", "operation": "new_body"}})
    assert r["ok"], r
    p = s.paso(paso).p
    assert (p["conicidad"], p["distancia"], p["orientacion"], p["operacion"]) == (5, 0.5, "paralela", "nuevo")
    r1 = 3 + 15 * math.tan(math.radians(5))
    assert api.llamar(s, "get_physical_properties", {})["result"]["total"]["volume"] == pytest.approx(
        math.pi * 15 / 3 * (9 + 3 * r1 + r1 * r1), rel=1e-4)


def test_edit_feature_nombre_repetido_pide_uno_solo():
    s = _sesion(CIRCULO, [{"type": "line", "start": [0, 0], "end": [0, 30]}])
    paso = _barrer(s)["result"]["feature"]["id"]
    r = api.llamar(s, "edit_feature", {"feature": paso, "params": {"taper_angle": 5, "conicidad": 6}})
    assert not r["ok"] and "mismo campo" in r["mensaje"]


def test_edit_feature_acepta_los_nombres_de_create_surface_sweep():
    s = _sesion(CIRCULO, [{"type": "line", "start": [0, 0], "end": [0, 30]}])
    r = api.llamar(s, "create_surface_sweep", {"profiles": [{"sketch": "Perfil", "profile": 0}],
                                               "path": [{"sketch": "Ruta", "curve": 3}]})
    assert r["ok"], r
    paso = r["result"]["feature"]["id"]
    r = api.llamar(s, "edit_feature", {"feature": paso, "params": {"rail_scale": "stretch", "extent": "full",
                                                                    "twist_angle": 0, "path_distance": 0.5}})
    assert r["ok"], r
    p = s.paso(paso).p
    assert (p["escala_carril"], p["extension"], p["distancia"]) == ("estirar", "completa", 0.5)
