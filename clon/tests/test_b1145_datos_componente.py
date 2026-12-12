# -*- coding: utf-8 -*-
"""B-1145: un solo lugar arma el dict de un componente; el sólido envolvente respeta el componente activo y lleva `base`."""
from omnicad import api
from omnicad.timeline.operaciones import datos_componente

from test_ensamblar_asm import llamar


def test_datos_componente_base_igual_a_matriz_y_extras():
    d = datos_componente("X", "P", True, origen="a.f3d")
    assert d["nombre"] == "X" and d["padre"] == "P" and d["fijo"] is True and d["origen"] == "a.f3d"
    assert d["base"] == d["matriz"] and d["base"] is not d["matriz"]


def test_envolvente_con_componente_activo_cuelga_de_el_y_tiene_base():
    s = api.Sesion()
    a = llamar(s, "create_box", length=10, width=10, height=10)["bodies_created"][0]["id"]
    llamar(s, "create_component", bodies=[a], name="Activo")
    llamar(s, "activate_component", component="Activo")
    llamar(s, "create_bounding_solid", bodies=[a], component=True)
    comps = s.doc.estado_final.componentes
    nuevo = [k for k, d in comps.items() if d["nombre"] != "Activo"]
    assert len(nuevo) == 1
    activo = next(k for k, d in comps.items() if d["nombre"] == "Activo")
    assert comps[nuevo[0]]["padre"] == activo and "base" in comps[nuevo[0]]
