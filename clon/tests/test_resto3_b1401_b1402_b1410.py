"""RESTO-3: B-1401 (bobina de más de 20 m de hélice), B-1402 (celosía al reabrir) y B-1410 (peso de la solevación)."""
import math
import time

import numpy as np
import pytest

from omnicad import api
from omnicad.nucleo import geometria as geo
from omnicad.nucleo import solidos_crear as sc
from omnicad.nucleo.solidos_crear_bobina_tuberia import TOPE_LARGO_HELICE

Z = (0, 0, 1)


def test_b1401_bobina_enorme_se_rechaza_rapido():
    t = time.perf_counter()
    with pytest.raises(Exception, match="demasiado grande"):
        sc.bobina((0, 0, 0), Z, diametro=20, revoluciones=20, altura=1e6, angulo=15, tamano_seccion=3)
    with pytest.raises(Exception, match="demasiado grande"):         # lo mismo con un millón de vueltas
        sc.bobina((0, 0, 0), Z, diametro=20, revoluciones=1e6, paso=6, tamano_seccion=3)
    with pytest.raises(Exception, match="demasiado grande"):         # y con una espiral que se abre sin fin
        sc.bobina((0, 0, 0), Z, diametro=20, revoluciones=1e5, paso=6, tamano_seccion=3, tipo="espiral")
    assert time.perf_counter() - t < 2


def test_b1401_bobina_grande_pero_razonable_sigue_andando():
    forma = sc.bobina((0, 0, 0), Z, diametro=1000, revoluciones=5, altura=30, tamano_seccion=3)    # 15,7 m de hélice
    assert 5 * math.hypot(2 * math.pi * 500, 6) < TOPE_LARGO_HELICE
    assert geo.es_valida(forma)


def test_b1401_superficie_enorme_da_error_y_el_documento_queda_igual():
    s = api.Sesion()
    r = api.llamar(s, "create_surface_coil", {"diameter": 20, "revolutions": 20, "height": 1e6, "angle": 15})
    assert not r["ok"] and "demasiado grande" in r["mensaje"]
    assert api.llamar(s, "get_scene_info", {})["result"]["bodies"] == []


def test_b1402_la_celosia_no_cambia_al_guardar_y_reabrir(tmp_path):
    s = api.Sesion()
    for tool, args in [("create_sketch", {}), ("draw_rectangle", {"x1": 0, "y1": 0, "x2": 60, "y2": 40}),
                       ("draw_circle", {"radius": 8}),
                       ("extrude", {"sketch": "Boceto1", "profile": "all", "taper_angle": -5}),
                       ("create_lattice_infill", {"body": "op2.c2"})]:
        assert api.llamar(s, tool, args)["ok"], tool
    ruta = str(tmp_path / "celosia.omnicad")
    assert api.llamar(s, "save_document", {"path": ruta, "overwrite": True})["ok"]
    otra = api.Sesion()
    assert api.llamar(otra, "open_document", {"path": ruta})["ok"]
    antes, despues = s.cuerpo("op3.c1").forma, otra.cuerpo("op3.c1").forma
    assert np.array_equal(antes.vertices, despues.vertices) and np.array_equal(antes.caras, despues.caras)


@pytest.mark.parametrize("peso", [10, 1000])
def test_b1410_peso_de_la_solevacion_tiene_tope(peso):
    s = api.Sesion()
    r = api.llamar(s, "create_surface_loft", {"profiles": ["x", "y"], "start_condition": {"type": "tangent", "weight": peso}})
    assert not r["ok"] and "5 o menos" in r["mensaje"]


def test_b1410_el_peso_tope_se_acepta():
    s = api.Sesion()
    for tool, args in [("create_sketch", {}), ("draw_circle", {"radius": 5}),
                       ("create_construction_plane", {"plane": "XY", "offset": 20, "name": "P20"}),
                       ("create_sketch", {"plane": "P20"}), ("draw_circle", {"radius": 5})]:
        assert api.llamar(s, tool, args)["ok"], tool
    r = api.llamar(s, "create_surface_loft", {"profiles": [{"sketch": "Boceto1", "curve": 1}, {"sketch": "Boceto2", "curve": 1}],
                                              "start_condition": {"type": "direction", "weight": 5}})
    assert r["ok"], r
